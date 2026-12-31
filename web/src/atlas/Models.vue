<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useLandStore } from '../stores/land'
import { landModelNames, dimensions, modelPrinciple } from '../services/modelInputs'
import { useReleaseData } from '../services/useReleaseData'
import AccuracyTable from '../components/AccuracyTable.vue'
import { ArrowLeftRight, Download } from '@lucide/vue'
import { fmt, pct, signed, exportCsv, type Experiment, type Town, type Survey } from './data'
import StoryLink from './StoryLink.vue'
import MethodChart from './MethodChart.vue'
import SceneStrip from './SceneStrip.vue'
import SurfaceLab from './SurfaceLab.vue'
import type { Palette } from './surface'

const props = defineProps<{ experiment: Experiment; district: Town; pixel?: {row:number;column:number}; scenes:Survey[]; palettes:Palette }>()
const emit = defineEmits<{ settled: [] }>()
const land = useLandStore()
const { data: binaryData } = useReleaseData<{
  metrics: { method:string; year:number; decision:string; fp:number; scored:number }[]
  area: { experiment:string; classifiable_coverage_pct:number }[]
}>('impervious')
const binaryLabels: Record<string,string> = {
  A_rf_spectral:'光谱 RF', B2_rf_context:'邻域 RF', C_xgboost_context:'XGBoost', D_rf_patch_context:'斑块等权 RF',
  E_agreement:'三模型一致', F_extra_trees_context:'ExtraTrees', G_mlp_context:'神经网络', H_knn_context:'K 近邻', I_logistic_context:'逻辑回归',
}
const binary = ref(false)
const year = defineModel<number>('year',{ required:true })
const index = ref(year.value===1992 ? 0 : 1)
watch(year, value => {
  if (grid.value.year!==value) setGrid(value===1992 ? 0 : 1)
})
const activeRows = computed(() => land.accuracy!.evaluations.filter(r =>
  r.year === props.experiment.grids[index.value].year && r.resolution_m === props.experiment.grids[index.value].meters))
