<script setup lang="ts">
import { computed } from 'vue'
import { fmt, signed, type Experiment } from './data'

const props = defineProps<{
  grids: Experiment['grids']; index: number; pair: number[]; names: string[]; ids: string[]
}>()
const emit = defineEmits<{ choose: [index: number]; compare: [ids: number[]] }>()
const abbreviations: Record<string,string> = { object_mlp:'MLP',object_knn:'KNN',object_logistic:'LR',object_extra_trees:'ET',
  svm_6band:'SVM',rf_indices:'RF',object_rf:'地块RF',object_lightgbm:'LGBM',object_catboost:'Cat',stacking_before_crf:'Stack',obia_stacking:'+CRF' }
const labels = computed(() => props.ids.map(id=>abbreviations[id]))
const scores = computed(() => props.grids[props.index].scores)
// Fix the same symmetric scale across all three grids. A diagonal is a score, never a 0-point difference.
const extent = computed(() => Math.ceil(Math.max(...props.grids.map(g => {
  const a = g.scores.filter((v): v is number => v != null)
  return Math.max(...a) - Math.min(...a)
})) / 5) * 5)
const cells = computed(() => scores.value.map((a, row) => scores.value.map((b, col) => {
  const d = a != null && b != null ? +(b - a).toFixed(2) : null
  const strength = d === null ? 0 : Math.abs(d) / extent.value
  const selected = props.pair[0] === row && props.pair[1] === col
  const style = d == null || row === col ? {} : {
    backgroundColor: 'rgba(' + (d > 0 ? '25, 77, 112, ' : '175, 63, 43, ') + strength + ')',
    color: strength > .64 ? 'white' : '#102e40',
  }
  return { d, selected, style }
})))
const comparisons = computed(() => props.grids.map(g => {
  const a = g.scores[props.pair[0]], b = g.scores[props.pair[1]]
  return { a, b, d: a != null && b != null ? +(b - a).toFixed(2) : null }
}))
</script>

<template>
  <figure class="matrix-figure">
    <div class="matrix-heading">
      <span>行 A → 列 B</span>
      <span class="scale-label">差值 / 百分点</span>
      <span class="scale">−{{ extent }} <i></i> +{{ extent }}</span>
    </div>
    <div class="matrix-scroll" tabindex="0" aria-label="算法差值矩阵，可横向滚动">
    <table class="pair-matrix" aria-label="同网格方法逐对总体精度差值">
      <thead><tr>
        <th scope="col">A ＼ B</th>
        <th v-for="(label, i) in labels" :key="i" scope="col" :title="names[i]" :class="{ pick: pair[1]===i }">{{ label }}</th>
      </tr></thead>
      <tbody>
        <tr v-for="(line,i) in cells" :key="i">
          <th scope="row" :title="names[i]" :class="{ pick: pair[0]===i }">{{ labels[i] }}</th>
          <td v-for="(cell, j) in line" :key="j">
            <span v-if="cell.d == null" class="absent" :aria-label="names[i]+' 与 '+names[j]+' 无可比结果'">—</span>
            <span v-else-if="i===j" class="self" :aria-label="names[i]+' 总体精度 '+fmt(scores[i])+'%'">{{ fmt(scores[i]) }}%</span>
            <button v-else :aria-label="names[i]+' 对比 '+names[j]+'，'+signed(cell.d)+' 个百分点'"
              :aria-pressed="cell.selected" :style="cell.style" @click="emit('compare',[i,j])">
              {{ signed(cell.d) }}
            </button>
          </td>
        </tr>
      </tbody>
    </table>
    </div>
    <figcaption class="note">对角线是各方法的 OA。点选其余格子，用列方法 B 减去行方法 A。蓝色为提升，赭红为下降，斜纹为未评估。</figcaption>
    <table class="paired" aria-label="当前两种方法的各网格留出精度">
      <thead><tr><th>留出网格</th><th>A / %</th><th>B / %</th><th>差值 / 百分点</th></tr></thead>
      <tbody>
        <tr v-for="(c,i) in comparisons" :key="i" :class="{ current:i===index }">
          <th scope="row">
            <button v-if="c.d!=null" :aria-pressed="index===i" @click="emit('choose',i)">
              {{ grids[i].year }} · {{ grids[i].meters }} m
            </button>
            <span v-else>{{ grids[i].year }} · {{ grids[i].meters }} m</span>
          </th>
          <td>{{ fmt(c.a) }}</td>
          <td>{{ fmt(c.b) }}</td>
          <td :class="{ positive:c.d!=null && c.d>0, negative:c.d!=null && c.d<0 }">{{ c.d == null ? '不可比' : signed(c.d) }}</td>
        </tr>
      </tbody>
    </table>
  </figure>
