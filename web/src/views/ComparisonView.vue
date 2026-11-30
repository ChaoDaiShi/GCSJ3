<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { BarChart3, ChartScatter, Grid2X2, Images, RefreshCw } from '@lucide/vue'
import { useRoute, useRouter } from 'vue-router'
import AccuracyPanel from '../components/AccuracyPanel.vue'
import AssociationPanel from '../components/AssociationPanel.vue'
import DriverPanel from '../components/DriverPanel.vue'
import ExpansionPanel from '../components/ExpansionPanel.vue'
import { animateIn, animateOut, cancelMotion } from '../motion'
import { comparisonIssues } from '../services/comparison'
import { useReleaseData } from '../services/useReleaseData'
import { useAnalysis } from '../services/useAnalysis'
import { useReleaseStore } from '../stores/release'
import type { AnalysisOptions, MethodComparisonData, MethodId } from '../types/api'

const tabs = [
  { id: 'accuracy', name: '分类精度', icon: Grid2X2 },
  { id: 'expansion', name: '街镇扩张', icon: BarChart3 },
  { id: 'drivers', name: '驱动因素', icon: ChartScatter },
  { id: 'maps', name: '分类图对照', icon: Images },
] as const
const route = useRoute()
const router = useRouter()
const release = useReleaseStore()
const { data, loading, error } = useReleaseData<MethodComparisonData>('method_comparison')
const active = computed(() => tabs.find((tab) => tab.id === route.query.tab) ?? tabs[0])
const methods = computed(() => ['baseline', 'optimized'].flatMap((id) => data.value?.methods.find((item) => item.id === id) ?? []))
const archive = computed(() => release.manifest?.profile === 'accuracy-archive')
const years = computed(() => release.manifest?.years ?? [1992, 2021])
const year = ref(years.value[1]!)
const runId = computed(() => release.manifest?.run_id ?? '')
const analysisVersion = computed(() => release.manifest?.analysis_version ?? 0)
const { result: options, loading: optionsLoading, error: optionsError, execute: fetchOptions, reset: resetOptions } =
  useAnalysis<AnalysisOptions>('options', () => runId.value)
const driverMode = ref<'towns' | 'grid'>('towns')
const hasAssociations = computed(() => options.value?.methods.some((method) => method.association_factors?.length))
const mapErrors = ref<MethodId[]>([])
const mapEntries = computed(() => methods.value.map((method) => ({
  method, map: method.maps.find((item) => item.year === year.value),
})))
const issues = computed(() => methods.value.length === 2 ? comparisonIssues(methods.value[0]!, methods.value[1]!) : [])
const subtitles = {
  accuracy: '查看模型的总体精度、类别混淆与留出样本分布。',
  expansion: '按街镇和指标筛选，查看扩张排名与街镇差异。',
  drivers: '按街镇或网格选择特征，查看后端重算的相关性与空间解释力。',
  maps: '切换观测年份，核对各方案的地类空间分布。',
}

watch(years, (items) => { if (!items.includes(year.value)) year.value = items[1]! })
watch([year, runId], () => { mapErrors.value = [] })
watch([() => release.apiBase, () => release.manifest], () => {
  resetOptions()
  if (runId.value && analysisVersion.value >= 1) void fetchOptions()
}, { immediate: true })

function switchTab(id: typeof tabs[number]['id']) {
  if (active.value.id !== id) void router.push({ query: { ...route.query, tab: id } })
}

function navigateTabs(event: KeyboardEvent, index: number) {
  const target = event.key === 'ArrowLeft' ? (index + tabs.length - 1) % tabs.length
    : event.key === 'ArrowRight' ? (index + 1) % tabs.length
    : event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1 : null
  if (target === null) return
  event.preventDefault()
  const id = tabs[target]!.id
  switchTab(id)
  document.getElementById(`tab-${id}`)?.focus()
}

function assetUrl(path: string) {
  return new URL(path.replace(/^\/+/, ''), release.apiBase).toString()
}
</script>

