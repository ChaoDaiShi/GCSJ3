<script setup lang="ts">
import { computed, ref, shallowRef, watch } from 'vue'
import { Download } from '@lucide/vue'
import { useReleaseStore } from '../stores/release'
import { landModelNames } from '../services/modelInputs'
import { exportCsv } from '../atlas/data'

type Matrix = { matrix:number[][]; excluded:number }
type Results = { run:string; classes:string[]; models:string[]; products:Record<string,[string,string,string]>; data:Record<string,Matrix> }
const props = defineProps<{ model:string; year:number }>()
const release = useReleaseStore()
const batch = 'xindu-manual-20261123'
const enabled = computed(() => release.manifest?.resources.accuracy?.path === 'runs/' + batch + '/accuracy.json')
const data = shallowRef<Results>()
const error = ref(false)
const scope = ref('all')
const product = ref('clcd')
const normalized = ref(false)
const year = ref(props.year)
const model = ref(props.model)
watch(()=>props.model,v=>model.value=v)
watch(()=>props.year,v=>year.value=v)
const choices = computed(() => ['clcd',year.value===2021?'wc':'gisa',...(year.value===2021?['gisa']:scope.value==='case'?['old']:[])])
watch(choices,v=>{ if(!v.includes(product.value)) product.value='clcd' })
watch([enabled,()=>release.apiBase],async ([ok,base],_,cleanup)=>{
  data.value=undefined
  error.value=false
  if(!ok) return
  const controller=new AbortController()
  cleanup(()=>controller.abort())
  try {
    const response=await fetch(new URL('runs/'+batch+'/files/reference-matrices.json',base),{signal:controller.signal})
    if(!response.ok) throw new Error(String(response.status))
    const payload:Results=await response.json()
    if(payload.run!==batch) throw new Error('批次不一致')
    data.value=payload
  } catch { if(!controller.signal.aborted) error.value=true }
},{immediate:true})
const source=computed(()=>data.value?.products[product.value])
const result=computed(()=>data.value?.data[[model.value,year.value,product.value,scope.value].join('/')])
const names=computed(()=>product.value==='gisa'?['建设用地','非建设用地']:data.value?.classes??[])
const sum=(row:number[])=>row.reduce((a,b)=>a+b,0)
const rows=computed(()=>result.value?.matrix??[])
const n=computed(()=>sum(rows.value.map(sum)))
const matched=computed(()=>sum(rows.value.map((r,i)=>r[i]!)))
const rate=(x:number,y:number)=>y?(x*100/y).toFixed(2)+'%':'—'
const fmt=(x:number)=>x.toLocaleString('zh-CN')
const scopes:Record<string,string>={all:'全区共同有效范围',hold:'人工留出位置',case:'33 个争议像元'}
function download(){
  exportCsv([model.value,year.value,product.value,scope.value,'公开产品混淆矩阵'].join('_'),[
    ['公开产品 / 模型预测',...names.value,'参考行合计'],
    ...rows.value.map((r,i)=>[names.value[i]!,...r,sum(r)]),
    ['预测列合计',...names.value.map((_,i)=>sum(rows.value.map(r=>r[i]!))),n.value],
    ['算法',landModelNames[model.value]!],['年份',year.value],['参考产品',source.value![0]],['统计范围',scopes[scope.value]!],
    ['未纳入',result.value!.excluded],['一致像元',matched.value],['一致率',rate(matched.value,n.value)],
    ['口径',source.value![1]],['来源',source.value![2]],['说明','仅反映产品间一致性，不等同于人工留出精度。争议位置固定来自 Stacking + DenseCRF。']
  ])
}
</script>

