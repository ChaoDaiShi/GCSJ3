<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, shallowRef, watch } from 'vue'
import { ArrowUpRight, ArrowDown, Download, Maximize2, Minimize2, RotateCcw, ScanLine } from '@lucide/vue'
import { gsap } from 'gsap'
import { useReleaseStore } from '../stores/release'
import { fmt, pct, signed, figureUrl, exportCsv } from './data'
import { prepare, drawSurface, type Grid, type Palette, type Field, type Index, type View } from './surface'
import SectionLine from './SectionLine.vue'

const props=defineProps<{ joint?:boolean; palettes:Palette; pixel:{column:number;row:number} }>()
const emit=defineEmits<{ locate:[p:{column:number;row:number}]; settled:[] }>()
const joint=!!props.joint
const graph=ref<HTMLCanvasElement|null>(null)
const expanded=ref(false)
const release=useReleaseStore()
const choices=joint?[10,20,25]:[450,600,900]
const resolution=ref(choices[1])
const field=ref<Field>(joint?'joint':'decline')
const fields=[{key:'decline',label:'降幅'},{key:'early',label:'1992'},{key:'late',label:'2021'}] as const
const grid=shallowRef<Grid>()
const model=computed(()=>grid.value ? prepare(grid.value,field.value,props.palettes):null)
const selection=ref<Index>({i:0,j:0})
const axis=ref<'x'|'y'>('x')
const limit=ref(false)
const loading=ref(false)
const error=ref('')
const theme=joint
  ?{dark:false,ink:'#12372f',muted:'#415963',rule:'#b2c5c4',background:'#f5f6ef'}
  :{dark:true,ink:'#f3f7f2',muted:'#c2ddd7',rule:'#45706b',background:'#092b25'}
