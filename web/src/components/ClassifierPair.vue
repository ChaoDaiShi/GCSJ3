<script setup lang="ts">
import { ref, watch } from 'vue'
import { ArrowLeftRight } from '@lucide/vue'
import { resourceUrl } from '../services/api'
import { dimensions, type ModelInput } from '../services/modelInputs'
import ModelInputs from './ModelInputs.vue'

const props = defineProps<{
  selected: string[]
  choices: string[]
  names: Record<string, string>
  maps: Record<string, string>
  inputs: Record<string, ModelInput>
  period: string
  legend: [string, string][]
}>()
const emit = defineEmits<{ choose: [side: number, id: string] }>()
const failed = ref<string[]>([])
watch(() => props.maps, () => { failed.value = [] })
</script>

<template>
  <div class="model-controls">
    <div v-for="(id, index) in selected" :key="index" class="model-pick" :class="{ right: index }">
      <span>{{ index ? 'B' : 'A' }}</span>
      <select :aria-label="index ? '右侧算法' : '左侧算法'" :value="id"
              @change="emit('choose', index, ($event.target as HTMLSelectElement).value)">
        <option v-for="choice in choices" :key="choice" :value="choice">{{ names[choice] ?? choice }} · {{ dimensions(inputs[choice]) }}</option>
      </select>
    </div>
    <button v-if="selected.length === 2" class="swap" title="交换左右算法" aria-label="交换左右算法"
            @click="emit('choose', 0, selected[1]!)"><ArrowLeftRight :size="17" /></button>
  </div>
  <slot name="finding" />
  <div class="map-key">
    <strong>分类图</strong>
    <span v-for="[label, color] in legend" :key="label"><i :style="{ background: color }" />{{ label }}</span>
  </div>
  <div class="classifier-pair">
    <figure v-for="(id, index) in selected" :key="index" :class="index ? 'right' : 'left'">
      <div class="map-title"><span>{{ index ? 'B' : 'A' }}</span>{{ names[id] }}</div>
      <div class="model-map">
        <img v-if="maps[id] && !failed.includes(maps[id])" :key="maps[id]" :src="resourceUrl(maps[id])"
             :alt="period + ' ' + names[id] + '分类图'" @error="failed.push(maps[id])">
        <span v-else>{{ maps[id] ? '该分类图加载失败' : '该批次仅提供指标' }}</span>
      </div>
      <figcaption><slot :id="id" :index="index" /></figcaption>
      <ModelInputs v-if="inputs[id]" :id="id" :input="inputs[id]" />
      <slot name="afterMap" :id="id" />
    </figure>
  </div>
</template>

<style scoped>
.classifier-pair, .model-controls { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); position: relative; gap: 18px; }
.model-controls { gap: 54px; }
figure { margin: 0; min-width: 0; background: white; border: 1px solid var(--line); border-radius: 10px; overflow: hidden; display:flex; flex-direction:column; }
figure:only-child, .model-pick:only-child { grid-column: 1 / -1; }
.model-pick,.map-title { display: flex; align-items: center; gap: 10px; padding: 10px 15px; font-size:15px; font-weight:600; }
.model-pick { border:1px solid #c5d8cc; background:white; border-radius:8px; }
.model-pick span, .map-title span { flex-shrink: 0; display: grid; place-items: center; width: 25px; height: 25px; border-radius: 6px; color: #fff; background: #24694f; font-weight: 650; font-size: 13px; }
.model-pick.right span, .right .map-title span { background: #37689b; }
.model-pick select { background: #fff; border: none; color: #213a32; font: inherit; font-size: 15px; font-weight: 650; min-width: 0; width: 100%; padding: 4px 3px; cursor: pointer; }
.model-map { background: #f7f9f6; border-block: 1px solid #edf1ed; height: clamp(215px, 31vh, 375px); display: grid; place-items: center; color: #64746b; font-size: 14px; }
.model-map img { width: 100%; height: 100%; min-height: 0; object-fit: contain; padding: 12px; }
figcaption { display: flex; justify-content: space-around; flex-wrap: wrap; gap: 10px; padding: 13px 8px; }
figcaption :deep(span) { font-size: 12px; color: #65746d; }
figcaption :deep(b) { display: block; margin-top: 4px; color: #153c2d; font: 600 18px/1.3 'DM Sans', sans-serif; font-variant-numeric: tabular-nums; }
.right figcaption :deep(b) { color: #295982; }
.swap { position: absolute; top: 48%; left: 50%; transform: translate(-50%, -50%); display: grid; place-items: center; width: 36px; height: 36px; border-radius: 50%; background: white; box-shadow: 0 2px 8px #112c2112; border: 1px solid #d8e4dd; cursor: pointer; color: #537268; }
.swap:hover { background: var(--green-soft); }
.map-key { display: flex; flex-wrap: wrap; align-items: center; gap: 7px 19px; font-size: 13px; margin: 14px 0; color: #54665d; }
.map-key strong { font-size:17px; color:#223b2e; }
.map-key span { display: inline-flex; align-items: center; gap: 6px; }
.map-key i { width: 11px; height: 11px; border-radius: 3px; border: 1px solid #304c4022; }
@media (max-width: 680px) {
  .classifier-pair, .model-controls { grid-template-columns: minmax(0, 1fr); gap: 14px; }
  .model-controls { padding-right:50px; gap:8px; }
  .model-map { height: 185px; }
  .model-pick { padding: 6px 10px; gap:6px; }
  .model-pick select { font-size: 14px; }
  figcaption { padding: 10px 6px; }
  figcaption :deep(b) { font-size: 16px; }
  .swap { top: 50%; left: auto; right: 7px; transform: translateY(-50%) rotate(90deg); }
  .map-key { gap:7px 12px; font-size:12px; }
  .map-key strong { width:100%; }
}
</style>
