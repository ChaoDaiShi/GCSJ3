<script setup lang="ts">
import { computed, ref, defineAsyncComponent } from 'vue'
import LandSelector from '../components/LandSelector.vue'
import TopicResults from '../components/TopicResults.vue'
import { useLandStore } from '../stores/land'
import { useReleaseData } from '../services/useReleaseData'
import { landModelNames } from '../services/modelInputs'
import { pct, fmt } from './data'
import { resourceUrl } from '../services/api'

const land = useLandStore()
const [fourPeriodMap] = Object.values(import.meta.glob<string>(
  '../../../outputs/atlas/four.html', { eager: true, query: '?url', import: 'default' }
))
const ModelDrivers = defineAsyncComponent(() => import('../components/ModelDrivers.vue'))
const { data: policies } = useReleaseData<Record<string,unknown>>('policies')
const pages = [
  ['maps','两期分类图'], ['transitions','地类转移'], ['drivers','驱动因素'], ['terrain','地形与洪涝'],
  ['landscape','耕地与景观'], ['policies','政策叠加'],
] as const
const active = ref<typeof pages[number][0]>('maps')
const choice = ref<'1992'|'2021'|'change'>('2021')
const now = computed(() => land.current!)
const payload = computed(() => {
  const item = now.value
  switch(active.value) {
    case 'transitions':return { units:item.terrain.units, rows:land.accuracy!.change_by_model![land.model] }
    case 'terrain': return {...item.terrain, flood:item.flood}
    case 'landscape':return item.landscape
    case 'policies':return policies.value
    default:return null
  }
})
const grid = computed(() => land.methods.map(method => {
  const item = land.analysis!.models[method.id]
  const layer = item.layers.find(l => choice.value==='change' ? l.year==null : String(l.year)===choice.value)!
  return { name: method.model_name, id:method.id, file:item.files[choice.value], src:layer.ref.path!,
    net:item.expansion.district.net_km2, score:method.accuracy.find(a=>String(a.year)===choice.value) }
}))
const {data: legend}=useReleaseData<{change_legend:{label:string;color:string}[]}>('layers')
const key = computed(() => choice.value==='change' ? legend.value?.change_legend : land.analysis?.classes.map(c=>({label:c.name,color:c.color})))
</script>

<template>
  <section id="analysis" class="atlas-section atlas-lab">
    <div class="atlas-container">
      <div class="atlas-grid section-intro" data-reveal>
        <div><span class="part">04 D / Spatial analysis</span><h2>换一种算法，<br>变化落在哪里？</h2></div>
        <p class="prose">在同一片土地上，比较两种分类方法的结果。两期地图和驱动因素并列展示 A 与 B，其他专题跟随主模型 A。原始卫星影像和植被指数保持不变。</p>
      </div>
      <LandSelector pair />
      <div class="lab-context" aria-live="polite">
        <strong>{{ landModelNames[land.model] }} · 30 米</strong>
        <span v-for="r in land.scores" :key="r.year" :class="{low:r.oa! <= .75}">{{ r.year }} 年 OA {{ pct(r.oa) }}{{ r.oa! <= .75 ? '（未超过 75%）' : '' }}</span>
        <span>建设用地净变化 {{ fmt(now.expansion.district.net_km2) }} km²</span>
      </div>
      <div class="line-tabs lab-tabs" role="group" aria-label="联动专题">
        <button v-for="[id,label] in pages" :key="id" :aria-pressed="active===id" @click="active=id">{{ label }}</button>
      </div>
      <div v-if="active==='maps'" class="lab-figure">
        <div class="bars-title">
          <div class="switch-set" role="group" aria-label="图志地图年份">
            <button v-for="v in (['1992','2021','change'] as const)" :key="v" :aria-pressed="choice===v" @click="choice=v">{{ v==='change'?'建设变化':v }}</button>
          </div>
          <RouterLink class="flat-link" to="/map">叠加街镇与河网 ↗</RouterLink>
        </div>
        <div class="lab-pair">
          <figure v-for="(g,i) in grid" :key="g.id">
            <figcaption>{{ i?'B':'A' }} · {{ g.name }} <a :href="resourceUrl(g.file)" download>GeoTIFF ↓</a></figcaption>
            <img :src="resourceUrl(g.src)" :alt="g.name + ' ' + choice" loading="lazy">
            <p class="note">{{ g.score ? '总体精度 '+pct(g.score.oa) : '1992—2021 年建设用地净变化 '+fmt(g.net)+' km²' }}</p>
          </figure>
        </div>
        <div class="lab-legend"><span v-for="item in key" :key="item.label"><i :style="{background:item.color}"/>{{ item.label }}</span></div>
      </div>
      <ModelDrivers v-else-if="active==='drivers'" />
      <TopicResults v-else-if="payload" :key="active" :topic="active" :payload="payload" />
      <p class="note lab-note">面积为两期共同有效范围内的图上统计，未经独立变化样本校正。政策时间轴属于共同资料，当前缺少正式功能区边界。</p>
      <nav class="lab-links" aria-label="分析明细">
        <RouterLink to="/workbench?tab=accuracy">精度诊断 ↗</RouterLink>
        <RouterLink to="/workbench?tab=expansion">扩张图表 ↗</RouterLink>
        <RouterLink to="/expansion">全部算法面积 ↗</RouterLink>
        <a v-if="fourPeriodMap" :href="fourPeriodMap" target="_blank" rel="noopener">四期不透水面地图 ↗</a>
        <RouterLink :to="'/'+(active==='maps'?'map':active)">打开当前专题 ↗</RouterLink>
        <RouterLink to="/results">下载模型成果 ↗</RouterLink>
      </nav>
    </div>
  </section>
</template>

<style scoped>
.atlas-lab { background:#edf1e9; }
.lab-tabs,.lab-links,.lab-context,.lab-legend { display:flex; align-items:center; flex-wrap:wrap; gap:12px 24px; }
.lab-context { margin:18px 0 25px; color:#405d50; font-size:14px; }
.low { color:#974420; }
.lab-tabs { margin:18px 0 28px; gap:5px 24px; }
.lab-links { margin-top:18px; font-size:14px; font-weight:600; color:var(--pine); }
.lab-links a:hover { text-decoration:underline; }
.lab-pair { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:24px; margin:24px 0; }
.lab-pair figure { border-top:2px solid var(--forest); padding-top:12px; }
.lab-pair figcaption { font-weight:600; font-size:16px; display:flex; flex-wrap:wrap; gap:10px; justify-content:space-between; }
.lab-pair a { color:var(--pine); font:13px var(--mono); }
.lab-pair img { width:100%; height:clamp(200px,29vw,455px); object-fit:contain; margin:8px 0; }
.lab-legend { font-size:14px; }
.lab-legend i { display:inline-block; width:11px; height:11px; margin-right:6px; }
.atlas .lab-note { margin-top:22px; }
.atlas-lab :deep(.topic-content) { background:#fff; border-radius:8px; }
.atlas-lab :deep(.topic-content h2) { font-size:21px; margin:14px 0; }
.atlas-lab :deep(.topic-content h3) { font-size:17px; margin:20px 0 8px; }
.atlas-lab :deep(.topic-content .topic-note) { margin:10px 0; font-size:14px; }
@media(max-width:720px){.lab-pair{grid-template-columns:1fr}.lab-context{gap:6px}.lab-tabs{gap:6px 16px}}
</style>
