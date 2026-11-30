<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { RefreshCw } from '@lucide/vue'
import ChartFigure from './ChartFigure.vue'
import { expansionMetrics, fmt } from '../chartOptions'
import { associationFactors, associationMatrix, associationScatter } from '../expansionCharts'
import { useAnalysis } from '../services/useAnalysis'
import type { AnalysisOptions, AssociationFactor, AssociationResult, ExpansionMetric, MethodId, MethodResult } from '../types/api'

const props = defineProps<{ methods: MethodResult[]; options: AnalysisOptions; runId: string }>()
const available = computed(() => props.options.methods.filter((entry) => entry.association_factors?.length))
const method = ref<MethodId>(available.value[0]?.id ?? 'baseline')
const metric = ref<ExpansionMetric>('annual_intensity_pct')
const config = computed(() => available.value.find((item) => item.id === method.value))
const factors = computed(() => config.value?.association_factors ?? [])
const towns = computed(() => props.methods.find((item) => item.id === method.value)?.expansion?.townships ?? [])
const selected = ref<AssociationFactor[]>([])
const units = ref<string[]>([])
const { result, loading, error, execute, reset } = useAnalysis<AssociationResult>('associations', () => props.runId)
const focus = ref<string | null>(null)
const submitted = ref('')
const signature = computed(() => JSON.stringify([method.value, metric.value, ...[selected.value, units.value].map((values) => [...values].sort())]))
const matrix = computed(() => result.value ? associationMatrix(result.value) : null)
const scatterFigures = computed(() => {
  const current = result.value
  if (!current) return []
  return current.analyses.filter((item) => item.points.length).map((item) => ({
    ...item, option: associationScatter(item, current.metric, focus.value),
  }))
})
watch([config, towns], () => {
  reset()
  focus.value = null
  selected.value = [...factors.value]
  units.value = towns.value.map((row) => row.unit_id)
  if (selected.value.length && units.value.length) void calculate()
}, { immediate: true })

async function calculate() {
  const parameters = signature.value
  const response = await execute({
    method: method.value, metric: metric.value, units: units.value, factors: factors.value.filter((factor) => selected.value.includes(factor)),
  })
  if (response) {
    submitted.value = parameters
    focus.value = null
  }
}

function selectTown(event: unknown) {
  const name = (event as { name?: string }).name
  if (name) focus.value = focus.value === name ? null : name
}
</script>

<template>
  <div class="panel-stack">
    <form class="analysis-controls" @submit.prevent="calculate" :aria-busy="loading">
      <div class="panel-toolbar">
        <div class="control-row">
          <label v-if="available.length > 1">分类方案<select v-model="method"><option v-for="item in available" :key="item.id" :value="item.id">{{ item.label }}</option></select></label>
          <label>扩张指标<select v-model="metric"><option v-for="(item, key) in expansionMetrics" :key="key" :value="key">{{ item.label }}</option></select></label>
        </div>
        <button type="submit" class="primary-button" :disabled="loading || !selected.length || !units.length">
          <RefreshCw :size="15" :class="{ spinning: loading }" />{{ loading ? '计算中' : '重算关联' }}
        </button>
      </div>
      <fieldset class="choice-field">
        <legend>参与分析的特征</legend>
        <div class="choice-list">
          <label v-for="factor in factors" :key="factor" class="choice-chip">
            <input v-model="selected" type="checkbox" :value="factor" /><span>{{ associationFactors[factor].name }}</span>
          </label>
        </div>
      </fieldset>
      <details class="scope-details">
        <summary>分析范围 · 已选 {{ units.length }}/{{ towns.length }} 个街镇</summary>
        <div class="choice-list">
          <label v-for="town in towns" :key="town.unit_id" class="choice-chip">
            <input v-model="units" type="checkbox" :value="town.unit_id" /><span>{{ town.name }}</span>
          </label>
          <button type="button" class="text-button" @click="units = towns.map(town => town.unit_id)">全选</button>
        </div>
      </details>
      <p v-if="error" class="query-error" role="alert">{{ error }}</p>
      <p v-else-if="result && signature !== submitted" class="chart-note" role="status">选择已修改，点击「重算关联」更新图表。</p>
    </form>
    <p v-if="loading && !result" class="workbench-empty" role="status">正在计算街镇相关系数与拟合线…</p>
    <template v-if="result">
      <div class="section-heading" aria-live="polite">
        <div>
          <h3>{{ expansionMetrics[result.metric].label }}与街镇特征</h3>
          <p>共同样本 n = {{ result.n }}<span v-if="result.dropped"> · 排除 {{ result.dropped }} 个数据缺失的街镇</span> · {{ result.analyses.length }} 个特征</p>
        </div>
        <button v-if="focus" type="button" class="text-button" @click="focus = null">清除 {{ focus }} 的聚焦</button>
      </div>
      <div class="chart-grid">
        <ChartFigure v-if="matrix" title="街镇相关系数矩阵" note="Pearson 衡量线性关系，Spearman 衡量排序关系" :option="matrix" :height="260" />
        <ChartFigure v-for="(analysis, index) in scatterFigures" :key="analysis.factor"
          :title="associationFactors[analysis.factor].name + '与扩张指标'"
          :note="`Pearson r = ${fmt(analysis.pearson, 2)} · Spearman ρ = ${fmt(analysis.spearman, 2)}`"
          :option="analysis.option" :height="260" :tone="index === 1 ? 'teal' : 'orange'" @point="selectTown" />
      </div>
      <p v-if="!matrix" class="chart-note">相关系数需要至少三个有效街镇，且选中指标有变异。</p>
      <p class="chart-note">这是街镇汇总层级的描述性分析，相关性不代表因果。拟合线仅覆盖已观测范围。</p>
    </template>
  </div>
</template>
