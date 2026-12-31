<script setup lang="ts">
import { computed, ref } from 'vue'
import { ArrowRight } from '@lucide/vue'
import AccuracyTable from './AccuracyTable.vue'
import PublicMatrix from './PublicMatrix.vue'
import { useModelPair } from '../services/useModelPair'
import { displayName, landModelNames as names } from '../services/modelInputs'
import { useLandStore } from '../stores/land'
import type { AccuracyEvaluation, ClassificationPair } from '../types/api'
import ClassifierPair from './ClassifierPair.vue'
import ComparisonReadout from './ComparisonReadout.vue'

const props = defineProps<{ rows: AccuracyEvaluation[]; metricsCsv?: string; pairs?: ClassificationPair[] }>()
const legend: [string, string][] = [['建设用地', '#D95F02'], ['耕地', '#E6C84F'], ['林草植被', '#2E8B57'], ['水体', '#377EB8']]
const choices = computed(() => props.rows.map(row => row.model_id))
const byId = computed(() => Object.fromEntries(props.rows.map(row => [row.model_id, row])))
const maps = computed(() => Object.fromEntries(props.rows.filter(row => row.map_path).map(row => [row.model_id, row.map_path!])))
const land = useLandStore()
// 单年 15 米的可选模型少两种，其选择不改变跨年统计使用的 30 米模型。
const preview = useModelPair(choices, [land.ids[0], land.ids[1]])
const selected = computed(() => props.rows[0]?.resolution_m === 15 ? preview.selected.value : land.ids)
function choose(side: number, id: string) {
  if (props.rows[0]?.resolution_m === 15) preview.choose(side, id)
  else void land.choose(side, id)
}
const pair = computed(() => selected.value.map(id => byId.value[id]!))
const changes = computed(() => props.pairs?.find(row => selected.value.every(id => id in row.only_correct)))
const first = computed(() => props.rows[0])
const sum = (counts: number[]) => counts.reduce((total, n) => total + n, 0)
const format = (n: number) => n.toLocaleString('zh-CN')
const focus = ref(-1)
const categories = ['全部地类', ...legend.map(([label]) => label)]
const category = computed(() => legend[focus.value]?.[0])
const pairNames = computed(() => selected.value.map(id => displayName(names[id] ?? id)))

// 混淆矩阵按行记录人工地类，按列记录预测地类。单类只用人工标为该类的格子作分母。
function counts(row: AccuracyEvaluation) {
  const matrix = row.confusion_matrix!
  const index = focus.value
  if (index === -1) {
    return { total: row.sample_count, correct: sum(matrix.map((line, i) => line[i])), extra: 0 }
  }
  const correct = matrix[index][index]
  return { total: sum(matrix[index]), correct, extra: sum(matrix.map(line => line[index])) - correct }
}
function sameTest(rows: AccuracyEvaluation[]) {
  const reference = rows[0]
  return !!reference?.holdout_id && rows.every(row => row.holdout_id === reference.holdout_id
    && row.sample_count === reference.sample_count && row.confusion_matrix
    && sum(row.confusion_matrix.flat()) === row.sample_count)
}
const comparable = computed(() => pair.value.length === 2 && sameTest(pair.value))
const scores = computed(() => pair.value.map(counts))
const ranking = computed(() => sameTest(props.rows) ? props.rows
  .map(row => ({ id: row.model_id, ...counts(row) })).sort((a, b) => b.correct - a.correct) : [])
const leaders = computed(() => ranking.value.filter(item => item.correct === ranking.value[0].correct)
  .map(item => names[item.id]).join('、'))
const context = computed(() => category.value
  ? '只看人工标为' + category.value + '的 ' + format(scores.value[0].total) + ' 格。横条表示其中有多少被正确认出。'
  : '用同一批没参加训练的 ' + first.value.group_count + ' 组人工标注地块做测试。横条表示全部测试格子中分对的比例。')

// 取两张表中同一类错误数量差距最大的一项，不能把数量差当作逐格纠错数。
const largestGap = computed(() => {
  const [a, b] = pair.value.map(row => row.confusion_matrix!)
  const errors = a.flatMap((line, i) => line.map((n, j) => ({ i, j, left: n, right: b[i][j], gap: Math.abs(n - b[i][j]) })))
  return errors.filter(({ i, j, gap }) => i !== j && gap > 0 && (focus.value === -1 || focus.value === i))
    .sort((x, y) => y.gap - x.gap)[0]
})
const pct = (value?: number | null) => typeof value === 'number' ? (100 * value).toFixed(2) + '%' : '—'
function delta(a?: number | null, b?: number | null) {
  if (a == null || b == null) return '—'
  return (b > a ? '+' : '') + ((b - a) * 100).toFixed(2) + ' 个百分点'
}
</script>

