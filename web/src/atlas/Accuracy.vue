<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { Check, Download, RotateCcw } from '@lucide/vue'
import { useAnalysis } from '../services/useAnalysis'
import { useReleaseStore } from '../stores/release'
import type { AccuracyReview } from '../types/api'
import { fmt, pct, exportCsv } from './data'
import ErrorBreakdown from './ErrorBreakdown.vue'
import PublicMatrix from '../components/PublicMatrix.vue'
import StoryLink from './StoryLink.vue'

import { useLandStore } from '../stores/land'
import { landModelNames } from '../services/modelInputs'
import LandSelector from '../components/LandSelector.vue'
const land = useLandStore()
const props = withDefaults(defineProps<{ hasMultiyear?: boolean }>(), { hasMultiyear: false })
const release = useReleaseStore()
const { result, execute, loading, error } = useAnalysis<AccuracyReview>('accuracy', () => release.manifest!.run_id!)
const classes = ['建设用地','耕地','林草','水体']
const codes = [1,2,3,4]
const year = defineModel<number>('year',{ required:true })
const active = ref([...codes])
const normalized = ref(false)
const selectedCell = ref<number[]>([])
const payload = computed(() => ({ classes: active.value.length === codes.length ? null : active.value }))
watch(payload, v => { void execute(v) }, { immediate:true })
const emit = defineEmits<{ settled: [] }>()
watch(loading, busy => { if (!busy) emit('settled') }, { once:true })
watch([active,year,() => land.model], () => { selectedCell.value = [] })
const score = computed(() => result.value?.methods[land.model]?.find(s => s.year === year.value))
const matrix = computed(() => score.value?.confusion?.map((counts,i) => {
  const code = score.value!.truth_codes![i]
  const total = counts.reduce((sum,a) => sum+a,0)
  return { code, counts, total, cells:counts.map((n, j) => ({ n, row: code, col: j+1, ratio:n/total, correct:code === j+1 })) }
}) ?? [])
const cells = computed(() => matrix.value.flatMap(row => row.cells))
const highlight = computed(() => cells.value.find(item =>
  item.row === selectedCell.value[0] && item.col === selectedCell.value[1]) ??
  [...cells.value].filter(item => !item.correct && item.n).sort((a,b) => b.n-a.n)[0] ?? cells.value.find(item => item.correct))