</template>
<style scoped>
.matrix-figure { --up:#194d70; --down:#af3f2b; }
.matrix-heading,.scale { display:flex; align-items:center; }
.matrix-heading { gap:12px; margin:21px 0 8px; font-size:12px; color:#3c5148; flex-wrap:wrap; }
.scale-label { margin-left:auto; }
.scale { gap:6px; font:12px var(--mono); }
.scale i { height:10px; width:clamp(68px,8vw,140px); background:linear-gradient(90deg,var(--down),#fff 50%,var(--up)); }
.pair-matrix,.paired { font-variant-numeric:tabular-nums; }
.pair-matrix { table-layout:fixed; width:calc(100% + 8px); margin-inline:-4px; border-spacing:4px; }
.pair-matrix td,.pair-matrix th { padding:0; }
.pair-matrix th { font-size:13px; font-weight:500; color:var(--faded); }
.pair-matrix thead th { height:32px; }
.pair-matrix th:first-child { width:17%; text-align:left; }
.pair-matrix th.pick { color:var(--forest); font-weight:730; }
.pair-matrix td { background:#fff; }
.pair-matrix td > * { min-height:clamp(56px,4.55vw,80px); border:0; font-size:clamp(14px,1.29vw,21px); font-weight:600; padding:0; width:100%; display:grid; place-content:center; }
.pair-matrix .self { background:#e1e8df; color:var(--forest); font-weight:660; }
.pair-matrix .absent { background:repeating-linear-gradient(135deg,#eef1ed 0 3px,#f8f9f6 3px 6px); color:#56665e; }
.pair-matrix button { position:relative; }
.pair-matrix button:hover { box-shadow:inset 0 0 0 1px #1c433c; }
.pair-matrix button[aria-pressed=true] { outline:2px solid #0b3429; outline-offset:0; box-shadow:inset 0 0 0 2px #fff; }
.pair-matrix button[aria-pressed=true]::before { content:''; position:absolute; top:5px; left:5px; border-top:7px solid currentColor; border-right:7px solid transparent; }
.matrix-figure figcaption { margin-top:13px; }
.paired { margin-top:20px; width:100%; border-collapse:collapse; }
.paired th,.paired td { text-align:right; font-size:14px; padding:8px; border-bottom:1px solid var(--hairline); }
.paired th { font-weight:500; }
.paired th:first-child { text-align:left; }
.paired thead th { font-size:12px; color:var(--faded); }
.paired button { font:inherit; background:none; padding:4px 0; border:none; color:var(--pine); }
.paired button:hover { text-decoration:underline; }
.paired .current { background:#e6eee4; }
.paired .current * { font-weight:660; }
.paired .positive { color:var(--up); }
.paired .negative { color:var(--down); }
@media(max-width:1080px) {
  .pair-matrix th { font-size:12px; }
  .paired th,.paired td { font-size:13px; }
}
@media(max-width:500px) {
  .matrix-heading { font-size:11px; gap:7px; }
  .scale { font-size:10px; gap:4px; }
  .scale i { width:55px; height:8px; }
  .pair-matrix { width:calc(100% + 6px); margin-inline:-3px; border-spacing:3px; }
  .pair-matrix th { font-size:clamp(10px,2.86vw,12px); }
  .pair-matrix td > * { font-size:clamp(11px,3.18vw,14px); min-height:clamp(45px,13vw,61px); }
  .paired th,.paired td { font-size:12px; padding:6px 3px; }
  .paired thead th { font-size:11px; }
}
.matrix-scroll { overflow:auto; }
.matrix-scroll .pair-matrix { min-width:720px; width:100%; margin:0; border-spacing:2px; }
.matrix-scroll .pair-matrix th:first-child { width:64px; position:sticky; left:0; background:var(--fog); z-index:2; }
.matrix-scroll .pair-matrix th { font-size:12px; }
.matrix-scroll .pair-matrix td > * { min-height:36px; font-size:12px; }
</style>
