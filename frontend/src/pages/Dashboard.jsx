import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../api.js'

const STEPS = [
  ['Upload', 'CT / MRI DICOM series, folder or .zip'],
  ['De-identify', 'PHI stripped (DICOM PS3.15) before storage'],
  ['Reconstruct', 'Slices sorted in patient space into a 3D volume'],
  ['Segment', 'Skin, bone, organs and lesion candidates'],
  ['Mesh', 'Marching cubes → smoothed, decimated glTF'],
  ['Explore in AR', 'WebXR on phone / tablet, no headset'],
]

export default function Dashboard() {
  const [studies, setStudies] = useState([])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [progress, setProgress] = useState(0)
  const [label, setLabel] = useState('')
  const [drag, setDrag] = useState(false)
  const fileRef = useRef()
  const dirRef = useRef()
  const navigate = useNavigate()

  const refresh = useCallback(() => api.listStudies().then(setStudies).catch((e) => setError(e.message)), [])

  useEffect(() => { refresh() }, [refresh])
  // Poll while anything is still processing
  useEffect(() => {
    if (!studies.some((s) => s.status === 'queued' || s.status === 'processing')) return
    const t = setInterval(refresh, 1500)
    return () => clearInterval(t)
  }, [studies, refresh])

  async function upload(fileList) {
    const files = [...fileList].filter((f) => !f.name.startsWith('.'))
    if (!files.length) return
    setError(''); setBusy(true); setProgress(0)
    try {
      await api.upload(files, label || `Study ${new Date().toLocaleString()}`, setProgress)
      setLabel('')
      refresh()
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  async function demo() {
    setError(''); setBusy(true)
    try { await api.createDemo(); refresh() } catch (e) { setError(e.message) } finally { setBusy(false) }
  }

  async function remove(id) {
    if (!confirm('Delete this study and all derived data?')) return
    await api.deleteStudy(id).catch((e) => setError(e.message))
    refresh()
  }

  return (
    <main className="dashboard">
      <section className="hero">
        <div>
          <h1>From 2D scans to 3D anatomy you can hold in your hands.</h1>
          <p>
            HoloSurg-X turns CT and MRI DICOM series into interactive, semi-transparent 3D models with
            highlighted structures — viewable in your browser and placed in the room through augmented
            reality on an ordinary smartphone or tablet.
          </p>
        </div>
        <ol className="pipeline">
          {STEPS.map(([t, d], i) => (
            <li key={t}><span className="num">{i + 1}</span><div><b>{t}</b><small>{d}</small></div></li>
          ))}
        </ol>
      </section>

      <section className="grid2">
        <div className="card">
          <h2>New study</h2>
          <input className="input" placeholder="Case label (no patient names)" value={label}
                 maxLength={120} onChange={(e) => setLabel(e.target.value)} />
          <div
            className={`dropzone ${drag ? 'over' : ''} ${busy ? 'busy' : ''}`}
            onDragOver={(e) => { e.preventDefault(); setDrag(true) }}
            onDragLeave={() => setDrag(false)}
            onDrop={(e) => { e.preventDefault(); setDrag(false); upload(e.dataTransfer.files) }}
            onClick={() => !busy && fileRef.current.click()}
          >
            {busy ? (
              <>
                <div className="spinner" />
                <p>Uploading… {Math.round(progress * 100)}%</p>
                <div className="bar"><div style={{ width: `${progress * 100}%` }} /></div>
              </>
            ) : (
              <>
                <p><b>Drop DICOM files or a .zip here</b></p>
                <p className="muted">or click to choose files</p>
              </>
            )}
          </div>
          <input ref={fileRef} type="file" multiple hidden accept=".dcm,.zip,application/dicom,application/zip,*/*"
                 onChange={(e) => upload(e.target.files)} />
          <input ref={dirRef} type="file" hidden webkitdirectory="" directory=""
                 onChange={(e) => upload(e.target.files)} />
          <div className="row">
            <button className="btn ghost" disabled={busy} onClick={() => dirRef.current.click()}>Upload a folder</button>
            <button className="btn" disabled={busy} onClick={demo}>Generate demo CT</button>
          </div>
          <p className="notice">
            🔒 Files are de-identified on arrival: names, IDs, dates, institutions and private tags are removed and
            UIDs re-mapped. Original uploads are deleted after anonymisation. File names are never transmitted.
          </p>
          {error && <p className="error">{error}</p>}
        </div>

        <div className="card">
          <h2>Studies</h2>
          {studies.length === 0 && <p className="muted">No studies yet — upload a series or generate the demo CT.</p>}
          <ul className="studies">
            {studies.map((s) => (
              <li key={s.id} className={`study ${s.status}`}>
                <div className="study-main">
                  <div className="study-title">
                    {s.status === 'ready' ? <Link to={`/study/${s.id}`}>{s.label}</Link> : <span>{s.label}</span>}
                    <span className={`badge ${s.status}`}>{s.status}</span>
                  </div>
                  <small className="muted">
                    {s.summary?.modality && `${s.summary.modality} · `}
                    {s.summary?.slice_count && `${s.summary.slice_count} slices · `}
                    {new Date(s.created_at).toLocaleString()}
                  </small>
                  {(s.status === 'processing' || s.status === 'queued') && (
                    <>
                      <div className="bar"><div style={{ width: `${s.progress}%` }} /></div>
                      <small>{s.message}</small>
                    </>
                  )}
                  {s.status === 'failed' && <small className="error">{s.message}</small>}
                  {s.structures?.length > 0 && (
                    <small className="muted">{s.structures.join(' · ')}</small>
                  )}
                </div>
                <div className="study-actions">
                  {s.status === 'ready' && <button className="btn sm" onClick={() => navigate(`/study/${s.id}`)}>Open</button>}
                  <button className="btn sm ghost" onClick={() => remove(s.id)} title="Delete">✕</button>
                </div>
              </li>
            ))}
          </ul>
        </div>
      </section>
      <footer className="disclaimer">
        Research &amp; education prototype. Automatic segmentations are not a medical device and must be verified by a
        qualified clinician before any clinical decision.
      </footer>
    </main>
  )
}