const algos = computed(() => activeRows.value.map(r => ({
  id:r.model_id, name:landModelNames[r.model_id], kind:dimensions(r), note:modelPrinciple(r.model_id),
})))
// 按模型编号对齐不同网格。15 米只有 9 种对象模型，不改变两期分析的选择。
const grids = computed(() => props.experiment.grids.map(g => {
  const rows = land.accuracy!.evaluations.filter(r => r.year===g.year && r.resolution_m===g.meters)
  return {...g, groups:rows[0].group_count, pixels:rows[0].sample_count, scores:algos.value.map(a => {
    const v = rows.find(r => r.model_id === a.id)?.oa
    return v == null ? null : v*100
  })}
}))
const grid = computed(() => grids.value[index.value])
const preview = ref([0,1])
const pair = computed({
  get: () => index.value===2 ? preview.value : land.ids.map(id => algos.value.findIndex(a => a.id === id)),
  set: (v:number[]) => {
    if (index.value===2) preview.value = v
    else void land.selectPair(algos.value[v[0]].id,algos.value[v[1]].id)
  },
})
const names = computed(() => algos.value.map((a,i) => ({ ...a, index:i, score:grid.value.scores[i] })))
const winner = computed(() => [...names.value].sort((a,b) => b.score!-a.score!)[0])
const diff = computed(() => grid.value.scores[pair.value[1]]! - grid.value.scores[pair.value[0]]!)
const nets = computed(() => land.methods.map(m => m.expansion!.district.net_km2!))
function setGrid(i:number) {
  index.value=i
  year.value=grid.value.year
  if (i===2) {
    const candidates = [...land.ids, ...algos.value.map(a => a.id)]
    preview.value = Array.from(new Set(candidates.map(id => algos.value.findIndex(a => a.id === id)).filter(n => n>=0))).slice(0,2)
  }
}
function toggle(value:boolean) {
  binary.value = value
  if (value && index.value === 2) setGrid(1)
}
function choose(side:number, id:number) {
  const next = [...pair.value]
  if (next[1-side] === id) next[1-side] = next[side]
  next[side] = id
  pair.value = next
}
const focusMethod = ref(0)
const weak = computed(() => (binaryData.value?.area ?? []).map(e => ({
  id:e.experiment, model:binaryLabels[e.experiment], coverage:e.classifiable_coverage_pct,
  periods:[1992,2021].map(y => {
    const m = binaryData.value!.metrics.find(r => r.method===e.experiment && r.year===y && r.decision==='published')!
    return { errors:m.fp, samples:m.scored, share:m.scored ? m.fp/m.scored : null }
  }),
})))
const focus = computed(() => weak.value[focusMethod.value])
const period = computed(() => focus.value.periods[index.value])
const broadest = computed(() => weak.value.reduce((a,b) => a.coverage > b.coverage ? a : b))
function shade(ratio:number|null, coverage=false) {
  if (ratio==null) return {}
  const alpha = Math.max(0,Math.min(1,coverage ? (ratio-70)/30 : ratio/.04))
  return {
    backgroundColor:'rgba('+(coverage ? '25,77,112,' : '161,56,30,')+alpha+')',
    color:alpha>.60 ? '#fff' : '#172923',
  }
}
function download() {
  if (binary.value) {
    exportCsv('不透水面_弱标签_' + grid.value.year, [['方法','误报点','可判点','误报点占可判点_%','两期可判面积占比_%'],
      ...weak.value.map(e => {
        const v = e.periods[index.value]
        return [e.model,v.errors,v.samples,v.share==null ? null : +(v.share*100).toFixed(2),e.coverage]
      })])
  } else {
    exportCsv('同批留出_算法对比', [['年份','分辨率_m','空间组','像元数', ...algos.value.map(a => a.name + '_OA_%')],
      ...grids.value.map(g => [g.year,g.meters,g.groups,g.pixels,...g.scores])])
  }
}
</script>

