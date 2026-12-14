"""Marching cubes -> smoothed, decimated meshes -> single multi-material GLB."""
import numpy as np
import trimesh
from scipy import ndimage as ndi
from skimage import measure
from trimesh.visual.material import PBRMaterial

from .config import TARGET_FACES_PER_STRUCTURE
from .segmentation import Structure


def mask_to_mesh(mask: np.ndarray, index_to_model: np.ndarray, step: tuple[int, int, int], smooth: int,
                 sigma: float = 1.0):
    """Return a trimesh in model space, or None if the mask is empty."""
    if mask.sum() < 20:
        return None
    # Gaussian pre-smoothing of the binary mask gives anatomically plausible, less "voxelly" surfaces
    padded = ndi.gaussian_filter(np.pad(mask.astype(np.float32), 2), sigma=sigma)
    try:
        verts, faces, _, _ = measure.marching_cubes(padded, level=0.5, allow_degenerate=False)
    except (ValueError, RuntimeError):
        return None
    verts -= 2.0  # undo padding
    # verts are (k, r, c) in down-sampled index space -> full-res (c, r, k)
    k, r, c = verts[:, 0] * step[0], verts[:, 1] * step[1], verts[:, 2] * step[2]
    idx = np.stack([c, r, k, np.ones_like(c)])
    pts = (index_to_model @ idx)[:3].T

    m = trimesh.Trimesh(vertices=pts, faces=faces, process=True)
    # Orientation of the index->model transform may flip handedness
    if np.linalg.det(index_to_model[:3, :3]) < 0:
        m.invert()
    if smooth:
        trimesh.smoothing.filter_taubin(m, iterations=smooth)
    if len(m.faces) > TARGET_FACES_PER_STRUCTURE:
        try:
            m = m.simplify_quadric_decimation(face_count=TARGET_FACES_PER_STRUCTURE)
        except Exception:
            pass
    m.fix_normals()
    return m


def build_glb(structures: list[Structure], index_to_model: np.ndarray, step, voxel_ml: float):
    scene = trimesh.Scene()
    stats = []
    for s in structures:
        mesh = mask_to_mesh(s.mask, index_to_model, step, s.smooth, s.sigma)
        if mesh is None:
            continue
        rgba = [*s.color, s.opacity]
        mesh.visual = trimesh.visual.TextureVisuals(material=PBRMaterial(
            name=s.key,
            baseColorFactor=rgba,
            metallicFactor=0.0,
            roughnessFactor=0.55,
            alphaMode="BLEND" if s.opacity < 1 else "OPAQUE",
            doubleSided=True,
        ))
        scene.add_geometry(mesh, node_name=s.key, geom_name=s.key)
        ext = mesh.bounds[1] - mesh.bounds[0]
        stats.append({
            "key": s.key,
            "name": s.name,
            "color": "#%02x%02x%02x" % tuple(int(255 * c) for c in s.color),
            "opacity": s.opacity,
            "volume_ml": round(float(s.mask.sum()) * voxel_ml, 2),
            "extent_mm": [round(float(e) * 1000, 1) for e in ext],
            "faces": int(len(mesh.faces)),
        })
    if not stats:
        raise ValueError("Segmentation produced no structures that could be meshed.")
    return scene.export(file_type="glb"), stats
