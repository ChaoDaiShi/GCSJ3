<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import { RouterLink, RouterView, useRoute } from 'vue-router'
import {
  Activity, BarChart3, BookOpen, Cloud, ExternalLink, FileStack, GitCompareArrows, Layers3,
  Mountain, LayoutDashboard, Sparkles, Waypoints,
  Map as MapIcon, Menu, RefreshCw, Settings2, X,
} from '@lucide/vue'
import { animateIn, animateOut, cancelMotion } from './motion'
import { useReleaseStore } from './stores/release'

const route = useRoute()
const release = useReleaseStore()
const sidebarOpen = ref(false)
const settingsOpen = ref(false)
const apiInput = ref(release.apiBase)
const apiError = ref('')
const apiField = ref<HTMLInputElement | null>(null)
const pageTitle = computed(() => String(route.meta.title || '项目总览'))
const isPublished = computed(() => release.manifest?.release_state === 'published')

const navigation = [
  { name: '项目', links: [
    { label: '项目总览', to: '/', icon: LayoutDashboard },
    { label: '分析工作台', to: '/workbench', icon: Activity },
    { label: '时空地图', to: '/map', icon: MapIcon },
  ] },
  { name: '分类与变化', links: [
    { label: '分类算法对比', to: '/comparison', icon: GitCompareArrows },
    { label: '不透水面分类', to: '/impervious', icon: Layers3 },
    { label: '街镇扩张', to: '/expansion', icon: BarChart3 },
    { label: '地类转移', to: '/transitions', icon: Waypoints },
  ] },
  { name: '专题与成果', links: [
    { label: '驱动因素', to: '/drivers', icon: Sparkles },
    { label: '地形与洪涝', to: '/terrain', icon: Mountain },
    { label: '耕地与景观', to: '/landscape', icon: Layers3 },
    { label: '政策叠加', to: '/policies', icon: BookOpen },
    { label: '成果中心', to: '/results', icon: FileStack },
  ] },
]

async function openSettings() {
  sidebarOpen.value = false
  apiInput.value = release.apiBase
  apiError.value = ''
  settingsOpen.value = true
  await nextTick()
  apiField.value?.focus()
}

function saveSettings() {
  try {
    release.updateApiBase(apiInput.value)
    settingsOpen.value = false
    release.refresh()
  } catch (cause) {
    apiError.value = (cause as Error).message
  }
}

onMounted(() => release.refresh())
</script>

<template>
  <div class="app-shell">
    <Transition name="fade"><button v-if="sidebarOpen" type="button" class="mobile-scrim" aria-label="关闭导航" @click="sidebarOpen = false"></button></Transition>
    <aside class="sidebar" :class="{ 'sidebar-open': sidebarOpen }">
      <RouterLink to="/" class="brand" @click="sidebarOpen = false">
        <span class="brand-mark"><span></span><span></span><span></span><span></span></span>
        <span class="brand-copy"><strong>新都遥感</strong><small>城市扩张分析 · 1992—2021</small></span>
      </RouterLink>

      <nav class="side-nav" aria-label="主导航">
        <div v-for="group in navigation" :key="group.name" class="nav-group">
          <div class="nav-heading">{{ group.name }}</div>
          <RouterLink
            v-for="item in group.links"
            :key="item.to"
            :to="item.to"
            class="nav-link"
            :class="{ 'nav-link-active': route.path === item.to || (route.name === 'accuracy' && item.to === '/comparison') }"
            @click="sidebarOpen = false"
          >
            <component :is="item.icon" :size="17" :stroke-width="1.8" />
            <span>{{ item.label }}</span>
          </RouterLink>
        </div>
      </nav>

      <div class="sidebar-bottom">
        <div class="sidebar-status">
          <span class="status-led" :class="{ 'status-led-on': isPublished }"></span>
          <div><strong>{{ isPublished ? '批次已发布' : '等待成果发布' }}</strong><small>{{ release.manifest?.run_id || '暂无批次' }}</small></div>
          <button class="icon-button tiny" title="刷新接口状态" aria-label="刷新接口状态" @click="release.refresh()"><RefreshCw :size="14" :class="{ spinning: release.loading }" /></button>
        </div>
        <button class="nav-link settings-link" @click="openSettings"><Settings2 :size="17" /><span>接口设置</span></button>
      </div>
    </aside>

    <main class="main-area">
      <header class="topbar">
        <div class="topbar-left">
          <button class="icon-button mobile-menu" title="打开导航" aria-label="打开导航" @click="sidebarOpen = true"><Menu :size="19" /></button>
          <div class="breadcrumbs"><span>新都区遥感分析</span><span class="crumb-slash">/</span><strong>{{ pageTitle }}</strong></div>
        </div>
        <div class="topbar-actions">
          <div class="release-chip" :class="{ 'release-chip-live': isPublished }"><span></span>{{ isPublished ? (release.manifest?.data_origin === 'mock' ? '联调示例' : '真实成果') : '未发布' }}</div>
        </div>
      </header>

      <div v-if="release.error" class="connection-banner">
        <Cloud :size="16" /><span>{{ release.error }}</span>
        <button @click="release.refresh()">重试</button>
        <button class="banner-close" aria-label="关闭" @click="release.error = null"><X :size="15" /></button>
      </div>
      <RouterView v-slot="{ Component, route: currentRoute }">
        <Transition appear mode="out-in" :css="false" @enter="animateIn" @leave="animateOut" @enter-cancelled="cancelMotion">
          <div :key="String(currentRoute.name)" class="route-stage"><component :is="Component" /></div>
        </Transition>
      </RouterView>
    </main>

    <Transition name="dialog">
    <div v-if="settingsOpen" class="modal-backdrop" @click.self="settingsOpen = false" @keydown.esc="settingsOpen = false">
      <section class="settings-modal" role="dialog" aria-modal="true" aria-labelledby="settings-title">
        <div class="modal-head"><h2 id="settings-title">接口设置</h2><button class="icon-button" aria-label="关闭" @click="settingsOpen = false"><X :size="18" /></button></div>
        <label class="field-label" for="api-base">API 基地址</label>
        <input id="api-base" ref="apiField" v-model="apiInput" class="text-input" spellcheck="false" placeholder="/api/v1/" @keyup.enter="saveSettings" />
        <p v-if="apiError" class="query-error" role="alert">{{ apiError }}</p>
        <p v-else class="field-hint">默认连接当前站点的 <code>/api/v1/</code>。</p>
        <div class="modal-foot"><span class="connection-test"><span class="status-led" :class="{ 'status-led-on': isPublished }"></span>{{ release.checkedAt ? `上次检查 ${release.checkedAt.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' })}` : '尚未检查' }}</span><button class="primary-button" @click="saveSettings"><ExternalLink :size="15" />保存并连接</button></div>
      </section>
    </div>
    </Transition>
  </div>
</template>
