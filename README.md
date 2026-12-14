# HoloSurg-X

**Team Error 505** · Sarangi Sajith, Lavanya Sasikumar, Ashmin Rose Babu, Alias P Biju

HoloSurg-X is an open-source web platform that turns CT and MRI DICOM series into interactive 3D anatomical
models. You can explore them in the browser or place them in the room through **WebXR augmented reality on an
ordinary smartphone or tablet**, with no headset needed.

```
DICOM upload ─► De-identification ─► Volume reconstruction ─► Segmentation ─► Marching cubes ─► GLB ─► Three.js / WebXR
 (zip/folder)    (PS3.15 subset)      (patient-space sort)     (classical│MONAI)  (smooth+decimate)       (desktop + AR)
```

## Features

| Area | What it does |
|---|---|
| Upload | Drag-and-drop DICOM files, a folder or a `.zip`. Upload progress is shown, and file names are never sent to the server. |
| Privacy | Every file is de-identified before it is stored: names, IDs, dates, addresses, institutions, physicians, private tags and all PN elements (even inside sequences) are removed; UIDs are re-mapped and ages over 89 are capped. The original upload is deleted. There is a one-click **de-identification audit**. |
| Reconstruction | Picks the largest series, sorts slices along the true slice normal (`ImagePositionPatient`/`ImageOrientationPatient`) and applies the rescale slope/intercept (HU). Also supports multi-frame (enhanced) DICOM. |
| Segmentation | **CT:** skin, bone, soft-tissue organs and enhancing lesion candidates. **MR:** body, parenchyma and hyperintense lesion candidates. A **MONAI/PyTorch** model plugs in through `HOLOSURG_MONAI_MODEL`. |
| 3D model | Gaussian-smoothed marching cubes, Taubin smoothing and quadric decimation, exported as one multi-material **GLB** in real-world metres, oriented anatomically. |
| 3D viewer | Orbit, zoom and standard views (A/P/L/R/S/I); per-structure visibility, opacity and "solo"; volume (ml) and extent for each structure. |
| Slicing | Axial, coronal and sagittal MPR with CT window presets. The **3D model can be cut at the current slice**, and the slice image can be shown *inside* the 3D model. |
| Measurement | Click two points on the surface to get the distance in mm. This works in AR too, by aiming at the centre of the screen. |
| AR (WebXR) | Surface detection with a hit-test reticle, tap to place, life-size or 0.5×/2×/4× scale, rotation, live slicing, measuring and repositioning. |
| AR fallback | `<model-viewer>` opens Scene Viewer on Android or Quick Look on iOS, and a QR code opens the study on a phone. |
| Demo | **"Generate demo CT"** writes a synthetic abdominal CT with a liver tumour as real DICOM *with fake PHI*, so the whole pipeline, de-identification included, can be shown without patient data. |

## Quick start

Requirements: Python 3.10 or newer and Node 18 or newer.

```bash
# Backend
cd backend
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

```bash
# Frontend (second terminal)
cd frontend
npm install
npm run dev          # http://localhost:5173
```

Open the app and click **Generate demo CT**. The study is ready in a few seconds.

### Using AR on a phone or tablet

WebXR needs HTTPS. Run the frontend with

```bash
npm run dev:https    # Vite prints a "Network: https://192.168.x.x:5173" URL
```

Open that URL on the phone (same Wi-Fi) and accept the self-signed certificate.
* **Android (Chrome with ARCore):** tap **Enter AR**, move the phone until the ring appears, then tap to place.
* **iPhone/iPad:** Safari has no WebXR. **View in AR** opens the model in Quick Look instead.

Alternatively, `./run.sh` starts both servers.

### Single-process deployment

`npm run build` in `frontend/` makes FastAPI serve the built app from `frontend/dist` at `/`. Put it behind an
HTTPS reverse proxy (Caddy or nginx) for AR.

## Deploying (Vercel + Render)

The **frontend** is a static Vite app and is deployed on **Vercel**. The **backend** needs persistent disk,
long-running background jobs and scientific Python libraries, which Vercel serverless functions don't support,
so it runs as a **Docker** web service on **Render**. Any Docker host works, e.g. Railway, Fly.io or Hugging Face
Spaces.

**1. Backend on Render** (deploy it first: the frontend needs its URL)
1. Go to [render.com](https://render.com) → **New → Blueprint** → connect GitHub and select this repository.
   Render reads `render.yaml` and builds `backend/Dockerfile`.
2. Once it's live, copy the URL, e.g. `https://holosurg-api.onrender.com`, and open
   `…/api/health` to check it returns `{"ok":true}`.

