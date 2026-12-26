<script setup lang="ts">
import { computed } from 'vue'
import type { ExpansionMetric } from '../types/api'
import { fmt, type Town } from './data'

const props = defineProps<{ rows: Town[]; metric: ExpansionMetric; label: string; unit: string; selected:string }>()
const emit = defineEmits<{ choose:[id:string] }>()
const rings = [
  { key:'added_km2',label:'新增' },
  { key:'persistent_km2',label:'持续' },
  { key:'lost_km2',label:'转出' },
  { key:'net_km2',label:'净增' },
  { key:'annual_intensity_pct',label:'年均强度' },
] as const
const palette = ['#e87a3d','#cf5849','#b04461','#924977','#714f85','#565689','#466996','#468298','#95b9c0']
const step = Math.PI / 180
const radius = (i:number)=>85+i*28
function polar(angle:number, r:number) {
  return [Math.sin(angle*step)*r,-Math.cos(angle*step)*r].join(' ')
}
function arc(a:number,b:number,r:number) {
  return 'M'+polar(a,r)+'A'+r+' '+r+' 0 '+Number(b-a>180)+' 1 '+polar(b,r)
}
function bubble(rank:number) {
  const score=(rank-1)/Math.max(1,props.rows.length-1)
  return { radius: Math.sqrt(144-126*score), color:palette[Math.round(score*(palette.length-1))] }
}
const ringIndex = computed(()=>rings.findIndex(item=>item.key===props.metric))
const sectors = computed(()=>{
  const width=334/props.rows.length
  return props.rows.map((town,index)=>{
    const angle=13+(index+.5)*width
    const spread=Math.min(width*.48,23)
    const cells=rings.map(({key,label},j)=>{
      const rank=1+props.rows.filter(t=>t[key]>town[key]).length
      return {key,label,j,rank,...bubble(rank),value:fmt(town[key],j===4?3:2)}
    })
    const dx=Math.sin(angle*step),dy=-Math.cos(angle*step)
    return {town,cells,angle,tx:dx*244,ty:dy*239,side:Math.abs(dx)>.81,
      arc:arc(angle-spread,angle+spread,214),
      zone:arc(angle-spread,angle+spread,214)+'L'+polar(angle+spread,70)+'A70 70 0 0 0 '+polar(angle-spread,70)+'Z',
    }
  })
})
const focus = computed(()=>sectors.value.find(s=>s.town.unit_id===props.selected)!)
const symbols = computed(()=>[...new Set([1,Math.ceil(props.rows.length/2),props.rows.length])].map(rank=>({rank,...bubble(rank)})))
</script>

<template>
  <figure class="radial" aria-label="街镇五项指标的环形名次矩阵">
    <div class="matrix-body">
      <svg viewBox="-291 -259 582 519" role="group" :aria-label="'从正上方顺时针按'+label+'排序，选择街镇查看名次'">
        <g fill="none">
          <path v-for="j in [0,1,2,3,4,5]" :key="j" :d="arc(9,351,radius(j)-14)" stroke="#c2d2df" stroke-width="1.1"/>
          <path :d="arc(9,351,radius(ringIndex))" stroke="#c9e2d2" stroke-width="23" opacity=".44"/>
          <path :d="arc(9,351,radius(ringIndex))" stroke="#75a995" stroke-dasharray="3 5"/>
        </g>
        <text v-for="(item,j) in rings" :key="item.key" class="ring-tag" x="0" :y="-radius(j)+5" text-anchor="middle" :class="{on:metric===item.key}">{{ 'ABCDE'[j] }}</text>
        <g v-for="s in sectors" :key="s.town.unit_id" role="button" tabindex="0" class="sector" :class="{current:s===focus}" :aria-pressed="s===focus"
          :aria-label="s.town.name+'，'+label+'第'+s.cells[ringIndex].rank+'名，'+s.cells[ringIndex].value+unit"
          @click="emit('choose',s.town.unit_id)" @keydown.enter.prevent="emit('choose',s.town.unit_id)" @keydown.space.prevent="emit('choose',s.town.unit_id)">
          <path :d="s.zone" class="sector-field"/>
          <path :d="s.arc" class="selection" fill="none" stroke-width="4.2" stroke-linecap="round"/>
          <g :style="{transform:'rotate('+s.angle+'deg)'}" class="bubbles">
            <circle v-for="v in s.cells" :key="v.key" :cy="-radius(v.j)" cx="0" :r="v.radius" :fill="v.color" stroke="#223f58" stroke-width="1.1">
              <title>{{ s.town.name }} · {{ v.label }} {{ v.value }} {{ v.j===4?'%/年':'km²' }}，第 {{ v.rank }} 名</title>
            </circle>
          </g>
          <text :x="s.tx" :y="s.ty+6" class="town-name" text-anchor="middle">{{ s.side ? s.town.name.replace(/街道$/, '') : s.town.name }}</text>
        </g>
        <g text-anchor="middle" class="hub" aria-hidden="true">
          <text y="-29" class="hub-name">{{ focus.town.name }}</text>
          <text y="5" class="hub-num">{{ focus.cells[ringIndex].value }}</text>
          <text y="30" class="hub-unit">{{ rings[ringIndex].label }} / {{ unit }}</text>
        </g>
      </svg>
      <div class="ring-data" aria-live="polite">
        <h4>{{ focus.town.name }}</h4>
        <p class="rank-caption">所选 {{ rows.length }} 个街镇中的名次</p>
        <table aria-label="当前街镇五项指标与名次">
          <thead><tr><th>内 → 外</th><th>数值</th><th>名次</th></tr></thead>
          <tbody>
            <tr v-for="v in focus.cells" :key="v.key" :class="{on:v.key===metric}">
              <th><span>{{ 'ABCDE'[v.j] }}</span>{{ v.label }}</th>
              <td>{{ v.value }}</td>
              <td><i :style="{ background:v.color }"></i>{{ v.rank }}</td>
            </tr>
          </tbody>
        </table>
        <p class="rank-caption">面积为 km²，年均强度为 %/年。</p>
        <div class="rank-key" aria-label="名次图例">
          <span v-for="v in symbols" :key="v.rank">
            <i :style="{ background:v.color, width:(v.radius*1.4)+'px',height:(v.radius*1.4)+'px' }"></i>{{ v.rank }} 名
          </span>
        </div>
      </div>
    </div>
    <figcaption class="note">从正上方顺时针按{{ label }}降序排列。每圈独立排名，圆越大、颜色越暖，表示同一指标的数值越高。选择街镇可查五项指标。</figcaption>
  </figure>
