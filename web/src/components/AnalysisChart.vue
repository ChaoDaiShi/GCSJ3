<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { reducedMotion } from '../motion'
import { loadCharts } from '../services/echarts'
import type { Chart } from '../services/echarts'

const props = withDefaults(defineProps<{ label: string; option: object; height?: number }>(), { height: 305 })
const emit = defineEmits<{ point: [value: unknown] }>()
const host = ref<HTMLElement | null>(null)
const error = ref(false)
const ready = ref(false)
let chart: Chart | undefined
let observer: ResizeObserver | undefined

function update() {
  chart?.setOption({
    textStyle: { fontFamily: "Segoe UI, Microsoft YaHei, Noto Sans SC, sans-serif", color: '#33485b' },
    animation: !reducedMotion.matches,
    animationDuration: 430,
    animationDurationUpdate: 360,
    animationEasingUpdate: 'cubicOut',
    ...props.option,
  }, { replaceMerge: ['series', 'visualMap', 'dataZoom', 'xAxis', 'yAxis', 'radar'] })
}

onMounted(async () => {
  try {
    const echarts = await loadCharts()
    if (!host.value) return
    chart = echarts.init(host.value)
    chart.on('click', (point) => emit('point', point))
    observer = new ResizeObserver(() => chart?.resize())
    observer.observe(host.value)
    reducedMotion.addEventListener('change', update)
    update()
    ready.value = true
  } catch {
    error.value = true
  }
})

function saveImage(name: string) {
  if (!ready.value || !chart) return
  const link = document.createElement('a')
  link.href = chart.getDataURL({ type: 'png', pixelRatio: 3, backgroundColor: '#ffffff' })
  link.download = name + '.png'
  link.click()
}

defineExpose({ ready, saveImage })

watch(() => props.option, update)
onBeforeUnmount(() => {
  observer?.disconnect()
  reducedMotion.removeEventListener('change', update)
  chart?.dispose()
})
</script>

<template>
  <p v-if="error" class="chart-empty-message" role="alert">图表加载失败，请刷新后重试。</p>
  <div v-else ref="host" class="echarts-host" role="img" :aria-label="label" :style="{ height: height + 'px' }"></div>
</template>