<template>
  <template v-if="first">
    <p class="compare-note">
      把新都卫星影像划成 {{ first.resolution_m }} 米 × {{ first.resolution_m }} 米的格子。从 {{ rows.length }} 种方案中选两种，看看谁分对得更多，哪些地类容易混淆。
      <span v-if="first.resolution_m === 15">15 米仅有 2021 年的分类结果。查看两期地类转移请切换到 30 米。</span>
      <span v-else>后续专题跟随 A，工作台同时对照 B。交换两侧可把 B 设为主模型。</span>
    </p>
    <ClassifierPair v-if="Object.keys(maps).length" :choices="choices" :selected="selected" :maps="maps" :inputs="byId"
                    :period="first.year + ' 年 ' + first.resolution_m + ' m'" :names="names" :legend="legend"
                    @choose="choose">
      <template #finding>
        <ComparisonReadout v-if="comparable" :names="pairNames" :correct="scores.map(s => s.correct)"
                           :total="scores[0].total" :category="category" :context="context">
          <template #filter>
            <div class="focus-tabs" role="group" aria-label="对比地类">
              <button v-for="(label, i) in categories" :key="label" :aria-pressed="focus === i - 1"
                      @click="focus = i - 1">{{ label }}</button>
            </div>
          </template>
          <template v-if="largestGap">
            <strong>把{{ legend[largestGap.i][0] }}认成{{ legend[largestGap.j][0] }}的格数相差最多。</strong>
            {{ pairNames[0] }} 错了 {{ format(largestGap.left) }} 格，{{ pairNames[1] }} 错了 {{ format(largestGap.right) }} 格。
          </template>
          <template v-else>两种方案在各项误判上的格数相同。</template>
          <div v-if="category" class="extra">
            <strong>误报指把其他地类错当成{{ category }}。</strong>{{ pairNames[0] }} 误报 {{ format(scores[0].extra) }} 格，{{ pairNames[1] }} 误报 {{ format(scores[1].extra) }} 格。
          </div>
        </ComparisonReadout>
        <p v-else class="compare-note">当前方案的测试格子无法一一对齐，下面分别展示各自的结果。</p>
        <details v-if="ranking.length && ranking[0].total" class="leaders">
          <summary>查看全部 {{ ranking.length }} 种方案<span>{{ category ? '认出' + category + '最多' : '总体正确率最高' }}的是 {{ leaders }}（{{ pct(ranking[0].correct / ranking[0].total) }}）</span></summary>
          <p class="compare-note">{{ first.year }} 年 · {{ first.resolution_m }} 米 · {{ first.group_count }} 组测试地块。按{{ category ? '认出的' + category : '分对的' }}格子数排序。<template v-if="category">误报单独统计，越少越好。</template>点击 A 或 B 可替换上方方案。各方案使用的特征和后处理可能不同。</p>
          <div v-for="entry in ranking" :key="entry.id" class="rank-line" :class="{ focused: category }">
            <strong>{{ names[entry.id] }}</strong>
            <span>{{ format(entry.correct) }} / {{ format(entry.total) }}</span>
            <b>{{ pct(entry.correct / entry.total) }}</b>
            <small v-if="category">误报 {{ format(entry.extra) }} 格</small>
            <div>
              <button v-for="(side, i) in ['A','B']" :key="side" :aria-label="names[entry.id] + ' 选为 ' + side"
                      :aria-pressed="selected[i] === entry.id" @click="choose(i, entry.id)">{{ side }}</button>
            </div>
          </div>
        </details>
      </template>
      <template #default="{ id, index }">
        <template v-if="category && comparable">
          <span>认出{{ category }}<b>{{ format(scores[index].correct) }} 格</b></span>
          <span>漏掉<b>{{ format(scores[index].total - scores[index].correct) }} 格</b></span>
          <span>误报<b>{{ format(scores[index].extra) }} 格</b></span>
        </template>
        <template v-else>
          <span>总体正确率<b>{{ pct(byId[id].oa) }}</b></span>
          <span>各组正确率的平均值<b>{{ pct(byId[id].group_equal_oa) }}</b></span>
        </template>
      </template>
      <template #afterMap="{ id }">
        <RouterLink v-if="first.resolution_m === 30" class="transfer-link"
                    :to="{ path: '/transitions', query: { model: id } }">
          查看 {{ displayName(names[id] ?? id) }} 的两期地类转移 <ArrowRight :size="15" />
        </RouterLink>
      </template>
    </ClassifierPair>
    <details class="compare-panel">
      <summary>全部算法精度 · {{ rows.length }} 种方案的中文解释、计算方法和下载表格</summary>
      <div v-if="comparable" class="pair-summary">
        <strong>同一批测试格子 · B 减 A</strong>
        <span>总体精度 <b>{{ delta(pair[0].oa, pair[1].oa) }}</b></span>
        <span>{{ category || '建设用地' }} F1 <b>{{ delta(pair[0].class_metrics[Math.max(0, focus)]?.f1, pair[1].class_metrics[Math.max(0, focus)]?.f1) }}</b></span>
        <div v-if="changes" class="pair-detail">全部地类中有 {{ format(changes.disagree) }} 格预测不同，其中只有 B 分对的有 {{ format(changes.only_correct[selected[1]]) }} 格，只有 A 分对的有 {{ format(changes.only_correct[selected[0]]) }} 格。</div>
      </div>
      <AccuracyTable :rows="rows" :selected="selected" :labels="categories.slice(1)" :focus="focus" :metrics-csv="metricsCsv" />
    </details>
    <details class="compare-panel">
      <summary>查看每种地类被认成了什么（混淆矩阵）</summary>
      <p class="compare-note">先看左侧的人工标注，再横着读算法把它分到了哪一类。绿色格子是分对的数量，其余格子是分错的数量。</p>
      <div class="matrix-grid">
        <div v-for="(row, idx) in pair" :key="row.model_id">
          <h3>{{ idx ? 'B' : 'A' }} · {{ names[row.model_id] }}</h3>
          <div v-if="row.confusion_matrix" class="data-table-wrap"><table class="data-table">
            <thead><tr><th>真值 / 预测</th><th v-for="[label] in legend" :key="label">{{ label }}</th></tr></thead>
            <tbody><tr v-for="(counts, i) in row.confusion_matrix" :key="i">
              <td>{{ legend[i]?.[0] }}</td>
              <td v-for="(count, j) in counts" :key="j" :class="{ correct: i === j }">{{ count }}</td>
            </tr></tbody>
          </table></div>
          <p v-else>当前批次没有发布该矩阵。</p>
        </div>
      </div>
    </details>
    <PublicMatrix v-if="first?.resolution_m === 30" :model="land.model" :year="first.year" />
  </template>
