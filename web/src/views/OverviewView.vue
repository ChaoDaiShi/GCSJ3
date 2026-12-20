<script setup lang="ts">
import { computed } from 'vue'
import { storeToRefs } from 'pinia'
import { useLandStore } from '../stores/land'
import { ArrowRight, ArrowUpRight, Download, GitCompareArrows, Layers3, Map as MapIcon, RefreshCw } from '@lucide/vue'
import { useReleaseStore } from '../stores/release'
import { useReleaseData } from '../services/useReleaseData'
import { resourceUrl } from '../services/api'
import { dimensions, landModelNames } from '../services/modelInputs'

const release = useReleaseStore()
const land = useLandStore()
const { model, year, accuracy } = storeToRefs(land)
const { data: experiment } = useReleaseData<{ metrics: {year:number;decision:string}[] }>('impervious')
const models = computed(() => accuracy.value?.evaluations.filter(row => row.year === year.value &&
  row.resolution_m === 30 && accuracy.value?.change_by_model?.[row.model_id]) ?? [])
const activeModel = computed(() => models.value.find(row => row.model_id === model.value))
const rows = computed(() => activeModel.value && accuracy.value?.change_by_model?.[activeModel.value.model_id])
const district = computed(() => rows.value?.[0])
const mapPath = computed(() => activeModel.value?.map_path)
const landCount = computed(() => accuracy.value?.evaluations.filter(row => row.year === year.value && row.resolution_m === 30).length)
const binaryCount = computed(() => experiment.value?.metrics.filter(row => row.year === year.value && row.decision === 'published').length)
const townships = computed(() => [...(rows.value?.slice(1) ?? [])].sort((a, b) => b.net_km2 - a.net_km2))
const maximum = computed(() => Math.max(0.01, ...townships.value.map(row => Math.abs(row.net_km2 ?? 0))))
const fmt = (value?: number | null) => value == null ? '—' : value.toFixed(2)
</script>

<template>
  <div class="page-wrap study-home">
    <header class="compare-bar">
      <div>
        <h1>新都区城市扩张分析</h1>
        <p>成都市新都区 · 1992—2021 · 30 m 共同有效范围内的图上统计</p>
      </div>
      <div class="compare-actions">
        <select v-if="models.length" v-model="model" aria-label="地图与统计模型">
          <option v-for="row in models" :key="row.model_id" :value="row.model_id">{{ landModelNames[row.model_id] }} · {{ dimensions(row) }}</option>
        </select>
        <RouterLink to="/comparison" class="primary-button"><GitCompareArrows :size="16" />分类算法对比<ArrowRight :size="15" /></RouterLink>
      </div>
    </header>
    <p v-if="release.manifest?.data_origin === 'mock'" class="comparison-notice">当前为联调示例数据。</p>
    <p v-if="activeModel?.oa != null" class="map-status">
      {{ landModelNames[activeModel.model_id] }} · {{ year }} 年留出 OA {{ (activeModel.oa * 100).toFixed(2) }}%
      <span v-if="activeModel.oa <= .75">未超过 75% 参考线，仅供方法对照</span>
    </p>
    <div class="home-metrics">
      <div><span>共同有效面积</span><b>{{ fmt(district?.comparable_area_km2) }} <small>km²</small></b></div>
      <div><span>新增建设用地</span><b>{{ fmt(district?.added_km2) }} <small>km²</small></b></div>
      <div><span>减少建设用地</span><b>{{ fmt(district?.lost_km2) }} <small>km²</small></b></div>
      <div><span>建设用地净变化</span><b>{{ fmt(district?.net_km2) }} <small>km²</small></b></div>
    </div>
    <div class="home-visuals">
      <section>
        <div class="compare-bar">
          <h2>土地覆盖分布</h2>
          <div class="segmented" aria-label="地图年份">
            <button v-for="value in [1992, 2021]" :key="value" :class="{ selected: value === year }" :aria-pressed="value === year" @click="year = value">{{ value }}</button>
          </div>
        </div>
        <div class="home-map">
          <img v-if="mapPath" :src="resourceUrl(mapPath)" :alt="year + ' 年新都区土地覆盖图'">
          <span v-else>{{ release.loading ? '正在读取分类图…' : '当前批次暂无该年份分类图' }}</span>
        </div>
        <div class="home-key"><span v-for="item in land.analysis?.classes" :key="item.name"><i :style="{backgroundColor:item.color}"/>{{ item.name }}</span></div>
        <RouterLink class="home-link" to="/map">查看当前模型的时空地图<MapIcon :size="15" /></RouterLink>
      </section>
      <section>
        <div class="compare-bar"><h2>街镇建设用地净变化</h2><span>km²</span></div>
        <div v-if="townships.length" class="ranking">
          <div v-for="row in townships" :key="row.unit_id">
            <span>{{ row.name }}</span>
            <div class="track"><i :class="{ loss: (row.net_km2 ?? 0) < 0 }" :style="{ width: Math.abs(row.net_km2 ?? 0) / maximum * 100 + '%' }" /></div>
            <b>{{ fmt(row.net_km2) }}</b>
          </div>
        </div>
        <p v-else class="compare-note">等待街镇统计发布</p>
        <RouterLink v-if="activeModel" class="home-link" :to="{path:'/transitions',query:{model: activeModel.model_id}}">查看各地类转入与转出<ArrowRight :size="15" /></RouterLink>
        <RouterLink v-else class="home-link" to="/expansion">查看街镇统计<ArrowRight :size="15" /></RouterLink>
      </section>
    </div>
    <div class="home-links">
      <RouterLink v-if="landCount" to="/comparison"><GitCompareArrows :size="20"/><div><strong>四类土地覆盖</strong><span>{{ year }} 年 · 30 m · {{ landCount }} 种方案</span></div><ArrowUpRight :size="16"/></RouterLink>
      <RouterLink v-if="binaryCount" to="/impervious"><Layers3 :size="20"/><div><strong>不透水面分类</strong><span>{{ year }} 年 · {{ binaryCount }} 种方案 · 空间四折</span></div><ArrowUpRight :size="16"/></RouterLink>
      <RouterLink to="/results"><Download :size="20"/><div><strong>成果中心</strong><span>专题图、统计表与报告</span></div><ArrowUpRight :size="16"/></RouterLink>
    </div>
    <footer><span>成果批次 {{ release.manifest?.run_id ?? '待发布' }}</span>
      <button class="icon-button" title="刷新清单" aria-label="刷新清单" @click="release.refresh()"><RefreshCw :size="15" /></button>
    </footer>
  </div>
