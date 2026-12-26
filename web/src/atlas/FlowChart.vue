<script setup lang="ts">
import { computed, ref } from 'vue'
import { ArrowRight } from '@lucide/vue'
import { fmt, pct, type Town } from './data'

const props = defineProps<{ d: Town }>()
const all = ref(false)
const focus = ref(1)
const d = computed(() => props.d)
const colors = ['#235b99', '#167353', '#b34b26', '#b7c5b6']
const bands = computed(() => {
  const { persistent_km2: kept, added_km2: gain, lost_km2: loss, comparable_area_km2: total } = d.value
  const rest = total - kept - gain - loss
  const unit = 254 / (all.value ? total : kept + gain + loss)
  // 两端同一条流带采用相同的面积尺度。中间 28 个绘图单位是分类间隙。
  const band = (index: number, label: string, amount: number, from: number, to: number, copy: string) => {
    const height = amount * unit
    const y1 = 12 + from
    const y2 = 12 + to
    return { index, label, amount, copy, height, y1, y2, color: colors[index],
      path: 'M20 ' + y1 + ' C242 ' + y1 + ' 298 ' + y2 + ' 520 ' + y2 + ' v' + height +
        ' C298 ' + (y2 + height) + ' 242 ' + (y1 + height) + ' 20 ' + (y1 + height) + 'Z' }
  }
  const rows = [
    band(0, '持续建设', kept, 0, 0, '两期都识别为建设用地的部分。'),
    band(1, '新增建设', gain, (kept + loss) * unit + 28, kept * unit, '由非建设用地转为建设用地。'),
    band(2, '减少建设', loss, kept * unit, (kept + gain) * unit + 28, '由建设用地转为非建设用地。'),
  ]
  if (all.value) rows.push(band(3, '持续非建设', rest, (kept + gain + loss) * unit + 28,
    (kept + gain + loss) * unit + 28, '两期均为非建设用地的部分。'))
  return rows
})
const chosen = computed(() => bands.value[focus.value])
function changeView(value: boolean) {
  all.value = value
  if (!value && focus.value === 3) focus.value = 1
}
</script>

<template>
  <figure class="flow-chart" aria-label="两期建设用地流向">
  <div class="bars-title">
    <h3>流向与面积</h3>
    <div class="switch-set" role="group" aria-label="流向范围">
      <button :aria-pressed="!all" @click="changeView(false)">涉及建设</button>
      <button :aria-pressed="all" @click="changeView(true)">全部用地</button>
    </div>
  </div>
  <div class="flow-years">
    <div>1992 <small>建设 {{ fmt(d.built_1992_km2) }} km²</small></div>
    <ArrowRight :size="22"/>
    <div>2021 <small>建设 {{ fmt(d.built_2021_km2) }} km²</small></div>
  </div>
  <svg viewBox="0 0 540 306" role="img" aria-label="流带宽度代表面积，点击图例查看详情">
    <defs>
      <linearGradient v-for="b in bands" :id="'band-'+b.index" :key="b.index">
        <stop :stop-color="b.color" stop-opacity=".62"/><stop offset="1" :stop-color="b.color"/>
      </linearGradient>
    </defs>
    <g v-for="b in bands" :key="b.index" :opacity="focus === b.index ? 1 : .51" class="flow-ribbon"
      @pointerenter="focus = b.index" @click="focus = b.index">
      <title>{{ b.label }} {{ fmt(b.amount) }} km²</title>
      <path :d="b.path" :fill="'url(#band-' + b.index + ')'"/>
      <rect x="6" width="14" :y="b.y1" :height="b.height" :fill="b.color" />
      <rect x="520" width="14" :y="b.y2" :height="b.height" :fill="b.color" />
    </g>
  </svg>
  <div class="flow-key" role="group" aria-label="选择用地流向">
    <button v-for="b in bands" :key="b.index" :aria-pressed="focus===b.index"
      :style="{ '--key': b.color }" @click="focus=b.index">
      <span class="key">{{ b.label }}</span><b>{{ fmt(b.amount) }}</b>
    </button>
  </div>
  <figcaption class="note" aria-live="polite">
    <strong>{{ chosen.label }} {{ fmt(chosen.amount) }} km²</strong>，占共同有效面积的 {{ pct(chosen.amount / d.comparable_area_km2) }}。{{ chosen.copy }}
  </figcaption>
</figure>
</template>
<style scoped>
.flow-chart { min-height:360px; }
.flow-chart h3 { font-size:16px; }
.flow-chart .switch-set button { font-size:12px; padding:6px 10px; min-height:29px; }
.flow-chart .switch-set { border:1px solid #d9e1d7; }
.flow-years { display:flex; justify-content:space-between; align-items:center; margin-top:14px; font-weight:650; font-size:21px; }
.flow-years div:last-child { text-align:right; }
.flow-years small { font-size:13px; font-weight:450; color:var(--faded); margin-left:5px; }
.flow-chart > svg { width:100%; display:block; margin:10px 0 15px; max-height:230px; }
.flow-ribbon { transition:opacity .24s; cursor:pointer; }
.flow-key { display:flex; justify-content:space-between; gap:8px; }
.flow-key button { display:flex; align-items:center; gap:9px; background:none; border:0; border-bottom:2px solid transparent; padding:8px 0; }
.flow-key button[aria-pressed=true] { border-color:var(--key); }
.flow-key b { font-size:16px; font-weight:620; }
.flow-chart figcaption { border-top:1px solid var(--hairline); padding-top:16px; min-height:60px; }
.flow-chart strong { font-weight:650; color:var(--ink-atlas); }
@media(max-width:1200px) {
  .flow-key button { flex-direction:column; align-items:start; gap:4px; }
  .flow-years small { display:block; margin:3px 0 0; font-size:12px; }
}
@media(max-width:720px) {
  .flow-years { margin-top:15px; font-size:17px; }
  .flow-key .key { font-size:11px; gap:4px; }
  .flow-key b { font-size:15px; }
  .flow-chart .bars-title { gap:8px; }
}
</style>
