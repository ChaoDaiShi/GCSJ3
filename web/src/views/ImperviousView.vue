<script setup lang="ts">
import { computed, ref } from 'vue'
import { useReleaseData } from '../services/useReleaseData'
import { resourceUrl } from '../services/api'

type Metric = {
  method: string; year: number; decision: string; precision: number | null; recall: number | null
  f1: number | null; coverage: number; fp: number; uncertain: number
}
type Experiment = {
  experiment: string; metrics: Metric[]; previews: Record<string, string>; downloads: Record<string, string>
  years: Record<string, { weak_n: number; blind_confirmed: number }>; certainty: number
  area: {experiment: string; gain_km2: number; loss_km2: number; classifiable_coverage_pct: number}[]
  review_areas: {unit_id: string; name: string; review_km2: number}[]
}
const { data, loading, error } = useReleaseData<Experiment>('impervious')
const year = ref(1992)
const decision = ref('published')
const names: Record<string,string> = {
  A_rf_spectral:'RF · 光谱', B1_rf_hard_negatives:'RF · 困难负例',
  B2_rf_context:'RF · 邻域', C_xgboost_context:'XGBoost · 邻域',
  D_rf_patch_context:'RF · 斑块等权', E_agreement:'三模型一致',
}
const titles: Record<string,string> = {
  'weak_oof_metrics.csv':'训练区折外诊断', 'block_published_map_scores.csv':'盲判精度表',
  'block_gain_scores.csv':'新增变化评价', 'township_change.csv':'九街镇变化统计',
  'season_sensitivity.csv':'冬夏敏感性', 'gain_review.tif':'新增待核查位置',
  'gain_review_by_unit.csv':'新增待核查街镇面积',
  'E_agreement_change.tif':'两期一致性变化图', 'E_agreement_1992_class.tif':'1992 一致性分类图',
  'E_agreement_2021_class.tif':'2021 一致性分类图',
}
const rows = computed(() => data.value?.metrics.filter(row => row.year === year.value && row.decision === decision.value))
const selected = computed(() => data.value?.years[year.value])
const percent = (value: number | null) => value == null ? '—' : (100 * value).toFixed(1) + '%'
</script>

<template>
  <main class="page-wrap impervious-page">
    <h1>不透水面分类</h1>
    <p v-if="loading">正在读取实验成果…</p>
    <p v-else-if="error" role="alert">{{ error }}</p>
    <p v-else-if="!data">当前发布批次尚未接入不透水面实验。</p>
    <template v-else>
      <p class="page-subtitle">实验 {{ data.experiment }} · Landsat 30 m</p>
      <section class="impervious-panel">
        <h2>三模型一致性分类图</h2>
        <label>观测年份 <select v-model.number="year"><option :value="1992">1992</option><option :value="2021">2021</option></select></label>
        <img v-if="data.previews[year]" :src="resourceUrl(data.previews[year]!)" :alt="year + ' 年不透水面三模型一致性图'">
        <div class="imp-legend"><span>不透水</span><span>非不透水</span><span>低置信度或分歧</span><span>缺测或区外</span></div>
        <p>光谱 RF、邻域 RF 与 XGBoost 均通过置信度阈值 {{ data.certainty }}，且判断相同时才赋类。</p>
      </section>
      <section class="impervious-panel">
        <h2>训练区空间四折对照</h2>
        <p>{{ year }} 年有 {{ selected?.weak_n }} 个弱标签点。表中指标衡量训练区折外预测与地图共识的一致性。独立主盲判已确认 {{ selected?.blind_confirmed }} 点。</p>
        <label>判定口径 <select v-model="decision"><option value="published">按出图口径拒判</option><option value="hard">全部强制二选一</option></select></label>
        <div class="data-table-wrap"><table class="data-table"><thead><tr><th>方案</th><th>查准率</th><th>查全率</th><th>F1</th><th>误报点</th><th>可判率</th></tr></thead>
          <tbody><tr v-for="row in rows" :key="row.method"><td>{{ names[row.method] }}</td><td>{{ percent(row.precision) }}</td><td>{{ percent(row.recall) }}</td><td>{{ percent(row.f1) }}</td><td>{{ row.fp }}</td><td>{{ percent(row.coverage) }}</td></tr></tbody></table></div>
      </section>
      <section class="impervious-panel"><h2>两期全区图上变化</h2><p>各方法可判范围不同。面积统计只计入两期都可判的位置。</p>
        <div class="data-table-wrap"><table class="data-table"><thead><tr><th>方案</th><th>新增 km²</th><th>减少 km²</th><th>可判面积占比</th></tr></thead>
          <tbody><tr v-for="row in data.area" :key="row.experiment"><td>{{ names[row.experiment] }}</td><td>{{ row.gain_km2.toFixed(2) }}</td><td>{{ row.loss_km2.toFixed(2) }}</td><td>{{ row.classifiable_coverage_pct.toFixed(1) }}%</td></tr></tbody></table></div>
      </section>
      <section class="impervious-panel"><h2>新增斑块优先复核街镇</h2>
        <p>按光谱 RF 判为新增、其余方案未一致确认的面积排序。</p>
        <ol><li v-for="unit in data.review_areas.filter(item => item.unit_id !== '510114').slice(0, 3)" :key="unit.unit_id">
          {{ unit.name }} · {{ unit.review_km2.toFixed(2) }} km²
        </li></ol>
      </section>
      <section class="impervious-panel"><h2>实验成果下载</h2><div class="imp-files"><a v-for="(path,file) in data.downloads" :key="file" :href="resourceUrl(path)" :download="file">{{ titles[file] }} ({{ file.split('.').pop()?.toUpperCase() }})</a></div></section>
    </template>
  </main>
</template>

<style scoped>
.impervious-page {max-width:1100px}
.impervious-panel {margin:20px 0;padding:20px;border:1px solid var(--line);background:#fff;border-radius:8px}
.impervious-panel p,.imp-files,.imp-legend,.impervious-panel label {font-size:14px;line-height:1.65}
.impervious-panel img {display:block;width:100%;height:clamp(230px,35vh,420px);object-fit:contain;margin:12px 0;background:#f8faf7}
.impervious-panel select {margin:4px 0 8px 8px;padding:5px 9px}
.imp-files,.imp-legend {display:flex;flex-wrap:wrap;gap:8px 20px}
.imp-files a {color:var(--green-dark);text-decoration:underline}
.imp-legend span::before {content:'';display:inline-block;width:12px;height:12px;background:#186466;margin-right:5px}
.imp-legend span:nth-child(2)::before {background:#e0e7da}.imp-legend span:nth-child(3)::before {background:#e09e3a}
.imp-legend span:nth-child(4)::before {background:#f8faf7;border:1px solid #aaa}
.data-table th,.data-table td {font-size:13px}
</style>
