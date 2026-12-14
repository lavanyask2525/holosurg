"""End-to-end processing: raw upload -> de-identified DICOM -> volume -> segmentation -> GLB."""
import logging
import math
import shutil
import traceback
from pathlib import Path

import numpy as np

from . import db
from .config import MAX_VOXELS_PER_AXIS, STORAGE_DIR
from .deid import deidentify, read_dataset
from .mesh import build_glb
from .segmentation import segment
from .volume import build_volume, model_matrix

log = logging.getLogger("holosurg.pipeline")


def study_dir(study_id: str) -> Path:
    return STORAGE_DIR / "studies" / study_id


def default_window(modality: str, data: np.ndarray) -> dict:
    if modality == "CT":
        return {"center": 40, "width": 400}
    lo, hi = np.percentile(data[::2, ::4, ::4], [1, 99.5])
    return {"center": float((lo + hi) / 2), "width": float(max(hi - lo, 1))}


def process_study(study_id: str, raw_dir: Path) -> None:
    out = study_dir(study_id)
    anon_dir = out / "dicom"
    anon_dir.mkdir(parents=True, exist_ok=True)
    try:
        # 1. De-identify every file before anything else touches it
        db.update_study(study_id, status="processing", progress=5, message="De-identifying DICOM")
        files = [p for p in raw_dir.rglob("*") if p.is_file()]
        datasets = []
        for i, p in enumerate(files):
            ds = read_dataset(p)
            if ds is None or "PixelData" not in ds and "SOPClassUID" not in ds:
                continue
            ds = deidentify(ds, study_id)
            ds.save_as(anon_dir / f"{i:05d}.dcm", enforce_file_format=False)
            datasets.append(ds)
        shutil.rmtree(raw_dir, ignore_errors=True)  # originals with PHI are never retained
        if not datasets:
            raise ValueError("No readable DICOM files found.")

        # 2. Volume reconstruction
        db.update_study(study_id, progress=20, message=f"Reconstructing volume from {len(datasets)} images")
        vol = build_volume(datasets)
        del datasets
        np.save(out / "volume.npy", vol.data.astype(np.int16 if vol.data.max() < 32767 else np.float32))
        mm = model_matrix(vol)

        # 3. Down-sample for segmentation / meshing
        step = tuple(max(1, math.ceil(n / MAX_VOXELS_PER_AXIS)) for n in vol.data.shape)
        small = vol.data[::step[0], ::step[1], ::step[2]]
        sp = vol.spacing
        small_spacing = (sp[0] * step[0], sp[1] * step[1], sp[2] * step[2])

        db.update_study(study_id, progress=40, message="Segmenting anatomical structures")
        structures, engine = segment(small, vol.modality, small_spacing)

        db.update_study(study_id, progress=65, message="Generating 3D meshes (marching cubes)")
        glb, stats = build_glb(structures, mm, step, float(np.prod(small_spacing)) / 1000.0)
        (out / "model.glb").write_bytes(glb)

        k, r, c = vol.data.shape
        meta = {
            **vol.info,
            "modality": vol.modality,
            "shape": [k, r, c],
            "spacing_mm": [round(x, 4) for x in sp],
            "index_to_model": mm.tolist(),   # (c, r, k, 1) -> model metres; used for slice <-> clip sync
            "window": default_window(vol.modality, vol.data),
            "value_range": [float(vol.data.min()), float(vol.data.max())],
            "structures": stats,
            "segmentation_engine": engine,
            "deidentified": True,
            "glb_bytes": len(glb),
        }
        db.update_study(study_id, status="ready", progress=100, message="Ready", modality=vol.modality, meta=meta)
    except Exception as exc:  # noqa: BLE001
        log.error("Processing failed for %s: %s\n%s", study_id, exc, traceback.format_exc())
        shutil.rmtree(raw_dir, ignore_errors=True)
        db.update_study(study_id, status="failed", message=str(exc)[:500])
