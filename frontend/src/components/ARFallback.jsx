import { useEffect, useState } from 'react'
import QRCode from 'qrcode'
import '@google/model-viewer'

/**
 * Shown when WebXR immersive-ar is not available in this browser (desktop, iOS Safari).
 * - On Android/iOS, <model-viewer> hands the GLB to Scene Viewer / Quick Look for native AR.
 * - On desktop, a QR code opens this page on a phone.
 */
export default function ARFallback({ modelUrl, onClose }) {
  const [qr, setQr] = useState('')
  const pageUrl = window.location.href
  const isLocal = /localhost|127\.0\.0\.1/.test(window.location.hostname)

  useEffect(() => {
    QRCode.toDataURL(pageUrl, { margin: 1, width: 220, color: { dark: '#0b1220', light: '#ffffff' } }).then(setQr)
  }, [pageUrl])

  const absModel = new URL(modelUrl, window.location.href).href

  return (
    <div className="modal" onClick={onClose}>
      <div className="modal-body" onClick={(e) => e.stopPropagation()}>
        <button className="modal-close" onClick={onClose} aria-label="Close">✕</button>
        <h2>View in augmented reality</h2>
        <div className="ar-fallback">
          <model-viewer
            src={absModel}
            ar
            ar-modes="webxr scene-viewer quick-look"
            ar-scale="auto"
            camera-controls
            touch-action="pan-y"
            shadow-intensity="1"
            exposure="1.1"
            style={{ width: '100%', height: '320px', background: '#0f1a2e', borderRadius: '12px' }}
          >
            <button slot="ar-button" className="btn ar-slot">📱 Place in your room</button>
          </model-viewer>
          <div className="qr">
            {qr && <img src={qr} alt="QR code to open this study on a phone" />}
            <p>Scan with a phone or tablet to open this model there, then tap <b>View in AR</b>.</p>
            {isLocal && (
              <p className="warn">
                You are on <code>localhost</code>, which a phone cannot reach. Start the frontend with
                <code> npm run dev:https</code> and open the <i>Network</i> URL it prints.
              </p>
            )}
          </div>
        </div>
        <p className="muted small">
          Android Chrome uses full WebXR (with slicing, scaling and measuring). iPhone/iPad open the model in
          Quick Look. Desktop browsers have no camera-based AR.
        </p>
      </div>
    </div>
  )
}