const initial=():View=>({ yaw:joint?-39:-32,elevation:joint?17:21,zoom:1 })
const view=ref<View>(initial())
const plan=computed(()=>view.value.elevation>=87)
const dragging=ref(false)
const canvasLabel=joint?'两次观测 NDVI 联合分布曲面':'格网平均植被指数与降幅曲面'
const sample=computed(()=>{
  if(!grid.value||!model.value)return null
  const {i,j}=selection.value
  const {x,y,n,fields,block,start}=grid.value
  const value=model.value.scale.z[j][i]
  return { x:x[i],y:y[j],value, n:n?.[j][i],a:fields.early?.[j][i],b:fields.late?.[j][i],
    pixel:joint?null:{column:Math.floor(start![0]+(i+.5)*block!),row:Math.floor(start![1]+(y.length-j-.5)*block!)} }
})
const rid=release.manifest!.run_id!
const ids=computed(()=>joint?'joint-'+resolution.value:'spatial-'+resolution.value)
const styles=computed(()=>model.value?'linear-gradient(to right,'+model.value.colors.join(',')+')':'')
const xLabel=joint?'1992 NDVI':'东向 (km)'
const yLabel=joint?'2021 NDVI':'北向 (km)'
const zLabel=computed(()=>joint?'像元数':field.value==='decline'?'NDVI 降幅':'平均 NDVI')
const profile=computed(()=>{
  const g=grid.value!,z=model.value!.scale.z
  const {i,j}=selection.value
  if(axis.value==='x') return {values:z[j],coord:g.x,label:xLabel,index:i}
  return {values:z.map(line=>line[i]),coord:g.y,label:yLabel,index:j}
})
const position=computed(()=>axis.value==='x' ? selection.value.j:selection.value.i)
const dec=(n:number|null|undefined) => fmt(n,joint?0:3)
const number=(v:number|null|undefined)=>v==null?'缺测':field.value==='decline'?signed(v,3):dec(v)
const clamp=(v:number,k:number)=>Math.max(0,Math.min(v,k-1))
function move(i:number,j:number) {
  outside.value=false
  if(grid.value)selection.value={i:clamp(i,grid.value.x.length),j:clamp(j,grid.value.y.length)}
}
function slide(v:number) {
  const {i,j}=selection.value
  axis.value==='x'?move(i,v):move(v,j)
}
function track(v:number) {
  const {i,j}=selection.value
  axis.value==='x'?move(v,j):move(i,v)
}
function toSource() {
  const g=grid.value
  if(!g || joint)return
  const x=Math.floor((props.pixel.column-g.start![0])/g.block!)
  const y=g.y.length-1-Math.floor((props.pixel.row-g.start![1])/g.block!)
  move(x,y)
  outside.value=x<0||x>=g.x.length||y<0||y>=g.y.length
}
const outside=ref(false)
defineExpose({toSource})
watch(()=>props.pixel,()=>{ if(grid.value&&!joint)toSource() })
watch(field,()=>{outside.value=false;if(model.value)selection.value={...model.value.scale.max}})
let controller:AbortController|undefined
async function loadGrid() {
  controller?.abort()
  controller=new AbortController()
  const {signal}=controller
  error.value='';loading.value=true
  try {
    const response=await fetch(figureUrl(rid,ids.value+'.json'),{signal})
    if(!response.ok)throw Error('无法读取此批次的曲面格网。')
    const g:Grid=await response.json()
    if(signal.aborted)return
    grid.value=g
    outside.value=false
    selection.value={...model.value!.scale.max}
  } catch(e) {
    if(!signal.aborted)error.value=(e as Error).message
  } finally {
    if(!signal.aborted)loading.value=false
  }
}
watch(resolution,loadGrid,{immediate:true})
watch(loading,busy=>{ if(!busy)emit('settled') },{once:true})
let pick:ReturnType<typeof drawSurface>|undefined
let animation:gsap.core.Tween|undefined
let live=false
let pending=0
function render() {
  pending=0
  const canvas=graph.value
  if(!model.value||!canvas||!live)return
  const w=canvas.clientWidth,h=canvas.clientHeight
  if(w<1||h<1)return
  const factor=dragging.value?1:Math.min(2,Math.max(1.5,devicePixelRatio))
  if(canvas.width!==Math.round(w*factor))canvas.width=Math.round(w*factor)
  if(canvas.height!==Math.round(h*factor))canvas.height=Math.round(h*factor)
  const ctx=canvas.getContext('2d')!
  ctx.setTransform(factor,0,0,factor,0,0)
  pick=drawSurface(ctx,w,h,model.value,view.value,theme,selection.value,axis.value,limit.value)
}
function redraw(){ if(live&&!pending)pending=requestAnimationFrame(render) }
const resizer=new ResizeObserver(redraw)
let first=true
const observer=new IntersectionObserver(entries=>{
  live=entries[0].isIntersecting
  if(live) {
    if(first&&!matchMedia('(prefers-reduced-motion: reduce)').matches){
      const dest=initial()
      view.value={...dest,yaw:dest.yaw-22,elevation:dest.elevation+9}
      turn(dest)
    }
    first=false
    redraw()
  } else animation?.progress(1)
},{rootMargin:'20px'})
function turn(next:View){
  animation?.kill()
  if(matchMedia('(prefers-reduced-motion: reduce)').matches){view.value=next;return}
  animation=gsap.to(view.value,{...next,duration:.78,ease:'power2.inOut',onUpdate:redraw})
}
function reset() {
  limit.value=false
  outside.value=false
  if(model.value)selection.value={...model.value.scale.max}
  turn(initial())
}
function togglePlan() {
  limit.value=false
  turn(plan.value?initial():{yaw:0,elevation:90,zoom:1})
}
function escape(e:KeyboardEvent){ if(expanded.value && e.key==='Escape')expanded.value=false }
watch([model,view,selection,axis,limit,dragging],redraw,{deep:false})
onMounted(()=>{
  observer.observe(graph.value!)
  resizer.observe(graph.value!)
  window.addEventListener('keydown',escape)
})
onUnmounted(()=>{
  observer.disconnect();resizer.disconnect();animation?.kill()
  cancelAnimationFrame(pending);controller?.abort();window.removeEventListener('keydown',escape)
})
let from:{x:number;y:number;state:View;pointer:number}|undefined
function begin(e:PointerEvent) {
  if(!e.isPrimary||e.button!==0)return
  animation?.kill()
  from={x:e.clientX,y:e.clientY,state:{...view.value},pointer:e.pointerId}
  graph.value!.setPointerCapture(e.pointerId)
}
function rotate(e:PointerEvent) {
  if(!from||e.pointerId!==from.pointer)return
  const x=e.clientX-from.x,y=e.clientY-from.y
  if(!dragging.value&&Math.hypot(x,y)<4)return
  dragging.value=true
  view.value={yaw:from.state.yaw+x*.36,elevation:Math.max(13,Math.min(75,from.state.elevation+y*.25)),zoom:from.state.zoom}
}
function releasePointer(e:PointerEvent) {
  if(!from||from.pointer!==e.pointerId)return
  if(!dragging.value&&e.type==='pointerup') {
    const box=graph.value!.getBoundingClientRect()
    const p=pick?.(e.clientX-box.left,e.clientY-box.top)
    if(p)move(p.i,p.j)
  }
  dragging.value=false;from=undefined
}
async function enlarge() {
  expanded.value=!expanded.value
  await nextTick()
  graph.value?.focus({preventScroll:true})
}
function returnToImage(){
  if(!sample.value?.pixel)return
  expanded.value=false
  emit('locate',sample.value.pixel)
}
function saveData(){
  const m=model.value!
  const g=m.grid
  exportCsv(ids.value+'-'+field.value, [[xLabel,yLabel,zLabel.value,...(joint?[]:['两期有效像元数','1992平均NDVI','2021平均NDVI'])],
    ...g.y.flatMap((y,j)=>g.x.map((x,i)=>[x,y,m.scale.z[j][i],...(joint?[]:[g.n![j][i],g.fields.early![j][i],g.fields.late![j][i]])]))])
}
</script>

