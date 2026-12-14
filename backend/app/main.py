"""HoloSurg-X API."""
import io
import logging
import shutil
import uuid
import zipfile
from pathlib import Path

import numpy as np
from fastapi import BackgroundTasks, FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from PIL import Image

from . import db
from .config import CORS_ORIGINS, MAX_FILES, MAX_UPLOAD_BYTES, STORAGE_DIR
from .deid import has_phi, read_dataset
from .phantom import write_phantom_series
from .pipeline import process_study, study_dir

logging.basicConfig(level=logging.INFO)
app = FastAPI(title="HoloSurg-X API", version="1.0.0")
app.add_middleware(
    CORSMiddleware, allow_origins=CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"],
)
db.init_db()

UPLOAD_TMP = STORAGE_DIR / "incoming"
UPLOAD_TMP.mkdir(parents=True, exist_ok=True)


def _valid_id(study_id: str) -> str:
    try:
        return str(uuid.UUID(study_id))
    except ValueError:
        raise HTTPException(400, "Invalid study id") from None


def _require(study_id: str, ready: bool = False) -> dict:
    s = db.get_study(_valid_id(study_id))
    if not s:
        raise HTTPException(404, "Study not found")
    if ready and s["status"] != "ready":
        raise HTTPException(409, f"Study is {s['status']}")
    return s


def _safe_extract(zf: zipfile.ZipFile, dest: Path, budget: int) -> int:
    """Extract a zip while guarding against zip-slip, zip bombs and too many entries."""
    total, count = 0, 0
    for info in zf.infolist():
        if info.is_dir():
            continue
        count += 1
        total += info.file_size
        if count > MAX_FILES or total > budget:
            raise HTTPException(413, "Archive exceeds size / file-count limits")
        target = (dest / f"z{count:05d}.dcm").resolve()  # never trust names inside the archive
        if dest.resolve() not in target.parents:
            raise HTTPException(400, "Unsafe path in archive")
        with zf.open(info) as src, open(target, "wb") as dst:
            shutil.copyfileobj(src, dst)
    return count


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/studies")
def list_studies():
    out = []
    for s in db.list_studies():
        meta = s.pop("meta") or {}
        s["summary"] = {k: meta.get(k) for k in ("modality", "study_description", "slice_count", "body_part")}
        s["structures"] = [x["name"] for x in meta.get("structures", [])]
        out.append(s)
    return out


@app.post("/api/studies", status_code=202)
async def upload_study(
    background: BackgroundTasks,
    files: list[UploadFile] = File(...),
    label: str = Query("Untitled study", max_length=120),
):
    if len(files) > MAX_FILES:
        raise HTTPException(413, f"Too many files (max {MAX_FILES})")
    study_id = str(uuid.uuid4())
    raw = UPLOAD_TMP / study_id
    raw.mkdir(parents=True)
    written = 0
    try:
        for i, f in enumerate(files):
            data = await f.read(MAX_UPLOAD_BYTES - written + 1)
            written += len(data)
            if written > MAX_UPLOAD_BYTES:
                raise HTTPException(413, "Upload too large")
            if data[:4] == b"PK\x03\x04":
                with zipfile.ZipFile(io.BytesIO(data)) as zf:
                    _safe_extract(zf, raw, MAX_UPLOAD_BYTES * 4)
            else:
                (raw / f"u{i:05d}.dcm").write_bytes(data)  # original filename is discarded
    except HTTPException:
        shutil.rmtree(raw, ignore_errors=True)
        raise
    except zipfile.BadZipFile:
        shutil.rmtree(raw, ignore_errors=True)
        raise HTTPException(400, "Corrupt zip archive") from None

    db.create_study(study_id, label.strip() or "Untitled study")
    background.add_task(process_study, study_id, raw)
    return {"id": study_id, "status": "queued"}


@app.post("/api/demo", status_code=202)
def create_demo(background: BackgroundTasks):
    """Generate a synthetic abdominal CT (with fake PHI) and run it through the full pipeline."""
    study_id = str(uuid.uuid4())
    raw = UPLOAD_TMP / study_id
    write_phantom_series(raw)
    db.create_study(study_id, "Demo: synthetic abdominal CT with liver lesion")
    background.add_task(process_study, study_id, raw)
    return {"id": study_id, "status": "queued"}


