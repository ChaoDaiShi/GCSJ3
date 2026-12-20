<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { Download } from '@lucide/vue'
import { resourceUrl } from '../services/api'
import { dimensions, landModelNames as names } from '../services/modelInputs'
import { explain, metrics, percent, type ClassMetric, type Metric } from '../services/accuracyGuide'
import type { AccuracyEvaluation } from '../types/api'

const props = defineProps<{
  rows: AccuracyEvaluation[]
  selected: string[]
  labels: string[]
  focus: number
  metricsCsv?: string
}>()

const guide = ref<HTMLElement>()
const model = ref(props.selected[0])
const category = ref(Math.max(0, props.focus))
const topic = ref<Metric>('oa')
const perClass = ref<ClassMetric>('f1')
const sample = computed(() => props.rows.find(row => row.model_id === model.value)!)
const isClass = computed(() => topic.value === perClass.value)
const detail = computed(() => explain(sample.value, topic.value, category.value, props.labels[category.value]))

// 算例可选表中任一行。切换上方对比模型或测试网格时，从新一组的 A 开始。
watch(() => [props.selected[0], props.rows], () => { model.value = props.selected[0] })
watch(() => props.focus, index => {
  category.value = Math.max(0, index)
  topic.value = index === -1 ? 'oa' : perClass.value
})

const columns = computed<{ title: string; key: Metric; index?: number }[]>(() => [
  { title: '输入维度', key: 'inputs' }, { title: '总体 OA', key: 'oa' },
  { title: '地块等权 OA', key: 'group' }, { title: 'Kappa', key: 'kappa' },
  { title: '宏平均 F1', key: 'macro' },
  ...props.labels.map((title, index) => ({ title, key: perClass.value, index })),
])

function cell(row: AccuracyEvaluation, key: Metric, index?: number) {
  switch (key) {
    case 'inputs': return row.feature_names?.length ? dimensions(row) : '未提供'
    case 'oa': return percent(row.oa)
    case 'group': return percent(row.group_equal_oa)
    case 'kappa': return row.kappa?.toFixed(3) ?? '未提供'
    case 'macro': return percent(row.macro_f1)
    default: return percent(row.class_metrics.find(m => m.class_id === index! + 1)?.[key])
  }
}
function chooseTopic(key: Metric) {
  topic.value = key
  if (key === 'precision' || key === 'recall' || key === 'f1') perClass.value = key
}
async function inspect(id: string, key: Metric, index?: number) {
  model.value = id
  if (index != null) category.value = index
  chooseTopic(key)
  await nextTick()
  if (guide.value && guide.value.getBoundingClientRect().top < 64) guide.value.scrollIntoView({ block: 'start' })
}
</script>

<template>
  <header class="compare-bar">
    <h2>全部算法精度 · {{ rows.length }} 种方案</h2>
    <div class="compare-actions">
      <select v-model="perClass" aria-label="逐类指标" @change="chooseTopic(perClass)">
        <option value="f1">各类 F1</option>
        <option value="precision">各类查准率</option>
        <option value="recall">各类查全率</option>
      </select>
      <a v-if="metricsCsv" class="text-link" :href="resourceUrl(metricsCsv)" download><Download :size="15"/>下载指标</a>
    </div>
  </header>
  <section ref="guide" class="metric-guide" aria-label="指标含义与计算方法">
    <div class="example-head">
      <h3>指标怎么算？</h3>
      <select v-model="model" aria-label="算例算法">
        <option v-for="row in rows" :key="row.model_id" :value="row.model_id">{{ names[row.model_id] }}</option>
      </select>
      <select v-if="isClass" v-model="category" aria-label="算例地类">
        <option v-for="(label, i) in labels" :key="label" :value="i">{{ label }}</option>
      </select>
      <span>{{ sample.year }} 年 · {{ sample.resolution_m }} 米 · {{ sample.sample_count.toLocaleString('zh-CN') }} 个测试格子</span>
    </div>
    <div class="topic-buttons" role="group" aria-label="选择要解释的指标">
      <button v-for="(name, key) in metrics" :key="key" :aria-pressed="topic === key" @click="chooseTopic(key)">{{ name }}</button>
    </div>
    <div class="explanation" aria-live="polite">
      <p>{{ detail.meaning }}</p>
      <div class="formula">{{ detail.formula }}</div>
      <div class="calculation">{{ detail.example }} <strong>≈ {{ detail.result }}</strong></div>
      <p v-if="detail.note" class="calc-note">{{ detail.note }}</p>
      <details v-if="topic === 'group' && sample.group_counts?.length" class="group-rates">
        <summary>展开 {{ sample.group_counts.length }} 组的正确数与总数</summary>
        <ol><li v-for="(g, i) in sample.group_counts" :key="i">{{ g.correct }} / {{ g.total }} = {{ percent(g.correct / g.total) }}</li></ol>
      </details>
    </div>
  </section>
  <p class="table-tip">点表格中的数值可查看计算过程。最后四列显示{{ metrics[perClass] }}，绿色和蓝色分别标出方案 A 和 B。</p>
  <div class="data-table-wrap" tabindex="0" aria-label="各算法精度，可横向滚动">
    <table class="data-table accuracy-values">
      <thead><tr><th scope="col">算法</th>
        <th v-for="col in columns" :key="col.title" scope="col">{{ col.title }}<small v-if="col.index != null">{{ perClass === 'f1' ? 'F1' : metrics[perClass] }}</small></th>
      </tr></thead>
      <tbody>
        <tr v-for="row in rows" :key="row.model_id" :class="{ 'side-a': selected[0] === row.model_id, 'side-b': selected[1] === row.model_id }">
          <th scope="row">{{ names[row.model_id] || row.model_id }}</th>
          <td v-for="col in columns" :key="col.title">
            <button :aria-label="names[row.model_id] + ' ' + col.title + (col.index != null ? metrics[perClass] : '') + ' ' + cell(row, col.key, col.index)"
                    :aria-pressed="model === row.model_id && topic === col.key && (col.index == null || category === col.index)"
                    @click="inspect(row.model_id, col.key, col.index)">{{ cell(row, col.key, col.index) }}</button>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
  <p class="compare-caption">指标按未取整的数据计算。总体准确率按格子计，地块等权准确率按地块组计，宏平均 F1 按地类计。</p>