<template>
<section v-if="enabled" id="public-matrix" class="external-matrix" aria-label="公开产品混淆矩阵">
  <h3>公开产品混淆矩阵</h3>
  <p>行是公开参考产品，列是所选模型的预测。按 30 米像元统计，独立于人工精度表和它的行筛选。</p>
  <p v-if="error" role="alert">当前批次的公开产品矩阵未能加载。</p>
  <p v-else-if="!data">正在读取公开产品矩阵…</p>
  <template v-else>
    <div class="external-options">
      <label>分类方案<select v-model="model"><option v-for="id in data.models" :key="id" :value="id">{{ landModelNames[id] }}</option></select></label>
      <label>年份<select v-model="year"><option v-for="y in [1992,2021]" :key="y" :value="y">{{ y }} 年</option></select></label>
      <label>统计范围<select v-model="scope"><option v-for="(name,id) in scopes" :key="id" :value="id">{{ name }}</option></select></label>
      <label>参考产品<select v-model="product"><option v-for="k in choices" :key="k" :value="k">{{ data.products[k]?.[0] }}</option></select></label>
    </div>
    <template v-if="result && source">
      <div class="external-actions">
        <strong>一致率 {{ rate(matched,n) }}</strong>
        <span>{{ fmt(matched) }} / {{ fmt(n) }} 个像元一致，排除 {{ fmt(result.excluded) }} 个</span>
        <button :aria-pressed="normalized" @click="normalized=!normalized">{{ normalized?'显示像元数':'显示行占比' }}</button>
        <button @click="download"><Download :size="15"/>导出计数 CSV</button>
      </div>
      <div class="external-scroll">
        <table><thead><tr><th>参考 / 预测</th><th v-for="c in names" :key="c">{{ c }}</th><th>行合计</th></tr></thead>
        <tbody><tr v-for="(r,i) in rows" :key="i"><th scope="row">{{ names[i] }}</th>
          <td v-for="(v,j) in r" :key="j" :style="{background:!v?'#f4f6f5':(i===j?'rgba(22,137,96,':'rgba(207,98,49,')+(.08+.33*v/sum(r))+')'}">{{ normalized?rate(v,sum(r)):fmt(v) }}</td>
          <td>{{ fmt(sum(r)) }}</td></tr></tbody>
        <tfoot><tr><th>列合计</th><td v-for="(_,j) in names" :key="j">{{ fmt(sum(rows.map(r=>r[j]!))) }}</td><td>{{ fmt(n) }}</td></tr></tfoot></table>
      </div>
      <p v-if="scope==='case'">固定复核 Stacking + DenseCRF 的 33 个争议位置。切换方案只改变预测列，不重新挑选样本。不能外推全区精度。</p>
      <p v-if="scope==='hold'">只借用该年度留出样本的位置，参考标签取自公开产品。</p>
      <p v-if="scope==='all'">两期模型共同有效范围为 539,557 个像元。CLCD 再取两年均可映射的位置。其他产品按当年筛选，各产品分母可能不同。</p>
      <p><a :href="source[2]" target="_blank" rel="noopener">{{ source[0] }} 来源</a>　{{ source[1] }} 一致率不等于实地精度。</p>
    </template>
  </template>
</section>
</template>

<style scoped>
.external-matrix{scroll-margin-top:86px;grid-column:1/-1;min-width:0;margin:32px 0;padding:24px 0;border-top:1px solid #cddbd4;color:#19382f;text-align:left}
.external-matrix tbody th,.external-matrix thead th:first-child,.external-matrix tfoot th{position:sticky;left:0;background:#edf3f0}
.external-matrix h3{font-size:23px;margin:0 0 8px}
.external-matrix p{font-size:14px;color:#50665d;line-height:1.7;margin:8px 0}
.external-options{display:flex;gap:16px;flex-wrap:wrap;margin:20px 0}
.external-options label{display:grid;gap:6px;flex:1 1 135px;font-size:13px}
.external-options label:first-child{flex-grow:2}
.external-options select,.external-actions button{padding:9px 12px;border:1px solid #bbcec4;background:white;color:#174d3d;border-radius:6px;font:inherit;cursor:pointer;max-width:100%;min-width:0}
.external-options select{width:100%;font-size:14px}
.external-actions{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin-bottom:12px;font-size:14px}
.external-actions strong{font-size:22px;color:#11644b}
.external-actions span{margin-right:auto}
.external-actions button{display:flex;align-items:center;gap:7px}
.external-actions button:hover,.external-actions button[aria-pressed=true]{background:#e1f2ea}
.external-scroll{overflow-x:auto}
.external-matrix table{border-spacing:3px;border-collapse:separate;width:100%;min-width:565px;font-variant-numeric:tabular-nums}
.external-matrix td,.external-matrix th{padding:12px 6px;font-size:15px;text-align:center;white-space:nowrap;color:#19382f}
.external-matrix tfoot,.external-matrix thead{background:#edf3f0;font-weight:600}
.external-matrix a{color:#006654;text-decoration:underline}
@media(max-width:600px){.external-options label:first-child{flex-basis:100%}.external-options{gap:10px}.external-matrix td,.external-matrix th{font-size:13px;padding:10px 4px}.external-matrix table{min-width:470px}}
</style>
