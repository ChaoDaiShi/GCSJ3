<script setup lang="ts">
import { computed } from 'vue'
import { fmt, type Town } from './data'
import { useOrbit, type Vec3 } from './orbit'
import { axisMax } from './plot'
import OrbitTools from './OrbitTools.vue'
import type { ExpansionMetric } from '../types/api'

const props = defineProps<{ rows: Town[]; metric: ExpansionMetric; label: string; unit: string }>()
const { camera, gestures, adjust, dragging } = useOrbit(29, 24, [360, 300])
const selected = defineModel<string>('selected',{ required:true })
const focus = computed(() => props.rows.find(t => t.unit_id === selected.value) || props.rows[0])

const ticks = [0, .25, .5, .75, 1]
const lengths = computed(() => ['total_area_km2','built_1992_km2',props.metric].map(key =>
  axisMax(Math.max(...props.rows.map(t => t[key as ExpansionMetric|'total_area_km2'|'built_1992_km2'])) || 1)))
function p(x: number,y: number,z: number): Vec3 { return [x * 390 - 195,y * 310 - 155,z * 200] }
const floor = computed(() => {
  const { path, place, eastFace, northFace } = camera.value
  const x=Number(eastFace), y=Number(northFace)
  const faces = [
    path([p(0,0,0),p(0,1,0),p(1,1,0),p(1,0,0)])+'Z',
    path([p(1-x,0,0),p(1-x,1,0),p(1-x,1,1),p(1-x,0,1)])+'Z',
    path([p(0,1-y,0),p(1,1-y,0),p(1,1-y,1),p(0,1-y,1)])+'Z',
  ]
  const lines = ticks.flatMap(t => [
    path([p(t,y,0), p(t,1-y,0),p(t,1-y,1)]), path([p(x,t,0),p(1-x,t,0),p(1-x,t,1)]),
    path([p(x,1-y,t),p(1-x,1-y,t),p(1-x,y,t)]),
  ])
  // 刻度沿当前可见外缘排布，屏幕上的偏移量不随相机角度压缩。
  const left = place(...p(x,1-y,0))[0]<place(...p(1-x,y,0))[0] ? [x,1-y] : [1-x,y]
  const axisAt = [(t:number)=>p(t,y,0),(t:number)=>p(x,t,0),(t:number)=>p(left[0],left[1],t)]
  const axes=axisAt.map(at=>path([at(0),at(1)]))
  const labels=axisAt.flatMap((at,i)=>{
    const [x0,y0]=place(...at(0)),[x1,y1]=place(...at(1))
    const len=Math.hypot(x1-x0,y1-y0)
    const direction=i===2 ? -1 : Math.sign((y0-y1)*(x0-360)+(x1-x0)*(y0-300))
    const dx=(y0-y1)*direction/len, dy=(x1-x0)*direction/len
    return ticks.filter((t,j)=>t>0&&(len>=145 || j%2===0)).map(t=>{
      const [cx,cy]=place(...at(t))
      const text=Number((lengths.value[i]*t).toFixed(3))
      const distance=19+Math.abs(dx)*String(text).length*3
      return {cx:cx+dx*distance,cy:cy+dy*distance,text,i}
    })
  })
  return { faces,lines,axes,labels }
})
const dots = computed(() => props.rows.map(town => {
  const [x,y,z] = p(town.total_area_km2/lengths.value[0],
    town.built_1992_km2/lengths.value[1], town[props.metric]/lengths.value[2])
  const [cx, cy] = camera.value.place(x,y,z)
  const [bx, by] = camera.value.place(x,y)
  const xBack=camera.value.eastFace ? -195 : 195, yBack=camera.value.northFace ? -155 : 155
  const projection=camera.value.path([[xBack,y,z],[x,y,z],[x,yBack,z]])
  return { town,cx,cy,bx,by,projection,d:camera.value.depth(x,y) }
}).sort((a,b) => Number(a.town===focus.value)-Number(b.town===focus.value) || b.d-a.d))
const colors = ['#335f9d','#b4562a','#126348']
</script>

