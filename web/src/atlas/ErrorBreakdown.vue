<script setup lang="ts">
import { computed, ref } from 'vue'
import type { MethodAccuracy } from '../types/api'
import { fmt, pct, signed } from './data'

const props = defineProps<{ years: MethodAccuracy[]; selected: number; classes: string[] }>()
const emit = defineEmits<{ inspect:[year:number,from:number,to:number] }>()
const hover = ref('')
const name = (code:number) => props.classes[code-1] ?? '未分类'
const sum = (values:number[]) => values.reduce((a,b) => a+b,0)
const compare = computed(() => props.years.map(score =>
  (score.confusion ?? []).flatMap((line,i) => {
    const from = score.truth_codes?.[i] ?? i+1
    const n = sum(line)
    return line.map((v,j) => {
      const code = score.confusion_columns?.[j] ?? j+1
      const to = code==='unclassified' ? 0 : code
      return { key:from+'-'+to, from, to, v, n, rate:n ? v/n : null, year:score.year,
        color:from===to ? '#d4e3da' : from>to ? '#ad4428' : '#1e557e' }
    })
  })
))
type Flow = typeof compare.value[number][number]
const errors = computed(() => props.years.find(s => s.year===props.selected)?.errors ?? 0)
const directions = computed(() => {
  const keys = new Set(compare.value.flat().filter(v => v.from!==v.to && v.v).map(v => v.key))
  return Array.from(keys).map(key => {
    const pair = compare.value.map(month => month.find(v => v.key===key)!)
    const [a,b] = pair
    const delta = b.rate==null || a.rate==null ? null : (b.rate-a.rate)*100
    return { key, pair, delta, from:a.from, to:a.to, color:a.color }
  }).sort((a,b) => (b.pair[1].rate ?? 0)-(a.pair[1].rate ?? 0))
})

// The same reference classes are drawn in both panels. Marginal sums use only those rows.
function layout(cells:Flow[]) {
  const used = cells.filter(c => c.v && directions.value.some(d => d.from===c.from))
  const total = sum(used.map(c => c.v))
  const sources = [...new Set(used.map(c => c.from))]
  const targets = [...new Set(used.map(c => c.to))].sort((a,b) => a-b)
  const gap = 22
  const scale = (191 - gap*(Math.max(sources.length,targets.length)-1))/(total || 1)
  function positions(codes:number[], side:'from'|'to') {
    let y = 31 + (191-total*scale-gap*(codes.length-1))/2
    return codes.map(code => {
      const n = sum(used.filter(v => v[side]===code).map(v => v.v))
      const h = n*scale, start = y
      y += h+gap
      return {code,n,y:start,h,next:start}
    })
  }
  const left = positions(sources,'from'), right = positions(targets,'to')
  const ribbons = used.map(c => {
    const source = left.find(p => p.code===c.from)!, target = right.find(p => p.code===c.to)!
    const h = c.v*scale, y = source.next, z = target.next
    source.next+=h
    target.next+=h
    const path = 'M 59 '+y+' C 163 '+y+' 197 '+z+' 301 '+z+
      ' v '+h+' C 197 '+(z+h)+' 163 '+(y+h)+' 59 '+(y+h)+' Z'
    return { ...c, h, path, middle:(y+z+h)/2 }
  }).sort((a,b) => Number(a.from!==a.to)-Number(b.from!==b.to) || b.v-a.v)
  return { total, left, right, ribbons }
}
const panels = computed(() => compare.value.map((cells,i) => ({
  ...layout(cells), year:props.years[i].year, rows:directions.value.map(d => d.pair[i]),
})))
function describe(c:Flow) {
  return name(c.from)+' → '+name(c.to)+'，'+fmt(c.v,0)+' / '+fmt(c.n,0)+'，'+pct(c.rate)
}
</script>

