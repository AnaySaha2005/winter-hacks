import {
  BoxGeometry,
  BufferGeometry,
  CatmullRomCurve3,
  CylinderGeometry,
  DirectionalLight,
  Float32BufferAttribute,
  Group,
  HemisphereLight,
  IcosahedronGeometry,
  InstancedMesh,
  Mesh,
  MeshStandardMaterial,
  Object3D,
  OrthographicCamera,
  PCFShadowMap,
  Scene,
  Vector3,
  WebGLRenderer,
  type Material,
} from 'three'
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js'

const loopSeconds = 12
const trackPoints = [
  [-7.4, 0.5], [-5.9, 3.6], [-3.1, 4.0], [-0.2, 2.65],
  [3.1, 3.85], [6.45, 3.25], [7.65, 1.0], [6.35, -2.6],
  [3.1, -3.9], [0.1, -2.75], [-3.5, -3.8], [-6.8, -2.5],
]

function material(color: number) {
  return new MeshStandardMaterial({ color, roughness: 0.76 })
}

function box(
  parent: Object3D,
  surface: Material,
  size: [number, number, number],
  position: [number, number, number],
  radius = 0.06,
) {
  const part = new Mesh(new RoundedBoxGeometry(...size, 2, radius), surface)
  part.position.set(...position)
  part.castShadow = true
  part.receiveShadow = true
  parent.add(part)
  return part
}

function roadStrip(path: CatmullRomCurve3, width: number, offset: number, height: number, surface: Material) {
  const sections = 256
  const positions: number[] = []
  const indices: number[] = []
  const point = new Vector3()
  const tangent = new Vector3()
  for (let section = 0; section <= sections; section += 1) {
    const progress = section / sections
    path.getPointAt(progress, point)
    path.getTangentAt(progress, tangent)
    for (const edge of [offset + width / 2, offset - width / 2]) {
      positions.push(point.x - tangent.z * edge, height, point.z + tangent.x * edge)
    }
    if (section < sections) {
      const vertex = section * 2
      indices.push(vertex, vertex + 2, vertex + 1, vertex + 1, vertex + 2, vertex + 3)
    }
  }
  const geometry = new BufferGeometry()
  geometry.setAttribute('position', new Float32BufferAttribute(positions, 3))
  geometry.setIndex(indices)
  geometry.computeVertexNormals()
  const strip = new Mesh(geometry, surface)
  strip.receiveShadow = true
  return strip
}

function buildRoad(scene: Scene) {
  const path = new CatmullRomCurve3(trackPoints.map(([x, z]) => new Vector3(x, 0, z)), true)
  path.arcLengthDivisions = 900
  path.updateArcLengths()

  scene.add(
    roadStrip(path, 2.14, 0, -0.024, material(0x9eb9d7)),
    roadStrip(path, 1.85, 0, 0, material(0x304d76)),
  )
  const edge = material(0x9ebfe1)
  for (const side of [-1, 1]) {
    scene.add(roadStrip(path, 0.037, side * 0.805, 0.013, edge))
  }
  const count = Math.round(path.getLength() / 0.92)
  const dashes = new InstancedMesh(new BoxGeometry(0.43, 0.015, 0.046), material(0xe1efff), count)
  const mark = new Object3D()
  const point = new Vector3()
  const tangent = new Vector3()
  for (let index = 0; index < count; index += 1) {
    path.getPointAt(index / count, point)
    path.getTangentAt(index / count, tangent)
    mark.position.set(point.x, 0.012, point.z)
    mark.rotation.y = Math.atan2(-tangent.z, tangent.x)
    mark.updateMatrix()
    dashes.setMatrixAt(index, mark.matrix)
  }
  dashes.receiveShadow = true
  scene.add(dashes)
  return path
}

