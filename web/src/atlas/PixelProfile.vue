<script setup lang="ts">
import { computed, ref } from 'vue'
import { Download } from '@lucide/vue'
import { exportCsv, fmt, signed, type Probe, type Survey } from './data'

const props = defineProps<{ probe: Probe; scenes: Survey[] }>()
const hover = ref(3)
const labels = ['蓝', '绿', '红', '近红外', '短波 1', '短波 2']
const rows = computed(() => props.probe.pair)
const x = (j: number) => 42 + j * 61
const low = computed(() => Math.min(0, ...rows.value.flatMap(r => r?.bands ?? []).map(v => Math.floor(v*10)/10)))
const high = computed(() => Math.max(.4, ...rows.value.flatMap(r => r?.bands ?? []).map(v => Math.ceil(v*10)/10)))
const ticks = computed(() => Array.from({ length: 5 }, (_, i) => low.value + i * (high.value - low.value) / 4))
const y = (v: number) => 153 - (v - low.value) / (high.value - low.value) * 137
const delta = computed(() => {
  const [a,b] = rows.value
  return a?.ndvi != null && b?.ndvi != null ? b.ndvi - a.ndvi : null
})
function download() {
  exportCsv('两期反射率_列' + props.probe.column + '_行' + props.probe.row, [
    ['产品号','列_从0开始','行_从0开始',...labels,'NDVI'],
    ...props.scenes.map((s,i) => [s.product_id,props.probe.column,props.probe.row,
      ...(rows.value[i]?.bands ?? Array(6).fill(null)),rows.value[i]?.ndvi ?? null]),
  ])
}
</script>

<template>
  <figure class="spectrum" aria-label="同一像元的六波段地表反射率">
    <div class="spectrum-head"><span>地表反射率</span>
      <button @click="download" aria-label="导出取样 CSV" title="导出取样 CSV"><Download :size="15"/></button>
    </div>
    <svg v-if="rows.some(Boolean)" viewBox="0 0 380 186" role="img" aria-label="实心圆为 1992 年，空心方块为 2021 年。选择波段查看读数">
      <g v-for="n in ticks" :key="n">
        <line x1="37" x2="358" :y1="y(n)" :y2="y(n)" stroke="#41615a" stroke-width=".7"/>
        <text x="30" :y="y(n) + 4.5" text-anchor="end">{{ fmt(n,2) }}</text>
      </g>
      <path d="M37 12V153H358" stroke="#a6bcb1" fill="none"/>
      <path :d="'M'+x(hover)+' 10V153'" stroke="#edf6ea" stroke-dasharray="3 4" stroke-opacity=".85"/>
      <template v-for="(row,i) in rows" :key="i">
        <g v-if="row" :stroke="i === 0 ? '#84c8ff' : '#ffd083'" stroke-width="2.2">
          <polyline :points="row.bands.map((v,j) => x(j)+','+y(v)).join(' ')" fill="none" stroke-linejoin="round"/>
          <g v-for="(v,j) in row.bands" :key="j" :transform="'translate('+x(j)+' '+y(v)+')'">
            <circle v-if="!i" :r="hover===j ? 5 : 3.5" fill="#84c8ff"/>
            <rect v-else x="-4.3" y="-4.3" width="8.6" height="8.6" fill="#0a2a25"/>
          </g>
        </g>
      </template>
      <g v-for="(name,j) in labels" :key="name">
        <text :x="x(j)" y="177" text-anchor="middle" :class="{ bright:hover===j }">{{ name }}</text>
        <rect :x="x(j)-28" width="56" height="185" fill="transparent" style="cursor:pointer" @pointerenter="hover=j" @click="hover=j"/>
      </g>
    </svg>
    <p v-else class="empty">两期数据均已掩膜，请换一个位置。</p>
    <div class="spectrum-read" aria-live="polite">
      <div class="spec-title"><span>观测年</span>
        <select v-model="hover" aria-label="选取波段"><option v-for="(name,j) in labels" :key="name" :value="j">{{ name }}</option></select>
        <span>NDVI</span>
      </div>
      <div v-for="(s,i) in scenes" :key="s.year"><span><i :class="{ late: i===1 }"></i>{{ s.year }}</span>
        <template v-if="rows[i]"><b>{{ fmt(rows[i]?.bands[hover],4) }}</b><b>{{ fmt(rows[i]?.ndvi,3) }}</b></template>
        <span v-else class="unavailable">质量掩膜 · 缺测</span>
      </div>
    </div>
    <figcaption>该像元的植被指数变化 <b>{{ delta === null ? '不可比' : signed(delta,3) }}</b>。光谱会受地物、时相与传感器影响，单个像元无法代表街镇。</figcaption>
  </figure>
</template>

<style scoped>
.spectrum { margin-top:20px!important; }
.spectrum-head { display:flex; justify-content:space-between; align-items:center; color:#d1e1d7; font-size:13px; }
.spectrum-head button { display:flex; align-items:center; border:none; background:transparent; padding:6px; color:var(--lime); }
.spectrum svg { margin-block:5px 13px; width:100%; height:auto; max-height:237px; }
.spectrum text { fill:#b8cbc1; font:12px var(--sans); }
.spectrum text.bright { fill:white; font-weight:650; }
.spectrum-read > div { display:grid; grid-template-columns:1fr 1fr 1fr; align-items:center; border-top:1px solid #ffffff2b; padding-block:8px; font:15px var(--mono); }
.spectrum-read > div > :not(:first-child) { justify-self:end; font-weight:500; }
.spectrum-read .spec-title { font:12px var(--sans); color:#c2d7cc; }
.spectrum-read select { font-size:12px; padding:2px 3px; appearance:auto; color:#e3f2e9; background:#153c34; border:1px solid #6d8b7d; border-radius:3px; }
.spectrum-read i { display:inline-block; width:9px; height:9px; background:#84c8ff; border-radius:50%; margin-right:9px; }
.spectrum-read i.late { background:none; border:2px solid #ffd083; border-radius:0; }
.spectrum .unavailable { grid-column:2/-1; font:13px var(--sans); color:#d4d6cf; }
.spectrum .empty { padding:25px 0; color:#d1d9da; font-size:14px; }
.spectrum figcaption { font-size:13px; line-height:1.8; color:var(--faded); margin-top:12px; }
.spectrum figcaption b { color:var(--lime); font-weight:540; }
</style>
