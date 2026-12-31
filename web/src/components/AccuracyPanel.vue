<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { RefreshCw } from '@lucide/vue'
import ChartFigure from './ChartFigure.vue'
import PublicMatrix from './PublicMatrix.vue'
import { accuracyDrift, accuracyMetrics, accuracyYears, errorFlow } from '../accuracyCharts'
import { classColor, classMetrics, confusionOption, fmt, percent, predictedClasses, radarOption, shareOption, truthClasses } from '../chartOptions'
import { accuracyComparable, difference } from '../services/comparison'
import { useAnalysis } from '../services/useAnalysis'
import type { AccuracyReview, MethodAccuracy, MethodResult } from '../types/api'

const props = defineProps<{ methods: MethodResult[]; year: number; runId: string; online: boolean }>()
const emit = defineEmits<{ 'update:year': [year: number] }>()
const normalized = ref(true)
const detail = ref<string | null>(null)
const focus = ref<number | null>(null)
const choices = computed(() => [...new Map(props.methods.flatMap(
  (method) => method.classes.map((item) => [item.code, item] as const),
)).values()])
const selectedClasses = ref(choices.value.map((item) => item.code))
const { result: review, loading, error, execute } = useAnalysis<AccuracyReview>('accuracy', () => props.runId)
const pendingClasses = computed(() => selectedClasses.value.length === choices.value.length ? null : [...selectedClasses.value].sort((a, b) => a - b))
const dirty = computed(() => review.value && String(review.value.classes) !== String(pendingClasses.value))
const methods = computed(() => props.online
  ? props.methods.map((method) => ({ ...method, accuracy: review.value?.methods[method.id] ?? [] }))
  : props.methods)
const entries = computed(() => methods.value.flatMap((method) => {
  const score = method.accuracy.find((item) => item.year === props.year)
  return score ? [{ method, score, metrics: classMetrics(method, score) }] : []
}))
const selected = computed(() => entries.value.find(({ method }) => method.id === detail.value) ?? entries.value[0])
const flow = computed(() => selected.value ? errorFlow(selected.value.method, selected.value.score, focus.value) : null)
const drift = computed(() => selected.value ? accuracyDrift(selected.value.method) : null)
const focusedName = computed(() => selected.value?.method.classes.find((item) => item.code === focus.value)?.name)
const maxCount = computed(() => Math.max(1, ...entries.value.flatMap(({ score }) => score.confusion?.flat() ?? [])))
const matrices = computed(() => entries.value.map(({ method, score }) => ({
  method, score, option: confusionOption(method, score, normalized.value, maxCount.value),
})))
const plots = computed(() => selected.value ? {
  years: accuracyYears(selected.value.method, props.year),
  radar: radarOption(selected.value.metrics),
  share: shareOption(selected.value.metrics.map((item) => ({ name: item.name, value: item.support, color: classColor(item.code) }))),
} : null)
const canCompare = computed(() => props.methods.length === 2
  && accuracyComparable(props.methods[0]!, props.methods[1]!, props.year))
watch(() => props.year, () => { focus.value = null })
watch(() => props.online, (online) => { if (online) void apply() }, { immediate: true })

async function apply() {
  if (!selectedClasses.value.length) return
  if (await execute({ classes: pendingClasses.value })) focus.value = null
}

function selectMatrix(method: MethodResult, score: MethodAccuracy, event: unknown) {
  const value = (event as { value?: unknown[] }).value
  if (!value || typeof value[1] !== 'number') return
  const code = truthClasses(method, score)[value[1]]?.code
  if (code == null) return
  focus.value = detail.value === method.id && focus.value === code ? null : code
  detail.value = method.id
}

function selectYear(event: unknown) {
  const year = Number((event as { name?: string }).name)
  if (selected.value?.method.years.includes(year)) emit('update:year', year)
}

function metricDelta(metric: typeof accuracyMetrics[number]) {
  const value = difference(entries.value[0]?.score[metric.key], entries.value[1]?.score[metric.key])
  if (!canCompare.value || value === null) return '—'
  return `${value > 0 ? '+' : ''}${fmt(value * (metric.ratio ? 100 : 1), metric.ratio ? 2 : 3)}${metric.ratio ? ' 个百分点' : ''}`
}
</script>

