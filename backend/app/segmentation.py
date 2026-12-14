"""Anatomical structure segmentation.

Two engines are available:

* ``monai`` - if HOLOSURG_MONAI_MODEL points at a TorchScript model (e.g. a MONAI bundle export),
  it is run with sliding-window inference and its labels are used.
* ``classical`` (default) - modality-aware thresholding + morphology + connected components.
  This is a transparent baseline, NOT a diagnostic tool; lesion candidates are labelled as such.
"""
from dataclasses import dataclass

import numpy as np
from scipy import ndimage as ndi
from skimage.filters import threshold_otsu

from .config import MONAI_MODEL_PATH


@dataclass
class Structure:
    key: str
    name: str
    mask: np.ndarray
    color: tuple[float, float, float]
    opacity: float
    smooth: int = 10
    sigma: float = 1.0  # Gaussian pre-smoothing before marching cubes (keep low for thin structures)


def _largest_components(mask: np.ndarray, n: int = 1) -> np.ndarray:
    lab, num = ndi.label(mask)
    if num == 0:
        return mask
    sizes = ndi.sum(mask, lab, range(1, num + 1))
    keep = np.argsort(sizes)[::-1][:n] + 1
    return np.isin(lab, keep)


def _fill_holes_2d(mask: np.ndarray) -> np.ndarray:
    out = np.empty_like(mask)
    for i in range(mask.shape[0]):
        out[i] = ndi.binary_fill_holes(mask[i])
    return out


def _voxel_ml(spacing) -> float:
    return float(np.prod(spacing)) / 1000.0


def segment_ct(vol: np.ndarray, spacing) -> list[Structure]:
    structures = []
    body = vol > -400
    body = ndi.binary_opening(body, iterations=1)
    body = _largest_components(body)
    body = _fill_holes_2d(body)
    structures.append(Structure("skin", "Skin / body surface", body, (0.94, 0.76, 0.66), 0.18, 15))

    bone = (vol >= 250) & body
    bone = ndi.binary_opening(bone, iterations=1)
    if bone.sum() > 50:
        structures.append(Structure("bone", "Bone", bone, (0.96, 0.94, 0.86), 1.0, 6, 0.5))

    # Lesion candidates: enhancing soft tissue (90-200 HU) clusters, away from bone,
    # with plausible volume. Purely heuristic - intended to be replaced by the MONAI engine.
    enh = (vol > 90) & (vol < 200) & body
    enh = ndi.binary_opening(enh, iterations=2)
    near_bone = ndi.binary_dilation(bone, iterations=3) if bone.any() else np.zeros_like(bone)
    lab, num = ndi.label(enh)
    vml = _voxel_ml(spacing)
    lesion = np.zeros_like(enh)
    if num:
        sizes = ndi.sum(enh, lab, range(1, num + 1)) * vml
        touch = ndi.maximum(near_bone, lab, range(1, num + 1))
        for i, (ml, t) in enumerate(zip(sizes, touch), start=1):
            if 0.3 <= ml <= 300 and not t:
                lesion |= lab == i
    if lesion.sum() > 10:
        structures.append(Structure("lesion", "Lesion candidate (auto-segmented)", lesion, (0.9, 0.12, 0.15), 0.95, 5))

    soft = (vol > 50) & (vol < 90) & body & ~ndi.binary_dilation(lesion, iterations=1)
    soft = ndi.binary_opening(soft, iterations=2)
    soft = _largest_components(soft, 2)
    soft = ndi.binary_closing(soft, iterations=2) & body
    soft = _fill_holes_2d(soft)
    if soft.sum() > 500:
        structures.append(Structure("organ", "Soft-tissue organs", soft, (0.75, 0.35, 0.35), 0.35, 12))
    return structures


def segment_mr(vol: np.ndarray, spacing) -> list[Structure]:
    structures = []
    v = vol.astype(np.float32)
    thr = threshold_otsu(v[::2, ::2, ::2])
    body = v > thr * 0.5
    body = ndi.binary_opening(body, iterations=1)
    body = _largest_components(body)
    body = _fill_holes_2d(body)
    structures.append(Structure("skin", "Body surface", body, (0.94, 0.76, 0.66), 0.18, 15))

    inner = ndi.binary_erosion(body, iterations=4)
    vals = v[inner]
    if vals.size:
        hi = np.percentile(vals, 99.3)
        lesion = (v > hi) & inner
        lesion = ndi.binary_opening(lesion, iterations=1)
        lesion = _largest_components(lesion, 1)
        ml = lesion.sum() * _voxel_ml(spacing)
        if 0.2 <= ml <= 300:
            structures.append(Structure("lesion", "Hyperintense lesion candidate (auto-segmented)", lesion,
                                        (0.9, 0.12, 0.15), 0.95, 5))
        tissue = (v > thr) & inner & ~lesion
        tissue = ndi.binary_opening(tissue, iterations=1)
        tissue = _largest_components(tissue, 1)
        if tissue.sum() > 500:
            structures.append(Structure("tissue", "Parenchyma", tissue, (0.85, 0.55, 0.6), 0.35, 12))
    return structures


def segment_monai(vol: np.ndarray, modality: str) -> list[Structure] | None:
    """Run a TorchScript segmentation model if configured. Returns None if unavailable."""
    if not MONAI_MODEL_PATH:
        return None
    try:
        import torch
        from monai.inferers import sliding_window_inference
    except ImportError:
        return None
    model = torch.jit.load(MONAI_MODEL_PATH, map_location="cpu").eval()
    v = vol.astype(np.float32)
    if modality == "CT":
        v = np.clip((v + 1000) / 2000, 0, 1)
    else:
        v = (v - v.mean()) / (v.std() + 1e-6)
    x = torch.from_numpy(v)[None, None]
    with torch.no_grad():
        logits = sliding_window_inference(x, (96, 96, 96), 4, model, overlap=0.25)
    labels = logits.argmax(1)[0].numpy()
    palette = [(0.9, 0.12, 0.15), (0.2, 0.5, 0.95), (0.3, 0.8, 0.4), (0.95, 0.75, 0.2)]
    out = []
    for i, lab in enumerate(sorted(set(np.unique(labels)) - {0})):
        out.append(Structure(f"label{lab}", f"AI label {lab}", labels == lab, palette[i % 4], 0.9, 6))
    return out


def segment(vol: np.ndarray, modality: str, spacing) -> tuple[list[Structure], str]:
    ai = segment_monai(vol, modality)
    if ai:
        skin = segment_ct(vol, spacing)[:1] if modality == "CT" else segment_mr(vol, spacing)[:1]
        return skin + ai, "monai"
    if modality == "CT":
        return segment_ct(vol, spacing), "classical"
    return segment_mr(vol, spacing), "classical"
