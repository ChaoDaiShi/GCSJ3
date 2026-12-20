<script setup lang="ts">
import { computed, ref } from 'vue'
import { Download } from '@lucide/vue'
import ClassifierPair from '../components/ClassifierPair.vue'
import ComparisonReadout from '../components/ComparisonReadout.vue'
import ComparisonNav from '../components/ComparisonNav.vue'
import { useReleaseData } from '../services/useReleaseData'
import { useModelPair } from '../services/useModelPair'
import { dimensions, displayName, type ModelInput } from '../services/modelInputs'
import { resourceUrl } from '../services/api'

type Metric = {
  method: string; year: number; decision: string; precision: number | null; recall: number | null
  f1: number | null; coverage: number; fp: number; fn: number; uncertain: number; scored: number
}
type Pair = {
  year: number; decision: string; n: number; disagree: number
  models: Record<string, Pick<Metric, 'fp' | 'fn' | 'f1'>>
}
type MapIndex = Record<string, Record<string, string>>
type Experiment = {
  experiment: string; metrics: Metric[]; previews: Record<string, string>; downloads: Record<string, string>
  maps?: MapIndex; hard_maps?: MapIndex; pairs?: Pair[]
  feature_names?: Record<string, string[]>; agreement_members?: string[]
  years: Record<string, { weak_n: number; blind_confirmed: number; added_difficult_negatives: number }>
  certainty: number
  area: {experiment: string; gain_km2: number; loss_km2: number; net_gain_km2: number; classifiable_coverage_pct: number}[]
  review_areas: {unit_id: string; name: string; review_km2: number}[]
}
const { data, loading, error } = useReleaseData<Experiment>('impervious')
const year = ref(2021)
const decision = ref('published')
const names: Record<string, string> = {
  G_mlp_context: '神经网络（MLP）', H_knn_context: 'K 近邻（KNN）', I_logistic_context: '逻辑回归',
  A_rf_spectral: 'RF · 光谱', B1_rf_hard_negatives: 'RF · 困难负例',
  B2_rf_context: 'RF · 邻域', C_xgboost_context: 'XGBoost · 邻域',
  D_rf_patch_context: 'RF · 斑块等权', E_agreement: '三模型一致', F_extra_trees_context: 'ExtraTrees · 极端随机树',
}
const titles: Record<string, string> = {
  'common_point_comparison.csv': '全部算法共同可判点对比',
  'weak_oof_metrics.csv': '训练区折外诊断', 'block_published_map_scores.csv': '盲判精度表',
  'block_gain_scores.csv': '新增变化评价', 'township_change.csv': '九街镇变化统计',
  'season_sensitivity.csv': '冬夏敏感性', 'gain_review.tif': '新增待核查位置',
  'gain_review_by_unit.csv': '新增待核查街镇面积',
}
function fileTitle(file: string) {
  if (titles[file]) return titles[file]
  const match = file.match(/^(.+)_(?:(1992|2021)_class|change)\.tif$/)
  return match ? (names[match[1]] ?? match[1]) + (match[2] ? ' · ' + match[2] + ' 分类图' : ' · 两期变化图') : file
}

const current = computed(() => data.value?.years[year.value])
const rows = computed(() => {
  const options = data.value?.metrics.filter(item => item.year === year.value && item.decision === decision.value) ?? []
  const order = Object.keys(names)
  return options.sort((a, b) => order.indexOf(a.method) - order.indexOf(b.method))
})
const inputs = computed(() => {
  const fields = data.value?.feature_names ?? {}
  const result: Record<string, ModelInput> = {}
  for (const [id, features] of Object.entries(fields)) result[id] = { feature_names: features }
  const members = data.value?.agreement_members
  if (members?.every(id => fields[id])) {
    result.E_agreement = { member_dims: members.map(id => fields[id].length) }
  }
  return result
})
const metrics = computed(() => Object.fromEntries(rows.value.map(item => [item.method, item])))
const maps = computed(() => {
  const batch = data.value
  if (!batch) return {}
  const index = decision.value === 'hard' ? batch.hard_maps : batch.maps ?? { E_agreement: batch.previews }
  return Object.fromEntries(Object.entries(index ?? {}).map(([id, paths]) => [id, paths[year.value]]))
})
const choices = computed(() => rows.value.map(item => item.method).filter(id => maps.value[id]))
const { selected, choose } = useModelPair(choices, ['G_mlp_context', 'H_knn_context'])
const pair = computed(() => data.value?.pairs?.find(item =>
  item.year === year.value && item.decision === decision.value && selected.value.length === 2 &&
  selected.value.every(id => item.models?.[id])))
