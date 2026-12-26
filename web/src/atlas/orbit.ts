import { computed, ref } from 'vue'
import type { Point } from './data'

export type Vec3 = [number, number, number]
const rad = Math.PI / 180
const clamp = (t: number, min: number, max: number) => Math.max(min, Math.min(t, max))

/** 正交投影。数据使用右手坐标，X 向东，Y 向北，Z 向上。 */
export function useOrbit(initialYaw: number, initialTilt: number, center: Point) {
  const yaw = ref(initialYaw)
  const tilt = ref(initialTilt)
  const scale = ref(1)
  const dragging = ref(false)
  const camera = computed(() => {
    const ca = Math.cos(yaw.value * rad), sa = Math.sin(yaw.value * rad)
    const ct = Math.cos(tilt.value * rad), st = Math.sin(tilt.value * rad)
    const zoom = scale.value
    const place = (x: number, y: number, z = 0): Point => [
      center[0] + (ca * x - sa * y) * zoom,
      center[1] - ((sa * x + ca * y) * st + z * ct) * zoom,
    ]
    const path = (points: Vec3[]) => points.map(([x,y,z], i) =>
      (i ? 'L' : 'M') + place(x,y,z).map(n => n.toFixed(2)).join(',')).join('')
    const depth = (x: number, y: number) => sa * x + ca * y
    return { place, path, depth, eastFace: sa < 0, northFace: ca < 0 }
  })
  let start: { x: number; y: number; yaw: number; tilt: number; id: number } | undefined
  function down(e: PointerEvent) {
    if (!e.isPrimary || e.button !== 0) return
    start = { x: e.clientX, y: e.clientY, yaw: yaw.value, tilt: tilt.value, id: e.pointerId }
  }
  function move(e: PointerEvent) {
    if (!start || start.id !== e.pointerId) return
    const dx = e.clientX - start.x, dy = e.clientY - start.y
    if (Math.abs(dx) + Math.abs(dy) < 4 && !dragging.value) return
    if (!dragging.value) (e.currentTarget as SVGElement).setPointerCapture(e.pointerId)
    dragging.value = true
    yaw.value = start.yaw + dx * .38
    tilt.value = clamp(start.tilt + dy * .25, 14, 74)
  }
  function up() { start = undefined; dragging.value = false }
  function exit() { if (!dragging.value) up() }
  const gestures = { pointerdown: down, pointermove: move, pointerup: up, pointerleave: exit, pointercancel: up }
  function reset() { yaw.value = initialYaw; tilt.value = initialTilt; scale.value = 1 }
  function adjust(action: string) {
    if (action === 'reset') reset()
    if (action === 'left' || action === 'right') yaw.value += action === 'left' ? -15 : 15
    if (action === 'up' || action === 'down') tilt.value = clamp(tilt.value + (action === 'up' ? 8 : -8), 14, 74)
    if (action === 'in' || action === 'out') scale.value = clamp(scale.value + (action === 'in' ? .15 : -.15), .65, 1.9)
  }
  return { camera, gestures, dragging, adjust }
}