<template>
  <section id="methods" class="methods">
    <div class="atlas-container atlas-grid method-hero">
      <div class="method-story" data-reveal>
        <span class="part">04 / Model comparison</span>
        <h2>同一片土地，<br>两种估计相差 <em>{{ fmt(Math.abs(nets[1]-nets[0]),3) }}</em> km²</h2>
        <p class="prose">在 {{ fmt(district.comparable_area_km2) }} km² 共同有效区内，对比 A、B 两种算法的建设用地净变化。切换下方方法，封面、街镇、专题和精度复核都会随 A 更新。</p>
        <div class="model-net">
          <div><span>A · {{ land.methods[0].model_name }}</span><b>{{ fmt(district.net_km2,3) }} <small>km²</small></b></div>
          <div><span>B · {{ land.methods[1].model_name }}</span><b>{{ fmt(nets[1],3) }} <small>km²</small></b></div>
        </div>
      </div>
      <SceneStrip v-if="pixel" :pixel="pixel" :scenes="scenes"/>
    </div>

    <SurfaceLab v-if="pixel" joint :pixel="pixel" :palettes="palettes" @settled="emit('settled')"/>
    <div id="experiments" class="atlas-container methods-body">
      <div class="bars-title method-head">
        <div class="line-tabs" role="group" aria-label="分类任务">
          <button :aria-pressed="!binary" @click="toggle(false)">四类土地覆盖</button>
          <button :aria-pressed="binary" @click="toggle(true)">不透水面</button>
        </div>
        <div class="row-tools">
          <div class="switch-set" role="group" aria-label="算法对比网格">
            <button v-for="(g,i) in grids.slice(0,binary ? 2 : 3)" :key="i" :aria-pressed="i===index" @click="setGrid(i)">{{ g.year }} · {{ g.meters }} m</button>
          </div>
          <button class="flat-link" aria-label="导出当前实验 CSV" title="导出实验表" @click="download"><Download :size="17"/></button>
        </div>
      </div>

      <div v-if="!binary" class="atlas-grid model-detail">
        <div class="oa-chart">
          <h3>同网格总体精度 <small>OA / %</small></h3>
          <p class="note">当前网格含 {{ grid.groups }} 个空间留出组，共 {{ fmt(grid.pixels,0) }} 个像元。<b>{{ winner.name }}</b> 的正确分类比例最高，为 <b>{{ fmt(winner.score) }}%</b>。</p>
          <MethodChart :grids="grids" :index="index" :names="algos.map(a=>a.name)" :ids="algos.map(a=>a.id)" :pair="pair" @choose="setGrid" @compare="pair=$event"/>
          <p v-if="grid.meters===15" class="note warn">15 米仅提供 2021 年的 9 种对象模型。跨年专题继续使用两期 30 米结果。</p>
          <p v-else class="note">同年各方法使用同一批空间留出样本。A 决定图志各章的统计，B 用于对照。</p>
        </div>
        <div class="pair-readout">
          <div class="bars-title"><h3>方法 A 与 B</h3><button class="flat-link" aria-label="交换对比方法" @click="pair=[pair[1],pair[0]]"><ArrowLeftRight :size="16"/>交换</button></div>
          <div v-for="(id,side) in pair" :key="side" class="pair-block">
            <label><span>{{ side ? 'B' : 'A' }}</span>
              <select :aria-label="'对比方法 ' + (side ? 'B' : 'A')" :value="id" @change="choose(side,Number(($event.target as HTMLSelectElement).value))">
                <option v-for="a in names" :key="a.index" :value="a.index">{{ a.name }}</option>
              </select>
              <b>{{ fmt(grid.scores[id]) }}%</b>
            </label>
            <p class="note">{{ algos[id].kind }}。{{ algos[id].note }}</p>
          </div>
          <div class="model-delta" aria-live="polite">
            <span>{{ grid.year }} · {{ grid.meters }} m　总体精度 B − A</span>
            <strong :class="{ negative:diff<0 }">{{ signed(diff) }} <small>个百分点</small></strong>
          </div>
          <p class="note">建设用地 F1　A {{ pct(activeRows[pair[0]].class_metrics[0].f1) }} · B {{ pct(activeRows[pair[1]].class_metrics[0].f1) }}。差值使用未取整的总体准确率计算。</p>
          <RouterLink to="/comparison" class="flat-link">并排查看分类图、输入字段与错分原因 →</RouterLink>
        </div>
      </div>

      <div v-else-if="weak.length" class="atlas-grid model-detail">
        <div class="weak-chart">
          <h3>误报与覆盖范围如何权衡？</h3>
          <p class="note">前两列按各年训练区的空间四折验证结果，列出误报点占本方案可判点的比例。最后一列统计两期都可明确判类的面积占全区的比例。</p>
          <table class="weak-matrix" aria-label="不透水面方案的误报与可判面积">
            <thead>
              <tr><th scope="col">方案</th>
                <th v-for="(g,j) in grids.slice(0,2)" :key="g.year" scope="col" :class="{ focused:j===index }">{{ g.year }}<small>误报 / 可判</small></th>
                <th scope="col">两期<small>可判面积</small></th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(r,i) in weak" :key="r.model">
                <th scope="row" :class="{ focused:i===focusMethod }">{{ r.model }}</th>
                <td v-for="(v,j) in r.periods" :key="j">
                  <button :aria-pressed="i===focusMethod && j===index" :style="shade(v.share)"
                    :aria-label="grids[j].year+' 年 '+r.model+'，误报 '+v.errors+' 点，可判 '+v.samples+' 点'"
                    @click="focusMethod=i; setGrid(j)">
                    {{ pct(v.share) }}<small>{{ v.errors }} / {{ fmt(v.samples,0) }}</small>
                  </button>
                </td>
                <td><span :style="shade(r.coverage,true)">{{ fmt(r.coverage) }}%</span></td>
              </tr>
            </tbody>
          </table>
          <p class="note">赭色越深，误报点占比越高（0–4%）。蓝色越深，可判面积占比越高（70–100%）。点选任一年份下的数值查看方案。</p>
        </div>
        <aside class="pair-readout" aria-live="polite">
          <h3>{{ focus.model }}</h3>
          <p class="prose">{{ grid.year }} 年的 {{ fmt(period.samples,0) }} 个可判点中，{{ period.errors }} 个被误报为不透水面，占 {{ pct(period.share) }}。</p>
          <div class="model-delta"><span>两期均可判定的区域占全区面积</span>
            <strong>{{ fmt(focus.coverage) }}<small>%</small></strong></div>
          <p class="note" v-if="focus.coverage < broadest.coverage">比可判范围最大的 {{ broadest.model }} 少 {{ fmt(broadest.coverage-focus.coverage) }} 个百分点。</p>
          <p class="note" v-else>该方案的两期可判面积占比最高。覆盖范围大，不代表分类更准确。</p>
          <p v-if="focus.id==='E_agreement'" class="note">光谱随机森林、邻域随机森林和邻域 XGBoost 都以至少 0.65 的分数判为同一类时，方案 E 才给出结果。</p>
          <p class="note">这些点由已有地图共同标注。各方案可判点集合不同，不能直接比较误报个数，也不能将表中占比视作独立验证的误报率。</p>
        </aside>
      </div>
      <details v-if="!binary" class="compare-panel classifier-page model-guide">
        <summary>全部 {{ algos.length }} 种方案的精度、中文指标说明与计算过程</summary>
        <AccuracyTable :rows="activeRows" :selected="pair.map(i => algos[i].id)" :focus="-1" :labels="['建设用地','耕地','林草植被','水体']" :metrics-csv="land.accuracy?.metrics_csv" />
      </details>
      <RouterLink v-else class="flat-link" to="/impervious">打开不透水面图层、共同可判点和误报检查 →</RouterLink>
      <StoryLink to="accuracy" :question="'复核 '+year+' 年的分类结果，错误主要发生在哪两类地物之间？'"/>
    </div>
  </section>