</template>

<style scoped>
.study-home { max-width: 1360px; }
.study-home h1 { font-size: 27px; }
.map-status { display:flex; gap:6px 16px; flex-wrap:wrap; color:#44574f; font-size:13px; margin:14px 0 0; }
.map-status span { color:#905321; }
.study-home h2 { font-size: 16px; margin: 0; }
.study-home header p, .home-metrics span, .home-visuals .compare-bar > span, .home-links span { margin: 6px 0 0; font-size: 13px; line-height: 1.6; color: #617068; }
.study-home .primary-button { font-size: 14px; height: 42px; }
.study-home select { font:inherit; font-size:14px; padding:10px; border:1px solid #c5d6cc; border-radius:6px; background:white; color:var(--green-dark); max-width:100%; }
.home-metrics, .home-visuals, .home-links { display: grid; gap: 16px; margin-top: 18px; }
.home-metrics { grid-template-columns: repeat(4, minmax(0, 1fr)); }
.home-metrics > div, .home-visuals section, .home-links a { background: white; border-radius: 10px; border: 1px solid var(--line); padding: 18px 20px; }
.home-metrics b { display:block; font-size:clamp(21px,2vw,30px); margin-top:6px; font-variant-numeric:tabular-nums; }
.home-metrics small { font-size:13px; font-weight:500; }
.home-metrics div:last-child { background: #205d4d; color:#fff; }
.home-metrics div:last-child span { color:#daeee4; }
.home-visuals { grid-template-columns: minmax(0,1.4fr) minmax(0,1fr); }
.home-visuals section { display:flex; flex-direction:column; }
.home-visuals .compare-bar { min-height:34px; }
.home-map { background:#f7f9f6; height:clamp(240px,32vh,370px); display:flex; align-items:center; justify-content:center; padding:10px; margin:14px 0; border-radius:8px; color:#5b6f65; font-size:13px; }
.home-map img { object-fit:contain; height:100%; width:100%; }
.home-key, .home-key span, .home-link, .home-links a, footer { display:flex; align-items:center; }
.home-key { flex-wrap:wrap; gap:7px 18px; padding-bottom:14px; }
.home-key span { font-size:12px; gap:6px; }
.home-key i { width:11px; height:11px; border-radius:3px; }
.home-link, footer { justify-content:space-between; }
.home-link { margin-top:auto; border-top:1px solid var(--line); padding-top:14px; font-size:13px; color:var(--green-dark); font-weight:600; }
.ranking { display:flex; flex-direction:column; flex:1; padding:14px 0; justify-content:space-around; }
.ranking > div { display:grid; grid-template-columns:72px 1fr 46px; gap:7px; align-items:center; font-size:13px; min-height:31px; }
.ranking b { text-align:right; font-variant-numeric:tabular-nums; }
.track, .track i { border-radius:3px; height:9px; background:#eef3ef; }
.track i { display:block; background:#4a9277; }
.track i.loss { background:#d58142; }
.home-links { grid-template-columns:repeat(auto-fit,minmax(min(100%,240px),1fr)); }
.home-links a { justify-content:space-between; gap:12px; color:var(--green-dark); }
.home-links a:hover { border-color:#79a894; }
.home-links div { flex:1; }
.home-links strong,.home-links span { display:block; }
.home-links strong { font-size:15px; }
.home-links span { font-size:12px; margin-top:3px; }
footer { font-size:12px; margin-top:12px; color:#728478; }
@media(max-width:1060px) { .home-metrics { grid-template-columns:repeat(2,minmax(0,1fr)); } .home-visuals { grid-template-columns:1fr; } }
@media(max-width:560px) {
  .study-home h1 { font-size:23px; }
  .home-metrics,.home-visuals,.home-links { gap:10px; margin-top:12px; }
  .home-metrics > div,.home-visuals section,.home-links a { padding:14px; }
  .home-metrics span { font-size:12px; }
  .home-metrics small { font-size:11px; }
}
</style>
