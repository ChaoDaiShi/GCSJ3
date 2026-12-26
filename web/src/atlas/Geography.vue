<script setup lang="ts">
import { computed, ref, shallowRef } from 'vue'
import { Box, Check, Map, Scan, Minus, Plus } from '@lucide/vue'
import { type Geography, type Place, type Point, type Shape, fmt } from './data'
import Density from './Density.vue'

const props = defineProps<{ geo: Geography }>()
const space = ref(false)
const g = props.geo
const layer = ref('both')
const dots = ref(true)
const zoom = ref(1)
const reference = g.points.find(t => t[2] === '新都区')!
const focus = shallowRef<Place>(reference)
const showNames = ['清流镇','新繁镇','龙桥镇','大丰街道','军屯镇','新都区','石板滩镇','三河街道','青白江区','郫县','泰兴镇']
const labelled = g.points.filter(t => showNames.includes(t[2]))
const region = [...g.county.flat(2), ...g.candidate.flat(2)]
function bounds(list: Point[]) {
  const xs = list.map(p => p[0]), ys = list.map(p => p[1])
  return { x:(Math.max(...xs)+Math.min(...xs))/2, y:(Math.max(...ys)+Math.min(...ys))/2,
    dx:Math.max(...xs)-Math.min(...xs), dy:Math.max(...ys)-Math.min(...ys) }
}
const center = bounds(region)
const city = bounds(g.city.flat(2))
const cityScale = Math.min(195/city.dx,163/city.dy)
const locator = (x:number,y:number): Point => [104+(x-city.x)*cityScale,90-(y-city.y)*cityScale]
const k = Math.min(678/center.dx,480/center.dy)
const project = (x:number,y:number):Point => [400+(x-center.x)*k,290-(y-center.y)*k]
function path(shape:Shape, f:(x:number,y:number) => Point) {
  return shape.map(poly => poly.map(ring => ring.map(([x,y],i) => {
    const p = f(x,y)
    return (i === 0 ? 'M' : 'L')+p[0].toFixed(1)+' '+p[1].toFixed(1)
  }).join('')+'Z').join('')).join('')
}
const countyPath = path(g.county,project)
const candidatePath = path(g.candidate,project)
const cityPath = path(g.city,locator)
const inset = path(g.county,locator)
const nearby = g.neighbors.map(item => path(item.geometry,project)).join(' ')
const places = g.points.map(t => ({ t, p:project(t[0],t[1]) }))
const active = computed(() => project(focus.value[0], focus.value[1]))
const move = computed(() => {
  const adj = (c:number,x:number) => Math.min(0, Math.max(2*c*(1-zoom.value), c-x*zoom.value))
  return 'translate('+ adj(400,active.value[0]) + ' ' + adj(290,active.value[1]) + ') scale(' + zoom.value + ')'
})
const names = computed(() => labelled.filter(t => t !== focus.value))
function changeZoom(sign:number) { zoom.value = Math.min(3,Math.max(1,zoom.value+sign*.5)) }
function reset() { focus.value=reference; zoom.value=1; layer.value='both'; dots.value=true }
function choose(place: Place) { focus.value = place }
</script>

