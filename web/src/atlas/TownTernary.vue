<script setup lang="ts">
import { computed, ref } from 'vue'
import { fmt, pct, type Town } from './data'
import type { ExpansionMetric } from '../types/api'

const props = defineProps<{ rows: Town[]; metric: ExpansionMetric; label: string; unit: string; selected:string }>()
const emit = defineEmits<{ choose:[id:string] }>()
const zoomed=ref(true)
const palette=['#e87a3d','#cf5849','#b04461','#924977','#714f85','#565689','#466996','#468298','#95b9c0']
const side=388, cx=300, top=45, height=side*Math.sqrt(3)/2, base=top+height
const scale=computed(()=>zoomed.value ? .5 : 1)
const minGain=computed(()=>1-scale.value)
const guides=computed(()=>Array.from({length:Math.round(scale.value*10)-1},(_,k)=>{
  const u=(k+1)*.1/scale.value
  // 斜边分别为转出 = 0、持续 = 0，底边为新增 = 当前显示下限。
  const dx=side*u/2
  const y=top+u*height
  return { k,dx,y,amount:(k+1)*10,addition:100-(k+1)*10 }
}))
const towns=computed(()=>{
  const points = props.rows.map((t,i)=>{
    const sum=t.added_km2+t.persistent_km2+t.lost_km2
    const gain=t.added_km2/sum,kept=t.persistent_km2/sum,lost=t.lost_km2/sum
    const rank=1+props.rows.filter(item=>item[props.metric]>t[props.metric]).length
    const color=palette[Math.round((rank-1)*8/Math.max(1,props.rows.length-1))]
    return {t,i,sum,gain,kept,lost,rank,color,
      x:cx+(lost-kept)*side/2/scale.value,y:top+(1-gain)*height/scale.value,
      left:false,ty:0}
  })
  // 按横坐标分两侧，再沿高度排序，挪动标签而不抖动观测点本身。
  const sorted=[...points].sort((a,b)=>a.x-b.x)
  const n=Math.ceil(points.length/2)
  for(const [idx,group] of [sorted.slice(0,n),sorted.slice(n)].entries()) {
    const ordered=group.sort((a,b)=>a.y-b.y)
    let previous=20
    for(const [j,p] of ordered.entries()){
      p.left=idx===0
      p.ty=Math.min(290-(ordered.length-1-j)*41,Math.max(previous+41,p.y))
      previous=p.ty
    }
  }
  return points
})
const focus=computed(()=>towns.value.find(p=>p.t.unit_id===props.selected)!)
const points=computed(()=>[...towns.value.filter(p=>p!==focus.value),focus.value])
const rays=computed(()=>{
  const p=focus.value
  return [[cx-(p.y-top)/Math.sqrt(3),p.y],[cx+side*(.5-p.kept/scale.value),base],
    [cx+side*p.lost/2/scale.value,top+height*p.lost/scale.value]]
})
const ratioLabels=['新增','持续','转出']
</script>

