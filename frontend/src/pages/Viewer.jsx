import { useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../api.js'
import { SceneEngine } from '../three/SceneEngine.js'
import { sliceCorners, slicePlane } from '../three/sliceGeometry.js'
import SlicePanel from '../components/SlicePanel.jsx'
import ARFallback from '../components/ARFallback.jsx'

const VIEWS = ['anterior', 'posterior', 'left', 'right', 'superior', 'inferior']

export default function Viewer() {
  const { id } = useParams()
  const [study, setStudy] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [structs, setStructs] = useState({})
  const [measureMode, setMeasureMode] = useState(false)
  const [measurements, setMeasurements] = useState([])
  const [slice, setSlice] = useState(null)
  const [arSupported, setArSupported] = useState(false)
  const [inAR, setInAR] = useState(false)
  const [arPlaced, setArPlaced] = useState(false)
  const [arScale, setArScale] = useState(1)
  const [arRot, setArRot] = useState(0)
  const [showFallback, setShowFallback] = useState(false)
  const [audit, setAudit] = useState(null)
  const [panel, setPanel] = useState('viewport') // mobile tab
  const mountRef = useRef()
  const overlayRef = useRef()
  const engineRef = useRef()

  // Load study metadata
  useEffect(() => {
    api.getStudy(id).then((s) => {
      if (s.status !== 'ready') throw new Error(`Study is ${s.status}`)
      setStudy(s)
      setStructs(Object.fromEntries(s.meta.structures.map((x) => [x.key, { visible: true, opacity: x.opacity }])))
      setSlice({
        axis: 'axial', index: Math.floor(s.meta.shape[0] / 2),
        wc: s.meta.window.center, ww: s.meta.window.width,
        show3d: false, clip: false, flip: false,
      })
    }).catch((e) => setError(e.message))
    SceneEngine.arSupported().then(setArSupported)
  }, [id])

  // Create the 3D engine once metadata is known
  useEffect(() => {
    if (!study) return
    const engine = new SceneEngine(mountRef.current, {
      onMeasure: setMeasurements,
      onARChange: (v) => { setInAR(v); setArPlaced(false) },
      onARPlaced: () => setArPlaced(true),
    })
    engineRef.current = engine
    engine.load(api.modelUrl(study.id), study.meta.structures)
      .then(() => setLoading(false))
      .catch((e) => setError(`Could not load 3D model: ${e.message}`))
    return () => engine.dispose()
  }, [study])

  // Sync slice state -> 3D clipping plane and in-model slice texture
  useEffect(() => {
    const e = engineRef.current
    if (!e || !slice || !study) return
    const { point, normal } = slicePlane(study.meta, slice.axis, slice.index)
    e.setClip(slice.clip, normal, point, !slice.flip)
    e.setSlicePlane(
      sliceCorners(study.meta, slice.axis, slice.index),
      api.sliceUrl(study.id, slice.axis, slice.index, slice.wc, slice.ww),
      slice.show3d,
    )
  }, [slice, study, loading])

  useEffect(() => { engineRef.current?.setMeasureMode(measureMode) }, [measureMode, loading])
  useEffect(() => { if (inAR) engineRef.current?.setARTransform({ scale: arScale, rotationY: arRot }) }, [arScale, arRot, inAR])

  function updateStruct(key, patch) {
    setStructs((s) => {
      const next = { ...s[key], ...patch }
      engineRef.current?.setVisible(key, next.visible)
      engineRef.current?.setOpacity(key, next.opacity)
      return { ...s, [key]: next }
    })
  }

  function isolate(key) {
    for (const k of Object.keys(structs)) updateStruct(k, { visible: k === key })
  }

  async function enterAR() {
    if (!arSupported) return setShowFallback(true)
    try {
      setArScale(1); setArRot(0)
      await engineRef.current.startAR(overlayRef.current)
    } catch (e) {
      setError(`AR could not start: ${e.message}`)
      setShowFallback(true)
    }
  }

  function screenshot() {
    const a = document.createElement('a')
    a.href = engineRef.current.screenshot()
    a.download = `holosurg-${id.slice(0, 8)}.png`
    a.click()
  }

  if (error && !study) return <main className="center"><p className="error">{error}</p><Link to="/" className="btn">Back</Link></main>
  if (!study || !slice) return <main className="center"><div className="spinner" /></main>

  const m = study.meta
  return (
    <main className="viewer">
      <div className="viewer-head">
        <Link to="/" className="btn sm ghost">← Studies</Link>
        <div className="viewer-title">
          <h2>{study.label}</h2>
          <small className="muted">
            {m.modality} · {m.shape[0]}×{m.shape[1]}×{m.shape[2]} voxels · {m.spacing_mm.map((v) => v.toFixed(2)).join(' × ')} mm
            {m.study_description && ` · ${m.study_description}`}
          </small>
        </div>
        <span className="badge ready" title="Patient identifiers removed">🔒 De-identified</span>
      </div>

      <nav className="mobile-tabs">
        {['structures', 'viewport', 'slices'].map((t) => (
          <button key={t} className={panel === t ? 'on' : ''} onClick={() => setPanel(t)}>{t}</button>
        ))}
      </nav>

      <div className={`viewer-grid show-${panel}`}>
        <aside className="panel structures-panel">
          <div className="panel-head"><h3>Structures</h3></div>
          <ul className="struct-list">
            {m.structures.map((s) => (
              <li key={s.key}>
                <div className="struct-row">
                  <label className="check">
                    <input type="checkbox" checked={structs[s.key]?.visible ?? true}
                           onChange={(e) => updateStruct(s.key, { visible: e.target.checked })} />
                    <span className="swatch" style={{ background: s.color }} />
                    <span>{s.name}</span>
                  </label>
                  <button className="link" onClick={() => isolate(s.key)} title="Show only this">solo</button>
                </div>
                <input type="range" min="0.05" max="1" step="0.05" value={structs[s.key]?.opacity ?? 1}
                       onChange={(e) => updateStruct(s.key, { opacity: +e.target.value })} />
                <small className="muted">
                  {s.volume_ml >= 1000 ? `${(s.volume_ml / 1000).toFixed(2)} L` : `${s.volume_ml} ml`} ·
                  {' '}{s.extent_mm.join(' × ')} mm
                </small>
              </li>
            ))}
          </ul>
          <small className="muted">Segmentation engine: <b>{m.segmentation_engine}</b></small>

          <div className="panel-head"><h3>Tools</h3></div>
          <div className="tools">
            <button className={`btn sm ${measureMode ? '' : 'ghost'}`} onClick={() => setMeasureMode((v) => !v)}>
              📏 {measureMode ? 'Measuring…' : 'Measure'}
            </button>
            <button className="btn sm ghost" onClick={() => engineRef.current?.clearMeasurements()}>Clear</button>
            <button className="btn sm ghost" onClick={() => engineRef.current?.frame()}>Reset view</button>
            <button className="btn sm ghost" onClick={screenshot}>📷 Snapshot</button>
            <a className="btn sm ghost" href={api.modelUrl(id)} download>⬇ GLB</a>
          </div>
          {measureMode && <p className="hint">Click two points on the model to measure the distance between them.</p>}
          {measurements.length > 0 && (
            <ol className="measures">{measurements.map((d, i) => <li key={i}>{d.toFixed(1)} mm</li>)}</ol>
          )}

          <div className="panel-head"><h3>Privacy audit</h3></div>
          {audit ? (
            <p className={audit.clean ? 'ok' : 'error'}>
              {audit.clean ? '✔ No identifying tags found' : `Remaining: ${audit.remaining_phi_tags.join(', ')}`}
              <br /><small className="muted">{audit.files_checked}/{audit.total_files} files checked · patient name stored as {audit.patient_names.join(', ')}</small>
            </p>
          ) : (
            <button className="btn sm ghost" onClick={() => api.audit(id).then(setAudit).catch((e) => setError(e.message))}>Run de-identification audit</button>
          )}
        </aside>

        <section className="viewport-wrap">
          <div ref={mountRef} className="viewport" />
          {loading && <div className="viewport-loading"><div className="spinner" />Loading 3D model…</div>}
          <div className="view-buttons">
            {VIEWS.map((v) => <button key={v} onClick={() => engineRef.current?.setView(v)}>{v[0].toUpperCase()}</button>)}
          </div>
          <button className="btn ar-btn" onClick={enterAR}>
            {arSupported ? '🕶 Enter AR' : '📱 View in AR'}
          </button>
          {error && <p className="error floating">{error}</p>}

          {/* WebXR DOM overlay: rendered on top of the camera feed during an AR session */}
          <div ref={overlayRef} className={`ar-overlay ${inAR ? 'active' : ''}`}>
            {inAR && (
              <div className="ar-ui" onClick={(e) => e.stopPropagation()}
                   ref={(el) => el?.addEventListener('beforexrselect', (ev) => ev.preventDefault())}>
                <div className="ar-top">
                  <span>{arPlaced ? (measureMode ? 'Aim the centre dot and tap to measure' : 'Model placed') : 'Move your device to find a surface, then tap to place'}</span>
                  <button className="btn sm" onClick={() => engineRef.current.stopAR()}>Exit AR</button>
                </div>
                {arPlaced && (
                  <div className="ar-bottom">
                    <div className="ar-row">
                      {[0.5, 1, 2, 4].map((s) => (
                        <button key={s} className={`chip ${arScale === s ? 'on' : ''}`} onClick={() => setArScale(s)}>
                          {s === 1 ? 'Life size' : `${s}×`}
                        </button>
                      ))}
                    </div>
                    <label>Rotate
                      <input type="range" min={-Math.PI} max={Math.PI} step="0.01" value={arRot}
                             onChange={(e) => setArRot(+e.target.value)} />
                    </label>
                    <label>Slice ({slice.axis})
                      <input type="range" min={0} max={m.shape[{ axial: 0, coronal: 1, sagittal: 2 }[slice.axis]] - 1}
                             value={slice.index}
                             onChange={(e) => setSlice({ ...slice, index: +e.target.value, clip: true })} />
                    </label>
                    <div className="ar-row">
                      <button className={`chip ${slice.clip ? 'on' : ''}`} onClick={() => setSlice({ ...slice, clip: !slice.clip })}>Cut</button>
                      <button className={`chip ${slice.show3d ? 'on' : ''}`} onClick={() => setSlice({ ...slice, show3d: !slice.show3d })}>CT slice</button>
                      <button className={`chip ${measureMode ? 'on' : ''}`} onClick={() => setMeasureMode((v) => !v)}>Measure</button>
                      <button className="chip" onClick={() => { engineRef.current.repositionAR(); setArPlaced(false) }}>Move</button>
                    </div>
                    {measurements.length > 0 && <div className="ar-row">Last: {measurements.at(-1).toFixed(1)} mm</div>}
                  </div>
                )}
                {measureMode && arPlaced && <div className="ar-crosshair" />}
              </div>
            )}
          </div>
        </section>

        <aside className="slices-col">
          <SlicePanel study={study} state={slice} setState={setSlice} />
        </aside>
      </div>
      {showFallback && <ARFallback modelUrl={api.modelUrl(id)} onClose={() => setShowFallback(false)} />}
    </main>
  )
}
