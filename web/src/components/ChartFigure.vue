<script setup lang="ts">
import { ref } from 'vue'
import { Download } from '@lucide/vue'
import AnalysisChart from './AnalysisChart.vue'

const props = defineProps<{ title: string; note?: string; label?: string; option: object; height?: number; tone?: 'blue' | 'orange' | 'teal' | 'violet' }>()
const emit = defineEmits<{ point: [value: unknown] }>()
const chart = ref<InstanceType<typeof AnalysisChart> | null>(null)
</script>

<template>
  <article class="chart-card scientific-figure" :data-tone="tone ?? 'blue'">
    <header class="figure-head">
      <div><h3>{{ title }}</h3><p v-if="note">{{ note }}</p></div>
      <div class="figure-actions">
        <slot name="actions" />
        <button type="button" class="icon-button figure-save" :aria-label="`下载${title} PNG`" title="下载 PNG"
          :disabled="!chart?.ready" @click="chart?.saveImage(props.label ?? props.title)"><Download :size="15" /></button>
      </div>
    </header>
    <AnalysisChart ref="chart" :label="label ?? title" :option="option" :height="height" @point="emit('point', $event)" />
  </article>
</template>
