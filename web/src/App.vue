<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { RouterLink, RouterView, useRoute } from 'vue-router'
import { ArrowUpRight, Database, Menu, RefreshCw, Settings2, X, Maximize, Minimize } from '@lucide/vue'
import { useReleaseStore } from './stores/release'
import { chapters } from './atlas/data'
import './atlas/style.css'
import './atlas/unified.css'

const AtlasPage = defineAsyncComponent(() => import('./atlas/AtlasPage.vue'))
const route = useRoute()
const release = useReleaseStore()
const isAtlas = computed(() => release.manifest?.resources.atlas?.status === 'ready')
const story = computed(() => isAtlas.value && route.name === 'overview')
const isCover = computed(() => story.value && scrolled.value < 54)
const menu = ref<HTMLDialogElement | null>(null)
const settings = ref(false)
const apiInput = ref(release.apiBase)
const apiError = ref('')
const active = ref('intro')
const scrolled = ref(0)
const progress = ref(0)
const full = ref(false)
const canExpand = document.fullscreenEnabled

const routes = [
  ['/overview', '项目总览'], ['/workbench', '分析工作台'], ['/map', '时空地图'], ['/comparison', '算法对比'],
  ['/impervious', '不透水面'], ['/accuracy', '分类精度'], ['/expansion', '街镇扩张'],
  ['/transitions', '地类转移'], ['/drivers', '驱动因素'], ['/terrain', '地形与洪涝'],
  ['/landscape', '耕地与景观'], ['/policies', '政策叠加'], ['/results', '成果中心'],
]
const hasMultiyear = computed(() => release.manifest?.resources.multiyear?.status === 'ready')
const readingOrder = computed(() => [
  chapters[0], chapters[1], { id:'surface', name:'三维探索' }, chapters[2], chapters[3],
  chapters[4], { id:'distribution', name:'联合分布' }, { id:'experiments', name:'方法矩阵' }, { id:'analysis', name:'空间专题' }, chapters[5], ...(hasMultiyear.value ? [chapters[6]] : []), chapters[7],
])
const links = computed(() => isAtlas.value
  ? [...readingOrder.value.map(item => ({ ...item, to: '/#' + item.id })), ...routes.map(([to,name]) => ({ id:to, name, to }))]
  : routes.map(([to, name]) => ({ id: to, name, to })))
const primary = computed(()=>isAtlas.value ? links.value.filter(link=>!link.id.startsWith('/') && !['intro','distribution','experiments','sources'].includes(link.id)) : links.value.slice(0,6))

function openMenu(config = false) {
  settings.value = config
  apiInput.value = release.apiBase
  apiError.value = ''
  menu.value?.showModal()
}
async function saveSettings() {
  try {
    release.updateApiBase(apiInput.value)
    await release.refresh()
    if (release.error) apiError.value = release.error
    else menu.value?.close()
  } catch (error) {
    apiError.value = (error as Error).message
  }
}
function onScroll() {
  scrolled.value = window.scrollY
  const height = document.documentElement.scrollHeight - window.innerHeight
  progress.value = height > 0 ? Math.min(1, Math.max(0, window.scrollY / height)) : 0
  if (!story.value) return
  const current = readingOrder.value.filter(({ id }) =>
    (document.getElementById(id)?.getBoundingClientRect().top ?? Infinity) <= window.innerHeight * .34)
  const id = current.at(-1)?.id
  active.value = progress.value > .99 ? 'sources' : (id==='distribution'||id==='experiments') ? 'methods' : id || 'intro'
}
function syncFull() { full.value = !!document.fullscreenElement }
function toggleFull() {
  if (full.value) void document.exitFullscreen()
  else void document.documentElement.requestFullscreen()
}
watch(() => route.fullPath, () => { menu.value?.close(); nextTick(onScroll) })
onMounted(() => {
  void release.refresh()
  onScroll()
  window.addEventListener('scroll', onScroll, { passive: true })
  window.addEventListener('resize', onScroll)
  document.addEventListener('fullscreenchange', syncFull)
})
onUnmounted(() => {
  window.removeEventListener('scroll', onScroll)
  window.removeEventListener('resize', onScroll)
  document.removeEventListener('fullscreenchange', syncFull)
})
</script>

