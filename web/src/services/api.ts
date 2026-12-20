import type { ApiEnvelope, Manifest } from '../types/api'

const STORAGE_KEY = 'xindu-api-base'
const DEFAULT_BASE = `${window.location.origin}/api/v1/`

export function getApiBase() {
  const saved = localStorage.getItem(STORAGE_KEY)
  return normalizeBase(saved || DEFAULT_BASE)
}

export function setApiBase(value: string) {
  const base = normalizeBase(value)
  localStorage.setItem(STORAGE_KEY, base)
  return base
}

function normalizeBase(value: string) {
  const trimmed = value.trim()
  if (!trimmed) throw new Error('请输入 API 基地址')
  const url = new URL(trimmed, window.location.origin)
  url.pathname = `${url.pathname.replace(/\/+$/, '')}/`
  return url.toString()
}

export async function getManifest(signal?: AbortSignal): Promise<Manifest> {
  return getJson<Manifest>('manifest.json', { signal })
}

export async function getResource<T>(path: string, signal?: AbortSignal): Promise<T> {
  return getResourceEnvelope<T>(path, signal).then((response) => response.data)
}

export async function getResourceEnvelope<T>(path: string, signal?: AbortSignal): Promise<ApiEnvelope<T>> {
  return getJson<ApiEnvelope<T>>(path, { signal })
}

export async function analysisRequest<T>(endpoint: string, runId: string, payload?: object, signal?: AbortSignal) {
  const search = new URLSearchParams({ run_id: runId })
  const response = await getJson<ApiEnvelope<T>>(`analysis/${endpoint}${payload ? '' : `?${search}`}`, {
    method: payload ? 'POST' : 'GET',
    body: payload ? JSON.stringify({ ...payload, run_id: runId }) : undefined,
    headers: payload ? { 'Content-Type': 'application/json' } : undefined,
    signal,
  })
  if (response.run_id !== runId) throw new Error('收到的结果与当前发布批次不一致，请刷新。')
  return response.data
}

export function resourceUrl(path: string) {
  return new URL(path.replace(/^\/+/, ''), getApiBase()).href
}

async function getJson<T>(path: string, options: RequestInit): Promise<T> {
  const url = new URL(path.replace(/^\/+/, ''), getApiBase())
  const response = await fetch(url, {
    // 同一批次可重新导出，清单和精度等明细都要跳过浏览器已有的旧响应。
    cache: 'no-store',
    ...options,
    headers: { Accept: 'application/json', ...options.headers },
  })
  if (!response.ok) {
    const body = response.headers.get('content-type')?.includes('application/json')
      ? await response.json().catch(() => null) : null
    const error = new Error(body?.error || `请求失败（HTTP ${response.status}）`)
    Object.assign(error, { status: response.status })
    throw error
  }
  return response.json() as Promise<T>
}
