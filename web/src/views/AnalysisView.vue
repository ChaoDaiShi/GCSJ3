<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute } from 'vue-router'
import { Database, Download, FileWarning } from '@lucide/vue'
import { useReleaseStore } from '../stores/release'
import { useLandStore } from '../stores/land'
import { useReleaseData } from '../services/useReleaseData'
import { resourceUrl } from '../services/api'
import { landModelNames } from '../services/modelInputs'
import type { AccuracyEvaluation } from '../types/api'
import LandCoverComparison from '../components/LandCoverComparison.vue'
import LandSelector from '../components/LandSelector.vue'
import ComparisonNav from '../components/ComparisonNav.vue'
import TopicResults from '../components/TopicResults.vue'

const route = useRoute()
const release = useReleaseStore()
const land = useLandStore()
const resource = computed(() => String(route.meta.resource))
const { data: policies } = useReleaseData<Record<string, unknown>>('policies')
const loading = computed(() => land.loading || release.loading)
const ready = computed(() => !!land.current && !!land.accuracy)
const resourceError = computed(() => land.error || release.error)
const transitionScores = computed(() => land.scores)
const transitionCsv = computed(() => land.current?.files.transitions)
const data = computed<Record<string, unknown> | null>(() => {
  const model = land.current
  if (!model) return null
  switch (resource.value) {
    case 'accuracy': return land.accuracy as Record<string, unknown>
    case 'transitions': return { units: model.terrain.units, rows: land.accuracy?.change_by_model?.[land.model] }
    case 'terrain': return { ...model.terrain, flood: model.flood }
    case 'landscape': return model.landscape
    case 'drivers': return model.drivers
    case 'expansion': return model.expansion
    case 'policies': return policies.value
    default: return null
  }
})
const expansionRows = computed(() => land.current?.expansion.townships ?? [])
const districtComparison = computed(() => land.options.map(row => ({
  id: row.model_id, ...land.analysis!.models[row.model_id].expansion.district,
})).sort((a, b) => b.net_km2! - a.net_km2!))
const gridKey = (row: AccuracyEvaluation) => row.year + '/' + row.resolution_m
const evaluations = computed(() => land.accuracy?.evaluations ?? [])
const evaluatedGrids = computed(() => [...new Set(evaluations.value.map(gridKey))])
const preview15 = ref(false)
const accuracyGrid = computed({
  get: () => preview15.value ? '2021/15' : land.year + '/30',
  set: (key: string) => {
    preview15.value = key === '2021/15'
    land.year = Number(key.split('/')[0])
  },
})
const accuracyRows = computed(() => evaluations.value.filter(row => gridKey(row) === accuracyGrid.value))
const accuracyPairs = computed(() => land.accuracy?.pairs?.[accuracyGrid.value])
type Sensitivity = {
  year: number
  stacking_18: { oa: number; group_equal_oa: number }
  stacking_22: { oa: number; group_equal_oa: number }
  stacking_22_crf: { oa: number; group_equal_oa: number }
}
const featureAudit = computed(() => (data.value?.sensitivity as Sensitivity[] | undefined)
  ?.find(row => `${row.year}/30` === accuracyGrid.value))
const percent = (value: number | null) => value === null ? '—' : (value * 100).toFixed(2) + '%'

const descriptions: Record<string, string> = {
  expansion: '比较区级与九街镇 1992—2021 年建设用地面积、净变化与年均扩张强度。',
  accuracy: '查看本轮空间分组留出评价，按年份和分辨率对照模型与逐类精度。',
  transitions: '追踪四类地物在共同有效范围内的面积转移与街镇差异。',
  drivers: '对比高程、坡度、地形湿度与河距的地理探测器 q 值和交互作用。',
  terrain: '分析新增建设的地形分布、水系缓冲区暴露与建设用地面积重心。',
  landscape: '查看耕地转出、农田参考范围与景观斑块格局变化。',
  policies: '沿政策时间轴检查规划事件及功能区空间叠加统计。',
}
const title = computed(() => String(route.meta.title || '专题分析'))
const formatNumber = (value: unknown, digits = 2) => typeof value === 'number' ? value.toFixed(digits) : '—'
</script>