</template>

<style scoped>
.metric-guide { padding:16px 18px; background:#f5f8f6; border:1px solid #dfebe4; border-radius:9px; scroll-margin-top:76px; color:#243f34; font-size:14px; }
.example-head,.topic-buttons { display:flex; align-items:center; flex-wrap:wrap; gap:8px; }
.example-head h3 { font-size:16px; margin:0 6px 0 0; }
.example-head span { font-size:13px; color:#526a5e; margin-left:auto; }
.example-head select { max-width:100%; padding:5px 8px; }
.topic-buttons { margin:12px 0; gap:5px; }
button { color:inherit; font:inherit; border:0; background:none; cursor:pointer; border-radius:5px; }
.topic-buttons button { padding:6px 10px; font-size:13px; background:#e6eee9; }
.topic-buttons button:hover { background:#d9e8df; }
.topic-buttons button[aria-pressed=true] { color:#fff; background:var(--green-dark); }
.explanation { border-top:1px solid #dce8e0; padding-top:10px; line-height:1.65; }
.explanation p { margin:0; }
.formula { font-weight:600; margin:4px 0; }
.calculation { display:flex; align-items:baseline; flex-wrap:wrap; gap:3px 8px; font-variant-numeric:tabular-nums; }
.calculation strong { font-size:18px; color:var(--green-dark); }
.explanation .calc-note,.table-tip,.group-rates { margin:6px 0 0; font-size:13px; color:#52695f; line-height:1.6; }
.group-rates summary { width:fit-content; color:var(--green-dark); cursor:pointer; }
.group-rates ol { display:grid; grid-template-columns:repeat(auto-fit,minmax(162px,1fr)); gap:5px 20px; padding-left:26px; margin:6px 0; }
.table-tip { margin:12px 0 8px; }
table.accuracy-values td { padding:0; }
table.accuracy-values th { padding:6px 9px; }
.accuracy-values th:first-child { z-index:1; }
.accuracy-values th small { display:block; color:#567667; font-size:11px; }
.accuracy-values tbody th { font-family:inherit; font-weight:500; }
.accuracy-values .side-a th { color:#1a6144; background:#ecf6ef; }
.accuracy-values .side-b th { color:#255887; background:#eff5fa; }
.accuracy-values button { padding:9px; min-height:37px; width:100%; text-align:right; font:inherit; font-variant-numeric:tabular-nums; }
.accuracy-values button:hover { background:#dfeee7; }
.accuracy-values button[aria-pressed=true] { box-shadow:inset 0 0 0 2px #36806b; }
.accuracy-values button:focus-visible { outline-offset:-3px; }
@media(max-width:720px) {
  .metric-guide { padding:12px; font-size:13px; }
  .example-head span { width:100%; }
  .topic-buttons button { padding:6px 8px; font-size:12px; }
  .accuracy-values th:first-child { max-width:115px; white-space:normal; overflow-wrap:anywhere; }
  .accuracy-values button { padding:6px; }
}
</style>
