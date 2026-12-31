<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useLandStore } from '../stores/land'
import { useRoute } from 'vue-router'
import { Check, Download, RotateCcw } from '@lucide/vue'
import { useAnalysis } from '../services/useAnalysis'
import { useReleaseStore } from '../stores/release'
import type { ExpansionQuery, ExpansionMetric } from '../types/api'
import { fmt, pct, exportCsv, townTable, type Area, type Town } from './data'
import LandSelector from '../components/LandSelector.vue'
import TownPlot from './TownPlot.vue'
import TownRelation from './TownRelation.vue'
import TownRanking from './TownRanking.vue'
import TownTernary from './TownTernary.vue'
import StoryLink from './StoryLink.vue'

const props = defineProps<{ area: Area }>()
const release = useReleaseStore()
const route = useRoute()
const land = useLandStore()
const all = computed(() => props.area.townships)
const ids = all.value.map(t => t.unit_id)
const presets = [
  { label:'全部', ids }, { label:'街道', ids:all.value.filter(t => t.unit_type === 'street').map(t => t.unit_id) },
  { label:'镇', ids:all.value.filter(t => t.unit_type === 'town').map(t => t.unit_id) },
]
const metrics = { net_km2:'净增面积', added_km2:'新增面积', lost_km2:'减少面积', annual_intensity_pct:'年均扩张强度' }
const tabs = ['环形矩阵', '三元图', '关联散点', '三维对比', '明细']
const mode = ref(0)
watch(() => route.fullPath, () => {
  if (route.name === 'drivers' || route.query.tab === 'drivers') mode.value = 2
}, { immediate: true })
const choice = ref([...ids])
const metric = ref<ExpansionMetric>('net_km2')
const focus = defineModel<string>('focus',{ required:true })
const isRate = computed(() => metric.value === 'annual_intensity_pct')
const unit = computed(() => isRate.value ? '%/年' : 'km²')
const { result, error, execute, loading } = useAnalysis<ExpansionQuery>('expansion', () => release.manifest!.run_id!)
const selection = computed(() => ({ metric:metric.value, units:choice.value }))
watch(selection, payload => { if (!choice.value.includes(focus.value)) focus.value=''; void execute(payload) }, { immediate:true, deep:true })
const emit = defineEmits<{ settled: [] }>()
watch(loading, busy => { if (!busy) emit('settled') }, { once:true })
const group = computed(() => !error.value ? result.value?.groups[land.model] : null)
const rows = computed(() => [...(group.value?.rows ?? []) as Town[]].sort((a,b) => b[metric.value] - a[metric.value]))
const current = computed(() => rows.value.find(t => t.unit_id === focus.value) || rows.value[0])
const byNet = computed(() => [...all.value].sort((a,b) => b.net_km2 - a.net_km2))
const topThree = computed(() => byNet.value.slice(0,3).reduce((sum,t) => sum+t.net_km2,0))
const fastest = computed(() => [...all.value].sort((a,b) => b.annual_intensity_pct-a.annual_intensity_pct)[0])
watch(focus, id => {
  if (id && !choice.value.includes(id)) choice.value = [...choice.value, id]
})
function selectRank(id:string) { focus.value=id }
function compareSpeed() { choice.value=[...ids]; metric.value='net_km2'; focus.value=fastest.value.unit_id; mode.value=0 }
function reset() { choice.value = [...ids]; metric.value = 'net_km2'; mode.value = 0; focus.value = '' }
function changeTown(id: string) {
  choice.value = choice.value.includes(id) ? choice.value.filter(v => v !== id) : [...choice.value, id]
}
</script>

