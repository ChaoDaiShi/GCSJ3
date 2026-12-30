<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { RefreshCw } from '@lucide/vue'
import { useReleaseStore } from '../stores/release'
import { useReleaseData } from '../services/useReleaseData'
import { routeChapters, type Area, type Atlas, type MultiYearData } from './data'
import { useChapters } from './motion'
import Observation from './Observation.vue'
import AreaChange from './AreaChange.vue'
import Towns from './Towns.vue'
import Models from './Models.vue'
import Accuracy from './Accuracy.vue'
import MultiYear from './MultiYear.vue'
import Sources from './Sources.vue'
import SurfaceLab from './SurfaceLab.vue'

const emit = defineEmits<{ settings: []; ready: [] }>()
const route = useRoute()
const release = useReleaseStore()
const { data: atlas, error: atlasError } = useReleaseData<Atlas>('atlas')
const { data: area, error: areaError } = useReleaseData<Area>('expansion')
const { data: multiyear } = useReleaseData<MultiYearData>('multiyear')
const problem = computed(() => atlasError.value || areaError.value)
const root = ref<HTMLElement | null>(null)
const year = ref(2021)
const townsReady = ref(false)
const auditReady = ref(false)
const spatialReady = ref(false)
const jointReady = ref(false)
const settled = computed(() => townsReady.value && auditReady.value && spatialReady.value && jointReady.value)
const focus = ref('')
const pixel = ref<{row:number;column:number}>()
const spatial = ref<InstanceType<typeof SurfaceLab>|null>(null)
useChapters(root)
const target = computed(() => {
  if (route.hash) return route.hash.slice(1)
  if (route.name === 'workbench') return ({ accuracy: 'accuracy', expansion: 'towns', drivers: 'towns', maps: 'geography', models: 'methods' } as Record<string, string>)[String(route.query.tab)] || 'towns'
  return routeChapters[String(route.name)] || 'intro'
})
watch([root, target, settled, () => route.fullPath], async ([element, id, ready], [previous,,wasReady], onCleanup) => {
  if (!element || !ready) return
  let stale = false
  onCleanup(() => { stale = true })
  await nextTick()
  await document.fonts.ready
  if (!wasReady) {
    await new Promise<void>(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve())))
  }
  if (stale) return
  const animate = previous && wasReady && !window.matchMedia('(prefers-reduced-motion: reduce)').matches
  if (id !== 'intro' || previous && wasReady) {
    document.getElementById(id)?.scrollIntoView({ behavior: animate ? 'smooth' : 'instant' })
  }
  emit('ready')
}, { flush: 'post' })
</script>

<template>
  <div v-if="atlas && area" ref="root" class="atlas">
    <Observation :area="area" :atlas="atlas" :pixel="pixel" @year="year=$event" @locate="pixel=$event" @follow="spatial?.toSource()"/>
    <SurfaceLab v-if="pixel" ref="spatial" :pixel="pixel" :palettes="atlas.palettes" @locate="pixel=$event" @settled="spatialReady=true"/>
    <AreaChange :area="area" v-model:focus="focus"/>
    <Towns @settled="townsReady=true" v-model:focus="focus" :area="area"/>
    <Models v-model:year="year" :pixel="pixel" :palettes="atlas.palettes" :scenes="atlas.scenes" :experiment="atlas.experiments" :district="area.district" @settled="jointReady=true"/>
    <Accuracy @settled="auditReady=true" v-model:year="year" :has-multiyear="!!multiyear"/>
    <MultiYear v-if="multiyear" :data="multiyear"/>
    <Sources :atlas="atlas" :area="area" @settings="emit('settings')"/>
  </div>
  <div v-else class="atlas-state">
    <div class="state-copy"><span class="atlas-kicker">XINDU / LANDSAT</span>
      <h1>{{ problem || '正在读取研究数据' }}</h1>
      <button v-if="problem" class="atlas-action" @click="release.refresh()"><RefreshCw :size="16"/>刷新数据</button>
    </div>
  </div>
</template>
