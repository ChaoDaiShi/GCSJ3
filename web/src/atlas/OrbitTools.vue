<script setup lang="ts">
import { RotateCcw, RotateCw, Plus, Minus, Scan } from '@lucide/vue'
defineEmits<{ adjust: [action: string] }>()
</script>
<template>
  <div class="orbit-tools" aria-label="三维视角">
    <button aria-label="逆时针旋转" title="逆时针旋转" @click="$emit('adjust','left')"><RotateCcw :size="16"/></button>
    <button aria-label="顺时针旋转" title="顺时针旋转" @click="$emit('adjust','right')"><RotateCw :size="16"/></button>
    <button aria-label="缩小" title="缩小" @click="$emit('adjust','out')"><Minus :size="16"/></button>
    <button aria-label="放大" title="放大" @click="$emit('adjust','in')"><Plus :size="16"/></button>
    <button aria-label="重置视角" title="重置视角" @click="$emit('adjust','reset')"><Scan :size="16"/></button>
  </div>
</template>
<style scoped>
.orbit-tools { display:inline-flex; align-items:center; gap:2px; padding:3px; border:1px solid #81918a55; border-radius:28px; }
.orbit-tools button { display:grid; place-items:center; width:35px; height:35px; border-radius:50%; border:0; background:none; }
.orbit-tools button:hover { background:#89998730; }
</style>
