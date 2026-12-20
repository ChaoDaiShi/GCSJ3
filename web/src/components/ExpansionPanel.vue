<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { Download, RefreshCw } from '@lucide/vue'
import ChartFigure from './ChartFigure.vue'
import { expansionBars, expansionMetrics, fmt, townshipScatter } from '../chartOptions'
import { constructionChange, expansionGains, expansionPareto } from '../expansionCharts'
import { comparisonIssues, difference } from '../services/comparison'
import { useAnalysis } from '../services/useAnalysis'
import type { ExpansionMetric, ExpansionQuery, MethodResult } from '../types/api'

const props = defineProps<{ methods: MethodResult[]; runId: string; live: boolean }>()
const available = computed(() => props.methods.filter((method) => method.expansion))
const units = computed(() => [...new Map(available.value.flatMap((method) => method.expansion!.townships.map((row) => [row.unit_id, row.name] as const)))])
const selected = ref(units.value.map(([id]) => id))
const metric = ref<ExpansionMetric>('net_km2')
const { result: applied, loading, error, execute } = useAnalysis<ExpansionQuery>('expansion', () => props.runId)
const sort = ref<'value' | 'name' | 'delta'>('value')
const focus = ref<string | null>(null)
const diagnosticMethod = ref(available.value[0]?.id ?? 'baseline')
watch(() => available.value[0]?.id, (id) => { if (id) diagnosticMethod.value = id })
const activeMetric = computed(() => applied.value?.metric ?? (props.live ? 'net_km2' : metric.value))
const activeInfo = computed(() => expansionMetrics[activeMetric.value])
const groups = computed(() => available.value.map((method) => ({
  id: method.id, name: method.model_name,
  rows: applied.value ? applied.value.groups[method.id]?.rows ?? []
    : method.expansion!.townships.filter((row) => props.live || selected.value.includes(row.unit_id)),
})))
const comparable = computed(() => available.value.length === 2
  && comparisonIssues(available.value[0]!, available.value[1]!).length === 0
  && available.value[0]!.expansion!.elapsed_years === available.value[1]!.expansion!.elapsed_years)
const dirty = computed(() => props.live && (
  metric.value !== activeMetric.value || selected.value.slice().sort().join() !==
  [...new Set(groups.value.flatMap((group) => group.rows.map((row) => row.unit_id)))].sort().join()
))
const rows = computed(() => {
  const byGroup = groups.value.map((group) => new Map(group.rows.map((row) => [row.unit_id, row])))
  return units.value.flatMap(([id, name]) => {
    const entries = byGroup.map((group) => group.get(id))
    return entries.some(Boolean) ? [{ id, name, entries, delta: difference(entries[0]?.[activeMetric.value], entries[1]?.[activeMetric.value]) }] : []
  }).sort((a, b) => {
    const key = sort.value
    if (key === 'name') return a.name.localeCompare(b.name, 'zh-CN')
    const order = (row: typeof a) => (key === 'delta' ? row.delta : row.entries[0]?.[activeMetric.value]) ?? -Infinity
    return order(b) - order(a) || a.name.localeCompare(b.name, 'zh-CN')
  })
})
const focusedRow = computed(() => rows.value.find((row) => row.name === focus.value))
const diagnosticGroup = computed(() => groups.value.find((group) => group.id === diagnosticMethod.value) ?? groups.value[0])
const profileRows = computed(() => {
  const lookup = new Map(diagnosticGroup.value?.rows.map((row) => [row.unit_id, row]))
  return rows.value.flatMap(({ id }) => lookup.get(id) ?? [])
})
const rankOption = computed(() => expansionBars(groups.value, rows.value.map((row) => row.name), activeMetric.value, focusedRow.value?.name))
const scatterOption = computed(() => townshipScatter(groups.value, activeMetric.value, focusedRow.value?.name))
const areaOption = computed(() => {
  const years = available.value.find((method) => method.id === diagnosticGroup.value?.id)?.years
  return years ? constructionChange(profileRows.value, years, focusedRow.value?.name ?? null) : null
})
const changesOption = computed(() => expansionGains(profileRows.value, focusedRow.value?.name ?? null))
const contributionOption = computed(() => expansionPareto(profileRows.value, focusedRow.value?.name ?? null))

onMounted(() => { if (props.live && selected.value.length) void apply() })

function apply() {
  if (!props.live || !selected.value.length) return
  void execute({ metric: metric.value, units: selected.value })
}

function selectPoint(point: unknown) {
  const { name, data } = point as { name?: string; data?: unknown }
  const label = Array.isArray(data) ? data[2] : name
  if (typeof label === 'string') focus.value = focus.value === label ? null : label
}

function exportCsv() {
  const heading = ['街镇编码', '街镇', ...groups.value.map((group) => `${group.name} ${activeInfo.value.label}（${activeInfo.value.unit}）`)]
  if (comparable.value) heading.push('差值 B − A')
  const values = rows.value.map((row) => {
    const cells = [row.id, row.name, ...row.entries.map((entry) => entry?.[activeMetric.value] ?? '')]
    if (comparable.value) cells.push(row.delta ?? '')
    return cells
  })
  const csv = '\uFEFF' + [heading, ...values].map((row) => row.map((cell) => `"${String(cell).replace(/"/g, '""')}"`).join(',')).join('\r\n')
  const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }))
  const link = document.createElement('a')
  link.href = url
  link.download = `townships-${groups.value.map(group => group.id).join('-')}-${activeMetric.value}.csv`
  link.click()
  URL.revokeObjectURL(url)
}
</script>