<template>
  <section id="towns" class="atlas-section is-white">
    <div class="atlas-container">
      <div class="atlas-grid section-intro" data-reveal>
        <div><span class="part">03 / Townships</span><h2>前三个街镇贡献了<br>全区净增的 <em>{{ pct(topThree/area.district.net_km2) }}</em></h2></div>
        <p class="prose">{{ byNet.slice(0,3).map(t=>t.name).join('、') }}共净增 <b>{{ fmt(topThree) }} km²</b>。若将净增除以辖区面积和 {{ area.elapsed_years }} 年，年均扩张强度最高的是<b>{{ fastest.name }}</b>，它在净增面积上仅排第 {{ byNet.indexOf(fastest)+1 }}。</p>
      </div>
      <div class="atlas-model-row"><LandSelector label="街镇分析算法"/><RouterLink class="flat-link" to="/workbench?tab=expansion">对照两种算法的扩张排名 ↗</RouterLink></div>
      <div class="atlas-grid town-grid">
        <aside class="town-filter">
          <div class="bars-title">
            <h3>选取街镇</h3>
            <button class="flat-link" @click="reset"><RotateCcw :size="14"/>重置</button>
          </div>
          <div class="town-groups" role="group" aria-label="街镇分组">
            <button v-for="preset in presets" :key="preset.label" :aria-pressed="choice.length === preset.ids.length && preset.ids.every(id => choice.includes(id))" @click="choice=[...preset.ids]">
              {{ preset.label }} <small>{{ preset.ids.length }}</small>
            </button>
          </div>
          <div class="town-choices" role="group" aria-label="按街镇筛选">
            <button v-for="t in all" :key="t.unit_id" :aria-pressed="choice.includes(t.unit_id)"
              :disabled="choice.length === 1 && choice.includes(t.unit_id)" @click="changeTown(t.unit_id)">
              <i><Check v-if="choice.includes(t.unit_id)" :size="12" :stroke-width="3"/></i>{{ t.name }}
            </button>
          </div>
          <div class="town-summary" aria-live="polite">
            <span class="sum-label">{{ choice.length }} 个街镇 · {{ isRate ? '加权年均扩张强度' : metrics[metric] + '合计' }}</span>
            <p class="number" data-test="town-aggregate">{{ fmt(loading ? null : group?.aggregate, isRate ? 3 : 2) }} <small>{{ unit }}</small></p>
            <p v-if="error" role="alert" class="atlas-error">{{ error }} <button class="flat-link" @click="execute(selection)">重试</button></p>
            <span v-else class="response" :class="{pending:loading}">{{ loading ? '正在查询…' : '已按选择范围重算' }}</span>
          </div>
          <button class="speed-link flat-link" @click="compareSpeed">对照{{ fastest.name }}的两项名次 ↗</button>
        </aside>
        <div class="town-display" :aria-busy="loading">
          <div class="bars-title town-top">
            <div role="group" aria-label="扩张指标" class="switch-set">
              <button v-for="(name, key) in metrics" :key="key" :aria-pressed="metric===key" @click="metric=key">{{ name }}</button>
            </div>
            <button class="flat-link export-selection" :disabled="!rows.length || loading" @click="exportCsv('街镇扩张_所选范围_'+land.model,townTable(rows))"><Download :size="16"/>导出 CSV</button>
          </div>
          <div class="line-tabs" role="group" aria-label="街镇图表">
            <button v-for="(tab, i) in tabs" :key="tab" :aria-pressed="mode===i" @click="mode=i">{{ tab }}</button>
          </div>
          <div v-if="rows.length" class="table-figure">
            <template v-if="mode < 2">
              <component :is="mode===0 ? TownRanking : TownTernary" :rows="rows" :metric="metric" :label="metrics[metric]" :unit="unit"
                :selected="current.unit_id" @choose="selectRank"/>
              <p class="town-readout" aria-live="polite"><b>{{ current.name }}</b> 的建设用地从 {{ fmt(current.built_1992_km2) }} 变为 {{ fmt(current.built_2021_km2) }} km²，净增 {{ fmt(current.net_km2) }} km²。两期共同有效覆盖率为 {{ pct(current.valid_ratio) }}。<strong v-if="current.valid_ratio < .9">有效范围较小，比较时需谨慎。</strong>
                <RouterLink to="/#change" @click="focus=current.unit_id">查看该街镇的面积增减 ↑</RouterLink>
              </p>
            </template>
            <TownRelation v-else-if="mode===2" v-model:selected="focus" :rows="rows" :metric="metric" :label="metrics[metric]" :unit="unit"/>
            <TownPlot v-else-if="mode===3" v-model:selected="focus" :rows="rows" :metric="metric" :label="metrics[metric]" :unit="unit"/>
            <div v-else>
              <p class="note">面积单位为 km²，强度单位为 %/年。表内按{{ metrics[metric] }}降序排列。</p>
              <div class="table-scroll" tabindex="0" aria-label="街镇扩张明细">
                <table class="atlas-table">
                  <thead><tr><th>街镇</th><th>1992</th><th>2021</th><th>新增</th><th>减少</th><th>净增</th><th>强度</th><th>覆盖率</th></tr></thead>
                  <tbody><tr v-for="t in rows" :key="t.unit_id">
                    <th>{{ t.name }}</th><td>{{ fmt(t.built_1992_km2) }}</td><td>{{ fmt(t.built_2021_km2) }}</td>
                    <td>{{ fmt(t.added_km2) }}</td><td>{{ fmt(t.lost_km2) }}</td><td>{{ fmt(t.net_km2) }}</td>
                    <td>{{ fmt(t.annual_intensity_pct,3) }}</td><td>{{ pct(t.valid_ratio,1) }}</td>
                  </tr></tbody>
                </table>
              </div>
            </div>
          </div>
          <p v-else-if="loading" class="note">读取所选街镇…</p>
        </div>
      </div>
      <StoryLink to="methods" :question="'全区净增 '+fmt(area.district.net_km2)+' km²，换一种算法会怎样？'"/>
    </div>
  </section>
