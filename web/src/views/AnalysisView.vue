<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ArrowRight, Database, FileWarning } from '@lucide/vue'
import { useReleaseStore } from '../stores/release'
import { getResourceEnvelope } from '../services/api'
import type { AccuracyEvaluation } from '../types/api'
import TopicResults from '../components/TopicResults.vue'

const route = useRoute()
const release = useReleaseStore()
const resource = computed(() => String(route.meta.resource || ''))
const refData = computed(() => release.manifest?.resources?.[resource.value])
const ready = computed(() => release.manifest?.release_state === 'published' && refData.value?.status === 'ready')
const data = ref<Record<string, unknown> | null>(null)
const loading = ref(false)
const resourceError = ref<string | null>(null)
const expansionRows = computed(() => Array.isArray(data.value?.townships) ? data.value.townships as Record<string, unknown>[] : [])
const accuracyGrid = ref('2021/30')
const evaluations = computed(() => (data.value?.evaluations as AccuracyEvaluation[] | undefined) || [])
const gridKey = (row: AccuracyEvaluation) => `${row.year}/${row.resolution_m}`
const evaluatedGrids = computed(() => [...new Set(evaluations.value.map(gridKey))])
const accuracyRows = computed(() => evaluations.value.filter(row => gridKey(row) === accuracyGrid.value))
const sameHoldout = computed(() => new Set(accuracyRows.value.map(row => row.holdout_id)).size === 1)
const classNames = ['建设用地', '耕地', '林草', '水体']
const modelNames: Record<string, string> = {
  svm_6band: '像元 SVM', rf_indices: '像元随机森林', stacking_before_crf: '对象 Stacking',
  obia_stacking: '对象 Stacking + DenseCRF',
}
type Sensitivity = {
  year: number
  stacking_18: { oa: number; group_equal_oa: number }
  stacking_22: { oa: number; group_equal_oa: number }
  stacking_22_crf: { oa: number; group_equal_oa: number }
}
type AreaSensitivity = {
  pre_crf: { net_km2: number }
  post_crf: { net_km2: number }
  prior_delivery: { net_km2: number }
}
const featureAudit = computed(() => (data.value?.sensitivity as Sensitivity[] | undefined)
  ?.find(row => `${row.year}/30` === accuracyGrid.value))
const areaAudit = computed(() => data.value?.sensitivity as AreaSensitivity | undefined)
const percent = (value: number | null) => value === null ? '—' : `${(value * 100).toFixed(2)}%`
let controller: AbortController | undefined

watch([resource, refData, ready, () => release.apiBase, () => release.manifest?.run_id], loadResource, { immediate: true })
onBeforeUnmount(() => controller?.abort())

async function loadResource() {
  controller?.abort()
  data.value = null
  resourceError.value = null
  loading.value = false
  if (!ready.value || !refData.value?.path) return
  const request = new AbortController()
  const runId = release.manifest?.run_id
  controller = request
  loading.value = true
  try {
    const response = await getResourceEnvelope<Record<string, unknown>>(refData.value.path, request.signal)
    if (request.signal.aborted) return
    if (response.run_id !== runId) {
      resourceError.value = '成果文件与当前发布批次不一致。'
      return
    }
    data.value = response.data
    if (evaluatedGrids.value.length && !evaluatedGrids.value.includes(accuracyGrid.value)) {
      accuracyGrid.value = evaluatedGrids.value[0]!
    }
  } catch (cause) {
    if (request.signal.aborted) return
    resourceError.value = (cause as { status?: number }).status === 404
      ? '成果文件缺失：发布清单标记为 ready，但对应文件返回 404。'
      : '读取成果文件失败，请检查服务状态或资源路径。'
  } finally {
    if (controller === request) loading.value = false
  }
}

const descriptions: Record<string, string> = {
  expansion: '比较区级与九街镇 1992—2021 年建设用地面积、净变化与年均扩张强度。',
  accuracy: '查看本轮空间分组留出评价，按年份和分辨率对照模型与逐类精度。',
  transitions: '追踪四类地物在共同有效范围内的面积转移与街镇差异。',
  drivers: '浏览地形、交通、水系与政策因子的地理探测器 q 值和交互结果。',
  terrain: '分析新增建设的地形梯度分布、水系缓冲区暴露与高程重心。',
  landscape: '查看耕地转出、农田参考范围与景观斑块格局变化。',
  policies: '沿政策时间轴检查规划事件及功能区空间叠加统计。',
}
const title = computed(() => String(route.meta.title || '专题分析'))
const formatNumber = (value: unknown, digits = 2) => typeof value === 'number' ? value.toFixed(digits) : '—'
</script>

