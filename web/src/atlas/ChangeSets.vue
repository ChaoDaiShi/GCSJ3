<script setup lang="ts">
import { computed, ref } from 'vue'
import { fmt, pct, type Town } from './data'

const props=defineProps<{ d:Town }>()
const selected=ref(1)
// Solve the two-circle intersection for the observed persistent area.
// Distances in this diagram encode overlap only, not geography.
function distance(a:number,b:number,area:number) {
  const cap=(r:number,x:number) => r*r*Math.acos(Math.min(1,Math.max(-1,x/r)))-x*Math.sqrt(Math.max(0,r*r-x*x))
  let low=Math.abs(a-b),high=a+b
  for(let t=0;t<48;t++){
    const d=(low+high)/2
    const x=(d*d+a*a-b*b)/(2*d)
    if(cap(a,x)+cap(b,d-x)>area)low=d
    else high=d
  }
  return (high+low)/2
}
const plot=computed(()=>{
  const d=props.d
  const b=135
  const unit=Math.PI*b*b/d.built_2021_km2
  const a=Math.sqrt(d.built_1992_km2*unit/Math.PI)
  const dx=distance(a,b,d.persistent_km2*unit)
  const x1=320+(a-dx-b)/2,x2=x1+dx
  return {a,b,x1,x2,left:x1-a,right:x2+b,start:x2-b,end:x1+a}
})
const parts=computed(()=>[
  { label:'转出',amount:props.d.lost_km2,shade:'#af4827',desc:'1992 年属于建设用地，2021 年转为非建设用地。' },
  { label:'持续建设',amount:props.d.persistent_km2,shade:'#225581',desc:'两期都属于建设用地。占 1992 年建设用地的 '+pct(props.d.persistent_km2/props.d.built_1992_km2)+'。' },
  { label:'转入',amount:props.d.added_km2,shade:'#106448',desc:'1992 年属于非建设用地，2021 年转为建设用地。' },
])
const chosen=computed(()=>parts.value[selected.value])
</script>
<template>
  <figure class="euler">
    <div class="euler-legend">
      <span>1992　<b>{{ fmt(d.built_1992_km2) }}</b> km²</span>
      <span>2021　<b>{{ fmt(d.built_2021_km2) }}</b> km²</span>
    </div>
    <svg viewBox="0 0 640 340" role="img" aria-label="建设用地面积比例欧拉图。交集面积对应持续建设，左右独有面积对应转出、转入。">
      <defs>
        <clipPath id="overlap-early"><circle :cx="plot.x1" cy="165" :r="plot.a"/></clipPath>
        <pattern id="hatch-early" width="5.5" height="5.5" patternUnits="userSpaceOnUse" patternTransform="rotate(34)"><path d="M0 0V6" stroke="#964622" stroke-width="1.35"/></pattern>
        <pattern id="hatch-persistent" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(-38)"><path d="M0 0V6" stroke="#fff" stroke-width="1.2" stroke-opacity=".38"/></pattern>
      </defs>
      <g :key="d.unit_id" class="areas">
        <g class="subset" @pointerenter="selected=0" @click="selected=0">
          <circle :cx="plot.x1" cy="165" :r="plot.a" fill="#f5d8bc"/>
          <circle :cx="plot.x1" cy="165" :r="plot.a" fill="url(#hatch-early)"/>
        </g>
        <circle :cx="plot.x2" cy="165" :r="plot.b" class="subset" fill="#bddaca" @pointerenter="selected=2" @click="selected=2"/>
        <g clip-path="url(#overlap-early)" class="subset" @pointerenter="selected=1" @click="selected=1">
          <circle :cx="plot.x2" cy="165" :r="plot.b" fill="#235882"/>
          <circle :cx="plot.x2" cy="165" :r="plot.b" fill="url(#hatch-persistent)"/>
        </g>
        <g fill="none" stroke-width="1.7" pointer-events="none">
          <circle :cx="plot.x1" cy="165" :r="plot.a" stroke="#99502e"/>
          <circle :cx="plot.x2" cy="165" :r="plot.b" stroke="#1b6d53"/>
        </g>
      </g>
      <g class="callouts" pointer-events="none">
        <g v-for="(p,i) in parts" :key="p.label" :fill="p.shade" :class="{active:selected===i}">
          <path :d="i===0?'M22 199H104L'+(plot.left+plot.start)/2+' 165':i===1?'M110 44H201L'+(plot.start+plot.end)/2+' 165':'M620 112H549L'+(plot.right-45)+' 165'" :stroke="i===1?'#174161':p.shade" stroke-width="1.2" fill="none"/>
          <circle :cx="i===0?(plot.left+plot.start)/2:i===1?(plot.start+plot.end)/2:plot.right-45" cy="165" r="4.4" stroke="white" stroke-width="1.4"/>
          <text :x="[22,91,618][i]" :y="[150,30,61][i]" :text-anchor="i===2?'end':'start'">{{ p.label }}</text>
          <text :x="[22,91,618][i]" :y="[184,76,96][i]" class="val" :text-anchor="i===2?'end':'start'">{{ fmt(p.amount) }}</text>
        </g>
        <g :transform="'translate('+(plot.x2+18)+' 175)'" text-anchor="middle" fill="#134a3a">
          <text y="-20" class="year">2021</text>
          <text y="9" class="explain">当年建设用地中</text>
          <text y="36" class="explain">{{ pct(d.added_km2/d.built_2021_km2,1) }} 为转入</text>
        </g>
        <path :d="'M'+plot.x1+' '+(167+plot.a)+'V279H'+(plot.x1-13)" fill="none" stroke="#875535"/>
        <text :x="plot.x1-19" y="287" text-anchor="end" class="year" fill="#8f492d">1992</text>
        <text x="320" y="332" text-anchor="middle" class="unit">圆面积按建设用地面积缩放　·　单位 km²</text>
      </g>
    </svg>
    <div class="legend">
      <button v-for="(p,i) in parts" :key="p.label" :style="{'--color':p.shade}" :aria-pressed="selected===i"
        @click="selected=i">{{ p.label }}</button>
    </div>
    <figcaption class="note"><b :style="{color:chosen.shade}">{{ chosen.label }} {{ fmt(chosen.amount) }} km²</b>　{{ chosen.desc }}</figcaption>
  </figure>
