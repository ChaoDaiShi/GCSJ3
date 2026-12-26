<script setup lang="ts">
import { ArrowDownRight } from '@lucide/vue'
import { chapters } from './data'
import { computed } from 'vue'
const props = defineProps<{ to: string; question: string }>()
const chapter = computed(() => chapters.find(item => item.id === props.to)!)
const index = computed(() => chapters.indexOf(chapter.value))
</script>
<template>
  <RouterLink class="thread" :to="'/#'+to">
    <span>{{ String(index).padStart(2,'0') }}　{{ chapter.name }}</span>
    <i aria-hidden="true"><u></u></i>
    <strong>{{ question }}</strong>
    <ArrowDownRight :size="20"/>
  </RouterLink>
</template>
<style scoped>
.thread { display:flex; align-items:center; color:var(--pine); gap:20px; margin-top:clamp(38px,4.2vw,78px); padding-block:14px; }
.thread span { font:13px var(--mono); white-space:nowrap; }
.thread i { flex:1; background:var(--hairline); height:1px; position:relative; }
.thread u { position:absolute; inset:0; background:currentColor; transform:scaleX(0); transform-origin:left; transition:transform .5s; }
.thread:hover u { transform:scaleX(1); }
.thread strong { font-size:15px; font-weight:580; text-align:right; }
.thread svg { transition:transform .25s; }
.thread:hover svg { transform:translate(2px,3px); }
@media(max-width:720px) {
  .thread { gap:8px; flex-wrap:wrap; }
  .thread span { font-size:11px; }
  .thread strong { flex-basis:calc(100% - 29px); text-align:left; font-size:14px; }
}
</style>