<template>
  <section id="reference" class="atlas-section geo-section">
    <div class="atlas-container">
      <div class="atlas-grid section-intro" data-reveal>
        <div><span class="part">01 c / Spatial reference</span><h2>影像里的新都，边界在哪里？</h2></div>
        <p class="prose">两份历史县界与四川地名点提供区位参照。图中保留原始资料里的名称和范围，2021 年九街镇的统计值单独展示。</p>
      </div>
      <div class="atlas-grid map-grid">
        <aside class="layer-panel">
          <div class="switch-set" role="group" aria-label="空间视图">
            <button :aria-pressed="!space" @click="space=false"><Map :size="15"/>二维县界</button>
            <button :aria-pressed="space" @click="space=true"><Box :size="15"/>三维地名</button>
          </div>
          <div class="mini-locator">
            <svg viewBox="0 0 208 180" role="img" aria-label="历史新都县在成都市的相对位置">
              <path :d="cityPath" fill="#245347" stroke="#89afa0" stroke-width="1.2" fill-rule="evenodd"/>
              <path :d="inset" fill="#d4fd8d" stroke="#edffbc" stroke-width=".8"/>
            </svg>
            <p><b>成都市</b><span>市界 · {{ geo.city_year }} 年</span><span class="inset-key">历史新都县</span></p>
          </div>
          <template v-if="!space">
            <h3>边界图层</h3>
            <div class="layer-choices" role="group" aria-label="历史边界">
              <button v-for="l in [{id:'both',name:'叠加'},{id:'county',name:'1990 资料'},{id:'candidate',name:'历史候选'}]" :key="l.id"
                :aria-pressed="layer===l.id" @click="layer=l.id">{{ l.name }}</button>
            </div>
            <div class="map-legend">
              <span v-if="layer !== 'candidate'"><i></i>1990 年区划资料 · 新都县</span>
              <span v-if="layer !== 'county'"><i class="dashed"></i>截至 2008 年资料 · 年份待核</span>
              <button :aria-pressed="dots" @click="dots=!dots"><i><Check v-if="dots" :size="12"/></i>显示 {{ geo.version.slice(0,4) }} 年版地名点</button>
            </div>
            <p class="note">区划包标称 1990 年，新都县记录的年份字段为 {{ geo.county_year_field }}。两套边界的差异不能直接解释为城市扩张。</p>
          </template>
          <template v-else>
            <h3>每格有多少地名？</h3>
            <div class="density-stats"><b>{{ fmt(geo.points.length,0) }}</b> 个地名点 <i></i> <b>{{ geo.counts.length }}</b> 个有记录的格网</div>
            <p class="note">以 {{ geo.cell_m/1000 }} × {{ geo.cell_m/1000 }} km 格网汇总县界外包框周边的历史地名。高度和颜色都表示记录个数，不能据此推断人口或建设密度。</p>
            <p class="note">拖动图形旋转视角，选择一个格子查看其中的地名。窗口包括部分邻区。</p>
          </template>
        </aside>
        <figure class="geo-plot">
          <Density v-if="space" :geo="geo"/>
          <template v-else>
            <div class="map-stage">
              <svg viewBox="0 0 800 580" role="img" aria-label="两套历史新都县界与 2008 年版地名点">
                <defs>
                  <pattern id="gridLines" :width="5000*k" :height="5000*k" patternUnits="userSpaceOnUse">
                    <path :d="'M0 '+(5000*k)+'V0 H'+(5000*k)" stroke="#86b2a2" stroke-opacity=".32" stroke-width="1" fill="none"/>
                  </pattern>
                </defs>
                <g :transform="move">
                  <path :d="nearby" fill="none" stroke="#386a5e" stroke-width="1.1" stroke-linejoin="round"/>
                  <rect width="800" height="580" fill="url(#gridLines)"/>
                  <path v-if="layer!=='candidate'" :d="countyPath" stroke="#d4fb88" fill="#7da753" fill-opacity=".23" stroke-width="2.5" stroke-linejoin="round" vector-effect="non-scaling-stroke"/>
                  <path v-if="layer!=='county'" :d="candidatePath" stroke="#ffc893" fill="#d99760" fill-opacity=".06" stroke-width="1.8" stroke-dasharray="6 4" stroke-linejoin="round" vector-effect="non-scaling-stroke"/>
                  <g v-if="dots">
                    <circle v-for="({ t,p },i) in places" :key="i" :cx="p[0]" :cy="p[1]" :r="t[3] === 'vi' ? 2.25 : 3.8"
                      :fill="t[3] === 'vi' ? '#8bac9d' : '#d4e7dd'" :opacity="t[3] === 'vi' ? .57 : .85"
                      class="map-dot" @click="choose(t)"><title>{{ t[2] }}</title></circle>
                    <g v-for="t in names" :key="t[2]" class="map-name"
                      :transform="'translate('+project(t[0],t[1]).join(' ')+') scale('+(1/zoom)+')'" @click="choose(t)">
                      <circle r="4.5" fill="#f3fff5"/>
                      <text y="-13" text-anchor="middle">{{ t[2] }}</text>
                    </g>
                    <g class="map-focus" :transform="'translate('+active.join(' ')+') scale('+(1/zoom)+')'">
                      <circle r="16" stroke="#ddfa86" stroke-opacity=".76" fill="#c8ec6f" fill-opacity=".25"/>
                      <circle r="6" fill="#ddfa86"/>
                      <text :y="active[1]<45 ? 40 : -26" text-anchor="middle">{{ focus[2] }}</text>
                    </g>
                  </g>
                </g>
                <g transform="translate(747 64)" fill="white">
                  <path d="M0 -18 9 13 0 7 -9 13Z"/><text y="-26" font-size="17" text-anchor="middle">N</text>
                </g>
                <g transform="translate(25 545)" fill="white">
                  <path :d="'M0 -7V0 H'+(5000*k*zoom)+'V-7'" stroke="white" stroke-width="2" fill="none"/>
                  <text x="0" y="-15" font-size="16">5 km</text>
                </g>
              </svg>
            </div>
            <div class="bars-title map-bottom">
              <select v-if="dots" aria-label="定位地名" :value="g.points.indexOf(focus)" @change="choose(g.points[Number(($event.target as HTMLSelectElement).value)])">
                <option v-for="p in (labelled.includes(focus) ? labelled : [focus,...labelled])" :key="g.points.indexOf(p)" :value="g.points.indexOf(p)">{{ p[2] }}</option>
              </select>
              <span v-else>新都县 · 510125</span>
              <div class="map-icons">
                <button aria-label="缩小地图" :disabled="zoom<=1" @click="changeZoom(-1)"><Minus :size="17"/></button>
                <button aria-label="放大地图" :disabled="zoom>=3" @click="changeZoom(1)"><Plus :size="17"/></button>
                <button aria-label="重置地图" @click="reset"><Scan :size="17"/></button>
              </div>
            </div>
          </template>
          <figcaption>WGS 84 / UTM 48N · {{ geo.crs }}　地名点版本 {{ geo.version }}　成都市界来源为锐多宝、CTAMap，仅供非商业教学参考。</figcaption>
        </figure>
      </div>
    </div>
  </section>
