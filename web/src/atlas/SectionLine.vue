<script setup lang="ts">
import { computed } from 'vue'
const props=defineProps<{ profile:{values:(number|null)[];coord:number[];label:string;index:number};domain:[number,number];joint:boolean }>()
const emit=defineEmits<{pick:[i:number]}>()
const x=(i:number)=>42+247*i/(props.profile.coord.length-1)
const y=(v:number)=>106-91*(v-props.domain[0])/(props.domain[1]-props.domain[0])
const labels=computed(()=>props.domain.map(v=>props.joint?v:v.toFixed(2)))
const value=computed(()=>props.profile.values[props.profile.index])
const path=computed(()=>props.profile.values.map((v,i,all)=>v===null?'':((i>0&&all[i-1]!=null)?'L':'M')+x(i)+','+y(v)).join(' '))
function choose(e:MouseEvent) {
  const el=e.currentTarget as SVGSVGElement
  const axis=el.createSVGPoint();axis.x=e.clientX;axis.y=e.clientY
  const u=axis.matrixTransform(el.getScreenCTM()!.inverse()).x
  emit('pick',Math.round((u-42)/247*(props.profile.coord.length-1)))
}
</script>
<template>
  <svg class="profile-curve" viewBox="0 0 310 152" role="img" aria-label="当前剖面折线，断点为无效格网" @click="choose">
    <path d="M42 12V106H289" stroke="currentColor" stroke-width=".9" fill="none"/>
    <path d="M42 15H289" stroke="currentColor" stroke-width=".6" opacity=".4" fill="none"/>
    <path v-if="domain[0]<0" :d="'M42 '+y(0)+'H289'" stroke="currentColor" stroke-dasharray="2 3" opacity=".6"/>
    <text v-for="(item,i) in labels" :key="i" x="37" :y="y(domain[i])+4" text-anchor="end">{{ item }}</text>
    <text v-for="n in [0,.5,1]" :key="n" :x="42+n*247" y="122" text-anchor="middle">{{ profile.coord[Math.round(n*(profile.coord.length-1))].toFixed(joint?2:1) }}</text>
    <text x="166" y="142" text-anchor="middle">{{ profile.label }}</text>
    <path :d="path" fill="none" stroke="var(--tone)" stroke-linejoin="round" stroke-width="1.8"/>
    <path :d="'M'+x(profile.index)+' 12V106'" stroke="currentColor" stroke-dasharray="3 3"/>
    <circle v-if="value!=null" :cx="x(profile.index)" :cy="y(value)" r="4" fill="#ffc359" stroke="#174339"/>
  </svg>
</template>
<style scoped>
.profile-curve { display:block; width:100%; max-height:192px; color:var(--dim); cursor:crosshair; }
.profile-curve text { font:11px var(--mono); fill:currentColor; }
</style>