function buildTruck() {
  const truck = new Group()
  const navy = material(0x1a365d)
  const blue = material(0x2371ef)
  const cobalt = material(0x185bd0)
  const cargo = material(0xf5f9ff)
  const windowGlass = material(0x325675)
  const glassTrim = material(0xc5e6f9)
  const tire = material(0x19263d)
  const hub = material(0xc8def4)
  const lamp = material(0xffefcb)
  const marker = material(0xf6a275)

  box(truck, navy, [3.02, 0.23, 1.12], [0, 0.38, 0])
  box(truck, cobalt, [2.98, 0.14, 1.18], [0, 0.47, 0])
  box(truck, cargo, [1.88, 1.16, 1.20], [-0.55, 1.07, 0], 0.085)
  box(truck, blue, [1.14, 0.70, 1.12], [0.98, 0.75, 0], 0.13)
  box(truck, blue, [0.72, 0.70, 1.08], [0.82, 1.16, 0], 0.13)
  const windshield = box(truck, glassTrim, [0.035, 0.43, 0.91], [1.175, 1.215, 0], 0.014)
  windshield.rotation.z = 0.09
  const glazing = box(truck, windowGlass, [0.033, 0.345, 0.815], [1.20, 1.217, 0], 0.012)
  glazing.rotation.z = windshield.rotation.z
  box(truck, navy, [0.10, 0.18, 1.14], [1.57, 0.48, 0])
  box(truck, windowGlass, [0.026, 0.16, 0.42], [1.557, 0.73, 0], 0.01)

  for (const side of [-1, 1]) {
    box(truck, windowGlass, [0.477, 0.365, 0.025], [0.817, 1.22, side * 0.54], 0.012)
    box(truck, glassTrim, [0.49, 0.035, 0.024], [0.817, 1.034, side * 0.551], 0.008)
    box(truck, hub, [0.105, 0.035, 0.041], [0.855, 0.92, side * 0.56], 0.009)
    box(truck, lamp, [0.046, 0.122, 0.19], [1.559, 0.73, side * 0.37], 0.018)
    box(truck, marker, [0.045, 0.135, 0.10], [-1.53, 0.63, side * 0.48], 0.018)
    box(truck, blue, [0.48, 0.43, 0.035], [-0.52, 1.12, side * 0.61], 0.025)
    box(truck, cargo, [0.24, 0.038, 0.040], [-0.52, 1.16, side * 0.63], 0.008)
    box(truck, cargo, [0.055, 0.18, 0.04], [-0.52, 1.19, side * 0.632], 0.008)
    box(truck, glassTrim, [1.56, 0.045, 0.025], [-0.55, 0.64, side * 0.604], 0.008)
  }

  const wheels: Group[] = []
  const tireGeometry = new CylinderGeometry(0.285, 0.285, 0.20, 20)
  const rimGeometry = new CylinderGeometry(0.165, 0.165, 0.039, 16)
  const capGeometry = new CylinderGeometry(0.066, 0.066, 0.050, 12)
  for (const x of [-0.92, 1.04]) {
    for (const side of [-1, 1]) {
      const wheel = new Group()
      wheel.position.set(x, 0.285, side * 0.552)
      for (const [shape, surface, offset] of [
        [tireGeometry, tire, 0],
        [rimGeometry, hub, 0.105],
        [capGeometry, navy, 0.12],
      ] as const) {
        const part = new Mesh(shape, surface)
        part.rotation.x = Math.PI / 2
        part.position.z = side * offset
        part.castShadow = true
        wheel.add(part)
      }
      truck.add(wheel)
      wheels.push(wheel)
    }
  }
  return { truck, wheels }
}

function buildLandscape(scene: Scene) {
  box(scene, material(0x6e9dcf), [19.15, 0.43, 11.9], [0, -0.48, 0], 0.20)
  box(scene, material(0xd3eaff), [19.08, 0.26, 11.84], [0, -0.18, 0], 0.13)

  const evergreen = material(0x427cba)
  const frost = material(0x95c4f2)
  const snow = material(0xdcf0ff)
  const trunkGeometry = new CylinderGeometry(0.075, 0.11, 0.52, 7)
  const layer = new CylinderGeometry(0, 0.55, 0.86, 8)
  const trunkSurface = material(0x6682a0)
  const treePositions = [
    [-4.1, -0.35, 1.05], [-3.05, 0.65, 0.76], [3.8, -0.45, 1.15],
    [2.65, 0.38, 0.79], [-8.05, -4.55, 0.92], [-7.0, -4.75, 0.66],
    [7.75, 4.45, 0.92], [8.62, 3.73, 0.65], [0.45, 4.86, 0.59],
  ]
  for (const [x, z, scale] of treePositions) {
    const tree = new Group()
    tree.position.set(x, -0.045, z)
    tree.scale.setScalar(scale)
    const trunk = new Mesh(trunkGeometry, trunkSurface)
    trunk.position.y = 0.21
    trunk.castShadow = true
    tree.add(trunk)
    for (let level = 0; level < 3; level += 1) {
      const branch = new Mesh(layer, level === 0 ? evergreen : level === 1 ? frost : snow)
      branch.position.y = 0.66 + level * 0.31
      branch.scale.setScalar(1 - level * 0.17)
      branch.castShadow = true
      branch.receiveShadow = true
      tree.add(branch)
    }
    scene.add(tree)
  }
  const drift = new IcosahedronGeometry(1, 2)
  for (const [x, z, size] of [
    [-1.8, -0.9, 0.55], [-0.9, -0.85, 0.25], [4.85, 0.3, 0.29], [1.4, 0.35, 0.40],
    [-8.52, 2.6, 0.37], [-5.6, 4.55, 0.47], [7.2, -4.1, 0.56], [7.93, -4.06, 0.28],
  ]) {
    const bank = new Mesh(drift, snow)
    bank.position.set(x, -0.02, z)
    bank.scale.set(size * 1.3, size * 0.36, size * 0.76)
    bank.castShadow = true
    bank.receiveShadow = true
    scene.add(bank)
  }
}

