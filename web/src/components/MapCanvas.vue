<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref, watch } from 'vue'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { LocateFixed, Minus, Plus } from '@lucide/vue'
import type { MapOverlay, MapBounds } from '../types/api'

const props = defineProps<{ compact?: boolean; overlays?: MapOverlay[]; studyBounds?: MapBounds }>()
const mapElement = ref<HTMLDivElement | null>(null)
let mapRef: L.Map | null = null
const mapStatus = ref<'loading' | 'ready' | 'error'>('loading')
const displayed = new Map<string, L.Layer>()
let fallbackTimer = 0

function bounds([west, south, east, north]: MapBounds): L.LatLngBoundsExpression {
  return [[south, west], [north, east]]
}

function updateLayers() {
  if (!mapRef) return
  const requested = props.overlays || []
  for (const [id, layer] of displayed) {
    if (requested.some(overlay => overlay.id === id)) continue
    mapRef.removeLayer(layer)
    displayed.delete(id)
  }
  for (const overlay of requested) {
    if (displayed.has(overlay.id)) continue
    if (overlay.image) {
      displayed.set(overlay.id, L.imageOverlay(overlay.image, bounds(overlay.bounds), { opacity: 0.78 }).addTo(mapRef))
    } else if (overlay.geometry) {
      displayed.set(overlay.id, L.geoJSON(overlay.geometry, {
        style: { color: overlay.id === 'waterways' ? '#277cac' : '#163f38', weight: overlay.id === 'study_area' ? 2 : 1, fillOpacity: 0 },
        onEachFeature(feature, layer) {
          if (!feature.properties?.name) return
          const label = document.createElement('span')
          label.textContent = String(feature.properties.name)
          layer.bindTooltip(label)
        },
      }).addTo(mapRef))
    }
  }
}

const start = () => {
  if (!mapElement.value || mapRef) return
  const allowMotion = !window.matchMedia('(prefers-reduced-motion: reduce)').matches
  const map = L.map(mapElement.value, {
    zoomControl: false, attributionControl: true, scrollWheelZoom: !props.compact,
    zoomAnimation: allowMotion, fadeAnimation: allowMotion,
  }).setView([30.72, 104.08], 10)
  const tiles = L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
  })
  tiles.on('tileload', () => { mapStatus.value = 'ready' })
  tiles.addTo(map)
  fallbackTimer = window.setTimeout(() => {
    if (mapStatus.value === 'loading') mapStatus.value = 'error'
  }, 5000)
  mapRef = map
  L.control.scale({ imperial: false, position: 'bottomright' }).addTo(map)
  updateLayers()
  if (props.studyBounds) locate()
  window.setTimeout(() => map.invalidateSize(), 80)
}
function zoom(delta: number) { if (mapRef) mapRef.setZoom(mapRef.getZoom() + delta) }
function locate() {
  if (props.studyBounds) mapRef?.fitBounds(bounds(props.studyBounds), { padding: [22, 22] })
  else mapRef?.setView([30.72, 104.08], 11)
}
watch(() => props.overlays, updateLayers)
watch(() => props.studyBounds, locate)
onMounted(start)
onBeforeUnmount(() => {
  window.clearTimeout(fallbackTimer)
  mapRef?.remove()
  mapRef = null
})
</script>

<template>
  <div class="map-canvas">
    <div ref="mapElement" class="leaflet-map"></div>
    <div class="map-overlay-label"><span class="map-pulse"></span><span>{{ studyBounds ? '成都市新都区 · 30 m' : '成都平原 · 区位示意' }}</span></div>
    <div class="map-controls">
      <button title="放大" aria-label="放大地图" @click="zoom(1)"><Plus :size="17" /></button>
      <button title="缩小" aria-label="缩小地图" @click="zoom(-1)"><Minus :size="17" /></button>
      <span></span>
      <button title="定位研究区域" aria-label="定位研究区域" @click="locate"><LocateFixed :size="16" /></button>
    </div>
    <div v-if="mapStatus === 'error'" class="map-network-hint">在线底图不可达{{ studyBounds ? '，可继续查看本地研究图层' : '' }}</div>
  </div>
</template>
