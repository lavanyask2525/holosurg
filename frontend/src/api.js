// In production (Vercel) set VITE_API_BASE to the backend URL, e.g. https://holosurg-api.onrender.com
const BASE = (import.meta.env.VITE_API_BASE || '').replace(/\/+$/, '')

async function json(res) {
  if (!res.ok) {
    let detail = res.statusText
    try { detail = (await res.json()).detail || detail } catch { /* not json */ }
    throw new Error(detail)
  }
  return res.status === 204 ? null : res.json()
}

export const api = {
  listStudies: () => fetch(`${BASE}/api/studies`).then(json),
  getStudy: (id) => fetch(`${BASE}/api/studies/${id}`).then(json),
  deleteStudy: (id) => fetch(`${BASE}/api/studies/${id}`, { method: 'DELETE' }).then(json),
  createDemo: () => fetch(`${BASE}/api/demo`, { method: 'POST' }).then(json),
  audit: (id) => fetch(`${BASE}/api/studies/${id}/audit`).then(json),
  modelUrl: (id) => `${BASE}/api/studies/${id}/model.glb`,
  sliceUrl: (id, axis, index, wc, ww) =>
    `${BASE}/api/studies/${id}/slice/${axis}/${index}.png?wc=${wc}&ww=${ww}`,

  /** Upload with progress reporting (XHR, since fetch has no upload progress). */
  upload(files, label, onProgress) {
    return new Promise((resolve, reject) => {
      const fd = new FormData()
      for (const f of files) fd.append('files', f, 'file')
      const xhr = new XMLHttpRequest()
      xhr.open('POST', `${BASE}/api/studies?label=${encodeURIComponent(label)}`)
      xhr.upload.onprogress = (e) => e.lengthComputable && onProgress?.(e.loaded / e.total)
      xhr.onload = () => {
        let body = {}
        try { body = JSON.parse(xhr.responseText) } catch { /* ignore */ }
        xhr.status < 300 ? resolve(body) : reject(new Error(body.detail || `Upload failed (${xhr.status})`))
      }
      xhr.onerror = () => reject(new Error('Network error during upload'))
      xhr.send(fd)
    })
  },
}