<template>
  <section :id="joint?'distribution':'surface'" class="surface-lab" :class="{ joint }">
    <div class="atlas-container">
      <div class="atlas-grid surface-intro" data-reveal>
        <div>
          <span class="part">{{ joint?'04 B / Joint distribution':'01 C / Spatial variation' }}</span>
          <h2>{{ joint?'两期像元，聚在什么位置？':'从一个像元，看到整片区域' }}</h2>
        </div>
        <p v-if="joint" class="prose">将同址的两次植被指数作为横纵坐标。峰越高，落入这个组合的像元越多。地物的光谱可能重叠，仍需在留出样本上分别检验分类方法。</p>
        <p v-else class="prose">把两期均有效的像元放入同一格网。{{ field==='decline'?'高度表示 1992 年均值减去 2021 年均值，暖色波峰说明植被指数下降。':'高度表示 '+(field==='early'?1992:2021)+' 年该格内的平均植被指数，深绿色区域的指数较高。' }}这个窗口包含邻区，起伏不代表地形。</p>
      </div>
      <div class="research-frame" :class="{expanded}" :aria-busy="loading">
        <div class="surface-tools">
          <div v-if="!joint" class="surface-ctrl" role="group" aria-label="植被指数曲面">
            <button v-for="v in fields" :key="v.key" :aria-pressed="field===v.key" @click="field=v.key">{{ v.label }}</button>
          </div>
          <div class="surface-ctrl" role="group" :aria-label="joint?'联合分布组距':'空间网格边长'">
            <span>{{ joint?'分箱宽度':'格网' }}</span>
            <button v-for="r in choices" :key="r" :aria-pressed="resolution===r" @click="resolution=r">{{ joint?r/1000:r+' m' }}</button>
          </div>
          <div class="surface-ctrl view-tools">
            <button :aria-pressed="plan" @click="togglePlan"><ScanLine :size="15"/>{{ plan?'立体':'俯视' }}</button>
            <button aria-label="曲面复位" title="曲面复位" @click="reset"><RotateCcw :size="15"/></button>
            <button :aria-label="expanded?'退出曲面放大':'放大曲面'" @click="enlarge"><Minimize2 v-if="expanded" :size="16"/><Maximize2 v-else :size="16"/></button>
          </div>
        </div>
        <div class="surface-layout">
          <figure class="render-area">
            <div class="surface-key" v-if="model">
              <b>{{ zLabel }}</b><span>{{ joint?'0':fmt(model.scale.domain[0],2) }}</span>
              <i :style="{background:styles}"><span v-if="field==='decline'" class="zero">0</span></i>
              <span>{{ fmt(model.scale.domain[1],joint?0:2) }}</span>
              <small v-if="!joint">留白为观测不足</small>
            </div>
            <canvas ref="graph" :aria-label="canvasLabel+'。单击取样，拖动旋转，方向键移动选点。'" tabindex="0"
              :class="{ dragging }" @pointerdown="begin" @pointermove="rotate" @pointerup="releasePointer" @pointercancel="releasePointer" @lostpointercapture="releasePointer"
              @keydown.left.prevent="move(selection.i-1,selection.j)" @keydown.right.prevent="move(selection.i+1,selection.j)"
              @keydown.up.prevent="move(selection.i,selection.j+1)" @keydown.down.prevent="move(selection.i,selection.j-1)"/>
            <figcaption><span>拖动旋转 · 点选曲面 · 方向键取样</span>
              <button class="flat-link" :disabled="loading || !model" @click="saveData"><Download :size="14"/> 格网 CSV</button>
            </figcaption>
          </figure>
          <aside class="section-pane" v-if="sample && model && grid && !error">
            <div class="point-label"><i></i>{{ zLabel }}<span v-if="sample.value===model.scale.hi">最高点</span></div>
            <p v-if="outside" class="note">取样点在不足整格的边缘，以下为最近的整格。</p>
            <div class="sample-number" aria-live="polite">{{ number(sample.value) }}
              <small v-if="joint">个像元</small><small v-else-if="sample.n!=null">{{ sample.n }} / {{ grid.block!**2 }} 有效</small>
            </div>
            <div v-if="joint" class="spot">
              <span>1992 NDVI <b>{{ fmt(sample.x,3) }}</b></span>
              <span>2021 NDVI <b>{{ fmt(sample.y,3) }}</b></span>
              <p class="note">坐标为分箱中心。该格占显示范围内同址像元的 {{ pct((sample.value??0)/grid.population,3) }}。</p>
            </div>
            <div v-else class="spot">
              <span>1992 均值 <b>{{ fmt(sample.a,4) }}</b></span>
              <span>2021 均值 <b>{{ fmt(sample.b,4) }}</b></span>
              <p class="note">UTM 48N　E {{ fmt(sample.x,2) }}　N {{ fmt(sample.y,2) }} km</p>
            </div>
            <div class="profile-bar">
              <h3>剖面</h3>
              <div class="surface-ctrl">
                <button :aria-pressed="axis==='x'" @click="axis='x'">{{ joint?'沿 1992':'东西' }}</button>
                <button :aria-pressed="axis==='y'" @click="axis='y'">{{ joint?'沿 2021':'南北' }}</button>
                <button :aria-pressed="limit" :disabled="plan" @click="limit=!limit">{{ limit?'还原':'剖切' }}</button>
              </div>
            </div>
            <SectionLine :profile="profile" :domain="model.scale.domain" :joint="joint" @pick="track"/>
            <label class="slice-adjust">
              <span>{{ axis==='x' ? (joint?'固定 2021':'北向位置'):(joint?'固定 1992':'东向位置') }}</span>
              <input :aria-label="joint?'移动频数剖面':'移动空间剖面'" type="range" :min="0" :max="(axis==='x'?grid.y.length:grid.x.length)-1" :step="1" :value="position" @input="slide(Number(($event.target as HTMLInputElement).value))">
            </label>
            <div v-if="!joint" class="locate">
              <button @click="toSource">定位上次取样</button>
              <RouterLink to="/#probe" @click="returnToImage">查格心光谱 <ArrowUpRight :size="13"/></RouterLink>
            </div>
          </aside>
          <p v-if="error" role="alert">{{ error }} <button class="flat-link" @click="loadGrid">重试</button></p>
          <p v-else-if="loading" class="load-notice" role="status">读取曲面…</p>
        </div>
      </div>
      <div v-if="grid" class="scope">
        <p v-if="joint" class="note">同址有效观测共 {{ fmt(grid.population+grid.outside,0) }} 对。图内 {{ fmt(grid.population,0) }} 对，另有 {{ fmt(grid.outside,0) }} 对位于显示域外。分箱横纵步长均为 {{ grid.resolution }}，高度为箱内计数，网面只连接相邻箱心。</p>
        <p v-else class="note">以 {{ grid.resolution }} m 方格汇总，{{ fmt(grid.cells,0) }} 格达到两期共同有效率 70% 的显示标准，含 {{ fmt(grid.population,0) }} 对像元。降幅按未舍入的均值计算，边缘不足整格的部分不计。作物生长和拍摄时相也会影响植被指数。</p>
        <div class="links">
          <RouterLink class="flat-link" :to="joint?'/#surface':'/#distribution'">{{ joint?'空间变化曲面':'联合分布曲面' }} <ArrowUpRight :size="15"/></RouterLink>
          <RouterLink v-if="!joint" class="flat-link" to="/#change">看全区用地变化 <ArrowDown :size="15"/></RouterLink>
          <RouterLink v-else class="flat-link" to="/#experiments">对比分类方法 <ArrowDown :size="15"/></RouterLink>
        </div>
      </div>
    </div>
  </section>