const percentage = computed(() => score.value?.oa)
function color(correct: boolean, ratio: number) {
  if (!ratio) return { backgroundColor:'#f3f5f1',color:'#7b867e' }
  const strength = .13 + .87*Math.sqrt(ratio)
  return { backgroundColor: correct ? 'rgba(17,100,75,' + strength + ')' : 'rgba(184,69,28,' + strength + ')',
    color:strength>.68 ? '#fff' : '#172923' }
}
function toggle(code:number) {
  active.value = active.value.includes(code) ? active.value.filter(v => v !== code) : [...active.value,code].sort()
}
async function inspect(y:number,from:number,to:number) {
  year.value=y
  await nextTick()
  selectedCell.value=[from,to]
  document.querySelector('.matrix')?.scrollIntoView({ behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth', block:'center' })
}
function save() {
  exportCsv(land.model + '_混淆矩阵_' + year.value, [
    ['参考类别 / 预测类别', ...classes,'参考像元数'],
    ...matrix.value.map(row => [classes[row.code-1], ...row.counts, row.total]),
  ])
}
</script>

<template>
  <section id="accuracy" class="atlas-section is-white audit">
    <div class="atlas-container">
      <div class="atlas-grid section-intro" data-reveal>
        <div><span class="part">05 A / Accuracy review</span><h2>哪些地类容易混淆？</h2></div>
        <p class="prose">复核 {{ landModelNames[land.model] }} 的 30 米留出样本。筛选只改变人工标注的行，保留所有预测列。单期分类精度不能直接代替变化图精度。</p>
      </div>
      <div class="atlas-grid">
        <div class="measure">
          <LandSelector label="复核算法" />
          <div class="switch-set" role="group" aria-label="复核年份">
            <button v-for="y in [1992,2021]" :key="y" :aria-pressed="year === y" @click="year=y">{{ y }} 年</button>
          </div>
          <div class="measure-kpi" aria-live="polite">
            <p class="note">所选参考类别的总体精度</p>
            <div class="number" data-test="audit-oa">{{ loading || error ? '—' : pct(percentage) }}</div>
            <div v-if="score && !loading && !error" class="measure-counts">
              <span><b>{{ fmt(score.n,0) }}</b>参考像元</span>
              <span><b>{{ fmt(score.errors,0) }}</b>错分像元</span>
              <span><b>{{ fmt(score.kappa,3) }}</b>Kappa</span>
            </div>
            <p v-if="error" class="atlas-error" role="alert">{{ error }} <button class="flat-link" @click="execute(payload)">重新复核</button></p>
            <span v-else class="response" :class="{pending: loading}">{{ loading ? '正在读取矩阵…' : '已按 ' + active.length + ' 类参考样本复算' }}</span>
          </div>
          <div class="bars-title">
            <b>参考类别</b>
            <button class="flat-link" @click="active=[...codes]"><RotateCcw :size="14"/>全选</button>
          </div>
          <div class="audit-filters" role="group" aria-label="选择参考类别">
            <button v-for="code in codes" :key="code" :aria-pressed="active.includes(code)"
              :disabled="active.length === 1 && active.includes(code)" @click="toggle(code)">
              <Check v-if="active.includes(code)" :size="14"/>{{ classes[code-1] }}
            </button>
          </div>
          <p class="note">只筛选参考行，所有预测列均保留。单类复核时，总体精度等于该类的召回率。</p>
        </div>
        <div class="matrix" :aria-busy="loading">
          <div class="bars-title">
            <h3>混淆矩阵</h3>
            <div class="row-tools">
              <div class="switch-set" role="group" aria-label="矩阵数值">
                <button :aria-pressed="!normalized" @click="normalized=false">像元数</button>
                <button :aria-pressed="normalized" @click="normalized=true">行占比</button>
              </div>
              <button class="flat-link" title="下载矩阵 CSV" aria-label="下载矩阵 CSV" :disabled="!score || !!error || loading" @click="save"><Download :size="17"/></button>
            </div>
          </div>
          <div class="matrix-cap"><span class="key">分类正确</span><span class="key" style="--key:#bc552c">错分类别</span><span>色深表示行占比</span><span>预测类别 →</span></div>
          <template v-if="!loading && !error && score">
            <table class="matrix-table" aria-label="参考类别为行，预测类别为列">
              <thead><tr><th>参考 ↓</th><th v-for="c in classes" :key="c">{{ c }}</th></tr></thead>
              <tbody>
                <tr v-for="row in matrix" :key="row.code">
                  <th scope="row">{{ classes[row.code-1] }}</th>
                  <td v-for="v in row.cells" :key="v.col">
                    <button :aria-pressed="highlight === v" :aria-label="classes[v.row-1]+' 预测为 '+classes[v.col-1]+'，'+v.n+' 个像元'"
                      :style="color(v.correct,v.ratio)" @click="selectedCell = [row.code,v.col]">{{ normalized ? pct(v.ratio,1) : fmt(v.n,0) }}</button>
                  </td>
                </tr>
              </tbody>
            </table>
            <p v-if="highlight" class="cell-explanation" aria-live="polite">
              <b>{{ classes[highlight.row-1] }} → {{ classes[highlight.col-1] }}</b>
              {{ fmt(highlight.n,0) }} 个{{ classes[highlight.row-1] }}参考像元{{ highlight.correct ? '分类正确' : '被判为' + classes[highlight.col-1] }}，占该参考类别的 {{ pct(highlight.ratio) }}。
            </p>
            <details>
              <summary>按地类查看查准率、召回率与 F1</summary>
              <div class="table-scroll">
                <table class="atlas-table">
                  <thead><tr><th>参考类别</th><th>像元数</th><th>查准率</th><th>召回率</th><th>F1</th></tr></thead>
                  <tbody><tr v-for="v in score.class_metrics" :key="v.code"><th>{{ classes[v.code-1] }}</th><td>{{ fmt(v.support,0) }}</td>
                    <td>{{ pct(v.precision,1) }}</td><td>{{ pct(v.recall,1) }}</td><td>{{ fmt(v.f1,3) }}</td></tr></tbody>
                </table>
              </div>
            </details>
          </template>
        </div>
      </div>
      <PublicMatrix :model="land.model" :year="year" />
      <ErrorBreakdown v-if="!loading && !error && result?.methods[land.model]" :years="result.methods[land.model]!"
        :selected="year" :classes="classes" @inspect="inspect"/>
      <StoryLink :to="props.hasMultiyear ? 'multiyear' : 'sources'"
        :question="props.hasMultiyear ? '拉长时间轴，四期扩张、热岛与驱动如何演变？' : '核对原始记录，下载科研组图'"/>
    </div>
  </section>
</template>

<style scoped>
.audit { padding-bottom:clamp(20px,2vw,34px); }
.measure { grid-column:1/5; }
.matrix { grid-column:6/-1; }
.measure-kpi { padding:26px 0; border-bottom:1px solid var(--hairline); margin-bottom:20px; }
.measure-kpi .number { margin:7px 0 18px; color:var(--pine); font-size:clamp(57px,5.35vw,94px); }
.measure-counts { display:flex; gap:clamp(18px,2.3vw,48px); margin-bottom:20px; }
.measure-counts span { font-size:13px; color:var(--faded); }
.measure-counts b { display:block; font-size:23px; font-weight:570; color:var(--ink-atlas); margin-bottom:3px; }
.audit-filters { display:flex; flex-wrap:wrap; gap:6px; margin:12px 0; }
.audit-filters button { display:flex; align-items:center; gap:4px; border:1px solid var(--hairline); border-radius:5px; padding:9px 12px; background:none; font-size:13px; }
.audit-filters button[aria-pressed=true] { border-color:#95b6a1; background:#edf5ed; color:var(--pine); }
.matrix-cap { display:flex; flex-wrap:wrap; align-items:center; gap:16px; margin:22px 0 15px; font-size:13px; color:var(--faded); }
.matrix-cap span:last-child { margin-left:auto; }
.matrix-table { width:calc(100% + 12px); margin:0 -6px; border-spacing:6px; table-layout:fixed; }
.matrix-table th { font-size:14px; color:var(--faded); font-weight:500; padding:0 0 6px; }
.matrix-table td { padding:0; }
.matrix-table th:first-child { text-align:left; width:16%; }
.matrix-table button { width:100%; min-height:clamp(56px,4.6vw,82px); border:0; border-radius:4px; font-weight:560; font-size:clamp(16px,1.34vw,24px); }
.matrix-table button:hover { filter:brightness(.96); }
.matrix-table button[aria-pressed=true] { outline:2px solid #18382d; outline-offset:1px; }
.atlas .cell-explanation { margin-top:14px; font-size:14px; color:var(--faded); line-height:1.8; }
.cell-explanation b { color:var(--ink-atlas); margin-right:9px; }
.matrix details { border-top:1px solid var(--hairline); margin-top:20px; }
.matrix summary { font-size:14px; color:var(--pine); cursor:pointer; padding:16px 0; }
@media(max-width:1080px) { .measure { grid-column:1/6; padding-right:20px; } }
@media(max-width:840px) {
  .measure,.matrix { grid-column:1/-1; padding:0; }
  .measure-counts { gap:40px; }
  .matrix { margin-top:20px; }
}
@media(max-width:600px) {
  .audit-filters button { padding:9px; font-size:12px; }
  .measure-kpi { padding:18px 0; }
  .matrix .bars-title,.matrix .row-tools { gap:10px; }
  .matrix-table { border-spacing:4px; margin:0 -4px; width:calc(100% + 8px); }
  .matrix-table button { min-height:51px; padding:0; font-size:clamp(11px,3.1vw,15px); }
  .matrix-table th { font-size:clamp(10px,2.85vw,13px); }
  .matrix-table th:first-child { width:17%; }
  .matrix-cap,.matrix-cap .key { font-size:12px; }
  .matrix-cap { margin:17px 0 11px; gap:8px; }
  .matrix-cap span:last-child { font-size:11px; }
}
</style>