<template>
  <div v-if="available.length" class="panel-stack">
    <form class="analysis-controls" @submit.prevent="apply">
      <div class="panel-toolbar">
        <div class="control-row">
          <label>统计指标
            <select v-model="metric">
              <option v-for="(item, key) in expansionMetrics" :key="key" :value="key">{{ item.label }}</option>
            </select>
          </label>
          <label>街镇排序
            <select v-model="sort">
              <option value="value">按指标降序</option><option value="name">按名称</option><option v-if="comparable" value="delta">按差值降序</option>
            </select>
          </label>
        </div>
        <div class="control-row">
          <button type="button" class="outline-button" :disabled="!rows.length" @click="exportCsv"><Download :size="15" />导出 CSV</button>
          <button v-if="live" type="submit" class="primary-button" :disabled="loading || !selected.length">
            <RefreshCw :size="15" :class="{ spinning: loading }" />{{ loading ? '统计中' : '更新统计' }}
          </button>
        </div>
      </div>
      <fieldset class="choice-field">
        <legend>统计范围</legend>
        <div class="choice-list">
          <label v-for="[id, name] in units" :key="id" class="choice-chip">
            <input v-model="selected" type="checkbox" :value="id" /><span>{{ name }}</span>
          </label>
          <button type="button" class="text-button" @click="selected = units.map(([id]) => id)">全选</button>
        </div>
      </fieldset>
      <p v-if="error" class="query-error" role="alert">{{ error }}</p>
      <p v-else class="chart-note" aria-live="polite">
        {{ !selected.length ? '请至少选择一个街镇。' : dirty ? '筛选条件已修改，点击更新统计来应用。' : applied ? `已按当前条件统计 ${rows.length} 个街镇。` : `当前展示 ${rows.length} 个街镇。` }}
      </p>
    </form>
    <template v-if="rows.length">
      <p v-if="focusedRow" class="point-detail" aria-live="polite"><b>{{ focusedRow.name }}</b>
        <span v-for="(entry, index) in focusedRow.entries" :key="index">{{ groups[index]?.name }} · {{ activeInfo.label }} {{ fmt(entry?.[activeMetric], 3) }} {{ activeInfo.unit }}</span>
        <button type="button" class="text-button" @click="focus = null">清除</button>
      </p>
      <div class="chart-grid">
        <ChartFigure :title="activeInfo.label + '排名'"
          :note="applied ? '选中街镇汇总 · ' + groups.map(group => `${group.name} ${fmt(applied?.groups[group.id]?.aggregate, 3)} ${activeInfo.unit}`).join(' / ') : '点击柱形聚焦街镇'"
          label="街镇扩张排名条形图" :option="rankOption" :height="324" @point="selectPoint" />
        <ChartFigure :title="'辖区面积与' + activeInfo.label" note="每个点代表一个街镇 · 点击点联动其余图表"
          label="辖区面积与扩张指标散点图" tone="teal" :option="scatterOption" :height="324" @point="selectPoint" />
      </div>
      <div class="section-heading">
        <div><h3>建设用地变化结构</h3><p>对照两期面积、增减方向和新增用地贡献</p></div>
        <div v-if="groups.length > 1" class="segmented" aria-label="变化结构方案">
          <button v-for="group in groups" :key="group.id" :class="{ selected: diagnosticMethod === group.id }"
            :aria-pressed="diagnosticMethod === group.id" @click="diagnosticMethod = group.id">{{ group.name }}</button>
        </div>
      </div>
      <div class="chart-grid">
        <ChartFigure v-if="areaOption" title="两期建设用地面积" note="每条连线连接同一街镇的两期观测" :option="areaOption" :height="319" @point="selectPoint" />
        <ChartFigure v-if="profileRows.some(row => row.added_km2 != null || row.lost_km2 != null)" title="建设用地新增与减少"
          note="左侧为减少，右侧为新增" tone="orange" :option="changesOption" :height="319" @point="selectPoint" />
        <ChartFigure v-if="contributionOption" title="新增建设用地累计贡献" note="街镇按新增面积降序，累计占比以已选街镇为基准"
          tone="teal" :option="contributionOption" :height="310" class="chart-grid-full" @point="selectPoint" />
      </div>
    </template>
    <details v-if="rows.length" class="analysis-details">
      <summary>查看街镇统计数值</summary>
      <div class="data-table-wrap"><table class="data-table">
        <thead><tr><th>街镇</th><th v-for="group in groups" :key="group.id">{{ group.name }}（{{ activeInfo.unit }}）</th><th v-if="comparable">差值 B − A</th></tr></thead>
        <tbody><tr v-for="row in rows" :key="row.id"><th scope="row">{{ row.name }}</th><td v-for="(entry, index) in row.entries" :key="index">{{ fmt(entry?.[activeMetric], 3) }}</td><td v-if="comparable">{{ fmt(row.delta, 3) }}</td></tr></tbody>
      </table></div>
    </details>
  </div>
  <p v-else class="workbench-empty">当前批次尚无街镇扩张数据。</p>
</template>