<template>
  <figure class="ternary">
    <div class="controls">
      <span>涉及建设的用地构成</span>
      <div role="group" aria-label="三元图尺度" class="switch-set">
        <button :aria-pressed="zoomed" @click="zoomed=true">顶角放大</button>
        <button :aria-pressed="!zoomed" @click="zoomed=false">完整三角</button>
      </div>
    </div>
    <svg viewBox="0 0 600 444" role="group" aria-label="新增面积、持续建设面积与转出面积占三者合计的比例。点击点或地名选取街镇">
      <path :d="'M'+cx+' '+top+'L'+(cx-side/2)+' '+base+'H'+(cx+side/2)+'Z'" fill="#f6faf8" stroke="#375567" stroke-width="1.4"/>
      <g v-for="g in guides" :key="g.k">
        <g fill="none" stroke="#b5cbd1" stroke-width="1">
          <path :d="'M'+(cx-g.dx)+' '+g.y+'H'+(cx+g.dx)"/>
          <path :d="'M'+(cx-g.dx)+' '+g.y+'L'+(cx+side/2-2*g.dx)+' '+base"/>
          <path :d="'M'+(cx+g.dx)+' '+g.y+'L'+(cx-side/2+2*g.dx)+' '+base"/>
        </g>
        <g v-if="zoomed || g.amount%20===0" class="ticks">
          <text :x="cx-g.dx-11" :y="g.y+5" text-anchor="end">{{ g.addition }}</text>
          <text :x="cx+g.dx+11" :y="g.y+5">{{ g.amount }}</text>
          <text :x="cx+side/2-2*g.dx" :y="base+21" text-anchor="middle">{{ g.amount }}</text>
        </g>
      </g>
      <g class="axis-label">
        <text :x="cx" y="24" text-anchor="middle">新增 100%</text>
        <text :x="cx-side/2" :y="base+23" text-anchor="end">持续 {{ pct(scale,0) }}</text>
        <text :x="cx+side/2" :y="base+23">转出 {{ pct(scale,0) }}</text>
        <text :x="cx" :y="base+50" text-anchor="middle" class="base-label">底边 · 新增 {{ pct(minGain,0) }}</text>
      </g>
      <g aria-hidden="true" stroke="#ae5235" stroke-dasharray="4 4" stroke-width="1.4">
        <line v-for="([x,y],i) in rays" :key="i" :x1="focus.x" :y1="focus.y" :x2="x" :y2="y"/>
      </g>
      <g v-for="p in points" :key="p.t.unit_id" :class="['marker',{active:p===focus}]" role="button" tabindex="0"
        :aria-label="p.t.name+' 新增占比'+pct(p.gain)+'，持续占比'+pct(p.kept)+'，转出占比'+pct(p.lost)" :aria-pressed="p===focus"
        @click="emit('choose',p.t.unit_id)" @keydown.enter.prevent="emit('choose',p.t.unit_id)" @keydown.space.prevent="emit('choose',p.t.unit_id)">
        <title>{{ p.t.name }} · {{ label }} {{ fmt(p.t[metric],metric==='annual_intensity_pct'?3:2) }} {{ unit }}</title>
        <path :d="'M'+(p.left?109:491)+' '+p.ty+'L'+p.x+' '+p.y" class="leader"/>
        <rect :x="p.left?0:490" :y="p.ty-18" width="110" height="36" fill="transparent"/>
        <text :x="p.left?99:501" :y="p.ty+6" :text-anchor="p.left?'end':'start'">{{ p.t.name }}</text>
        <circle v-if="p===focus" :cx="p.x" :cy="p.y" r="11" stroke="#142e41" fill="none" stroke-width="1.8"/>
        <circle :cx="p.x" :cy="p.y" :r="p===focus?7.1:5.8" :fill="p.color" stroke="white" stroke-width="1.1"/>
      </g>
    </svg>
    <div class="ratios" aria-live="polite">
      <div><b>{{ focus.t.name }}</b><span>{{ fmt(focus.sum) }} km²</span></div>
      <div v-for="(v,i) in [focus.gain,focus.kept,focus.lost]" :key="i">
        <span>{{ ratioLabels[i] }}</span><b>{{ pct(v,1) }}</b>
      </div>
    </div>
    <figcaption class="note">每个点代表一个街镇。三项均除以该街镇新增、持续和转出面积之和，点越靠上，新增占比越高。颜色越暖，{{ label }}排名越靠前。</figcaption>
  </figure>
</template>

<style scoped>
.ternary { color:#15374c; container-type:inline-size; }
.controls { display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px; }
.controls > span { font-size:14px; font-weight:580; }
.ternary .controls button { font-size:12px; padding:6px 12px; min-height:30px; }
.ternary svg { width:100%; max-height:446px; display:block; margin:14px auto 18px; overflow:visible; }
.ticks text,.base-label { font:14px var(--mono); fill:#476777; }
.axis-label { font:590 16px var(--sans); fill:#173d51; }
.marker { cursor:pointer; }
.marker text { font-size:16px; fill:#173d51; font-weight:560; }
.leader { fill:none; stroke:#90aabb; stroke-width:.9; }
.marker.active .leader,.marker:hover .leader { stroke:#943e4e; stroke-width:1.6; }
.marker.active text,.marker:hover text { fill:#913448; font-weight:700; }
.marker circle { transition:cx .43s, cy .43s, fill .3s; }
.ticks text,.marker text { paint-order:stroke; stroke:#fff; stroke-width:3.5px; }
.ratios { display:grid; grid-template-columns:1.3fr repeat(3,1fr); border-block:1px solid var(--hairline); align-items:center; padding:14px 0; gap:10px; }
.ratios div { display:grid; gap:4px; text-align:center; }
.ratios div:first-child { text-align:left; }
.ratios span { font-size:12px; color:var(--faded); }
.ratios b { font-size:18px; font-weight:640; }
.ternary figcaption { margin-top:14px; }
@container(max-width:490px) {
  .axis-label,.marker text { font-size:19px; }
  .ticks text,.base-label { font-size:17px; }
  .ratios b { font-size:14px; }
  .ratios div:first-child b { font-size:13px; }
  .ratios { gap:4px; }
  .ternary .controls button { font-size:11px; padding:6px 8px; }
  .controls > span { font-size:12px; }
}
</style>
