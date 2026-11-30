<script setup lang="ts">
import { computed } from 'vue'
import { ArrowRight, BarChart3 } from '@lucide/vue'
import { RouterLink } from 'vue-router'
import ChartFigure from '../components/ChartFigure.vue'
import MapCanvas from '../components/MapCanvas.vue'
import { fmt, percent } from '../chartOptions'
import { districtLandUse } from '../expansionCharts'
import { useReleaseData } from '../services/useReleaseData'
import { useReleaseStore } from '../stores/release'
import type { MethodComparisonData } from '../types/api'

const release = useReleaseStore()
const { data, loading, error } = useReleaseData<MethodComparisonData>('method_comparison')
const method = computed(() => data.value?.methods.find((item) => item.id === 'baseline'))
const expansion = computed(() => method.value?.expansion)
const years = computed<[number, number]>(() => release.manifest?.years ?? [1992, 2021])
const latestScore = computed(() => method.value?.accuracy.find((score) => score.year === years.value[1]))
const districtOption = computed(() => districtLandUse(expansion.value?.district, years.value))
</script>

<template>
  <div class="page-wrap workbench">
    <header class="workbench-hero overview-hero">
      <div class="hero-copy">
        <p class="hero-context">成都市 · {{ years.join(' — ') }}</p>
        <h1>新都区城市扩张分析</h1>
        <p>土地覆被分类、精度评价与街镇建设用地变化</p>
      </div>
      <RouterLink class="hero-refresh hero-link" to="/comparison"><BarChart3 :size="17" />进入分析工作台<ArrowRight :size="16" /></RouterLink>
    </header>
    <p v-if="release.manifest?.data_origin === 'mock'" class="workbench-notice">联调示例数据，仅用于界面和接口验证。</p>
    <p v-else-if="release.manifest?.profile === 'accuracy-archive'" class="workbench-notice">历史成果批次 · 精度为同源规则下的内部一致性评价。</p>

    <div v-if="expansion || latestScore" class="stat-grid overview-stats">
      <article class="stat-card"><h3>全区建设用地净增</h3><div class="stat-value"><strong>{{ fmt(expansion?.district.net_km2) }}</strong><span>km²</span></div></article>
      <article class="stat-card" data-tone="orange"><h3>全区年均扩张强度</h3><div class="stat-value"><strong>{{ fmt(expansion?.district.annual_intensity_pct, 3) }}</strong><span>%/年</span></div></article>
      <article class="stat-card" data-tone="teal"><h3>{{ years[1] }} 年总体分类精度</h3><div class="stat-value"><strong>{{ percent(latestScore?.oa) }}</strong></div></article>
    </div>

    <div class="chart-grid overview-grid">
      <article class="chart-card overview-map">
        <header class="panel-toolbar"><div><h3>研究区区位</h3><p>成都市新都区</p></div><RouterLink to="/map" class="text-button">查看地图 <ArrowRight :size="14" /></RouterLink></header>
        <div class="overview-map-frame"><MapCanvas compact /></div>
      </article>
      <ChartFigure v-if="districtOption" title="全区建设用地构成" note="同一观测范围内的持续、减少和新增面积" tone="teal" :option="districtOption" :height="328">
        <template #actions><RouterLink to="/expansion" class="text-button">查看街镇 <ArrowRight :size="14" /></RouterLink></template>
      </ChartFigure>
      <p v-else class="workbench-empty">{{ loading ? '正在读取统计…' : error || '建设用地构成尚未发布。' }}</p>
    </div>
  </div>
</template>
