import * as THREE from 'three'

/**
 * Helpers mapping voxel indices to model space using the backend's `index_to_model`
 * matrix ((c, r, k, 1) -> metres, row-major 4x4).
 */
export function indexMatrix(meta) {
  const m = new THREE.Matrix4()
  m.set(...meta.index_to_model.flat())
  return m
}

export const AXES = {
  axial: { label: 'Axial', dimIndex: 0 },     // fixed k
  coronal: { label: 'Coronal', dimIndex: 1 }, // fixed r
  sagittal: { label: 'Sagittal', dimIndex: 2 }, // fixed c
}

export function sliceCount(meta, axis) {
  return meta.shape[AXES[axis].dimIndex]
}

/** (u, v) in [0,1] on a slice image -> voxel (c, r, k). Matches the PNG orientation served by the API. */
function uvToIndex(meta, axis, index, u, v) {
  const [K, R, C] = meta.shape
  if (axis === 'axial') return [u * (C - 1), (1 - v) * (R - 1), index]
  if (axis === 'coronal') return [u * (C - 1), index, v * (K - 1)]
  return [index, u * (R - 1), v * (K - 1)]
}

export function sliceCorners(meta, axis, index) {
  const m = indexMatrix(meta)
  return [[0, 0], [1, 0], [0, 1], [1, 1]].map(([u, v]) =>
    new THREE.Vector3(...uvToIndex(meta, axis, index, u, v)).applyMatrix4(m),
  )
}

/** Plane through the slice; normal points towards increasing index. */
export function slicePlane(meta, axis, index) {
  const m = indexMatrix(meta)
  const p0 = new THREE.Vector3(...uvToIndex(meta, axis, index, 0.5, 0.5)).applyMatrix4(m)
  const p1 = new THREE.Vector3(...uvToIndex(meta, axis, index + 1, 0.5, 0.5)).applyMatrix4(m)
  return { point: p0, normal: p1.sub(p0).normalize() }
}