</template>

<style scoped>
.methods { padding:var(--section) 0 clamp(20px,2vw,34px); }
.method-story { grid-column:1/8; }
.method-story em { color:var(--pine); font-weight:560; font-style:normal; }
.method-story .prose { max-width:34em; margin-top:20px; }
.model-net { display:flex; gap:clamp(26px,4vw,72px); margin-top:27px; }
.model-net span { color:var(--faded); font-size:14px; }
.model-net b { display:block; font-size:clamp(32px,3vw,54px); line-height:1.25; font-weight:540; letter-spacing:-.035em; margin-top:4px; }
.model-net > div:last-child b,.model-detail .note b { color:var(--pine); }
.model-net small { font-size:.42em; letter-spacing:0; }
.methods-body { padding-top:clamp(45px,5.5vw,92px); }
.methods-body .line-tabs { border:0; }
.method-head { border-bottom:1px solid var(--hairline); }
.method-head .row-tools { padding-bottom:14px; }
.method-head .line-tabs button { font-size:20px; padding-bottom:22px; padding-top:7px; }
.model-detail { margin-top:42px; }
.oa-chart,.weak-chart { grid-column:1/7; }
.oa-chart h3 small { font:14px var(--mono); margin-left:8px; }
.model-detail .note { margin-top:12px; }
.oa-chart .warn { color:#974420; }
.pair-readout { grid-column:8/-1; border-top:2px solid var(--forest); padding-top:20px; }
.pair-block { padding:20px 0; }
.pair-block + .pair-block { border-top:1px solid var(--hairline); }
.pair-block label { display:flex; align-items:center; gap:10px; }
.pair-block label b { font-size:16px; font-weight:600; }
.pair-block label span { font:15px var(--mono); background:#deeadc; color:#176043; border-radius:50%; width:32px; height:32px; display:grid; place-items:center; }
.pair-block select { min-width:0; flex:1; padding:9px 11px; border:1px solid var(--hairline); border-radius:5px; background:white; color:var(--forest); font-size:15px; font-weight:570; }
.model-delta { border-top:1px solid var(--hairline); padding-top:18px; }
.model-delta span { font-size:13px; color:var(--faded); }
.model-delta strong { display:block; margin-top:6px; font-size:clamp(38px,3.3vw,60px); letter-spacing:-.035em; line-height:1.15; font-weight:530; color:#194d70; }
.model-delta strong.negative { color:#af3f2b; }
.model-delta small { font-size:.37em; letter-spacing:0; }
.weak-matrix { margin:20px -3px 0; width:calc(100% + 6px); table-layout:fixed; border-spacing:3px; }
.weak-matrix th { color:var(--faded); font-size:14px; font-weight:520; padding:6px 0; }
.weak-matrix th:first-child { text-align:left; width:27%; }
.weak-matrix th.focused { color:var(--forest); font-weight:700; }
.weak-matrix td { padding:0; background:#fff; }
.weak-matrix td > * { display:grid; place-content:center; gap:4px; width:100%; border:0; padding:0; font-size:clamp(15px,1.3vw,20px); font-weight:600; min-height:clamp(65px,5.3vw,86px); }
.weak-matrix small { display:block; font-size:12px; font-weight:450; }
.weak-matrix button:hover { box-shadow:inset 0 0 0 1px #1c433c; }
.weak-matrix button[aria-pressed=true] { outline:2px solid var(--forest); box-shadow:inset 0 0 0 2px #fff; }
.pair-readout .prose { margin:23px 0; }
@media(max-width:1070px) {
  .pair-readout { grid-column:7/-1; margin-left:22px; }
  .method-story { grid-column:1/7; }
  .method-story h2 { font-size:clamp(24px,2.9vw,35px); }
}
@media(max-width:820px) {
  .method-story { grid-column:1/-1; }
  .method-hero { row-gap:32px; }
  .oa-chart,.weak-chart,.pair-readout { grid-column:1/-1; margin:0; }
  .model-detail { row-gap:38px; margin-top:32px; }
  .method-head { border-bottom:0; }
  .method-head .row-tools { width:100%; justify-content:space-between; gap:6px; padding:0; }
  .method-head .line-tabs { width:100%; border-bottom:1px solid var(--hairline); }
  .method-head .line-tabs button { padding:0 0 15px; font-size:17px; }
}
@media(max-width:720px) {
  .method-story h2 { font-size:clamp(21px,6.05vw,34px); }
  .model-net { gap:26px; margin-top:26px; }
  .model-net span { font-size:12px; }
  .model-net b { font-size:30px; }
  .method-head .switch-set button { padding-inline:8px; font-size:11px; }
  .pair-block select { font-size:14px; }
  .pair-block label b { font-size:14px; }
  .weak-matrix th { font-size:12px; }
  .weak-matrix small { font-size:11px; }
  .weak-matrix td > * { font-size:14px; min-height:60px; }
}
@media(max-width:380px) {
  .method-head .switch-set button { padding-inline:5px; font-size:10px; }
  .model-net { gap:16px; }
  .model-net span { font-size:11px; }
  .weak-matrix small { font-size:10px; }
  .weak-matrix td > * { font-size:13px; }
}
.model-guide { margin-top:30px; padding:20px; }
.model-guide summary { margin-bottom:12px; }
.model-net > div { min-width:0; }
.model-net b { font-size:clamp(22px,2.3vw,40px); }
@media(min-width:1071px){ .oa-chart { grid-column:1/9; } .oa-chart + .pair-readout { grid-column:9/-1; } }
</style>
