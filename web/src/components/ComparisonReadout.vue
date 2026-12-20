<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{
  names: string[]
  correct: number[]
  total: number
  context: string
  category?: string
  weak?: boolean
}>()

const format = (n: number) => n.toLocaleString('zh-CN')
const conclusion = computed(() => {
  if (!props.total) return '这两个方案没有共同可比较的样本'
  const [a, b] = props.correct
  if (a === b) return props.weak ? '两个方案与参考图一致的点一样多' : '两个方案分对的格子一样多'
  const better = props.names[a > b ? 0 : 1]
  const count = format(Math.abs(a - b))
  if (props.weak) return better + ' 与参考图一致的点多 ' + count + ' 个'
  if (props.category) return better + ' 多认出了 ' + count + ' 格' + props.category
  return better + ' 多分对了 ' + count + ' 个格子'
})
</script>

<template>
  <section class="readout" aria-live="polite">
    <slot name="filter" />
    <h2>{{ conclusion }}</h2>
    <p class="context">{{ context }}</p>
    <div v-if="total" class="bars">
      <div v-for="(name, i) in names" :key="name" class="result-line" :class="{ blue: i === 1 }">
        <strong>{{ name }}</strong>
        <div class="track"><i :style="{ width: (correct[i] / total * 100) + '%' }" /></div>
        <span>{{ format(correct[i]) }} / {{ format(total) }}</span>
        <b>{{ (correct[i] / total * 100).toFixed(2) }}%</b>
      </div>
    </div>
    <div v-if="total" class="story"><slot /></div>
  </section>
</template>

<style scoped>
.readout { padding:20px 24px; margin:14px 0 20px; background:white; border:1px solid var(--line); border-radius:10px; }
h2 { margin:0 0 6px; font-size:21px; line-height:1.45; color:#1a392f; text-wrap:balance; }
.context, .story { font-size:14px; line-height:1.7; color:#495e54; margin:0; }
.bars { display:grid; gap:12px; margin:17px 0; }
.result-line { display:grid; grid-template-columns:minmax(155px, 1fr) 3fr 128px 74px; align-items:center; gap:16px; color:#205a45; font-size:14px; }
.result-line.blue { color:#2e5e91; }
.track { background:#edf2ef; height:12px; border-radius:4px; overflow:hidden; }
i { display:block; height:100%; background:#358367; }
.blue i { background:#5383b5; }
span,b { text-align:right; font-variant-numeric:tabular-nums; }
b { font-size:16px; }
.story { padding:12px 15px; border-radius:6px; background:#f1f6f2; }
.story :deep(strong) { color:#223b30; }
@media (max-width:760px) {
  .readout { padding:15px; }
  h2 { font-size:18px; }
  .result-line { grid-template-columns:1fr auto auto; gap:6px 8px; font-size:12px; }
  .track { grid-row:2; grid-column:1 / -1; height:9px; }
  .context,.story { font-size:13px; }
  .story { padding:10px; }
  b { font-size:14px; }
}
</style>