export function createDeliveryAnimation(canvas: HTMLCanvasElement, onReady: (ready: boolean) => void) {
  const renderer = new WebGLRenderer({ canvas, antialias: true, alpha: true })
  renderer.setClearColor(0x000000, 0)
  renderer.shadowMap.enabled = true
  renderer.shadowMap.type = PCFShadowMap
  const scene = new Scene()
  const camera = new OrthographicCamera()
  camera.position.set(5.4, 17.3, 17.4)
  camera.lookAt(0, -0.25, 0)
  scene.add(new HemisphereLight(0xf2f9ff, 0x46699a, 2.15))

  const sun = new DirectionalLight(0xfff3e3, 2.15)
  sun.position.set(-8, 14, -4)
  sun.castShadow = true
  sun.shadow.mapSize.set(1024, 1024)
  sun.shadow.camera.left = -13
  sun.shadow.camera.right = 13
  sun.shadow.camera.top = 10
  sun.shadow.camera.bottom = -10
  sun.shadow.normalBias = 0.035
  sun.shadow.intensity = 0.75
  scene.add(sun)

  buildLandscape(scene)
  const path = buildRoad(scene)
  const { truck, wheels } = buildTruck()
  scene.add(truck)
  const drivePoint = new Vector3()
  const heading = new Vector3()
  const motionPreference = window.matchMedia('(prefers-reduced-motion: reduce)')
  const length = path.getLength()
  let elapsed = loopSeconds * 0.18
  let visible = true
  let active = true
  let paused = false
  let frame = 0
  let previous: number | undefined

  function render() {
    const progress = ((elapsed / loopSeconds) % 1 + 1) % 1
    path.getPointAt(progress, drivePoint)
    path.getTangentAt(progress, heading)
    truck.position.copy(drivePoint)
    truck.rotation.y = Math.atan2(-heading.z, heading.x)
    for (const wheel of wheels) wheel.rotation.z = (-elapsed * length / loopSeconds / 0.285) % (Math.PI * 2)
    renderer.render(scene, camera)
  }

  function resize() {
    const { width, height } = canvas.getBoundingClientRect()
    if (!width || !height) return
    const aspect = width / height
    const viewWidth = Math.max(23.5, 14 * aspect)
    camera.left = -viewWidth / 2
    camera.right = viewWidth / 2
    camera.top = viewWidth / aspect / 2
    camera.bottom = -camera.top
    camera.updateProjectionMatrix()
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 1.7))
    renderer.setSize(width, height, false)
    if (active) render()
  }

  function updatePlayback() {
    const playing = active && visible && !paused && !motionPreference.matches && !document.hidden
    if (playing && !frame) {
      frame = window.requestAnimationFrame(tick)
    } else if (!playing && frame) {
      window.cancelAnimationFrame(frame)
      frame = 0
      previous = undefined
    }
  }

  function tick(now: number) {
    frame = 0
    if (previous !== undefined) elapsed += Math.min((now - previous) / 1000, 0.08)
    previous = now
    render()
    updatePlayback()
  }

  function onContextLost(event: Event) {
    event.preventDefault()
    active = false
    updatePlayback()
    onReady(false)
  }

  function onContextRestored() {
    active = true
    resize()
    updatePlayback()
    onReady(true)
  }

  const intersection = new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting
    updatePlayback()
  })
  const dimensions = new ResizeObserver(resize)
  intersection.observe(canvas)
  dimensions.observe(canvas)
  document.addEventListener('visibilitychange', updatePlayback)
  motionPreference.addEventListener('change', updatePlayback)
  canvas.addEventListener('webglcontextlost', onContextLost)
  canvas.addEventListener('webglcontextrestored', onContextRestored)

  resize()
  onReady(true)
  updatePlayback()

  return {
    setPaused(value: boolean) {
      paused = value
      updatePlayback()
    },
    dispose() {
      active = false
      updatePlayback()
      intersection.disconnect()
      dimensions.disconnect()
      document.removeEventListener('visibilitychange', updatePlayback)
      motionPreference.removeEventListener('change', updatePlayback)
      canvas.removeEventListener('webglcontextlost', onContextLost)
      canvas.removeEventListener('webglcontextrestored', onContextRestored)
      const geometries = new Set<BufferGeometry>()
      const materials = new Set<Material>()
      scene.traverse((object) => {
        if (!(object instanceof Mesh)) return
        geometries.add(object.geometry)
        for (const surface of Array.isArray(object.material) ? object.material : [object.material]) {
          materials.add(surface)
        }
      })
      for (const geometry of geometries) geometry.dispose()
      for (const surface of materials) surface.dispose()
      sun.shadow.dispose()
      renderer.dispose()
    },
  }
}