<template>
  <div class="atlas-grid errors">
    <div class="direction">
      <span class="part">05 B / Error analysis</span>
      <h3>{{ errors ? '错分集中在哪个方向？' : '所选参考样本未出现错分' }}</h3>
      <template v-if="directions.length">
        <p class="prose">{{ selected }} 年所选范围内共有 {{ fmt(errors,0) }} 个像元被错分。两期样本量不同，比较时用各类的错分数除以该类全部参考像元数。</p>
        <div class="changes">
          <div class="change-head">{{ years[1].year }} 年相对 {{ years[0].year }} 年的行占比变化</div>
          <div v-for="d in directions" :key="d.key" class="change-row" :style="{ '--tone':d.color }"
            @pointerenter="hover=d.key" @pointerleave="hover=''">
            <span><i></i>{{ name(d.from) }} → {{ name(d.to) }}</span>
            <b>{{ d.delta==null ? '—' : signed(d.delta) }} <small>个百分点</small></b>
          </div>
        </div>
      </template>
      <p v-else class="prose">这只描述现有参考样本的结果。将耕地和林草纳入复核，可以查看两类之间的误判。</p>
    </div>
    <figure v-if="directions.length" class="error-rows">
      <section v-for="p in panels" :key="p.year" class="flow-panel" :class="{active:p.year===selected}">
        <header><b>{{ p.year }}</b><span>图中 {{ fmt(p.total,0) }} 个参考像元</span></header>
        <svg viewBox="0 0 360 237" role="img" :aria-label="p.year+' 年参考类别到预测类别的像元分配'">
          <text x="3" y="15" class="axis">参考</text>
          <text x="357" y="15" text-anchor="end" class="axis">预测</text>
          <g v-for="c in p.ribbons" :key="c.key" :class="{ dim: hover && hover!==c.key, correct:c.from===c.to }">
            <path :fill="c.color" :d="c.path"
              @pointerenter="hover=c.key" @pointerleave="hover=''" @click="emit('inspect',c.year,c.from,c.to)">
              <title>{{ describe(c) }}</title>
            </path>
            <text v-if="c.from===c.to && c.h>=27" x="180" :y="c.middle+4" text-anchor="middle" class="right-count">正确 {{ fmt(c.v,0) }}</text>
          </g>
          <g v-for="(nodes,side) in [p.left,p.right]" :key="side" :text-anchor="side ? 'start' : 'end'">
            <g v-for="n in nodes" :key="n.code">
              <rect :x="side ? 301 : 55" :y="n.y" width="4" :height="n.h" fill="#527767"/>
              <text :x="side ? 313 : 47" :y="n.y+n.h/2-2">{{ name(n.code) }}</text>
              <text :x="side ? 313 : 47" :y="n.y+n.h/2+15" class="count">{{ fmt(n.n,0) }}</text>
            </g>
          </g>
        </svg>
        <button v-for="c in p.rows" :key="c.key" :style="{ '--tone':c.color }"
          :aria-label="c.year+' 年'+name(c.from)+'错分为'+name(c.to)+'，查看矩阵'"
          :class="{ lit:hover===c.key }"
          @pointerenter="hover=c.key" @pointerleave="hover=''" @focus="hover=c.key" @blur="hover=''"
          @click="emit('inspect',c.year,c.from,c.to)">
          <span><i></i>{{ name(c.from) }} → {{ name(c.to) }}</span>
          <small>{{ fmt(c.v,0) }} / {{ fmt(c.n,0) }}</small>
          <strong>{{ pct(c.rate) }}</strong>
        </button>
      </section>
      <figcaption class="note">仅绘制任一期出现错分的参考类别。各年带宽按图内像元数分配，浅绿色为正确分类。选择下方的错分数值，可在上方混淆矩阵定位。</figcaption>
    </figure>
  </div>
</template>

<style scoped>
.errors { margin-top:clamp(48px,5vw,94px); border-top:1px solid var(--hairline); padding-top:42px; }
.direction { grid-column:1/5; }
.direction .prose { margin-top:17px; font-size:15px; }
.changes { margin-top:28px; max-width:360px; }
.change-head { color:var(--faded); font-size:13px; margin-bottom:12px; }
.change-row,.flow-panel header { display:flex; align-items:baseline; justify-content:space-between; gap:6px; border-top:1px solid var(--hairline); padding:13px 0; }
.change-row span,.flow-panel button span { font-size:14px; text-align:left; }
.change-row b { font-size:clamp(20px,1.65vw,28px); color:var(--tone); font-weight:600; }
.change-row small { font-size:12px; font-weight:480; color:var(--faded); }
.errors i { display:inline-block; width:9px; height:9px; margin:0 7px 1px 0; background:var(--tone); }
.error-rows { grid-column:5/-1; display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:16px clamp(18px,2vw,36px); margin-left:4%; }
.error-rows figcaption { grid-column:1/-1; }
.flow-panel header { border-top:2px solid var(--hairline); padding:10px 0 6px; }
.flow-panel.active header { border-color:var(--pine); }
.flow-panel header b { font-size:24px; font-weight:540; }
.flow-panel header span { color:var(--faded); font-size:13px; }
.flow-panel svg { display:block; width:100%; margin-bottom:6px; overflow:visible; }
.flow-panel text { font-size:15px; fill:#18362c; pointer-events:none; font-weight:570; }
.flow-panel text.count,.flow-panel text.axis { font-size:13px; fill:#51665a; font-weight:450; }
.flow-panel text.right-count { font-size:13px; fill:#305944; }
.flow-panel path { cursor:pointer; opacity:.86; }
.flow-panel g { transition:opacity .22s; }
.flow-panel .dim { opacity:.29; }
.flow-panel button { display:grid; grid-template-columns:1fr auto 64px; gap:10px; align-items:baseline; font-size:14px; width:100%; padding:11px 2px; text-align:right; background:transparent; border:none; border-bottom:1px solid var(--hairline); }
.flow-panel button.lit { background:#eef4ed; }
.flow-panel button small { font:12px var(--mono); color:var(--faded); white-space:nowrap; }
.flow-panel button strong { font-size:16px; color:var(--tone); font-weight:640; }
@media(max-width:1080px) {
  .error-rows { margin-left:0; }
  .change-row span,.flow-panel button span { font-size:13px; }
  .flow-panel button { gap:5px; grid-template-columns:1fr auto 55px; }
  .flow-panel button strong { font-size:14px; }
  .flow-panel button small { font-size:11px; }
}
@media(max-width:920px) {
  .direction,.error-rows { grid-column:1/-1; }
  .errors { margin-top:28px; padding-top:30px; }
  .direction .prose { font-size:14px; }
  .changes { margin-top:18px; max-width:none; }
  .change-row { padding:9px 0; }
}
@media(max-width:625px) {
  .error-rows { grid-template-columns:minmax(0,1fr); gap:24px; }
  .flow-panel header b { font-size:21px; }
  .flow-panel svg { max-height:285px; }
}
</style>
