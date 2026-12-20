<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { Download, FileImage, FileSpreadsheet, FileText, RefreshCw } from '@lucide/vue'
import { useReleaseStore } from '../stores/release'
import { getResourceEnvelope, resourceUrl } from '../services/api'
import LandSelector from '../components/LandSelector.vue'
import { useLandStore } from '../stores/land'
import { landModelNames } from '../services/modelInputs'

type FileArtifact = { artifact_id: string; title: string; kind: string; path: string; filename: string; size_bytes: number }
const release = useReleaseStore()
const land = useLandStore()
const titles: Record<string, string> = {
  '1992': '1992 年四分类 · GeoTIFF', '2021': '2021 年四分类 · GeoTIFF',
  change: '两期建设变化 · GeoTIFF', expansion: '全区与九街镇扩张 · CSV',
  transitions: '四类转移矩阵 · CSV', topics: '全部专题与驱动格网 · JSON',
}
const files = ref<FileArtifact[]>([])
const loading = ref(false)
const error = ref('')
const resource = computed(() => release.manifest?.resources.artifacts)
const groups = computed(() => [
  { title: '专题图件', icon: FileImage, files: files.value.filter(file => file.kind === 'figure') },
  { title: '统计表与评价明细', icon: FileSpreadsheet, files: files.value.filter(file => file.kind === 'table') },
  { title: '地理栅格与报告', icon: FileText, files: files.value.filter(file => !['table', 'figure'].includes(file.kind)) },
])

watch(() => [resource.value, release.manifest?.run_id, release.apiBase] as const,
  async ([refData, run], _, onCleanup) => {
    files.value = []
    error.value = ''
    const path = refData?.status === 'ready' ? refData.path : null
    loading.value = Boolean(path)
    if (!path) return
    const request = new AbortController()
    onCleanup(() => request.abort())
    try {
      const result = await getResourceEnvelope<{ files: FileArtifact[] }>(path, request.signal)
      if (result.run_id !== run) throw new Error('成果索引批次不匹配')
      if (!request.signal.aborted) files.value = result.data.files
    } catch {
      if (!request.signal.aborted) error.value = '读取成果索引失败，请刷新重试。'
    } finally {
      if (!request.signal.aborted) loading.value = false
    }
  }, { immediate: true })

const fileSize = (bytes: number) => bytes >= 1024 ** 2
  ? `${(bytes / 1024 ** 2).toFixed(1)} MB`
  : `${Math.max(1, Math.round(bytes / 1024))} KB`
</script>

<template>
  <div class="page-wrap results-page">
    <div class="analysis-header">
      <div><div class="eyebrow"><span class="eyebrow-line"></span>项目成果 / 文件目录</div><h1>成果中心</h1><p class="page-subtitle">下载本批次的专题图、数据表、地理栅格与说明。</p></div>
      <button class="outline-button" @click="release.refresh()"><RefreshCw :size="15" />刷新清单</button>
    </div>
    <div class="results-toolbar"><span>{{ release.manifest?.run_id || '尚无成果批次' }}</span><span>两期 30 米模型成果</span></div>
    <section class="compare-panel">
      <LandSelector />
      <div v-if="land.current" class="model-files">
        <a v-for="(title,key) in titles" :key="key" :href="resourceUrl(land.current.files[key])" download>
          <Download :size="15"/>{{ title }}
        </a>
      </div>
      <p class="compare-caption">{{ landModelNames[land.model] }} · 专题数据包含转移、地形、河流缓冲、景观、格网探测和街镇关联结果。</p>
    </section>
    <h2 class="archive-label">原交付与批次资料 · {{ files.length }} 项</h2>
    <p class="compare-note">以下保留原批次的固定图件、评价表及报告，不随上方模型切换。</p>
    <p v-if="release.manifest?.resources.impervious?.status === 'ready'"><RouterLink to="/impervious" class="text-link">不透水面实验 · 查看两期分类图、误报对照与下载</RouterLink></p>
    <div v-if="loading || error || !files.length" class="comparison-notice">{{ error || (loading ? '正在读取成果索引' : '当前批次暂无可下载文件') }}</div>
    <section v-for="group in groups.filter(item => item.files.length)" :key="group.title" class="artifact-group">
      <div class="artifact-heading"><component :is="group.icon" :size="17" /><h2>{{ group.title }}</h2><span>{{ group.files.length }}</span></div>
      <div class="artifact-list">
        <div v-for="file in group.files" :key="file.artifact_id" class="artifact-row">
          <div class="artifact-info"><b>{{ file.title }}</b><small>{{ file.filename }} · {{ fileSize(file.size_bytes) }}</small></div>
          <a :href="resourceUrl(file.path)" :download="file.filename" class="outline-button" :aria-label="`下载${file.title}`"><Download :size="15" />下载</a>
        </div>
      </div>
    </section>
    <footer class="page-footer"><span>本地实景成果</span><span>科学栅格保留原投影</span></footer>
  </div>
</template>

<style scoped>
.model-files { display:grid; grid-template-columns:repeat(auto-fit, minmax(min(245px,100%),1fr)); gap:12px; margin:15px 0; }
.model-files a { display:flex; align-items:center; gap:8px; background:#eff6f1; border-radius:6px; padding:13px; color:#24543e; font-size:14px; }
.model-files a:hover { background:#dceee2; }
.archive-label { font-size:18px; margin:26px 0 0; }
</style>
