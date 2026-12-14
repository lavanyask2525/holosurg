"""Build a 3D volume (with patient-space geometry) from a DICOM series."""
from dataclasses import dataclass, field

import numpy as np
from pydicom.dataset import Dataset


@dataclass
class Volume:
    data: np.ndarray                 # (k, r, c) = (slice, row, column), float32 (HU for CT)
    origin: np.ndarray               # LPS mm of voxel (0,0,0)
    row_dir: np.ndarray              # unit vector: increasing column index (DICOM IOP[0:3])
    col_dir: np.ndarray              # unit vector: increasing row index   (DICOM IOP[3:6])
    slice_vec: np.ndarray            # LPS mm step between consecutive slices
    pixel_spacing: tuple[float, float]  # (row spacing, column spacing) mm
    modality: str = "OT"
    info: dict = field(default_factory=dict)

    @property
    def spacing(self) -> tuple[float, float, float]:
        return (float(np.linalg.norm(self.slice_vec)), float(self.pixel_spacing[0]), float(self.pixel_spacing[1]))

    def index_to_lps(self) -> np.ndarray:
        """4x4 matrix mapping homogeneous (c, r, k, 1) voxel indices to LPS mm."""
        m = np.eye(4)
        m[:3, 0] = self.row_dir * self.pixel_spacing[1]
        m[:3, 1] = self.col_dir * self.pixel_spacing[0]
        m[:3, 2] = self.slice_vec
        m[:3, 3] = self.origin
        return m


# LPS (mm) -> three.js model space (metres, Y-up): X = patient Left, Y = Superior, Z = Anterior
LPS_TO_THREE = np.array([
    [1, 0, 0, 0],
    [0, 0, 1, 0],
    [0, -1, 0, 0],
    [0, 0, 0, 1],
], dtype=float)


def model_matrix(vol: Volume) -> np.ndarray:
    """4x4 matrix: (c, r, k, 1) voxel index -> centred three.js model coords in metres."""
    m = LPS_TO_THREE @ vol.index_to_lps()
    k, r, c = vol.data.shape
    corners = np.array([[x, y, z, 1] for x in (0, c - 1) for y in (0, r - 1) for z in (0, k - 1)]).T
    pts = (m @ corners)[:3]
    centre = (pts.min(axis=1) + pts.max(axis=1)) / 2
    t = np.eye(4)
    t[:3, 3] = -centre
    s = np.diag([1e-3, 1e-3, 1e-3, 1.0])
    return s @ t @ m


def _f(v, default):
    try:
        return [float(x) for x in v]
    except Exception:
        return default


def build_volume(datasets: list[Dataset]) -> Volume:
    """Select the largest image series, sort slices spatially and stack them."""
    series: dict[str, list[Dataset]] = {}
    for ds in datasets:
        if "PixelData" not in ds:
            continue
        uid = str(ds.get("SeriesInstanceUID", "unknown"))
        series.setdefault(uid, []).append(ds)
    if not series:
        raise ValueError("No DICOM images with pixel data were found in the upload.")

    slices = max(series.values(), key=len)
    first = slices[0]

    # Multi-frame (enhanced) object: treat frames as slices
    if len(slices) == 1 and int(first.get("NumberOfFrames", 1)) > 1:
        return _from_multiframe(first)

    if len(slices) < 3:
        raise ValueError("A 3D reconstruction needs at least 3 slices in one series.")

    iop = _f(first.get("ImageOrientationPatient"), [1, 0, 0, 0, 1, 0])
    row_dir, col_dir = np.array(iop[:3]), np.array(iop[3:])
    normal = np.cross(row_dir, col_dir)

    def pos(ds):
        return np.array(_f(ds.get("ImagePositionPatient"), [0, 0, float(ds.get("InstanceNumber", 0))]))

    slices.sort(key=lambda d: float(np.dot(pos(d), normal)))
    shape = (int(first.Rows), int(first.Columns))
    slices = [s for s in slices if (int(s.Rows), int(s.Columns)) == shape]

    stack = []
    for ds in slices:
        arr = ds.pixel_array.astype(np.float32)
        if arr.ndim == 3:  # RGB etc. -> luminance
            arr = arr.mean(axis=-1)
        arr = arr * float(ds.get("RescaleSlope", 1) or 1) + float(ds.get("RescaleIntercept", 0) or 0)
        stack.append(arr)
    data = np.stack(stack)

    p0, pn = pos(slices[0]), pos(slices[-1])
    if np.linalg.norm(pn - p0) > 1e-6:
        slice_vec = (pn - p0) / (len(slices) - 1)
    else:
        st = float(first.get("SpacingBetweenSlices", first.get("SliceThickness", 1.0)) or 1.0)
        slice_vec = normal * st

    ps = _f(first.get("PixelSpacing"), [1.0, 1.0])
    return Volume(
        data=data, origin=p0, row_dir=row_dir, col_dir=col_dir, slice_vec=slice_vec,
        pixel_spacing=(ps[0], ps[1]), modality=str(first.get("Modality", "OT")),
        info=_safe_info(first, len(slices)),
    )


def _from_multiframe(ds: Dataset) -> Volume:
    data = ds.pixel_array.astype(np.float32)
    data = data * float(ds.get("RescaleSlope", 1) or 1) + float(ds.get("RescaleIntercept", 0) or 0)
    ps, st, iop, ipp = [1.0, 1.0], 1.0, [1, 0, 0, 0, 1, 0], [0, 0, 0]
    try:
        shared = ds.SharedFunctionalGroupsSequence[0]
        pm = shared.PixelMeasuresSequence[0]
        ps = _f(pm.PixelSpacing, ps)
        st = float(pm.get("SpacingBetweenSlices", pm.get("SliceThickness", 1.0)))
        iop = _f(shared.PlaneOrientationSequence[0].ImageOrientationPatient, iop)
        ipp = _f(ds.PerFrameFunctionalGroupsSequence[0].PlanePositionSequence[0].ImagePositionPatient, ipp)
    except Exception:
        pass
    row_dir, col_dir = np.array(iop[:3]), np.array(iop[3:])
    return Volume(
        data=data, origin=np.array(ipp), row_dir=row_dir, col_dir=col_dir,
        slice_vec=np.cross(row_dir, col_dir) * st, pixel_spacing=(ps[0], ps[1]),
        modality=str(ds.get("Modality", "OT")), info=_safe_info(ds, data.shape[0]),
    )


def _safe_info(ds: Dataset, n: int) -> dict:
    """Non-identifying descriptive metadata only."""
    return {
        "modality": str(ds.get("Modality", "")),
        "body_part": str(ds.get("BodyPartExamined", "")),
        "study_description": str(ds.get("StudyDescription", "")),
        "series_description": str(ds.get("SeriesDescription", "")),
        "manufacturer": str(ds.get("Manufacturer", "")),
        "slice_count": n,
        "patient_sex": str(ds.get("PatientSex", "")),
        "patient_age": str(ds.get("PatientAge", "")),
    }