</template>

<style scoped>
.geo-section { background:#0b2c25; color:#f3f8ef; --faded:#c1d2c9; --ink-atlas:#fff; }
.geo-section .part { color:var(--lime); }
.layer-panel { grid-column:1/5; }
.geo-plot { grid-column:5/-1; margin-left:22px!important; min-width:0; align-self:start; }
.map-stage { background:#0e352e; overflow:hidden; border:1px solid #39675a; border-radius:4px; }
.map-stage svg { width:100%; height:auto; max-height:590px; display:block; }
.map-stage svg > g:first-of-type { transition:transform .35s ease-out; }
.map-name text,.map-focus text { stroke:#0a3028; stroke-width:5px; fill:white; font-size:17px; font-weight:540; paint-order:stroke; }
.map-focus text { font-size:21px; fill:#ddfa86; font-weight:630; }
.map-dot,.map-name { cursor:pointer; }
.map-dot:hover,.map-name:hover circle { fill:var(--lime); r:6px; }
.layer-panel .switch-set { background:#23473c; }
.layer-panel .switch-set button { color:#e2ede7; display:flex; align-items:center; gap:8px; padding:9px 17px; }
.layer-panel .switch-set button:hover { color:white; background:#40645a; }
.layer-panel .switch-set button[aria-pressed=true] { color:var(--forest); background:var(--lime); }
.mini-locator { display:flex; align-items:center; gap:20px; margin:29px 0; padding-bottom:25px; border-bottom:1px solid #ffffff3d; }
.mini-locator svg { width:min(53%,198px); }
.mini-locator p { display:grid; gap:8px; line-height:1.4; font-size:13px; color:var(--faded); }
.mini-locator b { font-size:19px; color:white; }
.mini-locator .inset-key { color:var(--lime); }
.layer-panel h3 { font-size:20px; }
.layer-choices { display:flex; flex-wrap:wrap; gap:8px; margin-top:18px; }
.layer-choices button { color:#effaf1; padding:9px 14px; font-size:13px; background:none; border:1px solid #76938a; border-radius:5px; }
.layer-choices button[aria-pressed=true] { background:#e7f4dc; border-color:#e7f4dc; color:var(--forest); }
.map-legend { display:grid; gap:14px; margin:22px 0; }
.map-legend span,.map-legend button { display:flex; align-items:center; gap:12px; font-size:14px; }
.map-legend span i { display:block; width:28px; border-top:2px solid var(--lime); }
.map-legend span i.dashed { border-top:2px dashed #ffc893; }
.map-legend button { background:none; padding:6px 0; border:0; width:fit-content; }
.map-legend button i { display:grid; place-items:center; width:17px; height:17px; margin-inline:5px 6px; border-radius:3px; border:1px solid #aecaaf; }
.atlas .layer-panel .note { max-width:29em; margin-block:14px; }
.map-bottom { margin-top:16px; }
.map-bottom select { appearance:auto; padding:9px 12px; border-radius:6px; background:#143f34; border:1px solid #668379; color:white; font-size:14px; }
.map-icons { display:flex; gap:6px; }
.map-icons button { width:38px; height:38px; display:grid; place-items:center; border-radius:50%; background:none; border:1px solid #638477; }
.map-icons button:hover { background:#285345; }
.geo-plot figcaption { margin-top:14px; line-height:1.8; font-size:12px; color:#b3cabd; }
.density-stats { display:flex; align-items:baseline; font-size:13px; flex-wrap:wrap; gap:6px; margin:17px 0; }
.density-stats b { font-size:25px; color:var(--lime); font-weight:550; }
.density-stats i { margin:0 5px; }
@media(max-width:1020px) {
  .geo-plot { margin-left:0!important; }
  .layer-panel .switch-set button { font-size:12px; padding-inline:10px; }
  .mini-locator { gap:12px; }
}
@media(max-width:860px) {
  .layer-panel,.geo-plot { grid-column:1/-1; }
  .mini-locator { float:right; margin:0 0 20px 24px; border:0; width:43%; }
  .layer-panel .switch-set { margin-bottom:28px; }
  .layer-panel .note { clear:both; max-width:none!important; }
  .map-legend { margin:17px 0; gap:10px; }
}
@media(max-width:640px) {
  .mini-locator { width:32%; margin:0; text-align:center; display:block; }
  .mini-locator svg { width:94%; max-height:110px; }
  .mini-locator p { display:block; font-size:10px; }
  .mini-locator b { font-size:12px; margin-right:3px; }
  .mini-locator .inset-key { display:none; }
  .layer-choices { gap:6px; }
  .layer-choices button { font-size:11px; padding:9px 8px; }
  .map-legend span,.map-legend button { font-size:12px; }
  .map-stage { margin-inline:-7px; }
  .map-name text { font-size:22px; }
  .map-focus text { font-size:27px; }
  .map-stage svg > g > text { font-size:24px; }
  .geo-plot figcaption { font-size:11px; }
}
</style>