<template>
  <form v-if="online" class="analysis-controls accuracy-filters" :aria-busy="loading" @submit.prevent="apply">
    <div class="panel-toolbar">
      <fieldset class="choice-field">
        <legend>参与复核的真值地类</legend>
        <div class="choice-list">
          <label v-for="item in choices" :key="item.code" class="choice-chip">
            <input v-model="selectedClasses" type="checkbox" :value="item.code" />{{ item.name }}
          </label>
          <button type="button" class="text-button" @click="selectedClasses = choices.map(item => item.code)">全选</button>
        </div>
      </fieldset>
      <button type="submit" class="primary-button" :disabled="loading || !selectedClasses.length">
        <RefreshCw :size="15" :class="{ spinning: loading }" />{{ loading ? '计算中…' : '重算分类精度' }}
      </button>
    </div>
    <p v-if="error" class="query-error" role="alert">{{ error }}</p>
    <p v-else class="chart-note" aria-live="polite">
      <template v-if="!selectedClasses.length">请至少勾选一个真值地类。</template>
      <template v-else-if="loading">正在查询批次数据库并重新计算精度…</template>
      <template v-else-if="dirty">选择已修改，点击「重算分类精度」更新结果。</template>
      <template v-else-if="review?.classes">已按 {{ review.classes.length }} 类真值重算，保留所有预测类别。精度和混淆比例对应所选样本。</template>
      <template v-else-if="review">已按全部真值地类重算。</template>
    </p>
  </form>
  <div v-if="entries.length" class="panel-stack">
    <div class="stat-grid">
      <article v-for="(metric, index) in accuracyMetrics" :key="metric.key" class="stat-card" :data-tone="['blue', 'orange', 'teal'][index]">
        <h3>{{ metric.label }}</h3>
        <div v-for="{ method, score } in entries" :key="method.id" class="stat-value">
          <span v-if="entries.length > 1">{{ method.model_name }}</span>
          <strong>{{ metric.ratio ? percent(score[metric.key]) : fmt(score[metric.key], 3) }}</strong>
        </div>
        <small v-if="canCompare">方案 B − A {{ metricDelta(metric) }}</small>
      </article>
    </div>

    <div class="chart-grid" :class="{ 'lead-figures': entries.length === 1 }">
      <template v-for="{ method, score, option } in matrices" :key="method.id">
        <ChartFigure v-if="score.confusion" :title="entries.length > 1 ? `混淆矩阵 · ${method.model_name}` : '分类混淆矩阵'"
          :note="`行是真值，列是预测 · ${score.n ?? score.confusion.flat().reduce((a, b) => a + b, 0)} 个留出像元`"
          :label="`${method.model_name}混淆矩阵`" :option="option" :height="286" @point="selectMatrix(method, score, $event)">
          <template #actions>
            <div class="segmented" aria-label="矩阵度量">
              <button :class="{ selected: normalized }" :aria-pressed="normalized" @click="normalized = true">按行比例</button>
              <button :class="{ selected: !normalized }" :aria-pressed="!normalized" @click="normalized = false">像元数</button>
            </div>
          </template>
        </ChartFigure>
        <p v-else class="workbench-empty">{{ method.model_name }} 当前年份暂无混淆矩阵。</p>
      </template>
      <ChartFigure v-if="entries.length === 1 && selected && plots && selected.method.accuracy.length > 1" title="两期精度指标对照"
        note="圆、方和三角分别表示三个指标，可点击观测点切换年份" tone="orange"
        :option="plots.years" :height="286" @point="selectYear" />
    </div>

    <p v-if="entries.length > 1 && !canCompare" class="chart-note">两个方案的评价范围或留出集不同，各方案的数值可分别查看。</p>
    <template v-if="selected">
      <div class="section-heading">
        <div><h3>分地类诊断</h3><p>查看样本构成、类别表现与错误去向</p></div>
        <div v-if="entries.length > 1" class="segmented" aria-label="分地类指标方案">
          <button v-for="{ method } in entries" :key="method.id" :aria-pressed="selected.method.id === method.id"
            :class="{ selected: selected.method.id === method.id }" @click="detail = method.id; focus = null">{{ method.model_name }}</button>
        </div>
      </div>
      <div v-if="selected.score.confusion && plots" class="chart-grid">
        <ChartFigure :key="selected.metrics.length >= 3 ? 'radar' : 'bars'"
          :title="selected.metrics.length >= 3 ? '类别精度雷达图' : '所选类别精度比较'"
          note="用户精度 UA、生产者精度 PA 与 F1 · 0–100%" tone="teal"
          :option="plots.radar" :height="276" />
        <ChartFigure title="留出样本构成" note="按真值类别统计像元" tone="violet" label="留出样本按真值类别的构成环形图"
          :option="plots.share" :height="276" />
        <ChartFigure v-if="flow?.total" title="分类错误流向" :note="`${flow.total} 个错误像元 · ${focusedName ? '聚焦 ' + focusedName : '点击混淆矩阵任一行聚焦真值类别'}`"
          tone="orange" :option="flow.option" :height="274">
          <template v-if="focusedName" #actions><button type="button" class="text-button" @click="focus = null">清除聚焦</button></template>
        </ChartFigure>
        <ChartFigure v-if="drift" title="两期分类比例差值"
          :note="`${selected.method.years[1]} − ${selected.method.years[0]} 年 · 按真值行计算，色标单位为百分点`" :option="drift" :height="274" />
        <ChartFigure v-if="entries.length > 1 && selected.method.accuracy.length > 1" title="两期精度指标对照" note="点击观测点切换年份"
          tone="orange" :option="plots.years" :height="274" @point="selectYear" />
      </div>
      <p v-if="drift" class="chart-note">两期留出样本分别统计，差值用于描述各期分类比例的变化。</p>
      <details v-if="selected.score.confusion" class="analysis-details">
        <summary>查看 {{ selected.method.model_name }} 的矩阵和分地类数值</summary>
        <div class="data-table-wrap">
          <table class="data-table">
            <thead><tr><th>真值 / 预测</th><th v-for="column in predictedClasses(selected.method, selected.score)" :key="column.code">{{ column.name }}</th><th>UA</th><th>PA</th><th>F1</th></tr></thead>
            <tbody><tr v-for="(row, index) in selected.score.confusion" :key="index">
              <th scope="row">{{ selected.metrics[index]?.name }}</th><td v-for="(count, column) in row" :key="column">{{ count }}</td>
              <td>{{ percent(selected.metrics[index]?.precision) }}</td><td>{{ percent(selected.metrics[index]?.recall) }}</td><td>{{ fmt(selected.metrics[index]?.f1, 3) }}</td>
            </tr></tbody>
          </table>
        </div>
      </details>
      <PublicMatrix :model="selected.method.id" :year="year" />
    </template>
  </div>
  <p v-else-if="!loading && !error" class="workbench-empty">当前年份尚无已发布的精度评价。</p>
</template>
