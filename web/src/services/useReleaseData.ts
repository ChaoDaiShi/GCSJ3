import { ref, shallowRef, watch } from 'vue'
import { useReleaseStore } from '../stores/release'
import { getResourceEnvelope } from './api'

export function useReleaseData<T>(resource: string) {
  const release = useReleaseStore()
  const data = shallowRef<T | null>(null)
  const loading = ref(false)
  const error = ref('')

  watch([() => release.manifest, () => release.apiBase], async ([manifest], _, onCleanup) => {
    data.value = null
    error.value = ''
    loading.value = false
    const entry = manifest?.resources[resource]
    if (manifest?.release_state !== 'published' || entry?.status !== 'ready' || !entry.path) return
    const request = new AbortController()
    onCleanup(() => request.abort())
    loading.value = true
    try {
      const response = await getResourceEnvelope<T>(entry.path, request.signal)
      if (request.signal.aborted) return
      if (response.run_id !== manifest.run_id) throw new Error('成果文件与当前发布批次不一致。')
      data.value = response.data
    } catch (cause) {
      if (!request.signal.aborted) error.value = (cause as Error).message
    } finally {
      if (!request.signal.aborted) loading.value = false
    }
  }, { immediate: true })

  return { data, loading, error }
}
