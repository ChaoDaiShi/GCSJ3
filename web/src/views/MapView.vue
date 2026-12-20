<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { Layers3, RotateCcw } from '@lucide/vue'
import MapCanvas from '../components/MapCanvas.vue'
import LandSelector from '../components/LandSelector.vue'
import { useLandStore } from '../stores/land'
import { landModelNames } from '../services/modelInputs'
import { useReleaseStore } from '../stores/release'
import { getResourceEnvelope, resourceUrl } from '../services/api'
import type { MapLayerIndex, MapOverlay } from '../types/api'

const release = useReleaseStore()
const land = useLandStore()
const year = ref(land.year)
const study = ref(true)
const townships = ref(true)
const rivers = ref(false)
const rasterVisible = ref(true)
const index = ref<MapLayerIndex | null>(null)
const vectors = ref<Record<string, GeoJSON.FeatureCollection>>({})
const error = ref('')
const loading = ref(false)
watch(() => [release.manifest?.resources.layers?.path, release.manifest?.run_id, release.apiBase] as const,
  async ([path, run], _, onCleanup) => {
    index.value = null
    vectors.value = {}
    error.value = ''
    loading.value = Boolean(path)
    if (!path) return
    const request = new AbortController()
    onCleanup(() => request.abort())
    try {
      const result = await getResourceEnvelope<MapLayerIndex>(path, request.signal)
      if (result.run_id !== run) throw new Error('图层索引批次不匹配')
      const entries = await Promise.all(result.data.layers
        .filter(layer => layer.kind === 'geojson' && layer.ref.status === 'ready' && layer.ref.path)
        .map(async layer => {
          const response = await fetch(resourceUrl(layer.ref.path!), { signal: request.signal })
          if (!response.ok) throw new Error(`图层无法载入：${layer.title}`)
          return [layer.layer_id, await response.json()] as const
        }))
      if (!request.signal.aborted) {
        vectors.value = Object.fromEntries(entries)
        index.value = result.data
      }
    } catch {
      if (!request.signal.aborted) error.value = '读取地图成果失败，可刷新后重试。'
    } finally {
      if (!request.signal.aborted) loading.value = false
    }
  }, { immediate: true })

const boundary = computed(() => index.value?.layers.find(layer => layer.layer_id === 'study_area'))
const current = computed(() => land.current?.layers.find(layer =>
  layer.layer_id === (year.value ? `lulc_${year.value}_30m` : 'urban_change_30m')))
const legend = computed(() => year.value ? index.value?.class_legend : index.value?.change_legend)
const overlays = computed<MapOverlay[]>(() => {
  const active: MapOverlay[] = []
  const raster = current.value
  if (rasterVisible.value && raster?.ref.path) active.push({
    id: land.model + '-' + raster.layer_id, bounds: raster.bounds_lonlat, image: resourceUrl(raster.ref.path),
  })
  const shown = { study_area: study.value, townships: townships.value, waterways: rivers.value } as Record<string, boolean>
  for (const layer of index.value?.layers || []) {
    const geometry = vectors.value[layer.layer_id]
    if (shown[layer.layer_id] && geometry) active.push({ id: layer.layer_id, bounds: layer.bounds_lonlat, geometry })
  }
  return active
})
function reset() {
  year.value = 2021
  study.value = true
  townships.value = true
  rivers.value = false
  rasterVisible.value = true
}
</script>

<template>
  <div class="map-page">
    <div class="map-toolbar">
      <div><div class="eyebrow"><span class="eyebrow-line"></span>空间分析 / 地图浏览</div><h1>时空地图</h1></div>
      <div class="map-toolbar-actions">
        <LandSelector />
        <div class="segmented" aria-label="观测时期">
          <button v-for="item in [1992, 2021, 0]" :key="item" :class="{ selected: year === item }" :aria-pressed="year === item" @click="year = item">{{ item || '变化' }}</button>
        </div>
        <button class="icon-button" title="重置图层" aria-label="重置图层" @click="reset"><RotateCcw :size="17" /></button>
      </div>
    </div>
    <div class="map-workspace">
      <section class="map-main"><MapCanvas :overlays="overlays" :study-bounds="boundary?.bounds_lonlat" />
        <div class="map-data-notice">
          <span class="notice-icon"><Layers3 :size="16" /></span>
          <div><strong>{{ error || current?.title || (loading || land.loading ? '正在读取成果图层' : '暂无成果图层') }}</strong><small>{{ current ? landModelNames[land.model] + ' · 30 米' : '区位底图' }}</small></div>
        </div>
      </section>
      <aside class="layer-drawer">
        <div class="drawer-heading"><div><span class="section-kicker">地图内容</span><h2>图层控制</h2></div></div>
        <fieldset class="drawer-group topic-layer-list" :disabled="!index">
          <legend class="drawer-group-title">研究成果</legend>
          <label><input v-model="rasterVisible" type="checkbox"> {{ year ? `${year} 年分类图` : '建设用地变化图' }}</label>
          <label><input v-model="study" type="checkbox"> 研究区边界</label>
          <label><input v-model="townships" type="checkbox"> 九街镇边界</label>
          <label><input v-model="rivers" type="checkbox"> HydroRIVERS 河网</label>
        </fieldset>
        <div v-if="legend && rasterVisible" class="legend-box">
          <span class="drawer-group-title">{{ year ? '分类图例' : '变化图例' }}</span>
          <div v-for="entry in legend" :key="entry.code" class="legend-row"><i class="legend-color" :style="{ background: entry.color }"></i><span>{{ entry.label }}</span></div>
        </div>
        <div class="drawer-bottom"><span>网页地图</span><strong>Web Mercator</strong></div>
      </aside>
    </div>
  </div>
</template>