<template>
  <div class="page-wrap analysis-page" :class="{ 'classifier-page': resource === 'accuracy' }">
    <template v-if="resource === 'accuracy'">
      <ComparisonNav active="land" />
      <div class="compare-bar">
        <h1>四类土地覆盖 · 算法对比</h1>
        <select v-if="evaluatedGrids.length" v-model="accuracyGrid" aria-label="评价网格">
          <option v-for="grid in evaluatedGrids" :key="grid" :value="grid">{{ grid.replace('/', ' 年 · ') }} m</option>
        </select>
      </div>
    </template>
    <template v-else>
      <div class="analysis-header"><div><h1>{{ title }}</h1><p class="page-subtitle">{{ descriptions[resource] }}</p></div>
        <div class="analysis-batch"><span class="status-led" :class="{ 'status-led-on': ready }"></span><span>{{ release.manifest?.run_id || '等待成果批次' }}</span></div>
      </div>
    </template>
    <div v-if="release.manifest?.data_origin === 'mock'" class="comparison-notice">当前为联调示例数据，不代表真实研究结论。</div>
    <section v-if="ready && data" :class="{ 'analysis-data': resource !== 'accuracy' }">
      <div v-if="resource !== 'accuracy' && land.current" class="transition-method">
        <LandSelector :label="resource === 'transitions' ? '地类转移模型' : '分类算法'" />
        <a v-if="resource === 'transitions' && transitionCsv" class="text-link" :href="resourceUrl(transitionCsv)" download>
          <Download :size="15" /> 下载全区及九街镇转移表
        </a>
        <a v-else class="text-link" :href="resourceUrl(resource === 'expansion' ? land.current.files.expansion : land.current.files.topics)" download>
          <Download :size="15" /> {{ resource === 'expansion' ? '下载全区及九街镇扩张表' : '下载当前模型专题数据' }}
        </a>
        <p class="transition-scores">30 米 · 全区测试集正确率
          <span v-for="row in transitionScores" :key="row.year" :class="{ 'under-target': row.oa != null && row.oa <= 0.75 }">
            {{ row.year }} 年 {{ percent(row.oa) }}<template v-if="row.oa != null && row.oa <= 0.75">（未超过 75% 参考线）</template>
          </span>
          图上建设用地净变化 {{ formatNumber(land.current.expansion.district.net_km2) }} km²
        </p>
        <p v-if="resource === 'policies'" class="topic-note">上方为所选模型的全区统计。事件日期和来源独立于分类算法，现有数据无法估算政策效果。</p>
      </div>
      <template v-if="resource === 'accuracy'">
        <LandCoverComparison :rows="accuracyRows" :pairs="accuracyPairs" :metrics-csv="data.metrics_csv as string | undefined" />
        <details v-if="featureAudit" class="compare-panel">
          <summary>查看集成模型加入地形、水文和空间后处理后的变化</summary>
          <p class="topic-note">固定对象、空间训练折、留出地块及模型设置。地块等权 OA 先分别计算各留出组的 OA，再取平均。</p>
          <div class="data-table-wrap"><table class="data-table"><thead><tr><th>同批次配置</th><th>像元 OA</th><th>地块等权 OA</th></tr></thead>
            <tbody>
              <tr><td>18 维光谱与纹理，CRF 前</td><td>{{ percent(featureAudit.stacking_18.oa) }}</td><td>{{ percent(featureAudit.stacking_18.group_equal_oa) }}</td></tr>
              <tr><td>22 维（加入地形水文），CRF 前</td><td>{{ percent(featureAudit.stacking_22.oa) }}</td><td>{{ percent(featureAudit.stacking_22.group_equal_oa) }}</td></tr>
              <tr><td>22 维，CRF 后</td><td>{{ percent(featureAudit.stacking_22_crf.oa) }}</td><td>{{ percent(featureAudit.stacking_22_crf.group_equal_oa) }}</td></tr>
            </tbody>
          </table></div>
        </details>
      </template>
      <template v-else-if="resource === 'expansion'">
        <div class="data-summary">
          <div><span>统计周期</span><strong>{{ data.elapsed_years || 29 }}<small> 年</small></strong></div>
          <div><span>街镇单元</span><strong>{{ expansionRows.length }}<small> 个</small></strong></div>
          <div><span>区级净变化</span><strong>{{ formatNumber((data.district as Record<string, unknown> | undefined)?.net_km2) }}<small> km²</small></strong></div>
          <div><span>年度扩张强度</span><strong>{{ formatNumber((data.district as Record<string, unknown> | undefined)?.annual_intensity_pct, 3) }}<small> %/年</small></strong></div>
        </div>
        <div class="data-table-wrap"><table class="data-table"><thead><tr><th>统计单元</th><th>辖区面积 km²</th><th>可比面积 km²</th><th>有效覆盖</th><th>新增 km²</th><th>减少 km²</th><th>净变化 km²</th><th>年均强度 %</th></tr></thead><tbody>
          <tr v-for="row in [land.current!.expansion.district, ...expansionRows]" :key="row.unit_id">
            <td><b>{{ row.name }}</b><small>{{ {district:'区级汇总',street:'街道',town:'镇'}[row.unit_type] }}</small></td>
            <td>{{ formatNumber(row.total_area_km2) }}</td><td>{{ formatNumber(row.comparable_area_km2) }}</td>
            <td>{{ percent(row.valid_ratio) }}</td><td>{{ formatNumber(row.added_km2) }}</td><td>{{ formatNumber(row.lost_km2) }}</td>
            <td :class="{ 'positive-value': row.net_km2! > 0, 'negative-value': row.net_km2! < 0 }">{{ formatNumber(row.net_km2) }}</td>
            <td>{{ formatNumber(row.annual_intensity_pct, 3) }}</td>
          </tr>
        </tbody></table></div>
        <p class="topic-note">年均扩张强度 = 建设用地净变化 ÷ 辖区总面积 ÷ 29 年 × 100%。切换算法可查看同一街镇的变化差异。</p>
        <details class="model-sensitivity">
          <summary>比较全部 {{ districtComparison.length }} 种算法的区级面积</summary>
          <p class="topic-note">按图上净变化排序。点击算法切换上方统计。面积差异反映了结果对分类方案的敏感性，不能用于判断哪个方案更准确。</p>
          <div class="data-table-wrap"><table class="data-table">
            <thead><tr><th>算法</th><th>1992 建设 km²</th><th>2021 建设 km²</th><th>净变化 km²</th><th>年均强度 %</th></tr></thead>
            <tbody><tr v-for="item in districtComparison" :key="item.id" :class="{active:land.model === item.id}">
              <td><button @click="land.model = item.id">{{ landModelNames[item.id] }}</button></td>
              <td>{{ formatNumber(item.built_1992_km2) }}</td><td>{{ formatNumber(item.built_2021_km2) }}</td>
              <td>{{ formatNumber(item.net_km2) }}</td><td>{{ formatNumber(item.annual_intensity_pct,3) }}</td>
            </tr></tbody>
          </table></div>
        </details>
      </template>
      <template v-else>
        <TopicResults :key="resource" :topic="resource" :payload="data" />
      </template>
    </section>
    <section v-else class="analysis-empty">
      <div class="empty-grid"><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i></div>
      <div class="empty-content">
        <div class="empty-file-icon"><component :is="ready ? Database : FileWarning" :size="23" /></div>
        <span class="section-kicker">{{ resource }}.json</span>
        <h2>{{ loading ? '正在读取专题数据…' : '当前模型没有可用的专题结果' }}</h2>
        <p>{{ resourceError || '使用两期均已发布的 30 米分类结果进行分析。' }}</p>
        <LandSelector v-if="!loading" />
        <button class="outline-button" @click="release.refresh()">刷新发布状态 <ArrowRight :size="14" /></button>
      </div>
    </section>

  </div>
</template>