</template>

<style scoped>
.radial { container-type:inline-size; color:#173c50; }
.matrix-body { display:grid; grid-template-columns:minmax(0,1fr) minmax(206px,31%); align-items:center; gap:14px; padding:14px 0; }
.radial svg { width:100%; display:block; overflow:visible; font-family:var(--sans); }
.sector { cursor:pointer; }
.sector-field { fill:transparent; transition:fill .2s; }
.sector.current .sector-field, .sector:hover .sector-field,.sector:focus-visible .sector-field { fill:#f2b970; fill-opacity:.19; }
.selection { stroke:transparent; }
.current .selection { stroke:#984259; }
.ring-tag { font:16px var(--mono); fill:#677f8a; }
.ring-tag.on { font-weight:650; fill:#0a634a; }
.town-name { font-size:17px; font-weight:560; fill:#173c50; paint-order:stroke; stroke:#fff; stroke-width:3px; }
.current .town-name,.sector:hover .town-name { fill:#8e364f; font-weight:720; }
.hub-name { font-size:17px; fill:#173c50; font-weight:600; }
.hub-num { font-size:31px; font-weight:625; fill:#105743; }
.hub-unit { font-size:14px; fill:#4e6b69; }
.bubbles { transition:transform .6s cubic-bezier(.2,.7,.24,1); }
.bubbles circle { transition:r .4s,fill .35s; animation:enter-point .48s cubic-bezier(.2,.9,.3,1); }
@keyframes enter-point { from { r:1; opacity:0; } }
.ring-data h4 { font-size:19px; font-weight:630; }
.ring-data .rank-caption { font-size:12px; color:var(--faded); line-height:1.7; margin:5px 0 12px; }
table { width:100%; border-collapse:collapse; font-size:13px; }
th,td { text-align:right; padding:8px 3px; font-weight:500; white-space:nowrap; border-bottom:1px solid #dfe7e4; }
th:first-child { text-align:left; }
th span { font:12px var(--mono); color:#587175; margin-right:8px; }
thead th { color:var(--faded); font-size:12px; border-top:1px solid var(--hairline); }
tr.on { background:#e7f2eb; color:var(--forest); }
tr.on > * { font-weight:700; }
td i { display:inline-block; border-radius:50%; width:7px; height:7px; margin-right:6px; vertical-align:1px; }
.rank-key,.rank-key span { display:flex; align-items:center; gap:5px; font-size:12px; }
.rank-key { gap:14px; flex-wrap:wrap; }
.rank-key i { border-radius:50%; border:1px solid #28455a; }
.radial figcaption { margin-top:10px; }
@container (max-width:645px) {
  .matrix-body { grid-template-columns:minmax(0,1fr); gap:16px; }
  .radial svg { max-width:455px; margin:auto; }
  .ring-data { display:grid; grid-template-columns:1fr auto; gap:10px 4px; align-items:center; }
  .ring-data h4 { font-size:16px; }
  .ring-data .rank-caption { margin:0; text-align:right; }
  .ring-data .rank-caption:last-of-type { grid-column:1/-1; text-align:left; }
  .ring-data table { grid-column:1/-1; }
  .rank-key { grid-column:1/-1; justify-content:start; gap:21px; }
  th,td { padding:7px 5px; }
}
@container (max-width:420px) {
  .town-name { font-size:20px; }
  .ring-tag,.hub-name { font-size:19px; }
  .hub-unit { font-size:16px; }
}
</style>
