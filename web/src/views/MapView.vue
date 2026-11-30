<script setup lang="ts">
import { ArrowRight } from '@lucide/vue'
import { RouterLink } from 'vue-router'
import MapCanvas from '../components/MapCanvas.vue'
</script>

<template>
  <div class="page-wrap workbench">
    <header class="workbench-panel-heading map-page-heading">
      <div><h1>时空地图</h1><p>成都市新都区 · OpenStreetMap 区位底图</p></div>
      <RouterLink class="outline-button" :to="{ name: 'comparison', query: { tab: 'maps' } }">查看遥感分类图 <ArrowRight :size="15" /></RouterLink>
    </header>
    <div class="research-map"><MapCanvas /></div>
  </div>
</template>
