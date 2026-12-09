<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { RefreshCw } from '@lucide/vue'
import ChartFigure from './ChartFigure.vue'
import { driverBars, driverInteractions, driverScatter, factorLabel, fmt, interactionLabel } from '../chartOptions'
import { animateIn, cancelMotion } from '../motion'
import { useAnalysis } from '../services/useAnalysis'
import type { AnalysisOptions, DriverQuery, MethodId, MethodResult } from '../types/api'

const props = defineProps<{ methods: MethodResult[]; runId: string; options: AnalysisOptions | null; optionsLoading: boolean; optionsError: string }>()
const candidates = computed(() => props.options?.methods.filter((method) => method.factors.length) ?? [])
const method = ref<MethodId>('baseline')
const factors = computed(() => candidates.value.find((item) => item.id === method.value)?.factors ?? [])
const selected = ref<string[]>([])
const axis = ref('')
const { result, loading, error, execute, reset } = useAnalysis<DriverQuery>('drivers', () => props.runId)
const dirty = computed(() => result.value && (result.value.selected.join() !== selected.value.join()
  || result.value.scatter_factor !== axis.value))
const archived = computed(() => props.methods.filter((item) => item.drivers.length))
const plots = computed(() => result.value?.status === 'computed' ? {
  bars: driverBars((result.value.factors ?? []).map((row) => ({ name: row.factor, q: row.q, p_value: row.p_permutation }))),
  scatter: driverScatter(result.value),
  interactions: driverInteractions(result.value),
} : null)
watch(candidates, (available) => {
  if (available.length && !available.some((item) => item.id === method.value)) method.value = available[0]!.id
}, { immediate: true })
watch(factors, (items) => {
  reset()
  selected.value = [...items]
  axis.value = items[0] ?? ''
  if (items.length) calculate()
}, { immediate: true })
watch(selected, (items) => {
  if (!items.includes(axis.value)) axis.value = items[0] ?? ''
})

function calculate() {
  if (!selected.value.length) return
  void execute({
    method: method.value, factors: factors.value.filter((factor) => selected.value.includes(factor)), scatter_factor: axis.value,
  })
}
</script>

<template>
  <div class="panel-stack">
    <form v-if="candidates.length" class="analysis-controls" @submit.prevent="calculate">
      <div class="panel-toolbar">
        <div class="control-row">
          <label>分类方案<select v-model="method"><option v-for="item in candidates" :key="item.id" :value="item.id">{{ item.label }}</option></select></label>
          <label>散点横轴<select v-model="axis" :disabled="!selected.length"><option v-for="factor in selected" :key="factor" :value="factor">{{ factorLabel(factor) }}</option></select></label>
        </div>
        <button type="submit" class="primary-button" :disabled="loading || !selected.length">
          <RefreshCw :size="15" :class="{ spinning: loading }" />{{ loading ? '计算中' : '重新计算' }}
        </button>
      </div>
      <fieldset class="choice-field">
        <legend>参与分析的因子</legend>
        <div class="choice-list">
          <label v-for="factor in factors" :key="factor" class="choice-chip">
            <input v-model="selected" type="checkbox" :value="factor" /><span>{{ factorLabel(factor) }}</span>
          </label>
          <button type="button" class="text-button" @click="selected = [...factors]">全选</button>
        </div>
      </fieldset>
      <p v-if="error" class="query-error" role="alert">{{ error }}</p>
      <p v-else class="chart-note" aria-live="polite">{{ !selected.length ? '请至少选择一个因子。' : dirty ? '因子或横轴已修改，重新计算后更新图表。' : '计算使用所选因子均具有效值的网格。' }}</p>
    </form>

    <Transition :css="false" @enter="animateIn" @enter-cancelled="cancelMotion">
      <div v-if="result?.status === 'computed' && plots" class="panel-stack" :key="result.method">
        <div class="panel-toolbar">
          <p class="analysis-status" role="status">纳入 {{ result.n.toLocaleString('zh-CN') }} 个网格<span v-if="result.dropped_grids"> · 排除 {{ result.dropped_grids }} 个缺失网格</span></p>
          <p class="chart-note">当前因子 · {{ result.selected.map(factorLabel).join('、') }}</p>
        </div>
        <div class="chart-grid">
          <ChartFigure title="因子解释力" note="按 GeoDetector q 值排序" label="驱动因子解释力排名" :option="plots.bars" />
          <ChartFigure :title="factorLabel(result.scatter_factor) + '与扩张强度'" note="每个点代表一个网格，可拖动滑块缩放"
            tone="teal" label="网格因子值与建设用地年均扩张强度散点图" :option="plots.scatter" />
          <ChartFigure v-if="result.interactions?.length" title="双因子交互探测" note="悬停查看联合 q、交互类型和单样本分层数"
            tone="orange" label="双因子联合作用解释力矩阵" :option="plots.interactions" :height="355" class="chart-grid-full" />
        </div>
        <details v-if="result.interactions?.length" class="analysis-details"><summary>查看交互探测数值</summary>
          <div class="data-table-wrap"><table class="data-table">
            <thead><tr><th>因子组合</th><th>联合 q</th><th>交互类型</th><th>单样本分层数</th></tr></thead>
            <tbody><tr v-for="row in result.interactions" :key="`${row.first}/${row.second}`"><th scope="row">{{ factorLabel(row.first) }} × {{ factorLabel(row.second) }}</th><td>{{ fmt(row.q, 3) }}</td><td>{{ interactionLabel(row.type) }}</td><td>{{ row.singleton_strata }}</td></tr></tbody>
          </table></div>
        </details>
        <p class="chart-note">q 描述空间关联。比较不同组合时，请同时查看纳入网格数。稀疏分层可能推高联合 q。</p>
      </div>
    </Transition>
    <p v-if="result?.status === 'undefined'" class="workbench-empty">当前所选因子的完整网格不足，或扩张强度没有变异，无法计算 q 值。</p>
    <p v-else-if="loading && !result" class="workbench-empty" role="status">正在计算因子解释力与交互作用…</p>

    <template v-if="!candidates.length">
      <p v-if="optionsLoading" class="workbench-empty" role="status">正在读取可用因子…</p>
      <p v-else-if="optionsError" class="workbench-empty" role="alert">{{ optionsError }}</p>
      <template v-else-if="archived.length">
        <div class="chart-grid">
          <ChartFigure v-for="item in archived" :key="item.id" :title="item.model_name" note="已发布的单因子解释力"
            :label="`${item.model_name}单因子解释力`" :option="driverBars([...item.drivers].sort((a, b) => b.q - a.q))" />
        </div>
        <p class="chart-note">当前批次只有汇总 q 值。在线重算需要原始因子网格。</p>
      </template>
      <p v-else class="workbench-empty">当前批次尚无驱动因子网格。发布含高程、坡度或交通距离等因子的新批次后，可在这里勾选并重算。</p>
    </template>
  </div>
</template>
