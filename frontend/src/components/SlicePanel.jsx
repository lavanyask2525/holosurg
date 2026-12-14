import { api } from '../api.js'
import { AXES, sliceCount } from '../three/sliceGeometry.js'

export const CT_PRESETS = {
  'Soft tissue': [40, 400],
  Bone: [400, 1800],
  Lung: [-600, 1500],
  Liver: [60, 160],
  Brain: [40, 80],
}

/** Multiplanar reconstruction (MPR) viewer. Pure view: state lives in the Viewer page. */
export default function SlicePanel({ study, state, setState }) {
  const meta = study.meta
  const { axis, index, wc, ww } = state
  const n = sliceCount(meta, axis)
  const presets = meta.modality === 'CT' ? CT_PRESETS : { Auto: [meta.window.center, meta.window.width] }

  function setAxis(a) {
    setState({ ...state, axis: a, index: Math.floor(sliceCount(meta, a) / 2) })
  }

  return (
    <div className="panel slice-panel">
      <div className="panel-head">
        <h3>2D slices</h3>
        <div className="seg">
          {Object.entries(AXES).map(([k, v]) => (
            <button key={k} className={axis === k ? 'on' : ''} onClick={() => setAxis(k)}>{v.label}</button>
          ))}
        </div>
      </div>
      <div
        className="slice-img"
        onWheel={(e) => {
          const d = Math.sign(e.deltaY)
          setState({ ...state, index: Math.min(n - 1, Math.max(0, index + d)) })
        }}
      >
        <img src={api.sliceUrl(study.id, axis, index, wc, ww)} alt={`${axis} slice ${index}`} draggable={false} />
        <span className="slice-tag">{AXES[axis].label} {index + 1}/{n}</span>
      </div>
      <input type="range" min={0} max={n - 1} value={index}
             onChange={(e) => setState({ ...state, index: +e.target.value })} />
      <div className="chips">
        {Object.entries(presets).map(([name, [c, w]]) => (
          <button key={name} className={`chip ${wc === c && ww === w ? 'on' : ''}`}
                  onClick={() => setState({ ...state, wc: c, ww: w })}>{name}</button>
        ))}
      </div>
      <label className="check">
        <input type="checkbox" checked={state.show3d} onChange={(e) => setState({ ...state, show3d: e.target.checked })} />
        Show slice inside 3D model
      </label>
      <label className="check">
        <input type="checkbox" checked={state.clip} onChange={(e) => setState({ ...state, clip: e.target.checked })} />
        Cut 3D model at this slice
      </label>
      {state.clip && (
        <label className="check">
          <input type="checkbox" checked={state.flip} onChange={(e) => setState({ ...state, flip: e.target.checked })} />
          Flip kept side
        </label>
      )}
    </div>
  )
}
