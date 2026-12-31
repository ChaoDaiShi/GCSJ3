<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { Download } from '@lucide/vue'
import { useAnalysis } from '../services/useAnalysis'
import { useLandStore } from '../stores/land'
import { useReleaseStore } from '../stores/release'
import type { AssociationResult, AssociationFactor, ExpansionMetric } from '../types/api'
import AnalysisChart from '../components/AnalysisChart.vue'
import { fmt, type Town } from './data'

const props = defineProps<{ rows: Town[]; metric: ExpansionMetric; label: string; unit: string }>()
const release = useReleaseStore()
const land = useLandStore()
const selected = defineModel<string>('selected',{ required:true })
function choose(point: unknown) {
  const t = props.rows.find(row=>row.name===(point as {name:string}).name)
  if (t) selected.value=t.unit_id
}
const chart = ref<InstanceType<typeof AnalysisChart> | null>(null)
const factors = { total_area_km2: '辖区面积', built_1992_km2: '1992 年建设面积', valid_ratio: '共同有效覆盖率' }
const factor = ref<AssociationFactor>('total_area_km2')
const { result, loading, error, execute } = useAnalysis<AssociationResult>('associations', () => release.manifest!.run_id!)
const params = computed(() => ({ method: land.model, factors: [factor.value], metric: props.metric, units: props.rows.map(r => r.unit_id) }))
watch(params, payload => { void execute(payload) }, { immediate: true })
const data = computed(() => result.value?.analyses[0])
const option = computed(() => {
  const item = data.value!
  const rate = item.factor === 'valid_ratio'
  const transform = ([x,y]: number[]) => [rate ? x * 100 : x, y]
  return {
    grid: { left: 12, top: 46, right: 28, bottom: 53, containLabel: true },
    xAxis: { type: 'value', scale: true, name: factors[item.factor] + (rate ? ' (%)' : ' (km²)'), nameLocation: 'middle', nameGap: 34, splitNumber: 4, splitLine: { lineStyle: { color: '#e5ebe5' } } },
    yAxis: { type: 'value', name: props.label + ' (' + props.unit + ')', nameLocation: 'end', nameTextStyle: { align: 'left' }, splitLine: { lineStyle: { color: '#d8dfd8', type:'dashed' } } },
    tooltip: { trigger: 'item', renderMode: 'richText', confine: true,
      formatter: (p: { name: string; value: number[] }) => p.name + '\n' + factors[item.factor] + '  ' + fmt(p.value[0]) + (rate ? '%' : ' km²') + '\n' + props.label + '  ' + fmt(p.value[1]) + ' ' + props.unit },
    series: [
      { type: 'scatter', symbolSize: 14, label: { show:true, position:'top', formatter:'{b}', color:'#18392d', fontSize:12 },
        labelLayout: { hideOverlap:true }, itemStyle: { color:'#126348', borderColor:'white', borderWidth:1.6, opacity:1 },
        data:item.points.map(([x,y,name]) => ({name,value:transform([x,y]),itemStyle: {color:props.rows.find(t=>t.name===name)?.unit_id===selected.value ? '#ac4923' : '#126348'}})) },
      ...(item.line ? [{ type:'line', data:item.line.map(transform), symbol:'none', silent:true, lineStyle:{ color:'#b4522f', width:2, type:'dashed' } }] : []),
    ],
  }
})
</script>

<template>
  <div>
    <div class="bars-title">
      <select v-model="factor" aria-label="选择关联因素"><option v-for="(name,k) in factors" :key="k" :value="k">{{ name }}</option></select>
      <button class="flat-link" :disabled="!chart?.ready" @click="chart?.saveImage(factors[factor]+'与'+label)"><Download :size="15"/>保存图表</button>
    </div>
    <p v-if="error" class="atlas-error" role="alert">{{ error }}</p>
    <p v-else-if="loading || !data" class="note">正在计算共同样本的相关系数…</p>
    <template v-else>
      <AnalysisChart ref="chart" @point="choose" :option="option" :label="factors[factor] + '与' + label + '散点图'" :height="332"/>
      <div v-if="data.pearson != null" class="relations">
        <span>样本 <b>{{ result!.n }}</b></span><span>Pearson <b>{{ fmt(data.pearson, 3) }}</b></span>
        <span>Spearman <b>{{ fmt(data.spearman, 3) }}</b></span>
      </div>
      <p class="note">{{ data.line ? '虚线是观测范围内的线性拟合。街镇数量有限，相关程度不能说明因果关系。' : '至少需要三个街镇，且指标有差异，才能计算相关系数和拟合线。' }}</p>
    </template>
  </div>
</template>
<style scoped>
select { background:white; border:1px solid var(--hairline); border-radius:6px; padding:9px 12px; font-size:14px; }
.relations { display:flex; flex-wrap:wrap; gap:12px 24px; font-size:13px; }
.relations b { font-size:17px; color:var(--pine); margin-left:4px; }
.atlas .note { margin-top:14px; }
</style>
