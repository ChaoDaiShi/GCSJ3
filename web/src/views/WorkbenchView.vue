<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { BarChart3, ChartScatter, GitCompareArrows, Grid2X2, Images, RefreshCw } from '@lucide/vue'
import { useRoute, useRouter } from 'vue-router'
import AccuracyPanel from '../components/AccuracyPanel.vue'
import LandCoverComparison from '../components/LandCoverComparison.vue'
import LandSelector from '../components/LandSelector.vue'
import ModelDrivers from '../components/ModelDrivers.vue'
import { useLandStore } from '../stores/land'
import { storeToRefs } from 'pinia'
import ExpansionPanel from '../components/ExpansionPanel.vue'
import { animateIn, animateOut, cancelMotion } from '../motion'
import { comparisonIssues } from '../services/comparison'
import { useReleaseStore } from '../stores/release'

const deliveryTabs = [
  { id: 'accuracy', name: '交付精度', icon: Grid2X2 },
  { id: 'expansion', name: '街镇扩张', icon: BarChart3 },
  { id: 'drivers', name: '驱动因素', icon: ChartScatter },
  { id: 'maps', name: '交付分类图', icon: Images },
] as const
const route = useRoute()
const router = useRouter()
const release = useReleaseStore()
const land = useLandStore()
const { accuracy, loading, error, year, methods } = storeToRefs(land)
const tabs = computed(() => [{ id: 'models' as const, name: '算法对比', icon: GitCompareArrows }, ...deliveryTabs])
const active = computed(() => tabs.value.find(tab => tab.id === route.query.tab) ?? tabs.value[0])
const years = computed(() => release.manifest?.years ?? [1992, 2021])
const rows = computed(() => accuracy.value?.evaluations.filter(row => row.year === year.value && row.resolution_m === 30) ?? [])
const runId = computed(() => release.manifest?.run_id ?? '')
const mapErrors = ref<string[]>([])
const mapEntries = computed(() => methods.value.map((method) => ({
  method, map: method.maps.find((item) => item.year === year.value),
})))
const issues = computed(() => methods.value.length === 2 ? comparisonIssues(methods.value[0]!, methods.value[1]!) : [])
const subtitles = {
  models: '选择年份，比较算法对同一批人工标注地块的分类结果。',
  accuracy: '查看模型的总体精度、类别混淆与留出样本分布。',
  expansion: '按街镇和指标筛选，查看扩张排名与街镇差异。',
  drivers: '比较两种算法下的地理探测器结果，以及街镇扩张与起始条件的相关性。',
  maps: '切换观测年份，核对各方案的地类空间分布。',
}

watch(years, (items) => { if (!items.includes(year.value)) year.value = items[1]! })
watch([year, runId, () => land.ids], () => { mapErrors.value = [] })

function switchTab(id: typeof tabs.value[number]['id']) {
  if (active.value.id !== id) void router.push({ query: { ...route.query, tab: id } })
}