</template>
<style scoped>
.euler svg { width:100%; display:block; max-height:390px; }
.euler-legend,.legend { display:flex; align-items:center; justify-content:space-between; gap:12px; }
.euler-legend { margin-bottom:12px; font-size:14px; }
.euler-legend b { font-size:19px; font-weight:580; }
.euler-legend span:first-child { color:#8f492d; }
.euler-legend span:last-child { color:var(--pine); }
.areas { animation:emerge .6s ease; }
@keyframes emerge { from{opacity:.25} }
.subset { cursor:pointer; }
.callouts text { font-size:17px; font-weight:560; }
.callouts .val { font-size:26px; font-weight:650; }
.callouts .year { font-size:21px; font-weight:580; }
.callouts .unit { font-size:13px; fill:var(--faded); font-weight:470; }
.callouts .explain { font-size:16px; }
.callouts .active path { stroke-width:2; }
.legend { justify-content:center; gap:24px; padding:10px 0 12px; }
.legend button { font-size:13px; font-weight:560; border:0; background:none; color:var(--color); padding:5px 0; border-bottom:2px solid transparent; }
.legend button[aria-pressed=true] { border-color:currentColor; }
.euler figcaption { border-top:1px solid var(--hairline); padding-top:15px; min-height:64px; }
@media(max-width:720px) { .callouts text { font-size:22px; }.callouts .unit,.callouts .explain { font-size:18px; }.callouts .val { font-size:28px; }.euler-legend { font-size:11px; }.euler-legend b { font-size:16px; } }
</style>