<template>
  <div class="town-space">
    <div class="axis-labels">
      <span v-for="(axis, i) in ['辖区面积 km²','1992 年建设用地 km²', label + ' ' + unit]" :key="axis"
        class="key" :style="{ '--key':colors[i] }">{{ 'XYZ'[i] }} · {{ axis }}</span>
    </div>
    <svg class="space" :class="{ grabbing: dragging }" viewBox="0 0 720 460" v-on="gestures"
      tabindex="0" @keydown.left.prevent="adjust('left')" @keydown.right.prevent="adjust('right')"
      @keydown.up.prevent="adjust('up')" @keydown.down.prevent="adjust('down')"
      aria-label="三维街镇散点图。拖动旋转，方向键改变视角，点选街镇查看数值。">
      <path v-for="(face,i) in floor.faces" :key="'f'+i" :d="face" :fill="['#e6f2ee','#f0f6f7','#f7f9fa'][i]"/>
      <path v-for="(line, i) in floor.lines" :key="i" :d="line" fill="none" stroke="#c5d8d8"/>
      <path v-for="(line,i) in floor.axes" :key="'a'+i" :d="line" fill="none" :stroke="colors[i]" stroke-width="2"/>
      <text v-for="(tick,i) in floor.labels" :key="'l'+i" :x="tick.cx" :y="tick.cy" :fill="colors[tick.i]" text-anchor="middle" dominant-baseline="middle" font-size="15" stroke="white" stroke-width="4" paint-order="stroke">{{ tick.text }}</text>
      <ellipse v-for="item in dots" :key="'b'+item.town.unit_id" :cx="item.bx" :cy="item.by" rx="6" ry="3" :fill="focus===item.town?'#b04461':'#466996'" opacity=".38"/>
      <g v-for="item in dots" :key="item.town.unit_id" class="town-point" :class="{ chosen: focus===item.town }"
        role="button" tabindex="0" :aria-pressed="focus===item.town" :aria-label="item.town.name+' '+label+' '+fmt(item.town[metric])+' '+unit"
        @keydown.enter.prevent="selected=item.town.unit_id" @keydown.space.prevent="selected=item.town.unit_id"
        @click="selected=item.town.unit_id">
        <g v-if="focus===item.town" stroke="currentColor" fill="none" pointer-events="none">
          <path :d="item.projection" stroke-dasharray="3 5" stroke-width="1.5"/>
          <line :x1="item.bx" :y1="item.by" :x2="item.cx" :y2="item.cy" stroke-dasharray="3 5" stroke-width="1.5"/>
          <circle :cx="item.cx" :cy="item.cy" r="15" stroke-width="1.4"/>
        </g>
        <circle :cx="item.cx" :cy="item.cy" :r="focus===item.town ? 12 : 8" fill="currentColor" stroke="#fff" stroke-width="2"/>
        <text v-if="focus===item.town" :x="item.cx" :y="item.cy<40?item.cy+36:item.cy-23" text-anchor="middle" font-size="18" font-weight="600" fill="#11372b" stroke="white" stroke-width="5" paint-order="stroke" pointer-events="none">{{ item.town.name }}</text>
      </g>
    </svg>
    <div class="bars-title">
      <select :value="focus.unit_id" @change="selected=($event.target as HTMLSelectElement).value" aria-label="查看三维散点">
        <option v-for="t in rows" :key="t.unit_id" :value="t.unit_id">{{ t.name }}</option>
      </select>
      <div class="read-xyz"><span v-for="(v,i) in [focus.total_area_km2,focus.built_1992_km2,focus[metric]]" :key="i" :style="{color:colors[i]}">{{ 'XYZ'[i] }} {{ fmt(v) }}</span></div>
      <OrbitTools @adjust="adjust"/>
    </div>
    <p class="note">横向拖动旋转视角，点选散点查看街镇。三个坐标轴分别按当前选择范围标度。</p>
  </div>
</template>
<style scoped>
.axis-labels, .read-xyz { display:flex; flex-wrap:wrap; gap:8px 16px; }
.space { display:block; width:100%; max-height:470px; touch-action:pan-y; cursor:grab; user-select:none; }
.grabbing { cursor:grabbing; }
.town-point { cursor:pointer; color:#466996; }
.town-point:hover,.town-point.chosen { color:#b04461; }
.read-xyz { font:13px var(--mono); }
.town-space select { background:none; border:1px solid var(--hairline); border-radius:6px; padding:8px 6px; font-size:14px; }
.town-space .note { margin-top:12px; }
@media(max-width:680px) { .space { width:110%; margin-inline:-5%; } .axis-labels .key { font-size:12px; } .space text { font-size:19px; } }
</style>