</template>

<style scoped>
.transfer-link { display:flex; align-items:center; gap:6px; margin-top:auto; padding:12px 16px; border-top:1px solid var(--line); font-size:14px; font-weight:600; color:var(--green-dark); }
.transfer-link:hover { background:var(--green-soft); }
.focus-tabs { display:flex; flex-wrap:wrap; gap:6px; margin-bottom:16px; }
.focus-tabs button,.rank-line button { font:inherit; font-size:13px; border:0; border-radius:6px; padding:7px 14px; background:#edf3ef; color:#345746; cursor:pointer; }
.focus-tabs button:hover,.rank-line button:hover { background:#dceae0; }
button[aria-pressed=true],button[aria-pressed=true]:hover { background:var(--green-dark); color:white; }
.rank-line button:last-child[aria-pressed=true] { background:#37689b; }
.extra { margin-top:4px; }
.leaders { background:white; border:1px solid var(--line); border-radius:9px; padding:14px 20px; margin:-8px 0 22px; }
summary { cursor:pointer; font-weight:600; font-size:15px; line-height:1.6; color:#24493a; }
.leaders summary span { margin-left:22px; color:#4b6259; font-size:14px; font-weight:400; }
.rank-line { display:grid; grid-template-columns:1fr 130px 84px 110px; gap:14px; align-items:center; text-align:right; font-size:14px; font-variant-numeric:tabular-nums; padding:7px 0; border-top:1px solid #ebf1ed; }
.rank-line strong { text-align:left; }
.rank-line.focused { grid-template-columns:1fr 130px 84px 130px 110px; }
.rank-line small { font-size:13px; color:#86502e; }
.rank-line button { margin-left:5px; }
.pair-summary { margin:14px 0 16px; }
.matrix-grid { display:grid; gap:22px; grid-template-columns:repeat(2,minmax(0,1fr)); }
.matrix-grid h3 { font-size:14px; margin:0 0 12px; }
.matrix-grid .data-table :is(td, th) { padding:8px; min-width:0; }
.matrix-grid .data-table .correct { background:#e4f3e9; color:var(--green-dark); font-weight:700; }
@media(max-width:1160px) { .matrix-grid {grid-template-columns:minmax(0,1fr)} }
@media(max-width:760px) {
  .focus-tabs { gap:4px; margin-bottom:10px; }
  .focus-tabs button { padding:7px 6px; font-size:12px; }
  .leaders { padding:12px 15px; }
  .leaders summary span { display:block; margin:5px 0 0; font-size:13px; }
}
@media(max-width:1040px) {
  .rank-line,.rank-line.focused { grid-template-columns:1fr auto auto; gap:4px 10px; font-size:13px; }
  .rank-line strong { grid-column:1 / 3; }
  .rank-line div { grid-column:3; grid-row:1 / 3; }
  .rank-line.focused div { grid-row:1 / 4; }
  .rank-line small { grid-column:1 / 3; text-align:left; }
  .rank-line span { text-align:left; }
  .rank-line button { padding:8px 11px; }
}
</style>