<template>
  <div class="page-wrap workbench">
    <header class="workbench-hero">
      <div class="hero-copy">
        <p class="hero-context">新都区 · 土地覆被与城市扩张</p>
        <h1>分析工作台</h1>
        <p>{{ years.join(' — ') }} <span>·</span> {{ methods.length ? methods.map(item => item.model_name).join(' / ') : '遥感分类与空间统计' }}</p>
      </div>
      <button class="hero-refresh" :disabled="release.loading || loading" @click="release.refresh()"><RefreshCw :size="16" :class="{ spinning: release.loading || loading }" /> 刷新成果</button>
    </header>

    <div v-if="release.manifest?.data_origin === 'mock'" class="workbench-notice">联调示例数据，仅用于界面和接口验证。</div>
    <div v-else-if="archive" class="workbench-notice">历史成果批次 · 精度为同源规则下的内部一致性评价。当前仅发布一套分类结果。</div>
    <div v-else-if="issues.length" class="workbench-notice">{{ issues.join('；') }}。两套方案分别展示。</div>

    <div class="workbench-tabs" role="tablist" aria-label="分析专题">
      <button v-for="(tab, index) in tabs" :id="`tab-${tab.id}`" :key="tab.id" type="button" role="tab"
        :aria-selected="active.id === tab.id" :aria-controls="`panel-${tab.id}`" :tabindex="active.id === tab.id ? 0 : -1"
        @click="switchTab(tab.id)" @keydown="navigateTabs($event, index)">
        <component :is="tab.icon" :size="17" :stroke-width="1.75" />{{ tab.name }}
      </button>
    </div>

    <Transition mode="out-in" :css="false" @enter="animateIn" @leave="animateOut" @enter-cancelled="cancelMotion">
      <section :id="`panel-${active.id}`" :key="active.id" class="workbench-panel" role="tabpanel" :aria-labelledby="`tab-${active.id}`">
        <header class="workbench-panel-heading">
          <div><h2>{{ active.name }}</h2><p>{{ subtitles[active.id] }}</p></div>
          <div v-if="active.id === 'accuracy' || active.id === 'maps'" class="segmented" aria-label="观测年份">
            <button v-for="item in years" :key="item" :class="{ selected: year === item }" :aria-pressed="year === item" @click="year = item">{{ item }}</button>
          </div>
        </header>

        <p v-if="loading || release.loading" class="workbench-empty" role="status">正在读取成果…</p>
        <p v-else-if="error" class="workbench-empty" role="alert">{{ error }}</p>
        <p v-else-if="!methods.length" class="workbench-empty">当前尚无已发布的分析成果。</p>
        <AccuracyPanel v-else-if="active.id === 'accuracy'" :key="runId" :methods="methods" :run-id="runId"
          :online="analysisVersion >= 2" v-model:year="year" />
        <ExpansionPanel v-else-if="active.id === 'expansion'" :key="runId" :methods="methods" :run-id="runId" :live="analysisVersion >= 1" />
        <template v-else-if="active.id === 'drivers'">
          <div v-if="hasAssociations" class="mode-switch segmented" aria-label="分析空间层级">
            <button :class="{ selected: driverMode === 'towns' }" :aria-pressed="driverMode === 'towns'" @click="driverMode = 'towns'">街镇指标关联</button>
            <button :class="{ selected: driverMode === 'grid' }" :aria-pressed="driverMode === 'grid'" @click="driverMode = 'grid'">网格因子探测</button>
          </div>
          <Transition mode="out-in" :css="false" @enter="animateIn" @leave="animateOut" @enter-cancelled="cancelMotion">
            <AssociationPanel v-if="hasAssociations && options && driverMode === 'towns'" :key="`${runId}-towns`"
              :methods="methods" :run-id="runId" :options="options" />
            <DriverPanel v-else :key="runId" :methods="methods" :run-id="runId" :options="options"
              :options-loading="optionsLoading" :options-error="optionsError" />
          </Transition>
        </template>
        <p v-else-if="!mapEntries.some(entry => entry.map)" class="workbench-empty">当前批次暂无 {{ year }} 年分类图。</p>
        <div v-else class="chart-grid">
          <article v-for="{ method, map } in mapEntries" :key="method.id" class="chart-card">
            <header><h3>{{ method.model_name }}</h3><p>{{ year }} 年土地覆被</p></header>
            <div v-if="map && !mapErrors.includes(method.id)" class="classification-image">
              <img :key="map.path" :src="assetUrl(map.path)" :alt="`${method.model_name} ${year} 年土地覆被分类图`" @error="mapErrors.push(method.id)" />
            </div>
            <p v-else class="chart-empty-message">{{ map ? '分类图读取失败。' : '当前年份暂无分类图。' }}</p>
            <div v-if="map" class="classification-legend"><span v-for="item in map.legend" :key="item.name"><i :style="{ background: item.color }"></i>{{ item.name }}</span></div>
          </article>
        </div>
      </section>
    </Transition>
  </div>
</template>
