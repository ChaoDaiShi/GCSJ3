<script setup lang="ts">
import { computed } from 'vue'
import { Download, RefreshCw } from '@lucide/vue'
import { useReleaseStore } from '../stores/release'

const release = useReleaseStore()
const labels: Record<string, string> = {
  method_comparison: '分类与方法成果', expansion: '区级与街镇扩张统计', accuracy: '分类精度',
  drivers: '驱动因素', layers: '地图图层索引', artifacts: '成果文件索引',
  transitions: '地类转移', terrain: '地形与洪涝', landscape: '耕地与景观', policies: '政策叠加',
}
const files = computed(() => Object.entries(release.manifest?.resources ?? {}).flatMap(([key, resource]) => (
  resource.status === 'ready' && resource.path
    ? [{ key, label: labels[key] ?? key, url: new URL(resource.path.replace(/^\/+/, ''), release.apiBase).href }]
    : []
)))
</script>

<template>
  <div class="page-wrap workbench">
    <header class="workbench-hero">
      <div class="hero-copy"><p class="hero-context">新都区 · {{ release.manifest?.years.join(' — ') ?? '1992 — 2021' }}</p><h1>成果中心</h1><p>{{ release.manifest?.run_id ?? '等待成果批次' }}</p></div>
      <button class="hero-refresh" :disabled="release.loading" @click="release.refresh()"><RefreshCw :size="16" :class="{ spinning: release.loading }" />刷新清单</button>
    </header>
    <div v-if="release.manifest?.data_origin === 'mock'" class="workbench-notice">联调示例数据，仅用于界面和接口验证。</div>
    <div v-if="files.length" class="result-files">
      <a v-for="file in files" :key="file.key" class="result-file" :href="file.url" download target="_blank" rel="noopener">
        <strong>{{ file.label }}</strong><span><Download :size="17" />下载数据</span>
      </a>
    </div>
    <p v-else class="workbench-empty">{{ release.loading ? '正在读取成果清单…' : '当前没有可下载的成果文件。' }}</p>
  </div>
</template>
