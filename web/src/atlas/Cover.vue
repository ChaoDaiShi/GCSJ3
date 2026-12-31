<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ArrowDown, ArrowUpRight, ChevronLeft, ChevronRight } from '@lucide/vue'
import { fmt, signed, type Area, type Experiment } from './data'
import fields from './art/fields.webp'
import orbit from './art/orbit.webp'

import { useLandStore } from '../stores/land'
import { landModelNames } from '../services/modelInputs'
const land = useLandStore()
const props = defineProps<{ area: Area; experiment: Experiment }>()
const emit = defineEmits<{ topic:[index:number] }>()
const current = ref(0)
watch(current, value => emit('topic', value))
const district = computed(() => props.area.district)
const leader = computed(() => [...props.area.townships].sort((a, b) => b.net_km2 - a.net_km2)[0])
const pages = computed(() => [
  { title: '新都的生长边界', photo: '', label: '城市扩张', chapter: 'geography', action: '对照两期影像',
    caption: landModelNames[land.model] + ' 的两期分类图显示，29 年间新都建设用地净增 ' + fmt(district.value.net_km2) + ' 平方公里。这些变化集中在哪里？从两次卫星过境说起。' },
  { title: '增长落在哪些街镇？', photo: fields, label: '街镇差异', chapter: 'towns', action: '比较街镇',
    caption: leader.value.name + '的建设用地净增 ' + fmt(leader.value.net_km2) + ' km²，位列全区第一。换成年均扩张强度，排名会怎样变化？' },
  { title: '从像元到地块', photo: orbit, label: '分类实验', chapter: 'methods', action: '对比算法',
    caption: '同一片土地，两种分类方案给出的净增面积相差 ' + fmt(Math.abs(land.methods[1].expansion!.district.net_km2! - district.value.net_km2)) + ' km²。对照两期留出精度，查看地类误报和漏报。' },
])
const page = computed(() => pages.value[current.value])
const slides = (step: number) => { current.value = (current.value + step + pages.value.length) % pages.value.length }
</script>

<template>
  <section id="intro" class="atlas-cover" aria-label="研究概览" @keydown.left.prevent="slides(-1)" @keydown.right.prevent="slides(1)">
    <div class="cover-picture" aria-hidden="true">
      <img v-for="(item, i) in pages.slice(1)" :key="item.label" :src="item.photo" :class="{ exposed: i+1 === current }"
        fetchpriority="low" alt=""/>
    </div>
    <div class="cover-shade"></div>
    <div class="atlas-container cover-core">
      <div class="atlas-grid">
        <div class="title-wrap">
          <div class="cover-label" data-opening><span class="sample-line"></span> 成都市 · 新都区 <i></i> <span>1992 — 2021</span></div>
          <div data-opening>
            <Transition name="cover-text" mode="out-in">
              <div :key="page.chapter" aria-live="polite">
                <h1 :class="{ 'long-heading': current === 1 }">{{ page.title }}</h1>
                <p>{{ page.caption }}</p>
              </div>
            </Transition>
          </div>
          <div class="cover-actions" data-opening>
            <RouterLink class="atlas-action lime" :to="'/#' + page.chapter">{{ page.action }}<ArrowDown :size="18" /></RouterLink>
            <RouterLink class="cover-jump" :to="current === 2 ? '/#distribution' : '/#surface'">
              {{ current === 2 ? '联合分布曲面' : '三维探索' }}<ArrowUpRight :size="17"/>
            </RouterLink>
          </div>
        </div>
      </div>
    </div>
    <div class="cover-foot atlas-container" data-opening>
      <dl class="cover-figures">
        <div><dt>1992 年建设用地</dt><dd>{{ fmt(district.built_1992_km2) }} <small>km²</small></dd></div>
        <div><dt>2021 年建设用地</dt><dd>{{ fmt(district.built_2021_km2) }} <small>km²</small></dd></div>
        <div><dt>建设用地净增</dt><dd>{{ signed(district.net_km2) }} <small>km²</small></dd></div>
      </dl>
      <div class="cover-controls" aria-label="封面主题">
        <span class="slide-count">0{{ current + 1 }} <i></i> 03</span>
        <button class="round" aria-label="上一主题" @click="slides(-1)"><ChevronLeft :size="19"/></button>
        <button class="round" aria-label="下一主题" @click="slides(1)"><ChevronRight :size="19"/></button>
      </div>
    </div>
    <span class="cover-credit">{{ current ? 'AI 示意图' : 'Landsat 5 / 8　·　植被指数 NDVI　·　圆内 1992 年，圆外 2021 年' }}</span>
  </section>
</template>