</template>

<style scoped>
.town-grid { align-items:start; }
.town-filter { grid-column:1/5; border-top:2px solid var(--forest); padding:24px 0 0; }
.town-display { grid-column:5/-1; margin-left:clamp(16px,3.2vw,65px); min-height:570px; }
.town-groups { display:flex; gap:18px; border-bottom:1px solid var(--hairline); margin-top:18px; padding-bottom:14px; }
.town-groups button { border:0; background:none; font-size:14px; font-weight:550; padding:5px 0; color:var(--faded); }
.town-groups small { font:12px var(--mono); margin-left:2px; }
.town-groups button[aria-pressed=true] { color:var(--pine); font-weight:700; }
.town-choices { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:3px 12px; padding:16px 0 26px; }
.town-choices button { display:flex; align-items:center; gap:10px; font-size:14px; background:none; border:0; padding:8px 0; }
.town-choices i { width:16px; height:16px; border:1px solid #839790; border-radius:4px; display:grid; place-items:center; }
.town-choices [aria-pressed=true] i { background:var(--pine); color:white; border-color:var(--pine); }
.town-choices button:hover { color:var(--pine); }
.town-summary { border-top:1px solid var(--hairline); padding-top:24px; }
.sum-label { font-size:14px; color:var(--faded); }
.town-summary .number { color:var(--pine); margin:10px 0 16px; }
.town-display .line-tabs { margin:32px 0 16px; }
.town-top .switch-set button { font-size:13px; padding-inline:14px; }
.town-display[aria-busy=true] .table-figure { opacity:.38; pointer-events:none; }
.town-readout a { color:var(--pine); white-space:nowrap; border-bottom:1px solid currentColor; }
.town-grid .speed-link { margin-top:18px; font-size:13px; }
#towns h2 em { font-style:normal; color:var(--pine); font-weight:560; }
.town-readout { border-left:3px solid var(--pine); padding:4px 0 4px 14px; margin-top:22px!important; font-size:14px; color:var(--faded); line-height:1.8; }
.town-readout strong { color:var(--accent); }
.town-readout b { color:var(--pine); }
@media(max-width:1120px) { .town-top .switch-set button { padding:6px 10px; font-size:12px; } }
@media(max-width:980px) {
  .town-filter,.town-display { grid-column:1/-1; margin:0; }
  .town-filter { display:grid; grid-template-columns:1fr 1fr; column-gap:20px; align-items:start; }
  .town-filter .bars-title,.town-groups,.town-choices { grid-column:1; }
  .town-summary { grid-column:2; grid-row:1 / span 3; border:0; padding:14px 0 0 20px; }
  .town-choices { grid-template-columns:repeat(3,1fr); }
  .town-choices button { gap:6px; font-size:13px; }
  .town-display { min-height:0; }
}
@media(max-width:720px) {
  .town-filter { display:block; padding-top:18px; }
  .town-groups { margin-top:10px; padding-bottom:10px; }
  .town-choices { padding:12px 0 18px; gap:2px 6px; }
  .town-choices button { font-size:12px; min-height:36px; }
  .town-summary { display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:7px; background:var(--fog); padding:18px; }
  .town-summary .number { width:100%; order:3; margin:0; font-size:38px; }
  .sum-label { font-size:12px; }
  .town-summary .response { font-size:11px; }
  .town-top { margin-top:14px; }
  .town-top .switch-set { width:100%; justify-content:space-between; }
  .town-top .switch-set button { padding-inline:5px; flex:1; font-size:clamp(10px,3vw,13px); }
  .town-top .export-selection { margin-left:auto; font-size:13px; }
  .town-display .line-tabs button { font-size:clamp(11px,3.2vw,14px); }
  .town-grid .speed-link { margin-top:8px; }
  .town-display .line-tabs { margin-top:12px; justify-content:space-between; gap:6px; }

}
</style>
