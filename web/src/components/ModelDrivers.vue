<script setup lang="ts">
import { computed, ref } from 'vue'
import { useLandStore } from '../stores/land'
import { driverBars, driverInteractions, driverScatter, expansionMetrics, factorLabel, fmt, interactionLabel } from '../chartOptions'
import { associationFactors, associationMatrix, associationScatter } from '../expansionCharts'
import type { AssociationFactor, DriverQuery, ExpansionMetric } from '../types/api'
import ChartFigure from './ChartFigure.vue'

const land = useLandStore()
const mode = ref<'grid' | 'towns'>('grid')
const axis = ref('river_distance')
const metric = ref<ExpansionMetric>('annual_intensity_pct')
const factor = ref<AssociationFactor>('built_1992_km2')
const factors = computed(() => Object.keys(land.current!.drivers.grid_values))
// 两幅图共享刻度，避免柱长随单张图的最大值变化。
const maximum = computed(() => Math.ceil(Math.max(...land.methods.flatMap(m => m.drivers.map(d => d.q))) * 10) / 10)
const plots = computed(() => land.methods.map(method => {
  const model = land.analysis!.models[method.id]
  const d = model.drivers
  const points: DriverQuery = {
    status: 'computed', method: method.id, selected: factors.value,
    n: d.sample_count, interactions: d.interactions, scatter_factor: axis.value,
    scatter: d.grid_ids.map((grid, i) => [d.grid_values[axis.value][i], d.added_share_pct[i], grid]),
  }
  const towns = model.associations[metric.value]
  const selected = towns.analyses.find(item => item.factor === factor.value)!
  return {
    id: method.id, title: method.model_name, driver: d,
    bars: driverBars(method.drivers, maximum.value), interaction: driverInteractions(points), scatter: driverScatter(points, true),
    towns, correlations: associationMatrix(towns), selected, townScatter: associationScatter(selected, metric.value, null),
  }
}))
</script>

<template>
  <div class="panel-stack">
    <div class="panel-toolbar">
      <div class="segmented" aria-label="分析空间层级">
        <button v-for="item in (['grid','towns'] as const)" :key="item" :class="{ selected: mode === item }"
                :aria-pressed="mode === item" @click="mode = item">{{ item === 'grid' ? '网格因子探测' : '街镇指标关联' }}</button>
      </div>
      <label v-if="mode === 'grid'">散点横轴
        <select v-model="axis" aria-label="散点横轴"><option v-for="key in factors" :key="key" :value="key">{{ factorLabel(key) }}</option></select>
      </label>
      <div v-else class="control-row">
        <label>扩张指标<select v-model="metric" aria-label="扩张指标"><option v-for="(value,key) in expansionMetrics" :key="key" :value="key">{{ value.label }}</option></select></label>
        <label>街镇特征<select v-model="factor" aria-label="街镇特征"><option v-for="(value,key) in associationFactors" :key="key" :value="key">{{ value.name }}</option></select></label>
      </div>
    </div>
    <p class="chart-note">{{ mode === 'grid' ? '以 500 米格网内新增建设占共同有效面积的比例为因变量。有效覆盖至少 80%，按五级分位数分层，置换 199 次。q 越高，该因子的分层越能解释空间差异。' : '以九街镇为样本。Pearson 衡量线性相关，Spearman 衡量排序相关。有效覆盖率用于检查缺测的影响。' }} 统计关联不代表因果关系。</p>
    <div class="chart-grid">
      <section v-for="p in plots" :key="p.id" class="panel-stack model-drivers">
        <h3>{{ p.title }}</h3>
        <template v-if="mode === 'grid'">
          <div class="driver-key">{{ p.driver.sample_count.toLocaleString('zh-CN') }} 个格网 · 解释力最高的因子为{{ factorLabel(p.driver.factors[0].factor) }}，q = {{ fmt(p.driver.factors[0].q, 4) }}</div>
          <ChartFigure title="单因子解释力" :label="p.title + '单因子解释力'" :option="p.bars" :height="220" />
          <ChartFigure title="双因子联合解释力" :option="p.interaction" :height="305" />
          <ChartFigure :title="factorLabel(axis) + '与新增建设占比'" :option="p.scatter" :height="270" />
          <details class="analysis-details">
            <summary>查看交互探测数值</summary>
            <div class="data-table-wrap"><table class="data-table">
              <thead><tr><th>组合</th><th>联合 q</th><th>交互类型</th></tr></thead>
              <tbody><tr v-for="r in p.driver.interactions" :key="r.first + r.second">
                <td>{{ factorLabel(r.first) }} × {{ factorLabel(r.second) }}</td><td>{{ fmt(r.q,4) }}</td><td>{{ interactionLabel(r.type) }}</td>
              </tr></tbody>
            </table></div>
          </details>
        </template>
        <template v-else>
          <div class="driver-key">{{ p.towns.n }} 个街镇 · Pearson r = {{ fmt(p.selected.pearson, 3) }} · Spearman ρ = {{ fmt(p.selected.spearman, 3) }}</div>
          <ChartFigure v-if="p.correlations" title="街镇相关系数" :option="p.correlations" :height="250" />
          <ChartFigure :title="associationFactors[factor].name + '与' + expansionMetrics[metric].label" :option="p.townScatter" :height="280" />
        </template>
        <RouterLink class="text-link" :to="{path:'/drivers',query:{model:p.id}}">查看 {{ p.title }} 的分层与显著性 →</RouterLink>
      </section>
    </div>
  </div>
</template>

<style scoped>
.model-drivers { min-width:0; }
h3 { margin:0; font-size:16px; }
.driver-key { font-size:14px; color:#1b5e47; border-left:3px solid #36826b; padding-left:10px; line-height:1.65; }
label { display:flex; align-items:center; flex-wrap:wrap; gap:7px; font-size:13px; }
select { padding:7px; font:inherit; border:1px solid #c7d6ce; border-radius:6px; background:white; }
</style>