function navigateTabs(event: KeyboardEvent, index: number) {
  const count = tabs.value.length
  const target = event.key === 'ArrowLeft' ? (index + count - 1) % count
    : event.key === 'ArrowRight' ? (index + 1) % count
    : event.key === 'Home' ? 0 : event.key === 'End' ? count - 1 : null
  if (target === null) return
  event.preventDefault()
  const id = tabs.value[target]!.id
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
        <p>{{ years.join(' — ') }} <span>·</span> {{ active.id === 'models' ? '四类土地覆盖 · ' + rows.length + ' 种方案' : methods.map(item => item.model_name).join(' / ') }}</p>
      </div>
      <button class="hero-refresh" :disabled="release.loading || loading" @click="release.refresh()"><RefreshCw :size="16" :class="{ spinning: release.loading || loading }" /> 刷新成果</button>
    </header>

    <div v-if="release.manifest?.data_origin === 'mock'" class="workbench-notice">联调示例数据，仅用于界面和接口验证。</div>
    <div v-else-if="issues.length" class="workbench-notice">{{ issues.join('；') }}。两套方案分别展示。</div>

    <div v-if="release.manifest?.resources.accuracy?.status === 'ready'" class="workbench-links">
      <RouterLink to="/comparison">四类算法与分辨率对比 →</RouterLink>
      <RouterLink to="/transitions">地类转移 →</RouterLink>
      <RouterLink to="/terrain">地形与洪涝 →</RouterLink>
      <RouterLink to="/landscape">耕地与景观 →</RouterLink>
      <RouterLink v-if="release.manifest.resources.impervious?.status === 'ready'" to="/impervious">不透水面算法对比 →</RouterLink>
    </div>
    <div class="workbench-tabs" role="tablist" aria-label="分析专题">
      <button v-for="(tab, index) in tabs" :id="`tab-${tab.id}`" :key="tab.id" type="button" role="tab"
        :aria-selected="active.id === tab.id" :aria-controls="`panel-${tab.id}`" :tabindex="active.id === tab.id ? 0 : -1"
        @click="switchTab(tab.id)" @keydown="navigateTabs($event, index)">
        <component :is="tab.icon" :size="17" :stroke-width="1.75" />{{ tab.name }}
      </button>
    </div>

    <LandSelector v-if="active.id !== 'models' || (!loading && methods.length !== 2)" pair />
    <Transition mode="out-in" :css="false" @enter="animateIn" @leave="animateOut" @enter-cancelled="cancelMotion">
      <section :id="`panel-${active.id}`" :key="active.id" class="workbench-panel" role="tabpanel" :aria-labelledby="`tab-${active.id}`">
        <header class="workbench-panel-heading">
          <div><h2>{{ active.name }}</h2><p>{{ subtitles[active.id] }}</p></div>
          <div v-if="active.id === 'models' || active.id === 'accuracy' || active.id === 'maps'" class="segmented" aria-label="观测年份">
            <button v-for="item in years" :key="item" :class="{ selected: year === item }" :aria-pressed="year === item" @click="year = item">{{ item }}</button>
          </div>
        </header>

        <div v-if="active.id === 'models'" class="classifier-page">
          <p v-if="loading" role="status">正在读取分类成果…</p>
          <p v-else-if="error" role="alert">{{ error }}</p>
          <LandCoverComparison v-else-if="methods.length === 2" :rows="rows" :pairs="accuracy?.pairs?.[year + '/30']" :metrics-csv="accuracy?.metrics_csv" />
        </div>
        <p v-else-if="loading || release.loading" class="workbench-empty" role="status">正在读取成果…</p>
        <p v-else-if="error" class="workbench-empty" role="alert">{{ error }}</p>
        <p v-else-if="methods.length !== 2" class="workbench-empty">请选择有两期成果的分类算法。</p>
        <AccuracyPanel v-else-if="active.id === 'accuracy'" :key="land.ids.join()" :methods="methods" :run-id="runId"
          :online="false" v-model:year="year" />
        <ExpansionPanel v-else-if="active.id === 'expansion'" :methods="methods" :run-id="runId" :live="false" />
        <ModelDrivers v-else-if="active.id === 'drivers'" />
        <p v-else-if="!mapEntries.some(entry => entry.map)" class="workbench-empty">当前批次暂无 {{ year }} 年分类图。</p>
        <div v-else class="chart-grid">
          <article v-for="{ method, map } in mapEntries" :key="method.id" class="chart-card">
            <header><h3>{{ method.model_name }}</h3><p>{{ year }} 年土地覆被 · 30 米</p></header>
            <div v-if="map && !mapErrors.includes(method.id)" class="classification-image">
              <img :key="map.path" :src="assetUrl(map.path)" :alt="`${method.model_name} ${year} 年土地覆被分类图`" @error="mapErrors.push(method.id)" />
            </div>
            <p v-else class="chart-empty-message">{{ map ? '分类图读取失败。' : '当前年份暂无分类图。' }}</p>
            <div v-if="map" class="classification-legend"><span v-for="item in map.legend" :key="item.name"><i :style="{ background: item.color }"></i>{{ item.name }}</span></div>
            <a v-if="land.analysis" :href="assetUrl(land.analysis.models[method.id].files[String(year)])" class="text-link" download>下载本期 GeoTIFF</a>
          </article>
        </div>
      </section>
    </Transition>
  </div>
</template>
