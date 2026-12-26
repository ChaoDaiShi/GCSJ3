<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowDown, ArrowDownRight, ArrowLeftRight, Crosshair, Minus, Plus, Scan, X } from '@lucide/vue'
import { useReleaseStore } from '../stores/release'
import { useAnalysis } from '../services/useAnalysis'
import { figureUrl, fmt, pct, type Area, type Atlas, type Layer, type Probe } from './data'
import { useFlight } from './flight'
import Cover from './Cover.vue'
import PixelProfile from './PixelProfile.vue'
import Geography from './Geography.vue'

const props = defineProps<{ atlas: Atlas; area: Area; pixel?:{row:number;column:number} }>()
const emit = defineEmits<{ year: [value:number]; locate:[value:{row:number;column:number}]; follow:[] }>()
const root = ref<HTMLElement | null>(null)
const windowEl = ref<HTMLElement | null>(null)
const release = useReleaseStore()
const run = release.manifest!.run_id!
const scenes = props.atlas.scenes
const { width, height, bounds } = scenes[0]
const aspect = width / height
const center = props.atlas.geo.points.find(p => p[2] === '新都区')!
const clamp = (value:number,min:number,max:number) => Math.min(max, Math.max(min,value))
const origin = { column: Math.floor((center[0]-bounds[0])*width/(bounds[2]-bounds[0])),
  row:Math.floor((bounds[3]-center[1])*height/(bounds[3]-bounds[1])) }
