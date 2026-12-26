<script setup lang="ts">
import { computed } from 'vue'
import { Crosshair, ArrowUpRight } from '@lucide/vue'
import { useReleaseStore } from '../stores/release'
import { figureUrl, type Survey } from './data'

const props = defineProps<{ pixel:{row:number;column:number}; scenes:Survey[] }>()
const id = useReleaseStore().manifest!.run_id!
const s = props.scenes[0]
const width = 300
const height = 170
const left = computed(() => Math.max(0,Math.min(s.width-width,props.pixel.column-width/2)))
const top = computed(() => Math.max(0,Math.min(s.height-height,props.pixel.row-height/2)))
const crop = computed(() => ({
  width:s.width/width*100+'%', height:s.height/height*100+'%',
  left:-100*left.value/width+'%', top:-100*top.value/height+'%',
}))
const cross = computed(() => ({
  left:100*(props.pixel.column+.5-left.value)/width+'%',
  top:100*(props.pixel.row+.5-top.value)/height+'%',
}))
</script>
<template>
  <figure aria-label="两年同一局部窗口的自然色与植被指数" class="scene-strip">
    <div class="strips">
      <span></span><strong v-for="item in scenes" :key="item.year">{{ item.year }}</strong>
      <template v-for="(label,mode) in {visible:'自然色',ndvi:'NDVI'}" :key="mode">
        <span>{{ label }}</span>
        <div v-for="s0 in scenes" :key="s0.year" class="crop" data-draw>
          <img :src="figureUrl(id,mode+'-'+s0.year+'.webp')" :alt="s0.year+' 年 '+label+' 局部'" loading="lazy" :style="crop">
          <Crosshair :size="17" :style="cross"/>
        </div>
      </template>
    </div>
    <figcaption>
      <span>9.0 × 5.1 km · 十字标出所选像元</span>
      <RouterLink to="/#probe">重新取样 <ArrowUpRight :size="13"/></RouterLink>
    </figcaption>
  </figure>
</template>
<style scoped>
.scene-strip { grid-column:8/-1; align-self:center; }
.strips { display:grid; grid-template-columns:auto 1fr 1fr; gap:6px; align-items:center; }
.strips span { text-align:right; margin-right:7px; font-size:12px; color:var(--faded); }
.strips strong { text-align:center; font:13px var(--mono); }
.crop { aspect-ratio:300/170; position:relative; overflow:hidden; background:#c6d1c8; }
.crop img { position:absolute; max-width:none; object-fit:fill; }
.crop svg { position:absolute; color:white; filter:drop-shadow(0 0 2px black); transform:translate(-50%,-50%); }
figcaption { display:flex; gap:8px; flex-wrap:wrap; color:var(--faded); font-size:12px; justify-content:space-between; margin:11px 0 0 52px; }
figcaption a { color:var(--pine); font-weight:550; }
@media(max-width:1060px) { .scene-strip { grid-column:7/-1; } }
@media(max-width:820px) { .scene-strip { grid-column:1/-1; width:100%; max-width:570px; } }
@media(max-width:540px) { .strips { gap:4px; } .strips span { font-size:11px; margin-right:2px; } figcaption { margin-left:0; font-size:11px; } }
</style>
