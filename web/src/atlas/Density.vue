<script setup lang="ts">
import { computed, shallowRef } from 'vue'
import type { Geography, Point } from './data'
import { useOrbit, type Vec3 } from './orbit'
import OrbitTools from './OrbitTools.vue'

const props = defineProps<{ geo: Geography }>()
const { camera, gestures, dragging, adjust } = useOrbit(-31, 41, [410, 303])
const cells = props.geo.counts
const selected = shallowRef(cells.reduce((a,b) => a[2]>b[2] ? a : b))
const max = Math.max(...cells.map(c => c[2]))
const palette = ['#266358','#388777','#67b384','#acdc78','#e4ff92']
const sizes = Array.from({ length:max },(_,i)=> i + 1)
const pitch = props.geo.cell_m
const east = cells.map(c => c[0])
const north = cells.map(c => c[1])
const center: Point = [(Math.max(...east)+Math.min(...east))/2,(Math.max(...north)+Math.min(...north))/2]
const step = Math.min(24, 550*pitch/(Math.max(...east)-Math.min(...east)+pitch))
const world = (x:number,y:number):Point => [(x-center[0])*step/pitch,(y-center[1])*step/pitch]
const base = computed(() => {
  const x = (Math.max(...east)-Math.min(...east)+pitch)/pitch*step/2
  const y = (Math.max(...north)-Math.min(...north)+pitch)/pitch*step/2
  const grid = []
  for (let i=-x; i <= x+.01; i+=step) grid.push(camera.value.path([[i,-y,0],[i,y,0]]))
  for (let i=-y; i <= y+.01; i+=step) grid.push(camera.value.path([[-x,i,0],[x,i,0]]))
  return grid.join(' ')
})
const columns = computed(() => {
  const { eastFace,northFace,path,depth } = camera.value
  const r = step * .456
  const sx = eastFace ? r : -r
  const sy = northFace ? r : -r
  return cells.map(cell => {
    const [x,y] = world(cell[0],cell[1])
    const h = cell[2]*16
    const v = (a:number,b:number,c:number): Vec3 => [x+a,y+b,c]
    return {
      cell, depth:depth(x,y), key:cell[0]+'-'+cell[1],
      sideX:path([v(sx,r,0),v(sx,-r,0),v(sx,-r,h),v(sx,r,h)])+'Z',
      sideY:path([v(-r,sy,0),v(r,sy,0),v(r,sy,h),v(-r,sy,h)])+'Z',
      top:path([v(-r,-r,h),v(r,-r,h),v(r,r,h),v(-r,r,h)])+'Z',
      fill:palette[Math.round((cell[2]-1)*4/(max-1))],
    }
  }).sort((a,b) => b.depth-a.depth)
})
const names = computed(() => {
  const [x,y] = selected.value
  return props.geo.points.filter(([a,b]) => Math.floor(a/pitch)*pitch+pitch/2 === x &&
    Math.floor(b/pitch)*pitch+pitch/2 === y).map(p => p[2])
})
const northArrow = computed(() => {
  const [x,y] = camera.value.place(0,1)
  return Math.atan2(x - 410,303 - y) * 180 / Math.PI
})
</script>

<template>
  <div class="spatial-density">
    <svg class="geo-space" viewBox="0 0 820 560" :class="{dragging}" v-on="gestures"
      aria-label="新都周边历史地名点频数。拖动或按方向键调整正交投影视角。" tabindex="0"
      @keydown.left.prevent="adjust('left')" @keydown.right.prevent="adjust('right')"
      @keydown.up.prevent="adjust('up')" @keydown.down.prevent="adjust('down')">
      <path :d="base" stroke="#467a6a" stroke-width=".65" fill="none"/>
      <g v-for="tile in columns" :key="tile.key" :fill="tile.fill" class="tile"
        @pointerenter="!dragging && (selected=tile.cell)" @click="selected=tile.cell">
        <path :d="tile.sideX" fill-opacity=".66"/>
        <path :d="tile.sideY" fill-opacity=".4"/>
        <path :d="tile.top" :stroke="tile.cell===selected ? 'white' : '#0a3027'" :stroke-width="tile.cell===selected ? 2 : .5"/>
      </g>
      <g transform="translate(765 62)" fill="white">
        <path d="M0 -24 9 12 0 7 -9 12Z" :transform="'rotate('+northArrow+')'" />
        <text text-anchor="middle" font-size="16" y="-32">N</text>
      </g>
    </svg>
    <div class="density-caption">
      <div class="density-key"><span v-for="n in sizes" :key="n"><i :style="{background:palette[Math.round((n-1)*4/(max-1))]}"></i>{{ n }}</span> 个地名 / 格</div>
      <OrbitTools @adjust="adjust"/>
    </div>
    <p class="place-label" aria-live="polite"><b>{{ selected[2] }} 个地名</b> {{ names.join('、') }}</p>
  </div>
</template>
<style scoped>
.geo-space { width:100%; max-height:525px; display:block; touch-action:pan-y; cursor:grab; user-select:none; }
.geo-space.dragging { cursor:grabbing; }
.tile:hover { filter:brightness(1.15); }
.density-caption,.density-key,.density-key span { display:flex; align-items:center; gap:10px; font-size:13px; }
.density-caption { justify-content:space-between; flex-wrap:wrap; }
.density-key span { gap:5px; }
.density-key i { width:13px; height:13px; border-radius:2px; }
.atlas .place-label { color:#deece1; min-height:43px; margin-top:12px; line-height:1.65; font-size:14px; }
.place-label b { font-weight:550; color:var(--lime); margin-right:9px; }
@media(max-width:640px) {
  .density-caption { justify-content:center; gap:15px; }
  .geo-space { width:108%; margin-inline:-4%; }
  .density-key { font-size:12px; }
}
</style>
