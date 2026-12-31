import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import { useRoute, useRouter } from 'vue-router'
import { useReleaseData } from '../services/useReleaseData'
import { defaultLandModel, landModelNames } from '../services/modelInputs'
import type { LandAccuracy, MethodResult, ModelAnalysis } from '../types/api'

// 只把具有两期 30 米图件及专题计算结果的模型列入跨年分析。15 米仅用于单年对照。
export const useLandStore = defineStore('land-analysis', () => {
  const route = useRoute()
  const router = useRouter()
  const year = ref(2021)
  const { data: accuracy, loading: loadingScores, error: scoreError } = useReleaseData<LandAccuracy>('accuracy')
  const { data: analysis, loading: loadingTopics, error: topicError } = useReleaseData<ModelAnalysis>('model_analysis')
  const loading = computed(() => loadingScores.value || loadingTopics.value)
  const error = computed(() => scoreError.value || topicError.value)
  const options = computed(() => accuracy.value?.evaluations.filter(row =>
    row.year === 2021 && row.resolution_m === 30 && analysis.value?.models[row.model_id]) ?? [])
  const ids = computed(() => {
    const first = String(route.query.model || defaultLandModel)
    const other = String(route.query.compare || 'object_rf')
    return [first, other === first ? defaultLandModel === first ? 'object_rf' : defaultLandModel : other]
  })
  function selectPair(model: string, compare: string) {
    return router.replace({ hash: route.hash, query: { ...route.query, model, compare } })
  }
  function choose(side: number, id: string) {
    const next = [...ids.value]
    if (next[1 - side] === id) next[1 - side] = next[side]
    next[side] = id
    return selectPair(next[0], next[1])
  }
  const model = computed({ get: () => ids.value[0], set: (id: string) => { void choose(0, id) } })
  const current = computed(() => analysis.value?.models[model.value])
  const scores = computed(() => accuracy.value?.evaluations.filter(row =>
    row.resolution_m === 30 && row.model_id === model.value) ?? [])
  const methods = computed<MethodResult[]>(() => {
    const result = analysis.value
    const batch = accuracy.value
    if (!result || !batch) return []
    const legend = result.classes.map(item => ({ name: item.name, color: item.color }))
    return ids.value.flatMap((id): MethodResult[] => {
      const topic = result.models[id]
      if (!topic) return []
      const rows = batch.evaluations.filter(row => row.resolution_m === 30 && row.model_id === id)
      return [{
        id, model_name: landModelNames[id], source: 'land', years: [1992, 2021],
        classes: result.classes, class_schema: 'xindu-lulc-four-classes',
        grid_sha256: result.grid_sha256, boundary_sha256: result.boundary_sha256,
        comparison_mask_sha256: topic.comparison_mask_sha256, expansion: topic.expansion,
        maps: rows.map(row => ({ year: row.year, path: row.map_path!, legend })),
        accuracy: rows.map(row => ({
          year: row.year, oa: row.oa, kappa: row.kappa, built_up_f1: row.class_metrics[0].f1,
          confusion: row.confusion_matrix, n: row.sample_count, holdout_sha256: row.holdout_id,
          feature_names: row.feature_names, coverage: row.confusion_matrix!.flat().reduce((a,b) => a+b, 0) / row.sample_count,
        })),
        drivers: topic.drivers.factors.map(row => ({
          name: topic.drivers.factor_labels[row.factor], q: row.q, p_value: row.p_permutation,
        })),
      }]
    })
  })
  return { year, accuracy, analysis, model, current, options, scores, ids, choose, selectPair, methods, loading, error }
})
