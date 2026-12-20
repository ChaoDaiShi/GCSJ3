<script setup lang="ts">
import { ArrowLeftRight } from '@lucide/vue'
import { useLandStore } from '../stores/land'
import { dimensions, landModelNames } from '../services/modelInputs'

withDefaults(defineProps<{ pair?: boolean; label?: string }>(), { label: '分类算法' })
const land = useLandStore()
</script>

<template>
  <div v-if="land.options.length" class="land-selector" :class="{ dual: pair }">
    <template v-for="(id, i) in land.ids.slice(0, pair ? 2 : 1)" :key="i">
      <button v-if="i" class="switch-side" title="交换 A 和 B" aria-label="交换 A 和 B" @click="land.choose(0, id)"><ArrowLeftRight :size="16" /></button>
      <label>
        <b v-if="pair" :class="{ secondary: i }">{{ i ? 'B' : 'A' }}</b><span v-else>{{ label }}</span>
        <select :aria-label="pair ? (i ? '对照算法 B' : '分析算法 A') : label" :value="id"
                @change="land.choose(i, ($event.target as HTMLSelectElement).value)">
          <option v-for="item in land.options" :key="item.model_id" :value="item.model_id">
            {{ landModelNames[item.model_id] }} · {{ dimensions(item) }}
          </option>
        </select>
      </label>
    </template>
  </div>
  <p v-else-if="land.error" class="compare-note" role="alert">{{ land.error }}</p>
</template>

<style scoped>
.land-selector, label { display:flex; align-items:center; gap:9px; flex-wrap:wrap; font-size:14px; color:#375549; min-width:0; }
.dual { display:grid; grid-template-columns:minmax(0,1fr) 34px minmax(0,1fr); gap:10px; margin:12px 0; }
.dual label { background:#fff; padding:6px 12px; border:1px solid #ccdbd1; border-radius:8px; flex-wrap:nowrap; }
b { padding:4px 8px; border-radius:5px; background:#24694f; color:white; }
.secondary { background:#37689b; }
.land-selector select { border:1px solid #c7d8cd; border-radius:7px; background:white; color:#193a2c; padding:8px; font:inherit; max-width:100%; min-width:0; cursor:pointer; }
.dual select { border:0; padding:4px; width:100%; font-weight:600; }
.switch-side { display:grid; place-items:center; color:#315849; background:white; border:1px solid #ccdbd1; border-radius:50%; width:34px; height:34px; cursor:pointer; }
@media(max-width:680px) {
  .dual { grid-template-columns:minmax(0,1fr) 34px; gap:6px; }
  .switch-side { grid-column:2; grid-row:1/3; transform:rotate(90deg); }
  .dual label { font-size:13px; gap:4px; padding:6px; }
  .land-selector select { font-size:13px; }
}
</style>