<template>
  <div class="atlas-site" :class="{ 'is-cover': isCover, 'is-archive': story }">
    <a href="#atlas-main" class="skip-main">跳到正文</a>
    <header class="atlas-head">
      <div class="atlas-container nav-bar">
        <RouterLink class="atlas-brand" :to="story ? '/#intro' : '/'" aria-label="新都遥感图志首页">
          <svg width="38" height="38" viewBox="0 0 44 44" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <path d="M2 14 22 4l20 10-20 10zM2 22l20 10 20-10M2 30l20 10 20-10" />
            <path d="m12 14 10-5 10 5-10 5z" fill="currentColor" stroke="none"/>
          </svg>
          <span>新都遥感<small>XINDU ATLAS</small></span>
        </RouterLink>
        <nav aria-label="主导航" class="primary-nav">
          <RouterLink v-for="item in primary" :key="item.id" :to="item.to"
            :class="{ selected: story ? active === item.id : route.path === item.to }"
            :aria-current="(story ? active === item.id : route.path === item.to) ? 'location' : undefined">
            {{ item.name }}
          </RouterLink>
        </nav>
        <div class="head-actions">
          <button v-if="canExpand" class="nav-square nav-full" :title="full ? '退出全屏' : '全屏展示'" :aria-label="full ? '退出全屏' : '全屏展示'" @click="toggleFull">
            <Minimize v-if="full" :size="17"/><Maximize v-else :size="17"/>
          </button>
          <RouterLink :to="isAtlas ? '/#sources' : '/results'" class="nav-data" :aria-current="active==='sources'?'location':undefined">
            <Database :size="15"/>数据与成果<ArrowUpRight :size="15"/>
          </RouterLink>
          <button class="nav-square nav-menu" aria-label="打开目录" @click="openMenu()"><Menu :size="23"/></button>
        </div>
      </div>
      <div class="read-progress" :style="{ transform: 'scaleX(' + progress + ')' }"></div>
    </header>

    <main id="atlas-main">
      <section v-if="!release.manifest && (release.loading || release.error)" class="atlas-state">
        <div class="state-copy"><span class="atlas-kicker">XINDU / LANDSAT</span>
          <h1>{{ release.loading ? '正在读取新都遥感成果' : '暂时无法连接成果服务' }}</h1>
          <p v-if="release.error">{{ release.error }}</p>
          <div v-if="!release.loading" class="row-tools"><button class="atlas-action" @click="release.refresh"><RefreshCw :size="16"/>重新连接</button>
            <button class="flat-link" @click="openMenu(true)">接口设置</button></div>
        </div>
      </section>
      <AtlasPage v-else-if="story" :key="release.manifest?.run_id || ''" @settings="openMenu(true)" @ready="onScroll" />
      <div v-else-if="release.checkedAt" class="legacy-body">
        <div class="atlas-container legacy-top">
          <button class="flat-link" @click="openMenu()"><Menu :size="17"/>全部专题</button>
          <RouterLink class="flat-link" to="/#analysis">返回图志 · 空间专题 ↑</RouterLink>
          <button class="flat-link" @click="openMenu(true)"><Settings2 :size="17"/>接口设置</button>
        </div>
        <RouterView :key="String(route.name)" />
      </div>
    </main>

    <dialog ref="menu" class="atlas-menu" @click="($event.target === menu) && menu?.close()">
      <div class="menu-pane">
        <header><span>{{ settings ? '接口设置' : '图志目录' }}</span>
          <button class="nav-square" aria-label="关闭" @click="menu?.close()"><X :size="22"/></button></header>
        <template v-if="!settings">
          <nav aria-label="完整目录">
            <RouterLink v-for="(item, index) in links" :key="item.id" :to="item.to" @click="menu?.close()">
              <small>{{ String(index + 1).padStart(2, '0') }}</small>{{ item.name }}<ArrowUpRight :size="18"/>
            </RouterLink>
          </nav>
          <button class="flat-link" @click="openMenu(true)"><Settings2 :size="16"/>接口设置</button>
        </template>
        <form v-else @submit.prevent="saveSettings">
          <label for="api-input">成果 API 地址</label>
          <input id="api-input" v-model="apiInput" placeholder="/api/v1/" required />
          <p>本机服务通过 <code>/api/v1/</code> 读取发布文件和分析结果。</p>
          <p v-if="apiError" role="alert">{{ apiError }}</p>
          <button type="submit" class="atlas-action" :disabled="release.loading">连接并刷新 <ArrowUpRight :size="17"/></button>
        </form>
      </div>
    </dialog>
  </div>
</template>