**2. Frontend on Vercel**
1. Go to [vercel.com/new](https://vercel.com/new) and import this repository.
2. Set **Root Directory** to `frontend`. The framework (Vite) is detected automatically.
3. Under **Environment Variables**, add `VITE_API_BASE` = your Render URL, with no trailing slash.
4. Click **Deploy**. Every push to `main` redeploys automatically.

**3. Lock down CORS**: in Render, set `HOLOSURG_CORS` to your Vercel URL, e.g. `https://holosurg.vercel.app`.

Notes:
* Vercel serves HTTPS, so **WebXR AR works directly from the Vercel URL** on an Android phone.
* Render's free plan sleeps after inactivity (the first request takes about a minute) and its disk is
  **ephemeral**, so studies disappear on restart or redeploy. That's fine for demos. For persistence, add a
  Render disk mounted at `/data` (paid plan).
* The free plan has 512 MB RAM. That is enough for the demo CT and moderate scans; large studies (500+ slices at
  512×512) need a bigger instance or a lower `HOLOSURG_MAX_AXIS`.

## Configuration (environment variables)

| Variable | Default | |
|---|---|---|
| `HOLOSURG_STORAGE` | `backend/storage` | Where de-identified data, volumes and models are stored |
| `HOLOSURG_DB` | `<storage>/holosurg.db` | SQLite file (the `db.py` interface is small, so swapping in PostgreSQL is easy) |
| `HOLOSURG_MAX_UPLOAD_MB` | `1024` | Upload size limit |
| `HOLOSURG_MAX_FILES` | `4000` | File-count limit (also applies inside zips) |
| `HOLOSURG_MAX_AXIS` | `256` | Down-sampling target for segmentation and meshing |
| `HOLOSURG_TARGET_FACES` | `120000` | Decimation target per structure |
| `HOLOSURG_MONAI_MODEL` | – | Path to a TorchScript segmentation model (needs `torch` and `monai`) |
| `HOLOSURG_CORS` | `*` | Comma-separated allowed origins |

## API

| Method | Path | |
|---|---|---|
| `POST` | `/api/studies?label=…` | multipart `files` (DICOM files and/or zip). Returns `202 {id}` |
| `POST` | `/api/demo` | Creates the synthetic phantom study |
| `GET` | `/api/studies`, `/api/studies/{id}` | Status, progress and metadata (structures, geometry, window) |
| `GET` | `/api/studies/{id}/model.glb` | 3D model |
| `GET` | `/api/studies/{id}/slice/{axial\|coronal\|sagittal}/{i}.png?wc=&ww=` | Windowed slice |
| `GET` | `/api/studies/{id}/audit` | Re-scans the stored DICOM for remaining PHI |
| `DELETE` | `/api/studies/{id}` | Deletes all data for the study |

Interactive docs are at `http://localhost:8000/docs`.

## Project layout

```
backend/app/
  main.py          FastAPI routes, secure upload (size limits, zip-slip guard), slice rendering
  deid.py          DICOM de-identification
  volume.py        Series selection, spatial sorting, voxel→patient→model geometry
  segmentation.py  Classical CT/MR segmentation and the optional MONAI engine
  mesh.py          Marching cubes, smoothing, decimation, GLB export
  pipeline.py      Background processing job
  phantom.py       Synthetic CT DICOM generator
  db.py            SQLite persistence
backend/tests/     End-to-end pipeline and security tests (pytest)
frontend/src/
  pages/Dashboard.jsx      Upload, studies list, live progress
  pages/Viewer.jsx         3D viewer, structures, tools, AR overlay UI
  three/SceneEngine.js     Three.js engine: GLB, clipping, slice-in-3D, measuring, WebXR hit-test
  three/sliceGeometry.js   Voxel-index → model-space mapping (shared with the backend matrix)
  components/SlicePanel.jsx  MPR viewer
  components/ARFallback.jsx  model-viewer / Quick Look / QR
```

Geometry note: the backend sends a single 4×4 `index_to_model` matrix (voxel `(c,r,k)` → metres, X = patient
left, Y = superior, Z = anterior). The 3D mesh, the clipping plane and the textured slice all use it, so they
always line up.

## Tests

```bash
cd backend && pip install -r requirements-dev.txt && python -m pytest -q
```

## Limitations and disclaimer

This is a research and education prototype, **not a medical device**. The classical segmentation is a
transparent baseline, and its lesion "candidates" are heuristics. Use a validated model (for example from the
MONAI Model Zoo) through `HOLOSURG_MONAI_MODEL` for real use, and have every result verified by a qualified
clinician. De-identification covers DICOM header tags but **not burned-in pixel annotations**. There is no
authentication yet: run it only on a trusted network or behind an authenticating proxy.