<template>
  <div class="page-wrap analysis-page">
    <div class="analysis-header"><div><div class="eyebrow"><span class="eyebrow-line"></span>{{ route.meta.section }} / 研究分析</div><h1>{{ title }}</h1><p class="page-subtitle">{{ descriptions[resource] }}</p></div><div class="analysis-batch"><span class="status-led" :class="{ 'status-led-on': ready }"></span><span>{{ release.manifest?.run_id || '等待成果批次' }}</span></div></div>
    <div class="analysis-tabs"><span class="tab-active">{{ title }}</span><span>{{ release.manifest?.years.join(' — ') || '1992 — 2021' }}</span><span>{{ release.manifest?.boundary_year || 2021 }} 统一边界</span></div>
    <div v-if="release.manifest?.data_origin === 'mock'" class="comparison-notice">当前为联调示例数据，不代表真实研究结论。</div>
    <section v-if="ready && data" class="analysis-data">
      <div class="data-toolbar"><div><span class="data-live"></span><span>资源读取成功</span><code>{{ refData?.path }}</code></div><span class="data-run">{{ release.manifest?.run_id }}</span></div>
      <template v-if="resource === 'accuracy'">
        <div class="panel-heading">
          <div><h2>同一批次模型评价</h2><p class="page-subtitle">{{ sameHoldout ? '本组模型使用同一批空间留出样本。' : '本组模型使用不同留出集，请分别解读。' }}</p></div>
          <select v-model="accuracyGrid" class="outline-button" aria-label="评价网格">
            <option v-for="grid in evaluatedGrids" :key="grid" :value="grid">{{ grid.replace('/', ' 年 / ') }} m</option>
          </select>
        </div>
        <div class="comparison-notice" v-if="accuracyGrid === '2021/15'">本地批次的 15 m 结果用于误差检查。查看下表的逐类 F1。</div>
        <div class="data-table-wrap"><table class="data-table">
          <thead><tr><th>模型</th><th>总体精度 OA</th><th>Kappa</th><th>留出像元 / 空间组</th><th v-for="name in classNames" :key="name">{{ name }} F1</th></tr></thead>
          <tbody><tr v-for="row in accuracyRows" :key="row.model_id">
            <td><b>{{ modelNames[row.model_id] || row.model_id }}</b></td><td>{{ percent(row.oa) }}</td><td>{{ formatNumber(row.kappa, 3) }}</td>
            <td>{{ row.sample_count.toLocaleString('zh-CN') }} / {{ row.group_count }}</td>
            <td v-for="item in row.class_metrics" :key="item.class_id">{{ formatNumber(item.f1, 3) }}</td>
          </tr></tbody>
        </table></div>
        <div v-for="row in accuracyRows.filter(item => item.confusion_matrix)" :key="row.model_id" class="data-table-wrap">
          <details><summary>{{ modelNames[row.model_id] || row.model_id }}混淆矩阵</summary>
            <table class="data-table"><thead><tr><th>真值 / 预测</th><th v-for="name in classNames" :key="name">{{ name }}</th></tr></thead>
              <tbody><tr v-for="(counts, index) in row.confusion_matrix" :key="index"><th>{{ classNames[index] }}</th><td v-for="(count, column) in counts" :key="column">{{ count }}</td></tr></tbody>
            </table>
          </details>
        </div>
        <p class="comparison-caption">指标来自本轮留出地块。旧交付的留出集不同，见方法对比页。</p>
        <div v-if="featureAudit" class="topic-content">
          <h2>特征和后处理敏感性</h2>
          <p class="topic-note">固定对象、空间训练折、留出地块及模型设置。地块等权 OA 先分别计算各留出组的 OA，再取平均。</p>
          <div class="data-table-wrap"><table class="data-table"><thead><tr><th>同批次配置</th><th>像元 OA</th><th>地块等权 OA</th></tr></thead>
            <tbody>
              <tr><td>18 维光谱与纹理，CRF 前</td><td>{{ percent(featureAudit.stacking_18.oa) }}</td><td>{{ percent(featureAudit.stacking_18.group_equal_oa) }}</td></tr>
              <tr><td>22 维（加入地形水文），CRF 前</td><td>{{ percent(featureAudit.stacking_22.oa) }}</td><td>{{ percent(featureAudit.stacking_22.group_equal_oa) }}</td></tr>
              <tr><td>22 维，CRF 后</td><td>{{ percent(featureAudit.stacking_22_crf.oa) }}</td><td>{{ percent(featureAudit.stacking_22_crf.group_equal_oa) }}</td></tr>
            </tbody>
          </table></div>
        </div>
      </template>
      <template v-else-if="resource === 'expansion'">
        <div class="data-summary">
          <div><span>统计周期</span><strong>{{ data.elapsed_years || 29 }}<small> 年</small></strong></div>
          <div><span>街镇单元</span><strong>{{ expansionRows.length }}<small> 个</small></strong></div>
          <div><span>区级净变化</span><strong>{{ formatNumber((data.district as Record<string, unknown> | undefined)?.net_km2) }}<small> km²</small></strong></div>
          <div><span>年度扩张强度</span><strong>{{ formatNumber((data.district as Record<string, unknown> | undefined)?.annual_intensity_pct, 3) }}<small> %/年</small></strong></div>
        </div>
        <div class="data-table-wrap"><table class="data-table"><thead><tr><th>统计单元</th><th>辖区面积 km²</th><th>可比面积 km²</th><th>有效覆盖</th><th>新增 km²</th><th>净变化 km²</th><th>年均强度 %</th></tr></thead><tbody>
          <tr v-for="row in [data.district as Record<string, unknown>, ...expansionRows]" :key="String(row.unit_id)"><td><b>{{ row.name }}</b><small>{{ row.unit_type === 'district' ? '区级汇总' : row.unit_type }}</small></td><td>{{ formatNumber(row.total_area_km2) }}</td><td>{{ formatNumber(row.comparable_area_km2) }}</td><td>{{ typeof row.valid_ratio === 'number' ? `${(row.valid_ratio * 100).toFixed(1)}%` : '—' }}</td><td>{{ formatNumber(row.added_km2) }}</td><td :class="{ 'positive-value': typeof row.net_km2 === 'number' && row.net_km2 > 0, 'negative-value': typeof row.net_km2 === 'number' && row.net_km2 < 0 }">{{ formatNumber(row.net_km2) }}</td><td>{{ formatNumber(row.annual_intensity_pct, 3) }}</td></tr>
        </tbody></table></div>
        <div v-if="areaAudit" class="topic-content">
          <h2>区级净增对方法的敏感性</h2>
          <p class="topic-note">三套图使用相同的共同有效面积。面积为分类图统计，误差校正仍需独立概率抽样。</p>
          <div class="data-summary">
            <div><span>交付基线</span><strong>{{ formatNumber(areaAudit.prior_delivery.net_km2) }}<small> km²</small></strong></div>
            <div><span>22 维 Stacking · CRF 前</span><strong>{{ formatNumber(areaAudit.pre_crf.net_km2) }}<small> km²</small></strong></div>
            <div><span>22 维 Stacking · CRF 后</span><strong>{{ formatNumber(areaAudit.post_crf.net_km2) }}<small> km²</small></strong></div>
          </div>
        </div>
      </template>
      <TopicResults v-else :key="resource" :topic="resource" :payload="data" />
    </section>
    <section v-else class="analysis-empty">
      <div class="empty-grid"><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i></div>
      <div class="empty-content">
        <div class="empty-file-icon"><component :is="ready ? Database : FileWarning" :size="23" /></div>
        <span class="section-kicker">{{ resource }}.json</span>
        <h2>{{ loading ? '正在读取资源…' : resourceError ? '成果文件不可用' : refData?.status === 'not_available' ? '此项成果暂不可用' : ready ? '等待资源加载' : '等待分析成果发布' }}</h2>
        <p>{{ resourceError || (refData?.status === 'not_available' ? '离线流程未发布此项资源，具体原因见下方。' : '此模块已接入发布清单。对应资源就绪后，页面将按当前 run_id 读取。') }}</p>
        <div class="empty-resource"><span>资源状态</span><b>{{ resourceError ? '文件缺失或读取失败' : refData?.status === 'not_available' ? '暂不可用' : ready ? '正在读取' : '尚无发布清单' }}</b><small>{{ refData?.reason || (ready ? refData?.path : '需要可访问的 manifest.json') }}</small></div>
        <button class="outline-button" @click="release.refresh()">刷新发布状态 <ArrowRight :size="14" /></button>
      </div>
    </section>
    <footer class="page-footer"><span>指标与评价结果由离线流程生成</span><span>浏览器仅负责读取、筛选与展示</span></footer>
  </div>
</template>
