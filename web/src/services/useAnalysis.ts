import { onScopeDispose, ref, shallowRef } from 'vue'
import { analysisRequest } from './api'

export function useAnalysis<Result>(endpoint: string, runId: () => string) {
  const result = shallowRef<Result | null>(null)
  const loading = ref(false)
  const error = ref('')
  let request: AbortController | undefined

  function reset() {
    request?.abort()
    result.value = null
    loading.value = false
    error.value = ''
  }

  async function execute(payload?: object) {
    request?.abort()
    request = new AbortController()
    const signal = request.signal
    error.value = ''
    loading.value = true
    try {
      const response = await analysisRequest<Result>(endpoint, runId(), payload, signal)
      if (!signal.aborted) {
        result.value = response
        return response
      }
    } catch (cause) {
      if (!signal.aborted) error.value = (cause as Error).message
    } finally {
      if (!signal.aborted) loading.value = false
    }
  }

  onScopeDispose(() => request?.abort())
  return { result, loading, error, execute, reset }
}