// 两个方案都给出确定判断时才计入横条。每个方案各自的可判点只用于下方明细表。
const shared = computed(() => selected.value.map(id => pair.value!.models[id]))
const pairNames = computed(() => selected.value.map(id => displayName(names[id] ?? id)))
const context = computed(() => '共 ' + current.value?.weak_n.toLocaleString('zh-CN') + ' 个参考点，两个方案都给出判断的有 '
  + pair.value?.n.toLocaleString('zh-CN') + ' 个。横条表示在这些点上与参考图一致的比例。')
const legend = computed<[string, string][]>(() => {
  const keys: [string, string][] = [['不透水', '#186466'], ['非不透水', '#e0e7da']]
  if (decision.value === 'published') keys.push(['低置信度或分歧', '#e09e3a'])
  return [...keys, ['缺测或区外', '#f8faf7']]
})
const pct = (v: number | null) => v == null ? '—' : (v * 100).toFixed(2) + '%'
const marker = (id: string) => ({ 'side-a': selected.value[0] === id, 'side-b': selected.value[1] === id })
</script>

<template>
  <div class="page-wrap classifier-page">
    <ComparisonNav active="impervious" />
    <div class="compare-bar">
      <h1>不透水面分类</h1>
      <div v-if="data" class="compare-actions">
        <select v-if="data.hard_maps" v-model="decision" aria-label="判定口径">
          <option value="published">拿不准的点留作待判</option>
          <option value="hard">有效点全部二选一</option>
        </select>
        <div class="year-switch" role="group" aria-label="观测年份">
          <button v-for="value in [1992, 2021]" :key="value" :aria-pressed="year === value"
                  @click="year = value">{{ value }}</button>
        </div>
      </div>
    </div>
    <p v-if="loading" class="compare-note">正在读取实验成果…</p>
    <p v-else-if="error" class="compare-note" role="alert">{{ error }}</p>
    <p v-else-if="!data" class="compare-note">当前发布批次尚未接入不透水面实验。</p>
    <template v-else>
      <p class="compare-note">判断地面是否像屋顶、硬化道路一样不透水。参考答案来自已有地图，独立人工判读已确认 {{ current?.blind_confirmed }} 点。当前结果仅反映与参考图的一致程度。</p>
      <ClassifierPair :selected="selected" :choices="choices" :names="names" :maps="maps" :inputs="inputs" :period="year + ' 年'" :legend="legend" @choose="choose">
        <template #finding>
          <ComparisonReadout v-if="pair" weak :names="pairNames" :correct="shared.map(item => pair!.n - item.fp - item.fn)"
                             :total="pair.n" :context="context">
            <div><strong>误报</strong>是把参考图上的其他地面判成不透水面。{{ pairNames[0] }} 有 {{ shared[0].fp }} 个，{{ pairNames[1] }} 有 {{ shared[1].fp }} 个。</div>
            <div><strong>漏报</strong>是没认出参考图上的不透水面。{{ pairNames[0] }} 有 {{ shared[0].fn }} 个，{{ pairNames[1] }} 有 {{ shared[1].fn }} 个。</div>
          </ComparisonReadout>
        </template>
        <template #default="{ id }">
          <span>给出判断<b>{{ metrics[id].scored }} 点</b></span>
          <span>待判<b>{{ metrics[id].uncertain }} 点</b></span>
          <span>可判率<b>{{ pct(metrics[id].coverage) }}</b></span>
        </template>
      </ClassifierPair>
      <details class="compare-panel">
        <summary>查看各方案的误报、漏报和完整指标</summary>
        <div v-if="pair" class="pair-summary">
          <strong>共同可判 {{ pair.n }} 点 · 分歧 {{ pair.disagree }} 点</strong>
          <span v-for="(id, i) in selected" :key="id">
            <b>{{ i === 0 ? 'A' : 'B' }}</b> 误报 {{ pair.models[id].fp }} · 漏报 {{ pair.models[id].fn }} · F1 {{ pct(pair.models[id].f1) }}
          </span>
        </div>
        <header class="compare-bar">
          <h2>各方案自己的可判点</h2>
          <div class="compare-actions">
            <a v-if="data.downloads['common_point_comparison.csv']" class="text-link" :href="resourceUrl(data.downloads['common_point_comparison.csv'])" download><Download :size="15"/>两两对比</a>
            <a class="text-link" :href="resourceUrl(data.downloads['weak_oof_metrics.csv'])" download><Download :size="15"/>下载指标</a>
          </div>
        </header>
        <p class="compare-note">把训练区按空间分成四份，轮流用三份训练、一份核对。下表计入每个方案能判断的所有点，数量可能比上方共同可判点多。查准率看报出的不透水面有多少符合参考图，查全率看参考图中的不透水面找到了多少，F1 综合两项表现。</p>
        <div class="data-table-wrap" tabindex="0" aria-label="弱标签对照，可横向滚动"><table class="data-table">
          <thead><tr><th>方案</th><th>输入维度</th><th>查准率</th><th>查全率</th><th>F1</th><th>误报</th><th>漏报</th><th>拒判</th><th>可判率</th></tr></thead>
          <tbody><tr v-for="row in rows" :key="row.method" :class="marker(row.method)">
            <td>{{ names[row.method] ?? row.method }}</td><td>{{ dimensions(inputs[row.method]) }}</td><td>{{ pct(row.precision) }}</td><td>{{ pct(row.recall) }}</td>
            <td>{{ pct(row.f1) }}</td><td>{{ row.fp }}</td><td>{{ row.fn }}</td><td>{{ row.uncertain }}</td><td>{{ pct(row.coverage) }}</td>
          </tr></tbody>
        </table></div>
        <p v-if="decision === 'published'" class="compare-caption">单模型接收分数达到 {{ data.certainty }} 的类别。三模型一致图要求光谱 RF、邻域 RF 和 XGBoost 均通过阈值且类别相同。</p>
        <p v-else class="compare-caption">强制分类使用 0.5 分界。三模型一致方案依赖拒判规则，仅在出图口径下提供。</p>
        <p v-if="current?.added_difficult_negatives === 0" class="compare-caption">困难负例 RF 待人工确认训练样本后再评估。</p>
      </details>
      <details class="compare-panel">
        <summary>查看 1992—2021 年全区图上变化</summary>
        <p class="compare-note">1992—2021 年 · 以下面积按出图阈值统计，只计入两期均可判的区域。</p>
        <div class="data-table-wrap" tabindex="0" aria-label="全区变化，可横向滚动"><table class="data-table">
          <thead><tr><th>方案</th><th>新增 km²</th><th>减少 km²</th><th>净变化 km²</th><th>可判面积占比</th></tr></thead>
          <tbody><tr v-for="row in data.area" :key="row.experiment" :class="marker(row.experiment)">
            <td>{{ names[row.experiment] ?? row.experiment }}</td><td>{{ row.gain_km2.toFixed(2) }}</td><td>{{ row.loss_km2.toFixed(2) }}</td>
            <td>{{ row.net_gain_km2.toFixed(2) }}</td><td>{{ row.classifiable_coverage_pct.toFixed(1) }}%</td>
          </tr></tbody>
        </table></div>
        <h3>新增斑块优先复核街镇</h3>
        <p class="compare-note">按光谱 RF 判为新增、邻域 RF 与 XGBoost 未共同确认的面积排序。</p>
        <ol class="review-units"><li v-for="unit in data.review_areas.filter(item => item.unit_id !== '510114').slice(0, 3)" :key="unit.unit_id">
          {{ unit.name }} · {{ unit.review_km2.toFixed(2) }} km²
        </li></ol>
      </details>
      <details class="compare-panel">
        <summary>实验成果下载 · {{ Object.keys(data.downloads).length }} 项</summary>
        <div class="imp-files">
          <a v-for="(path,file) in data.downloads" :key="file" :href="resourceUrl(path)" :download="file">
            <Download :size="14"/>{{ fileTitle(file) }} ({{ file.split('.').pop()?.toUpperCase() }})
          </a>
        </div>
      </details>
    </template>
  </div>
</template>

<style scoped>
.year-switch { display:flex; border:1px solid var(--line); background:#fff; border-radius:7px; padding:3px; }
.year-switch button { border:0; background:none; font-weight:600; cursor:pointer; padding:6px 17px; font-size:13px; border-radius:5px; }
.year-switch button[aria-pressed=true] { background:var(--green-dark); color:white; }
.review-units { display:flex; gap:14px 40px; flex-wrap:wrap; font-size:14px; margin:0; padding-left:20px; }
.imp-files { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(260px,100%),1fr)); gap:15px; margin:18px 0 4px; }
.imp-files a { display:flex; align-items:center; gap:7px; color:var(--green-dark); font-size:13px; }
.imp-files a:hover { text-decoration:underline; }
summary { cursor:pointer; font-size:15px; font-weight:600; }
.pair-summary { margin:14px 0; }
@media (max-width:480px) { .year-switch button { padding-inline:10px; } }
</style>
