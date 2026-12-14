import * as THREE from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'

/**
 * Framework-agnostic Three.js engine shared by the desktop viewer and the WebXR AR session.
 *
 * Scene graph:  scene > root (placement in AR) > model (GLB, metres, centred) > structures
 *                                                   > slicePlane (textured CT slice)
 *                                                   > measurements
 */
export class SceneEngine {
  constructor(container, { onMeasure, onARChange, onARPlaced } = {}) {
    this.container = container
    this.onMeasure = onMeasure
    this.onARChange = onARChange
    this.onARPlaced = onARPlaced
    this.structures = new Map()
    this.measureMode = false
    this.pending = null
    this.measurements = []

    const r = (this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true }))
    r.setPixelRatio(Math.min(window.devicePixelRatio, 2))
    r.localClippingEnabled = true
    r.xr.enabled = true
    r.outputColorSpace = THREE.SRGBColorSpace
    container.appendChild(r.domElement)

    this.scene = new THREE.Scene()
    this.background = new THREE.Color(0x0b1220)
    this.scene.background = this.background
    this.camera = new THREE.PerspectiveCamera(40, 1, 0.005, 50)
    this.camera.position.set(0, 0.1, 0.8)

    this.scene.add(new THREE.HemisphereLight(0xffffff, 0x334155, 1.4))
    const key = new THREE.DirectionalLight(0xffffff, 1.6)
    key.position.set(0.5, 1, 1)
    this.camera.add(key)
    this.scene.add(this.camera)

    this.controls = new OrbitControls(this.camera, r.domElement)
    this.controls.enableDamping = true
    this.controls.dampingFactor = 0.08

    this.grid = new THREE.GridHelper(1, 20, 0x1e3a5f, 0x14243d)
    this.scene.add(this.grid)

    this.root = new THREE.Group()
    this.model = new THREE.Group()
    this.root.add(this.model)
    this.scene.add(this.root)

    // Clipping plane is defined in model space and re-projected to world space every frame
    this.clipModel = new THREE.Plane(new THREE.Vector3(0, -1, 0), 0)
    this.clipWorld = new THREE.Plane()
    this.clipEnabled = false

    this.raycaster = new THREE.Raycaster()
    this._down = null
    r.domElement.addEventListener('pointerdown', (e) => (this._down = [e.clientX, e.clientY]))
    r.domElement.addEventListener('pointerup', (e) => this._onClick(e))

    this._resize = () => this.resize()
    this._ro = new ResizeObserver(this._resize)
    this._ro.observe(container)
    this.resize()
    r.setAnimationLoop((t, frame) => this._render(frame))
  }

  resize() {
    const { clientWidth: w, clientHeight: h } = this.container
    if (!w || !h || this.renderer.xr.isPresenting) return
    this.renderer.setSize(w, h)
    this.camera.aspect = w / h
    this.camera.updateProjectionMatrix()
  }

  async load(url, structureMeta = []) {
    const gltf = await new GLTFLoader().loadAsync(url)
    this.model.clear()
    this.structures.clear()
    const metaByKey = Object.fromEntries(structureMeta.map((s) => [s.key, s]))
    gltf.scene.traverse((o) => {
      if (!o.isMesh) return
      const key = metaByKey[o.name] ? o.name : (metaByKey[o.parent?.name] ? o.parent.name : o.name)
      const mat = o.material.clone()
      mat.clippingPlanes = []
      mat.clipShadows = true
      mat.side = THREE.DoubleSide
      const opacity = metaByKey[key]?.opacity ?? mat.opacity
      this._applyOpacity(mat, opacity)
      o.material = mat
      o.renderOrder = opacity < 1 ? 2 : 1
      this.structures.set(key, o)
    })
    this.model.add(gltf.scene)
    this.model.add(this._measureGroup = new THREE.Group())
    this.box = new THREE.Box3().setFromObject(gltf.scene)
    this.frame()
    this._applyClip()
    return [...this.structures.keys()]
  }

  _applyOpacity(mat, opacity) {
    mat.opacity = opacity
    mat.transparent = opacity < 0.999
    mat.depthWrite = opacity >= 0.6
    mat.needsUpdate = true
  }

  frame() {
    if (!this.box) return
    const size = this.box.getSize(new THREE.Vector3())
    const r = size.length() / 2
    const dist = r / Math.sin(THREE.MathUtils.degToRad(this.camera.fov / 2)) * 0.9
    this.controls.target.set(0, 0, 0)
    this.camera.position.set(0, r * 0.15, dist)
    this.camera.near = dist / 100
    this.camera.updateProjectionMatrix()
    this.grid.position.y = this.box.min.y
    this.grid.scale.setScalar(Math.max(size.x, size.z) * 1.6)
    this.controls.update()
  }

  setView(name) {
    if (!this.box) return
    const d = this.camera.position.distanceTo(this.controls.target)
    const dirs = {
      anterior: [0, 0, 1], posterior: [0, 0, -1], left: [1, 0, 0],
      right: [-1, 0, 0], superior: [0, 1, 0.001], inferior: [0, -1, 0.001],
    }
    const v = new THREE.Vector3(...dirs[name]).normalize().multiplyScalar(d)
    this.camera.position.copy(this.controls.target).add(v)
    this.controls.update()
  }

  setVisible(key, visible) {
    const m = this.structures.get(key)
    if (m) m.visible = visible
  }

  setOpacity(key, opacity) {
    const m = this.structures.get(key)
    if (m) this._applyOpacity(m.material, opacity)
  }

  /** Clip with a plane given in model space (normal, point). */
  setClip(enabled, normal, point, flip = false) {
    this.clipEnabled = enabled
    if (normal && point) {
      const n = normal.clone().normalize()
      if (flip) n.negate()
      this.clipModel.setFromNormalAndCoplanarPoint(n, point)
    }
    this._applyClip()
  }

  _applyClip() {
    for (const m of this.structures.values()) {
      m.material.clippingPlanes = this.clipEnabled ? [this.clipWorld] : []
      m.material.needsUpdate = true
    }
  }

  /** Show a CT/MR slice texture on an arbitrary quad (4 model-space corners: uv 00,10,01,11). */
  setSlicePlane(corners, url, visible) {
    if (!visible || !corners) {
      if (this.slicePlane) this.slicePlane.visible = false
      return
    }
    if (!this.slicePlane) {
      const geo = new THREE.BufferGeometry()
      geo.setAttribute('position', new THREE.Float32BufferAttribute(new Float32Array(12), 3))
      geo.setAttribute('uv', new THREE.Float32BufferAttribute([0, 0, 1, 0, 0, 1, 1, 1], 2))
      geo.setIndex([0, 1, 2, 2, 1, 3])
      const mat = new THREE.MeshBasicMaterial({ side: THREE.DoubleSide, transparent: true, opacity: 0.92, depthWrite: false })
      this.slicePlane = new THREE.Mesh(geo, mat)
      this.slicePlane.renderOrder = 3
      this.model.add(this.slicePlane)
      this._texLoader = new THREE.TextureLoader()
    }
    const pos = this.slicePlane.geometry.attributes.position
    corners.forEach((c, i) => pos.setXYZ(i, c.x, c.y, c.z))
    pos.needsUpdate = true
    this.slicePlane.geometry.computeBoundingSphere()
    this.slicePlane.visible = true
    if (url !== this._sliceUrl) {
      this._sliceUrl = url
      this._texLoader.load(url, (tex) => {
        if (url !== this._sliceUrl) return tex.dispose()
        tex.colorSpace = THREE.SRGBColorSpace
        this.slicePlane.material.map?.dispose()
        this.slicePlane.material.map = tex
        this.slicePlane.material.needsUpdate = true
      })
    }
  }

  // ---------- measurement ----------
  setMeasureMode(on) {
    this.measureMode = on
    this.pending = null
    this.renderer.domElement.style.cursor = on ? 'crosshair' : ''
  }

  clearMeasurements() {
    this._measureGroup?.clear()
    this.measurements = []
    this.pending = null
    this.onMeasure?.([])
  }

  _pick(ndc, camera) {
    this.raycaster.setFromCamera(ndc, camera)
    const meshes = [...this.structures.values()].filter((m) => m.visible)
    const hits = this.raycaster.intersectObjects(meshes, false)
    return hits.find((h) => !this.clipEnabled || this.clipWorld.distanceToPoint(h.point) >= 0)
  }

  _onClick(e) {
    if (!this.measureMode || !this._down) return
    if (Math.hypot(e.clientX - this._down[0], e.clientY - this._down[1]) > 5) return // was a drag
    const rect = this.renderer.domElement.getBoundingClientRect()
    const ndc = new THREE.Vector2(((e.clientX - rect.left) / rect.width) * 2 - 1, -((e.clientY - rect.top) / rect.height) * 2 + 1)
    const hit = this._pick(ndc, this.camera)
    if (hit) this._addMeasurePoint(hit.point)
  }

  _addMeasurePoint(worldPoint) {
    const p = this.model.worldToLocal(worldPoint.clone())
    const r = this.box ? this.box.getSize(new THREE.Vector3()).length() / 250 : 0.002
    const dot = new THREE.Mesh(new THREE.SphereGeometry(r, 16, 12), new THREE.MeshBasicMaterial({ color: 0x22d3ee, depthTest: false }))
    dot.position.copy(p)
    dot.renderOrder = 10
    this._measureGroup.add(dot)
    if (!this.pending) {
      this.pending = p
      return
    }
    const a = this.pending
    this.pending = null
    const line = new THREE.Line(
      new THREE.BufferGeometry().setFromPoints([a, p]),
      new THREE.LineBasicMaterial({ color: 0x22d3ee, depthTest: false }),
    )
    line.renderOrder = 10
    const mm = a.distanceTo(p) * 1000 // model units are metres at true scale
    const label = makeLabel(`${mm.toFixed(1)} mm`, r * 14)
    label.position.copy(a).add(p).multiplyScalar(0.5)
    this._measureGroup.add(line, label)
    this.measurements.push(mm)
    this.onMeasure?.([...this.measurements])
  }

  screenshot() {
    this.renderer.render(this.scene, this.camera)
    return this.renderer.domElement.toDataURL('image/png')
  }

  // ---------- WebXR AR ----------
  static async arSupported() {
    try { return !!(await navigator.xr?.isSessionSupported('immersive-ar')) } catch { return false }
  }

  async startAR(overlayRoot) {
    const session = await navigator.xr.requestSession('immersive-ar', {
      requiredFeatures: ['hit-test'],
      optionalFeatures: ['dom-overlay', 'local-floor'],
      ...(overlayRoot ? { domOverlay: { root: overlayRoot } } : {}),
    })
    this._saved = { pos: this.root.position.clone(), quat: this.root.quaternion.clone(), scale: this.root.scale.clone() }
    this.scene.background = null
    this.grid.visible = false
    this.root.visible = false
    this.arPlaced = false
    // Rest the model on the detected surface
    if (this.box) this.model.position.y = -this.box.min.y

    if (!this.reticle) {
      this.reticle = new THREE.Mesh(
        new THREE.RingGeometry(0.04, 0.05, 40).rotateX(-Math.PI / 2),
        new THREE.MeshBasicMaterial({ color: 0x38bdf8 }),
      )
      this.reticle.matrixAutoUpdate = false
      this.scene.add(this.reticle)
    }
    this.reticle.visible = false

    this.renderer.xr.setReferenceSpaceType('local')
    await this.renderer.xr.setSession(session)
    this.controls.enabled = false
    const viewerSpace = await session.requestReferenceSpace('viewer')
    this._hitSource = await session.requestHitTestSource({ space: viewerSpace })

    session.addEventListener('select', () => {
      if (this.measureMode && this.arPlaced) {
        // Measure by gaze: ray from the centre of the XR camera
        const cam = this.renderer.xr.getCamera()
        const hit = this._pick(new THREE.Vector2(0, 0), cam)
        if (hit) this._addMeasurePoint(hit.point)
        return
      }
      if (!this.reticle.visible) return
      this.reticle.matrix.decompose(this.root.position, new THREE.Quaternion(), new THREE.Vector3())
      // Face the user: rotate around Y towards the camera
      const cam = this.renderer.xr.getCamera()
      const camPos = new THREE.Vector3().setFromMatrixPosition(cam.matrixWorld)
      this.root.rotation.set(0, Math.atan2(camPos.x - this.root.position.x, camPos.z - this.root.position.z), 0)
      this.root.visible = true
      this.arPlaced = true
      this.onARPlaced?.()
    })
    session.addEventListener('end', () => this._endAR())
    this.onARChange?.(true)
  }

  stopAR() {
    this.renderer.xr.getSession()?.end()
  }

  repositionAR() {
    this.arPlaced = false
  }

  setARTransform({ scale, rotationY }) {
    if (scale != null) this.root.scale.setScalar(scale)
    if (rotationY != null) this.root.rotation.y = rotationY
  }

  _endAR() {
    this._hitSource?.cancel()
    this._hitSource = null
    this.scene.background = this.background
    this.grid.visible = true
    this.root.visible = true
    this.model.position.y = 0
    if (this._saved) {
      this.root.position.copy(this._saved.pos)
      this.root.quaternion.copy(this._saved.quat)
      this.root.scale.copy(this._saved.scale)
    }
    if (this.reticle) this.reticle.visible = false
    this.controls.enabled = true
    this.onARChange?.(false)
    requestAnimationFrame(() => this.resize())
  }

  _render(frame) {
    if (frame && this._hitSource) {
      const results = frame.getHitTestResults(this._hitSource)
      const ref = this.renderer.xr.getReferenceSpace()
      const pose = results.length ? results[0].getPose(ref) : null
      this.reticle.visible = !!pose && !this.arPlaced
      if (pose) this.reticle.matrix.fromArray(pose.transform.matrix)
    }
    if (!this.renderer.xr.isPresenting) this.controls.update()
    this.model.updateMatrixWorld(true)
    this.clipWorld.copy(this.clipModel).applyMatrix4(this.model.matrixWorld)
    this.renderer.render(this.scene, this.camera)
  }

  dispose() {
    this.renderer.setAnimationLoop(null)
    this._ro.disconnect()
    this.controls.dispose()
    this.renderer.dispose()
    this.renderer.domElement.remove()
  }
}

function makeLabel(text, height) {
  const c = document.createElement('canvas')
  const ctx = c.getContext('2d')
  ctx.font = 'bold 44px system-ui, sans-serif'
  const w = ctx.measureText(text).width + 32
  c.width = w
  c.height = 64
  ctx.font = 'bold 44px system-ui, sans-serif'
  ctx.fillStyle = 'rgba(8,15,30,0.85)'
  ctx.roundRect(0, 0, w, 64, 14)
  ctx.fill()
  ctx.fillStyle = '#67e8f9'
  ctx.textBaseline = 'middle'
  ctx.fillText(text, 16, 34)
  const tex = new THREE.CanvasTexture(c)
  tex.colorSpace = THREE.SRGBColorSpace
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, depthTest: false }))
  s.scale.set((height * w) / 64, height, 1)
  s.renderOrder = 11
  return s
}
