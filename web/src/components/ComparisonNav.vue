<script setup lang="ts">
import { RouterLink } from 'vue-router'
import { useReleaseStore } from '../stores/release'

defineProps<{ active: 'land' | 'impervious' | 'delivery' }>()
const release = useReleaseStore()
const pages = [
  { key: 'land', title: '四类土地覆盖', path: '/comparison', resource: 'accuracy' },
  { key: 'impervious', title: '不透水面', path: '/impervious', resource: 'impervious' },
  { key: 'delivery', title: '交付方案', path: '/comparison?scope=delivery', resource: 'method_comparison' },
]
</script>

<template>
  <nav class="scope-nav" aria-label="分类对比范围">
    <RouterLink v-for="page in pages.filter(item => release.manifest?.resources[item.resource]?.status === 'ready')"
                :key="page.key" :to="page.path" :class="{ current: active === page.key }">
      {{ page.title }}
    </RouterLink>
  </nav>
</template>

<style scoped>
.scope-nav { display: flex; gap: 24px; margin-bottom: 20px; border-bottom: 1px solid #d8e1db; }
.scope-nav a { padding: 0 2px 12px; font-size: 14px; font-weight: 500; color: #65746d; }
.scope-nav a:hover, .scope-nav .current { color: var(--green-dark); }
.scope-nav .current { border-bottom: 3px solid var(--green); margin-bottom: -1px; font-weight: 700; }
@media (max-width: 560px) {
  .scope-nav { gap: 16px; }
  .scope-nav a { font-size: 13px; padding-inline: 0; }
}
</style>