@app.get("/api/studies/{study_id}")
def get_study(study_id: str):
    return _require(study_id)


@app.delete("/api/studies/{study_id}", status_code=204)
def delete_study(study_id: str):
    s = _require(study_id)
    shutil.rmtree(study_dir(s["id"]), ignore_errors=True)
    db.delete_study(s["id"])
    return Response(status_code=204)


@app.get("/api/studies/{study_id}/model.glb")
def get_model(study_id: str):
    s = _require(study_id, ready=True)
    path = study_dir(s["id"]) / "model.glb"
    return FileResponse(path, media_type="model/gltf-binary", filename=f"holosurg-{s['id'][:8]}.glb")


_volume_cache: dict[str, np.ndarray] = {}


def _volume(study_id: str) -> np.ndarray:
    if study_id not in _volume_cache:
        if len(_volume_cache) > 4:
            _volume_cache.pop(next(iter(_volume_cache)))
        _volume_cache[study_id] = np.load(study_dir(study_id) / "volume.npy", mmap_mode="r")
    return _volume_cache[study_id]


@app.get("/api/studies/{study_id}/slice/{axis}/{index}.png")
def get_slice(study_id: str, axis: str, index: int,
              wc: float | None = None, ww: float | None = None):
    s = _require(study_id, ready=True)
    vol = _volume(s["id"])
    k, r, c = vol.shape
    meta = s["meta"]
    if axis == "axial":
        img = vol[min(max(index, 0), k - 1)]
        aspect = meta["spacing_mm"][1] / meta["spacing_mm"][2]
    elif axis == "coronal":
        img = vol[:, min(max(index, 0), r - 1), :][::-1]
        aspect = meta["spacing_mm"][0] / meta["spacing_mm"][2]
    elif axis == "sagittal":
        img = vol[:, :, min(max(index, 0), c - 1)][::-1]
        aspect = meta["spacing_mm"][0] / meta["spacing_mm"][1]
    else:
        raise HTTPException(400, "axis must be axial, coronal or sagittal")
    wc = meta["window"]["center"] if wc is None else wc
    ww = meta["window"]["width"] if ww is None else max(ww, 1)
    lo = wc - ww / 2
    u8 = (np.clip((np.asarray(img, dtype=np.float32) - lo) / ww, 0, 1) * 255).astype(np.uint8)
    im = Image.fromarray(u8)
    if abs(aspect - 1) > 0.01:  # correct anisotropic voxels for display
        im = im.resize((im.width, max(1, round(im.height * aspect))), Image.BILINEAR)
    buf = io.BytesIO()
    im.save(buf, format="PNG", optimize=False)
    return Response(buf.getvalue(), media_type="image/png", headers={"Cache-Control": "max-age=3600"})


@app.get("/api/studies/{study_id}/audit")
def deid_audit(study_id: str):
    """Re-scan the stored DICOM files and report any remaining identifying tags."""
    s = _require(study_id, ready=True)
    files = sorted((study_dir(s["id"]) / "dicom").glob("*.dcm"))
    leaks: set[str] = set()
    names = set()
    for p in files[:: max(1, len(files) // 25)]:
        ds = read_dataset(p)
        if ds is None:
            continue
        leaks.update(has_phi(ds))
        names.add(str(ds.get("PatientName", "")))
    return {"files_checked": min(len(files), 25), "total_files": len(files),
            "patient_names": sorted(names), "remaining_phi_tags": sorted(leaks), "clean": not leaks}


# Serve the built React app (frontend/dist) when present, for single-process deployment
_dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if _dist.exists():
    from fastapi.staticfiles import StaticFiles

    app.mount("/assets", StaticFiles(directory=_dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, "Not found")
        f = (_dist / path).resolve()
        if path and _dist in f.parents and f.is_file():
            return FileResponse(f)
        return FileResponse(_dist / "index.html")  # client-side routes such as /study/<id>