</template>

<style scoped>
.surface-lab { --sheet:#092b25; --type:#edf7ef; --tone:#daffa1; --dim:#b4ccc1; --rule:#ffffff36; --hover:#ffffff13; background:var(--sheet); color:var(--type); padding-block:clamp(56px,5vw,90px); }
.surface-lab.joint { --sheet:#f5f6ef; --type:var(--forest); --tone:var(--pine); --dim:#465f56; --rule:#16362b3b; --hover:#164f2812; padding-bottom:0; }
.surface-lab:not(.joint) { padding-top:0; }
.surface-lab:not(.joint) > .atlas-container { border-top:1px solid var(--rule); padding-top:clamp(37px,3.5vw,68px); }
.surface-intro { align-items:end; margin-bottom:33px; }
.surface-intro > div { grid-column:1/8; }
.surface-intro .prose { grid-column:8/-1; font-size:15px; color:var(--dim); }
.surface-lab .part,.surface-lab .flat-link { color:var(--tone); }
.surface-lab h2 { font-size:clamp(27px,2.55vw,46px); }
.surface-lab .note { color:var(--dim); }
.surface-layout { display:grid; grid-template-columns:minmax(0,2.38fr) minmax(290px,1fr); align-items:center; gap:clamp(32px,4.3vw,76px); position:relative; }
.research-frame { position:relative; background:var(--sheet); }
.research-frame.expanded { position:fixed; inset:0; z-index:100; width:100%; padding:32px 4vw; height:100dvh; overflow:auto; }
.expanded .surface-layout { min-height:calc(100dvh - 155px); }
.expanded .render-area canvas { height:calc(100svh - 231px); min-height:420px; }
.surface-tools,.surface-ctrl,.surface-ctrl button,.render-area figcaption,.surface-key,.point-label,.profile-bar,.scope,.locate,.slice-adjust { display:flex;align-items:center; }
.surface-tools { flex-wrap:wrap; justify-content:space-between; gap:12px 30px; padding:13px 0; border-block:1px solid var(--rule); }
.surface-ctrl { gap:5px; }
.surface-ctrl > span { color:var(--dim); font-size:13px; margin-right:10px; }
.surface-ctrl button { border:1px solid transparent; gap:6px; background:none; font-size:14px; padding:8px 13px; border-radius:5px; min-height:35px; font-weight:520; }
.surface-ctrl button[aria-pressed=true] { border-color:var(--rule); background:var(--hover); color:var(--tone); }
.surface-ctrl button:hover { background:var(--hover); }
.view-tools { margin-left:auto; }
.render-area { min-width:0; }
.render-area canvas { display:block; width:100%; height:clamp(430px,36.4vw,640px); touch-action:pan-y; cursor:grab; }
.render-area canvas.dragging { cursor:grabbing; }
.render-area figcaption { justify-content:space-between; gap:8px; font-size:12px; color:var(--dim); }
.render-area .flat-link { font-size:12px; }
.surface-key { color:var(--dim); gap:10px; font:12px var(--mono); margin-top:23px; }
.surface-key i { display:block; position:relative; width:clamp(120px,17vw,270px); height:9px; }
.zero { position:absolute; left:33.3333%; transform:translateX(-50%); top:100%; color:var(--dim); font:10px var(--mono); }
.zero::before { content:''; display:block; height:4px; margin:0 auto 1px; width:1px; background:currentColor; }
.surface-key b { font:540 13px var(--sans); color:var(--type); margin-right:5px; }
.surface-key small { font:12px var(--sans); margin-left:auto; }
.section-pane { min-width:0; padding-block:22px 14px; }
.point-label { font-size:14px; gap:10px; }
.point-label i { width:10px; height:10px; background:#edb856; transform:rotate(45deg); }
.point-label span { color:var(--dim); font-size:12px; margin-left:auto; }
.sample-number { color:var(--tone); font-weight:530; font-size:clamp(37px,3.3vw,62px); line-height:1.2; letter-spacing:-.03em; margin:9px 0 18px; }
.sample-number small { font-size:13px; letter-spacing:0; font-weight:450; color:var(--dim); margin-left:11px; white-space:nowrap; }
.spot { display:grid; grid-template-columns:1fr 1fr; gap:9px 14px; font-size:12px; color:var(--dim); }
.spot b { display:block; font-size:19px; color:var(--type); margin-top:4px; font-weight:560; }
.spot .note { grid-column:1/-1; font-size:12px; }
.profile-bar { margin-top:20px; border-top:1px solid var(--rule); padding-block:13px 3px; justify-content:space-between; }
.profile-bar h3 { font-size:16px; }
.profile-bar button { padding:5px 10px; min-height:30px; font-size:12px; }
.slice-adjust { font-size:12px; gap:16px; color:var(--dim); }
.slice-adjust input { width:0; flex:1; accent-color:var(--tone); cursor:ew-resize; }
.locate { justify-content:space-between; margin-top:12px; }
.locate button,.locate a { font-size:13px; background:none; border:0; color:var(--tone); padding:5px 0; }
.scope { border-top:1px solid var(--rule); padding-top:22px; margin-top:28px; justify-content:space-between; gap:22px; }
.scope p { max-width:62em; }
.scope .links { display:flex; flex-wrap:wrap; max-width:100%; gap:7px 19px; flex:none; }
.scope .flat-link { font-size:13px; flex:none; }
.load-notice { position:absolute; inset:0; display:grid; place-items:center; background:var(--sheet); }
@media(max-width:1050px) {
 .surface-tools { column-gap:15px; }
 .surface-ctrl button { padding-inline:9px; }
 .surface-layout { gap:22px; }
 .surface-intro > div,.surface-intro .prose { grid-column:1/-1; }
 .surface-intro .prose { max-width:50em; }
}
@media(max-width:880px) {
 .surface-layout { grid-template-columns:1fr; gap:0; }
 .render-area canvas { height:clamp(320px,58vw,480px); }
 .expanded .render-area canvas { height:55svh; min-height:340px; }
 .section-pane { padding-bottom:0; }
 .scope { flex-direction:column; align-items:start; gap:13px; }
 .surface-tools { column-gap:8px; }
 .surface-ctrl { gap:2px; }
 .surface-ctrl button,.surface-ctrl > span { font-size:12px; padding-inline:8px; }
}
@media(max-width:600px) {
 .surface-key small { display:none; }
 .surface-intro { gap:13px; margin-bottom:22px; }
 .surface-intro h2 { font-size:clamp(23px,6.5vw,30px); }
 .surface-ctrl > span { padding:0; margin-right:4px; }
 .surface-tools { justify-content:space-between; }
 .view-tools { margin-left:auto; }
 .surface-tools .surface-ctrl:first-child:not(:last-child) { margin-right:auto; }
 .render-area figcaption,.render-area .flat-link { font-size:11px; }
 .surface-key { gap:7px; font-size:11px; }
 .surface-key i { flex:1; width:auto; }
 .render-area canvas { height:clamp(268px,78vw,342px); }
 .surface-ctrl button { padding:7px; }
 .surface-ctrl button { min-height:35px; }
 .surface-layout { min-height:0; }
 .research-frame.expanded { padding-top:20px; }
 .section-pane { border-top:1px solid var(--rule); margin-top:14px; }
 .spot { grid-template-columns:1fr 1fr; }
 .scope { margin-top:15px; }
}
</style>
<style>body:has(.research-frame.expanded){overflow:hidden}</style>