const pixel = ref(origin)
const probe = useAnalysis<Probe>('probe', () => run)
const { result, loading, error } = probe
const activeLayer = ref<Layer>('ndvi')
const layers: { key:Layer; text:string; caption:string }[] = [
  { key:'ndvi',text:'植被指数',caption:'深绿表示较高的植被指数，浅色区域也可能是裸地或收割后的农田。' },
  { key:'visible',text:'自然色',caption:'红、绿、蓝波段合成。两景共用显示范围，局部亮度也会受大气和传感器影响。' },
  { key:'infrared',text:'短波红外',caption:'短波红外 2、近红外与红光合成。植被多呈绿色，部分建筑和裸地呈粉紫色。' },
]
const note = computed(() => layers.find(l => l.key === activeLayer.value)!.caption)
const raster = (key: Layer, year: number) => figureUrl(run, key+'-'+year+'.webp')
const ramp = 'linear-gradient(90deg,' + props.atlas.landsat.ndvi.colors.join(',') + ')'
const split = ref(55)
const manual = ref(false)
const zoom = ref(1)
const frame = ref(origin)
watch(()=>props.pixel,p=>{
  if (p && (p.row!==pixel.value.row || p.column!==pixel.value.column)) {
    pixel.value=p
    frame.value=p
    explored.value=true
  }
})
const topic = ref(0)
const tracking = ref(false)
const explored = ref(false)
const reference = ref(false)
const progress = useFlight(root, split, manual, aspect)
const originClass = computed(() => topic.value && progress.value < .08)
const offset = computed(() => [
  clamp(.5 - (frame.value.column+.5)*zoom.value/width,1-zoom.value,0),
  clamp(.5 - (frame.value.row+.5)*zoom.value/height,1-zoom.value,0),
])
const transform = computed(() => 'translate('+offset.value[0]*100+'%,'+offset.value[1]*100+'%) scale('+zoom.value+')')
const mark = computed(() => ({
  left:((pixel.value.column+.5)*zoom.value/width + offset.value[0])*100+'%',
  top:((pixel.value.row+.5)*zoom.value/height + offset.value[1])*100+'%',
}))
const scaleKm = computed(() => zoom.value===1 ? 5 : zoom.value===2 ? 2 : 1)
const location = computed(() => [
  Math.round(bounds[0]+(pixel.value.column+.5)*(bounds[2]-bounds[0])/width),
  Math.round(bounds[3]-(pixel.value.row+.5)*(bounds[3]-bounds[1])/height),
])
function adjustZoom(k:number) {
  frame.value = pixel.value
  zoom.value=clamp(k,1,4)
}
function reset() {
  manual.value = false
  split.value=50
  explored.value=false
  activeLayer.value='ndvi'
  pixel.value=origin
  adjustZoom(1)
}
function divider(position:number) {
  split.value=clamp(Math.round(position),0,100)
  manual.value=true
  if (split.value===0 || split.value===100) emit('year',split.value===0 ? 2021 : 1992)
}
function drag(e:PointerEvent) {
  if (!tracking.value) return
  const r = windowEl.value!.getBoundingClientRect()
  divider(100*(e.clientX-r.left)/r.width)
}
function start(e:PointerEvent) {
  if (e.button!==0) return
  ;(e.currentTarget as HTMLElement).setPointerCapture(e.pointerId)
  tracking.value=true
  drag(e)
}
function sample(e:MouseEvent) {
  const r = windowEl.value!.getBoundingClientRect()
  const u = ((e.clientX-r.left)/r.width-offset.value[0])/zoom.value
  const v = ((e.clientY-r.top)/r.height-offset.value[1])/zoom.value
  pixel.value = { column:clamp(Math.floor(width*u),0,width-1), row:clamp(Math.floor(height*v),0,height-1) }
  explored.value=true
}
function step(x:number,y:number) {
  pixel.value = { column:clamp(pixel.value.column+x,0,width-1), row:clamp(pixel.value.row+y,0,height-1) }
  if (zoom.value>1) frame.value=pixel.value
  explored.value=true
}
watch(pixel,v => {
  emit('locate',v)
  void probe.execute(v)
},{immediate:true})
function openReference() {
  reference.value=true
  requestAnimationFrame(() => document.getElementById('reference')?.scrollIntoView({behavior: matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'}))
}
const route = useRoute()
const router = useRouter()
function closeReference() {
  reference.value=false
  if (route.hash==='#reference') void router.replace('/#geography')
  else nextTick(()=>document.getElementById('geography')?.scrollIntoView({behavior:'instant'}))
}
watch(() => route.hash, value => {
  if (value==='#reference') {
    reference.value=true
    nextTick(() => document.getElementById('reference')?.scrollIntoView({behavior:'instant'}))
  }
}, { immediate:true })
</script>

<template>
  <div ref="root" class="observations" :style="{ '--map-aspect': String(aspect) }">
    <div class="scene-origin" aria-hidden="true">
      <div class="orbital-sheet">
        <img :src="raster('ndvi',2021)" alt="" fetchpriority="high" :width="width" :height="height">
        <div class="survey-lens" :class="{ invisible:originClass }">
          <img :src="raster('ndvi',1992)" alt="" :width="width" :height="height" fetchpriority="high">
          <div class="ocular">
            <svg viewBox="-120 -120 240 240" fill="none" stroke="white" stroke-width=".65">
              <circle r="109" stroke-opacity=".73"/>
              <circle r="119" stroke-opacity=".42" stroke-width=".45"/>
              <g v-for="n in 72" :key="n" :transform="'rotate('+n*5+')'">
                <path :d="n%9===0 ? 'M0 -109V-119' : 'M0 -109V-113'" :opacity="n%9===0 ? 1 : .53"/>
              </g>
              <path d="M-9 0H-3M3 0H9M0 -9V-3M0 3V9"/>
            </svg>
            <span class="lens-label early">1992</span>
            <span class="lens-label late">2021</span>
          </div>
        </div>
      </div>
    </div>
    <Cover :area="area" :experiment="atlas.experiments" @topic="topic=$event"/>
    <section id="geography" aria-label="卫星影像对照" class="scene-reader atlas-container atlas-grid">
      <div class="scene-step">
        <span class="part">01 A / Two summers</span>
        <h2>同一片土地，<br>相隔 <em>{{ area.elapsed_years }}</em> 个夏天</h2>
        <p class="prose">沿新都老城向南看。1992 年连成片的绿色，到 2021 年已被道路和密集的街区分开。拖动分隔线，比较同一位置的两次观测。</p>
        <div class="time-grid">
          <button v-for="(s,i) in scenes" :key="s.year" :aria-pressed="split === (i ? 0 : 100)" @click="divider(i ? 0 : 100)">
            <span>{{ i ? 'Landsat 8 · OLI' : 'Landsat 5 · TM' }}</span>
            <b>{{ s.acquisition_date.replaceAll('-','.') }}</b>
            <small>区内有效 {{ pct(s.valid_ratio) }}</small>
          </button>
        </div>
        <p class="note">影像覆盖 {{ fmt((bounds[2]-bounds[0])/1000) }} × {{ fmt((bounds[3]-bounds[1])/1000) }} km，包含邻区。两期在同一 30 m 网格上显示，区内有效率来自原预处理记录。</p>
        <div class="scene-links">
          <button class="flat-link" @click="openReference">查看历史区划与地名 <ArrowDownRight :size="16"/></button>
          <RouterLink to="/#probe" class="flat-link">查看光谱 <ArrowDown :size="15"/></RouterLink>
        </div>
      </div>
      <figure class="scene-dock">
        <div class="scene-tools">
          <div class="scene-tabs" role="group" aria-label="卫星显示方式">
            <button v-for="m in layers" :key="m.key" :aria-pressed="activeLayer===m.key" @click="activeLayer=m.key">{{ m.text }}</button>
          </div>
          <div class="scene-zoom">
            <button aria-label="缩小卫星图" :disabled="zoom===1" @click="adjustZoom(zoom/2)"><Minus :size="16"/></button>
            <span>{{ zoom }}×</span>
            <button aria-label="放大卫星图" :disabled="zoom===4" @click="adjustZoom(zoom*2)"><Plus :size="16"/></button>
            <button aria-label="重置卫星图" title="重置卫星图" @click="reset"><Scan :size="15"/></button>
          </div>
        </div>
        <div ref="windowEl" class="scene-window" :class="{ dragging:tracking }">
          <div class="sampling" role="button" tabindex="0" aria-label="在图中取样，方向键逐像元移动" @click="sample"
            @keydown.left.prevent="step(-1,0)" @keydown.right.prevent="step(1,0)" @keydown.up.prevent="step(0,-1)" @keydown.down.prevent="step(0,1)"
            @keydown.enter.prevent="explored=true" @keydown.space.prevent="explored=true">
            <div v-for="(s,i) in scenes.slice().reverse()" :key="s.year" class="scene-frame"
              :style="i===1 ? { clipPath:'inset(0 '+(100-split)+'% 0 0)' } : {}">
              <img :src="raster(activeLayer,s.year)" :alt="s.year+' 年'+layers.find(l=>l.key===activeLayer)?.text+'影像'"
                :width="width" :height="height" :style="{ transform }" draggable="false">
            </div>
            <span class="north">N<i></i></span>
            <span class="scene-scale" :style="{width:scaleKm*1000*zoom/(bounds[2]-bounds[0])*100+'%'}">{{ scaleKm }} km</span>
            <span v-show="split>18" class="window-year before">1992</span>
            <span v-show="split<77" class="window-year after">2021</span>
            <div class="crosshair" :style="mark"><Crosshair :size="27" :stroke-width="1.6"/></div>
          </div>
          <div class="divider" :style="{left:split+'%'}" tabindex="0" role="slider" aria-label="左右影像分隔线"
            aria-valuemin="0" aria-valuemax="100" :aria-valuenow="split" :aria-valuetext="'1992 年显示 '+split+'%'"
            @pointerdown.prevent="start" @pointermove="drag" @lostpointercapture="tracking=false" @pointercancel="tracking=false"
            @keydown.left.prevent="divider(split-2)" @keydown.right.prevent="divider(split+2)"
            @keydown.home.prevent="divider(0)" @keydown.end.prevent="divider(100)">
            <span><ArrowLeftRight :size="19"/></span>
          </div>
        </div>
        <figcaption>
          <div class="map-scale-row">
            <div v-if="activeLayer==='ndvi'" class="ndvi-scale"><b>NDVI</b> −0.2 <i :style="{background:ramp}"></i> 0.8</div>
            <div v-else class="ndvi-scale">{{ activeLayer==='visible' ? '真彩色 · RGB' : '合成 · SWIR 2 / NIR / R' }}</div>
            <span class="missing-flag"><i></i>质量掩膜</span>
            <button class="split-reset" @click="divider(50)">左右等分</button>
          </div>
          <p class="note">{{ note }}</p>
          <div v-if="explored" class="sample-inline" aria-live="polite">
            <span v-if="loading">正在读取光谱…</span>
            <span v-else-if="error">{{ error }}</span>
            <span v-else-if="result">NDVI　{{ fmt(result.pair[0]?.ndvi,3) }} → {{ fmt(result.pair[1]?.ndvi,3) }}</span>
            <RouterLink to="/#probe">六波段对照 ↓</RouterLink>
          </div>
        </figcaption>
      </figure>
      <div id="probe" class="probe-step">
        <span class="part">01 B / Spectral profile</span>
        <h2>一格像元里的变化</h2>
        <p class="prose">点选图中任意位置，比较 30 米见方的地表在六个波段的反射率。近红外与红光之差除以两者之和，即为植被指数 NDVI。</p>
        <div class="coords"><Crosshair :size="15"/> UTM 48N　E {{ location[0] }}　N {{ location[1] }} <span>m</span></div>
        <div class="probe-result" :aria-busy="loading">
          <p v-if="error" role="alert">{{ error }} <button class="flat-link" @click="probe.execute(pixel)">重新读取</button></p>
          <p v-else-if="loading" class="note">读取所选像元…</p>
          <PixelProfile v-else-if="result" :probe="result" :scenes="scenes"/>
        </div>
        <RouterLink to="/#surface" class="flat-link" @click="emit('follow')">把这个位置放到三维曲面上 <ArrowDown :size="16"/></RouterLink>
      </div>
    </section>
    <div v-if="reference" class="reference-box">
      <button class="close-ref flat-link" @click="closeReference"><X :size="16"/>收起历史地图</button>
      <Geography :geo="atlas.geo"/>
    </div>
  </div>
</template>

<style scoped>
.observations { position:relative; isolation:isolate; overflow:clip; background:#092b25; color:#f7faf1; --faded:#b9d1c7; --ink-atlas:#fff; }
.scene-origin { position:sticky; top:0; height:100svh; margin-bottom:-100svh; overflow:hidden; pointer-events:none; }
.orbital-sheet { position:absolute; left:0; top:0; aspect-ratio:var(--map-aspect); transform-origin:0 0; }
.orbital-sheet img,.survey-lens { display:block; position:absolute; width:100%; height:100%; inset:0; }
.survey-lens { --radius:160px; --lens-x:76%; --lens-y:45%; }
.survey-lens.invisible { visibility:hidden; }
.survey-lens img { clip-path:circle(var(--radius) at var(--lens-x) var(--lens-y)); }
.ocular { position:absolute; top:var(--lens-y); left:var(--lens-x); width:calc(var(--radius)*2.202); aspect-ratio:1; transform:translate(-50%,-50%); }
.ocular svg { width:100%; display:block; filter:drop-shadow(0 0 3px #062f1f); }
.lens-label { line-height:1; position:absolute; color:#fff; background:#082c25dc; border-radius:2px; font:13px var(--mono); letter-spacing:.06em; padding:5px 10px; left:50%; transform:translateX(-50%); border:1px solid #ffffff91; }
.lens-label.early { top:10%; }
.lens-label.late { top:102%; background:#e1feb7; border-color:#e1feb7; color:#0d2f22; }
.scene-reader { position:relative; align-items:start; padding-block:0 90px; row-gap:0; }
.scene-step,.probe-step { grid-column:1/6; display:flex; flex-direction:column; align-items:start; padding-right:clamp(22px,4.1vw,80px); }
.scene-step { min-height:calc(100svh - var(--nav-height)); padding-block:clamp(64px,11vh,168px); justify-content:center; }
.probe-step { padding-top:6vh; min-height:calc(94svh - var(--nav-height)); }
.scene-reader .part,.observations .flat-link { color:var(--lime); }
.scene-reader h2 { font-size:clamp(32px,3.2vw,60px); letter-spacing:-.035em; }
.scene-reader h2 em { font-family:var(--serif); font-weight:530; color:var(--lime); font-style:normal; }
.probe-step h2 { font-size:clamp(27px,2.28vw,43px); }
.scene-reader .prose { margin-block:21px 24px; color:#dbeae1; }
.time-grid { width:100%; display:grid; grid-template-columns:1fr 1fr; margin:8px 0 20px; border-bottom:1px solid #ffffff3d; gap:14px; }
.time-grid button { display:grid; text-align:left; padding:17px 0 20px; border:0; background:none; border-top:1px solid #ffffff52; gap:6px; }
.time-grid button:hover,.time-grid button[aria-pressed=true] { border-color:var(--lime); color:var(--lime); }
.time-grid button span { font:12px var(--mono); color:#b5cfc2; }
.time-grid b { font-size:clamp(17px,1.6vw,29px); font-weight:560; }
.time-grid small { font-size:12px; color:#c1d6cc; }
.scene-links { display:flex; flex-wrap:wrap; gap:6px 22px; margin-top:18px; }
.scene-links .flat-link,.probe-step .flat-link { font-size:13px; }
.probe-step .flat-link { margin-top:16px; }
.coords { font:12px var(--mono); display:flex; gap:5px; align-items:center; color:var(--lime); }
.coords svg { margin-right:5px; }
.probe-result { width:100%; min-height:348px; }
.probe-result [role=alert] { color:#f7bb8d; }
.scene-dock { position:sticky; top:calc(var(--nav-height) + 3.8svh); grid-row:1/3; grid-column:6/-1; width:min(100%, calc((90svh - var(--nav-height) - 148px)*var(--map-aspect))); justify-self:end; align-self:start; }
.scene-tools,.scene-tabs,.scene-zoom,.scene-zoom button,.map-scale-row,.missing-flag,.ndvi-scale,.sample-inline { display:flex; align-items:center; }
.scene-tools { justify-content:space-between; gap:10px; margin-bottom:13px; flex-wrap:wrap; }
.scene-tabs { gap:clamp(12px,1.8vw,28px); }
.scene-tabs button { background:none; border:0; padding:10px 0; color:#b5cabc; border-bottom:2px solid transparent; font-size:14px; font-weight:520; }
.scene-tabs button[aria-pressed=true] { color:var(--lime); border-color:var(--lime); }
.scene-zoom { gap:4px; }
.scene-zoom button { background:none; justify-content:center; border:1px solid #648078; border-radius:50%; width:32px; height:32px; padding:0; }
.scene-zoom button:hover { background:#285447; }
.scene-zoom span { font:13px var(--mono); min-width:32px; text-align:center; }
.scene-window { width:100%; position:relative; overflow:hidden; aspect-ratio:var(--map-aspect); background:#123e33; user-select:none; }
.sampling,.scene-frame,.scene-frame img { position:absolute; inset:0; width:100%; height:100%; cursor:crosshair; }
.scene-frame img { display:block; transform-origin:0 0; transition:transform .42s cubic-bezier(.12,.64,.24,1); }
.sampling:focus-visible { outline-offset:-4px; z-index:1; }
.scene-window .crosshair { position:absolute; transform:translate(-50%,-50%); color:white; filter:drop-shadow(0 0 2px #000); pointer-events:none; }
.divider { position:absolute; z-index:2; top:0; bottom:0; width:32px; transform:translateX(-50%); cursor:ew-resize; touch-action:none; }
.divider::before { position:absolute; inset:0 15px; content:''; background:white; box-shadow:0 0 4px #081a1699; }
.divider span { display:grid; place-items:center; margin-left:-5px; position:absolute; top:50%; transform:translateY(-50%); width:42px; height:42px; border-radius:50%; background:white; color:#0f3328; box-shadow:0 2px 8px #07171055; }
.divider:hover span,.dragging .divider span,.divider:focus-visible span { background:var(--lime); }
.window-year,.north,.scene-scale { position:absolute; font:13px var(--mono); pointer-events:none; text-shadow:0 1px 3px #000; }
.window-year { top:15px; padding:5px 10px; background:#081e19c9; border-radius:2px; }
.before { left:15px; }
.after { right:15px; }
.north { bottom:15px; right:18px; display:grid; gap:4px; justify-items:center; filter:drop-shadow(0 1px 3px #112219); }
.north i { width:14px; height:23px; background:white; clip-path:polygon(50% 0%,100% 100%,50% 76%,0 100%); }
.scene-scale { left:17px; bottom:17px; line-height:0; padding-bottom:14px; height:7px; white-space:nowrap; font-size:12px; filter:drop-shadow(0 1px 2px #061410); }
.scene-scale::after { position:absolute; content:''; inset:auto 0 0; height:6px; border:2px solid white; border-top:none; }
.map-scale-row { gap:20px; font:12px var(--mono); flex-wrap:wrap; margin:14px 0 7px; }
.ndvi-scale { gap:9px; }
.ndvi-scale i { display:block; width:clamp(68px,11vw,169px); height:10px; border:1px solid #add6ce70; }
.missing-flag { font:12px var(--sans); gap:7px; color:#ebefea; }
.missing-flag i { display:inline-block; width:11px; height:11px; background:#262b34; border:1px solid #b4c7c3; }
.split-reset { background:none; padding:3px 0; border:none; margin-left:auto; font:12px var(--sans)!important; color:var(--lime); }
.sample-inline { justify-content:space-between; font-size:13px; color:var(--lime); padding-top:10px; }
.reference-box { position:relative; border-top:1px solid #ffffff30; }
.close-ref { position:absolute; right:var(--gutter); top:28px; z-index:2; }
@media(min-width:981px) and (min-height:660px) and (max-height:790px) {
  .scene-step { padding-block:50px; }
  .scene-reader .prose { margin-block:14px 18px; }
  .scene-dock { top:calc(var(--nav-height) + 3svh); justify-self:center; }
  .scene-zoom span { display:none; }
  .time-grid { margin-block:4px 12px; }
}
@media(max-width:980px),(max-height:659px),(prefers-reduced-motion:reduce) {
  .scene-origin { position:absolute; inset:0 0 auto; margin-bottom:0; height:max(690px,100svh); }
}
@media(max-width:980px),(max-height:659px) {
  .scene-reader { padding:66px 0; }
  .scene-step,.probe-step,.scene-dock { grid-column:1/-1; grid-row:auto; padding:0; min-height:0; justify-self:center; width:100%; max-width:730px; }
  .scene-step h2 br { display:none; }
  .scene-dock { position:relative; top:auto; margin-block:30px 46px!important; }
  .scene-reader .prose { margin:15px 0; }
  .probe-step { scroll-margin-top:16px; }
  .probe-result { min-height:300px; }
  .scene-reader .part { margin-bottom:16px; }
}
@media(max-width:720px) {
  .scene-origin { height:max(666px,100svh); }
  .scene-step h2 { font-size:clamp(24px,6.7vw,34px); }
  .scene-tools { gap:8px; }
  .scene-tabs { gap:14px; }
  .scene-tabs button { font-size:12px; }
  .scene-zoom { gap:3px; }
  .scene-zoom span { display:none; }
  .scene-zoom button { width:30px; height:30px; }
  .time-grid span { font-size:11px; }
  .time-grid b { font-size:20px; }
  .time-grid button { padding:14px 0; }
  .window-year { top:9px; padding:3px 6px; font-size:12px; }
  .before { left:9px; } .after { right:9px; }
  .scene-scale { left:11px; bottom:11px; font-size:10px; }
  .north { right:12px; bottom:11px; font-size:10px; }
  .north i { width:11px; height:19px; }
  .map-scale-row { gap:8px 13px; font-size:10px; }
  .ndvi-scale { gap:5px; }
  .ndvi-scale i { width:63px; }
  .missing-flag,.split-reset { font-size:11px!important; }
  .lens-label { font-size:10px; padding:2px 5px; }
  .scene-links { margin-top:12px; }
}
@media(max-height:760px) and (max-width:720px) {
  .lens-label.late { top:53%; left:-16%; }
}
@media(max-width:350px) {
  .scene-zoom button { width:26px; height:26px; }
  .scene-tabs { gap:11px; }
}
</style>
