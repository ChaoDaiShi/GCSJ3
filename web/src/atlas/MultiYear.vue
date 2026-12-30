<script setup lang="ts">
import { computed, ref } from 'vue'
import { AlertTriangle, ArrowRight, Download } from '@lucide/vue'
import AnalysisChart from '../components/AnalysisChart.vue'
import { exportCsv, fmt, pct, signed, type MultiYearData } from './data'
import StoryLink from './StoryLink.vue'

const props = defineProps<{ data: MultiYearData }>()

const tabs = ['扩张轨迹与重心', '地表热岛 SUHI', '多期地理探测器', '九街镇四期']
const activeTab = ref(0)
const selectedPeriod = ref(0)
const sortBy = ref<'built_2021' | 'net'>('built_2021')
const chartRef = ref<InstanceType<typeof AnalysisChart> | null>(null)

const FONT_SANS = "'Manrope Variable', 'Noto Sans SC', 'Microsoft YaHei', sans-serif"
const FONT_MONO = "'IBM Plex Mono', Consolas, monospace"

const factorLabelMap = computed(() =>
  Object.fromEntries(props.data.detector.factors.map(f => [f.key, f.label]))
)

const periodLabel = (from: number, to: number) => `${from}–${to}`
const activePeriod = computed(() => props.data.detector.periods[selectedPeriod.value] ?? props.data.detector.periods[0])

const firstPoint = computed(() => props.data.district.series[0])
const lastPoint = computed(() => props.data.district.series[props.data.district.series.length - 1])
const firstLst = computed(() => props.data.lst.years[0])
const lastLst = computed(() => props.data.lst.years[props.data.lst.years.length - 1])
const peakLst = computed(() =>
  [...props.data.lst.years].sort((a, b) => b.suhi_c - a.suhi_c)[0]
)
const suhiDelta = computed(() => (lastLst.value && firstLst.value) ? lastLst.value.suhi_c - firstLst.value.suhi_c : 0)

const slopeTrend = computed(() =>
  props.data.detector.periods.map(p => p.factors.find(f => f.key === 'slope')?.q ?? null)
)

const sortedTownships = computed(() => {
  const list = [...props.data.townships]
  if (sortBy.value === 'net') return list.sort((a, b) => b.net_km2 - a.net_km2)
  return list.sort((a, b) => (b.built['2021'] ?? 0) - (a.built['2021'] ?? 0))
})

const totalTownNet = computed(() => props.data.townships.reduce((sum, t) => sum + t.net_km2, 0))
const topThreeTowns = computed(() => [...props.data.townships].sort((a, b) => b.net_km2 - a.net_km2).slice(0, 3))
const topThreeNet = computed(() => topThreeTowns.value.reduce((sum, t) => sum + t.net_km2, 0))
const flaggedTowns = computed(() =>
  props.data.townships.filter(t => t.growth.some(g => g.from === 2002 && g.to === 2015 && g.delta_km2 < -5))
)

function parseSceneDate(sceneId: string) {
  const m = sceneId.match(/_(\d{4})(\d{2})(\d{2})_/)
  return m ? `${m[1]}-${m[2]}-${m[3]}` : '—'
}

function parseSensor(sceneId: string) {
  if (sceneId.startsWith('LT05')) return 'L5 TM'
  if (sceneId.startsWith('LC08')) return 'L8 TIRS'
  return 'Landsat'
}

const isAnomaly2015 = (delta: number, from: number, to: number) => from === 2002 && to === 2015 && delta < -5
const isMildDrop2015 = (delta: number, from: number, to: number) => from === 2002 && to === 2015 && delta < 0 && delta >= -5

// ECharts option builders — strictly constrained to XINDU ATLAS editorial palette
const trajectoryOption = computed(() => {
  const series = props.data.district.series
  const intervals = props.data.district.intervals
  const years = series.map(s => String(s.year))
  const intensityByYear: (number | null)[] = years.map((_, i) =>
    i === 0 ? null : (intervals[i - 1]?.expansion_intensity_pct_per_year ?? null)
  )

  return {
    textStyle: { fontFamily: FONT_SANS, color: '#122922' },
    grid: { left: 10, right: 10, top: 64, bottom: 26, containLabel: true },
    legend: {
      top: 4,
      left: 0,
      itemWidth: 12,
      itemHeight: 10,
      textStyle: { color: '#5a6c64', fontSize: 12, fontFamily: FONT_SANS },
      data: ['建设用地面积 (km²)', '阶段年均扩张强度 (%/年)'],
    },
    tooltip: {
      trigger: 'axis',
      renderMode: 'richText',
      confine: true,
      backgroundColor: '#0b3026',
      borderWidth: 0,
      textStyle: { color: '#f5f6ef', fontSize: 12, fontFamily: FONT_SANS },
      formatter: (params: { dataIndex: number }[]) => {
        const idx = params[0]?.dataIndex ?? 0
        const pt = series[idx]
        const lines = [
          `${pt.year} 年`,
          `建设用地  ${fmt(pt.built_km2)} km²`,
          `重心坐标  (${fmt(pt.centroid_east_km)}, ${fmt(pt.centroid_north_km)}) km`,
        ]
        if (idx > 0 && intervals[idx - 1]) {
          const iv = intervals[idx - 1]
          lines.push(`${iv.from}–${iv.to} 年均强度  ${fmt(iv.expansion_intensity_pct_per_year)} %/年`)
          lines.push(`净增  ${signed(iv.net_km2)} km²（新增 ${iv.new_patches.toLocaleString('zh-CN')} 斑块）`)
        }
        return lines.join('\n')
      },
    },
    xAxis: {
      type: 'category',
      data: years,
      axisLine: { lineStyle: { color: '#cdd6cb' } },
      axisTick: { show: false },
      axisLabel: { color: '#122922', fontSize: 13, fontFamily: FONT_MONO, margin: 10 },
    },
    yAxis: [
      {
        type: 'value',
        name: 'km²',
        nameTextStyle: { color: '#5a6c64', fontSize: 11, align: 'left', padding: [0, 0, 8, -8] },
        splitNumber: 4,
        axisLabel: { color: '#5a6c64', fontSize: 12, fontFamily: FONT_MONO },
        splitLine: { lineStyle: { color: '#dde4dc', type: 'dashed' } },
      },
      {
        type: 'value',
        name: '%/年',
        min: 0,
        max: 20,
        nameTextStyle: { color: '#be542e', fontSize: 11, align: 'right', padding: [0, -6, 8, 0] },
        splitNumber: 4,
        axisLabel: { color: '#be542e', fontSize: 12, fontFamily: FONT_MONO },
        splitLine: { show: false },
      },
    ],
    series: [
      {
        name: '建设用地面积 (km²)',
        type: 'bar',
        yAxisIndex: 0,
        barMaxWidth: 46,
        data: series.map(s => s.built_km2),
        itemStyle: { color: '#126348', borderRadius: [2, 2, 0, 0] },
        label: {
          show: true,
          position: 'top',
          color: '#0b3026',
          fontSize: 12,
          fontFamily: FONT_MONO,
          fontWeight: 600,
          formatter: (p: { value: number }) => fmt(p.value),
        },
      },
      {
        name: '阶段年均扩张强度 (%/年)',
        type: 'line',
        yAxisIndex: 1,
        data: intensityByYear,
        connectNulls: false,
        symbol: 'circle',
        symbolSize: 8,
        lineStyle: { color: '#be542e', width: 2.5 },
        itemStyle: { color: '#fff', borderColor: '#be542e', borderWidth: 2.5 },
        label: {
          show: true,
          position: 'top',
          distance: 8,
          color: '#be542e',
          fontSize: 11,
          fontFamily: FONT_MONO,
          fontWeight: 600,
          backgroundColor: 'rgba(245, 246, 239, 0.94)',
          borderColor: 'rgba(190, 84, 46, 0.35)',
          borderWidth: 1,
          borderRadius: 3,
          padding: [2, 5],
          formatter: (p: { value: number | null; dataIndex: number }) =>
            p.value == null ? '' : `${fmt(p.value)}%`,
        },
      },
    ],
  }
})

const lstOption = computed(() => {
  const rows = props.data.lst.years
  const years = rows.map(r => String(r.year))
  return {
    textStyle: { fontFamily: FONT_SANS, color: '#122922' },
    grid: { left: 10, right: 10, top: 64, bottom: 26, containLabel: true },
    legend: {
      top: 4,
      left: 0,
      itemWidth: 14,
      itemHeight: 8,
      textStyle: { color: '#5a6c64', fontSize: 12, fontFamily: FONT_SANS },
      data: ['城区均值 (℃)', '郊区均值 (℃)', '热岛温差 SUHI (℃)'],
    },
    tooltip: {
      trigger: 'axis',
      renderMode: 'richText',
      confine: true,
      backgroundColor: '#0b3026',
      borderWidth: 0,
      textStyle: { color: '#f5f6ef', fontSize: 12, fontFamily: FONT_SANS },
      formatter: (params: { dataIndex: number }[]) => {
        const idx = params[0]?.dataIndex ?? 0
        const r = rows[idx]
        return [
          `${r.year} 年（${parseSceneDate(r.scene_id)}）`,
          `城区均值  ${fmt(r.urban_mean_c)} ℃`,
          `郊区均值  ${fmt(r.rural_mean_c)} ℃`,
          `SUHI 温差  ${fmt(r.suhi_c)} ℃`,
          `城区热像元占比  ${pct(r.urban_hot_fraction, 1)}`,
        ].join('\n')
      },
    },
    xAxis: {
      type: 'category',
      data: years,
      axisLine: { lineStyle: { color: '#cdd6cb' } },
      axisTick: { show: false },
      axisLabel: { color: '#122922', fontSize: 13, fontFamily: FONT_MONO, margin: 10 },
    },
    yAxis: [
      {
        type: 'value',
        name: '℃',
        min: 10,
        max: 50,
        interval: 10,
        nameTextStyle: { color: '#5a6c64', fontSize: 11, align: 'left', padding: [0, 0, 8, -8] },
        axisLabel: { color: '#5a6c64', fontSize: 12, fontFamily: FONT_MONO },
        splitLine: { lineStyle: { color: '#dde4dc', type: 'dashed' } },
      },
      {
        type: 'value',
        name: 'SUHI ℃',
        min: 0,
        max: 20,
        interval: 5,
        nameTextStyle: { color: '#0b3026', fontSize: 11, align: 'right', padding: [0, -6, 8, 0] },
        axisLabel: { color: '#0b3026', fontSize: 12, fontFamily: FONT_MONO },
        splitLine: { show: false },
      },
    ],
    series: [
      {
        name: '城区均值 (℃)',
        type: 'line',
        yAxisIndex: 0,
        data: rows.map(r => r.urban_mean_c),
        symbol: 'circle',
        symbolSize: 8,
        lineStyle: { color: '#be542e', width: 2.5 },
        itemStyle: { color: '#be542e', borderColor: '#fff', borderWidth: 1.5 },
        label: {
          show: true,
          position: 'top',
          distance: 6,
          color: '#be542e',
          fontSize: 11,
          fontFamily: FONT_MONO,
          backgroundColor: 'rgba(245, 246, 239, 0.92)',
          borderRadius: 2,
          padding: [1, 4],
          formatter: (p: { value: number }) => fmt(p.value, 1),
        },
      },
      {
        name: '郊区均值 (℃)',
        type: 'line',
        yAxisIndex: 0,
        data: rows.map(r => r.rural_mean_c),
        symbol: 'rect',
        symbolSize: 7,
        lineStyle: { color: '#126348', width: 2.5 },
        itemStyle: { color: '#126348', borderColor: '#fff', borderWidth: 1.5 },
        label: {
          show: true,
          position: 'bottom',
          distance: 6,
          color: '#126348',
          fontSize: 11,
          fontFamily: FONT_MONO,
          backgroundColor: 'rgba(245, 246, 239, 0.92)',
          borderRadius: 2,
          padding: [1, 4],
          formatter: (p: { value: number }) => fmt(p.value, 1),
        },
      },
      {
        name: '热岛温差 SUHI (℃)',
        type: 'line',
        yAxisIndex: 1,
        data: rows.map((r, i) => ({
          value: r.suhi_c,
          ...(i === 0 ? { label: { position: 'bottom', distance: 8 } } : {}),
        })),
        symbol: 'diamond',
        symbolSize: 9,
        lineStyle: { color: '#0b3026', width: 2.2, type: 'dashed' },
        itemStyle: { color: '#0b3026', borderColor: '#d3fa83', borderWidth: 1.5 },
        label: {
          show: true,
          position: 'top',
          distance: 7,
          color: '#0b3026',
          fontSize: 11,
          fontFamily: FONT_MONO,
          fontWeight: 700,
          backgroundColor: 'rgba(245, 246, 239, 0.92)',
          borderRadius: 2,
          padding: [1, 4],
          formatter: (p: { value: number; dataIndex: number }) =>
            p.dataIndex === rows.length - 1 ? `${fmt(p.value)} (${signed(suhiDelta.value)})` : fmt(p.value),
        },
      },
    ],
  }
})

const detectorOption = computed(() => {
  const periods = props.data.detector.periods
  const labels = periods.map(p => periodLabel(p.from, p.to))
  const styleMap: Record<string, { color: string; width: number; type?: 'solid' | 'dashed' | 'dotted'; symbol: string }> = {
    built_share_1km: { color: '#0b3026', width: 2.8, type: 'solid', symbol: 'circle' },
    built_distance: { color: '#126348', width: 2.5, type: 'solid', symbol: 'rect' },
    slope: { color: '#be542e', width: 2.5, type: 'solid', symbol: 'triangle' },
    elevation: { color: '#5a6c64', width: 1.8, type: 'dashed', symbol: 'diamond' },
    twi: { color: '#8f9d94', width: 1.8, type: 'dotted', symbol: 'emptyCircle' },
  }

  return {
    textStyle: { fontFamily: FONT_SANS, color: '#122922' },
    grid: { left: 10, right: 24, top: 68, bottom: 26, containLabel: true },
    legend: {
      top: 4,
      left: 0,
      itemWidth: 14,
      itemHeight: 8,
      itemGap: 14,
      textStyle: { color: '#5a6c64', fontSize: 12, fontFamily: FONT_SANS },
    },
    tooltip: {
      trigger: 'axis',
      renderMode: 'richText',
      confine: true,
      backgroundColor: '#0b3026',
      borderWidth: 0,
      textStyle: { color: '#f5f6ef', fontSize: 12, fontFamily: FONT_SANS },
      formatter: (params: { dataIndex: number }[]) => {
        const idx = params[0]?.dataIndex ?? 0
        const p = periods[idx]
        return [
          `${p.from}–${p.to}（n = ${p.n.toLocaleString('zh-CN')}）`,
          ...p.factors.map(f => `${factorLabelMap.value[f.key] ?? f.key}  q = ${fmt(f.q, 3)}  (p = ${fmt(f.p, 3)})`),
        ].join('\n')
      },
    },
    xAxis: {
      type: 'category',
      boundaryGap: true,
      data: labels,
      axisLine: { lineStyle: { color: '#cdd6cb' } },
      axisTick: { show: false },
      axisLabel: { color: '#122922', fontSize: 12, fontFamily: FONT_MONO, margin: 10 },
    },
    yAxis: {
      type: 'value',
      name: 'q 值',
      min: 0,
      max: 0.25,
      splitNumber: 5,
      nameTextStyle: { color: '#5a6c64', fontSize: 11, align: 'left', padding: [0, 0, 4, -8] },
      axisLabel: { color: '#5a6c64', fontSize: 12, fontFamily: FONT_MONO },
      splitLine: { lineStyle: { color: '#dde4dc', type: 'dashed' } },
    },
    series: props.data.detector.factors.map(meta => {
      const style = styleMap[meta.key] ?? { color: '#5a6c64', width: 2, type: 'solid', symbol: 'circle' }
      return {
        name: meta.label,
        type: 'line',
        data: periods.map(p => p.factors.find(f => f.key === meta.key)?.q ?? null),
        symbol: style.symbol,
        symbolSize: meta.key === 'slope' ? 9 : 7,
        lineStyle: { color: style.color, width: style.width, type: style.type ?? 'solid' },
        itemStyle: { color: style.color },
        endLabel: meta.key === 'slope' || meta.key === 'built_distance' || meta.key === 'built_share_1km'
          ? {
              show: true,
              color: style.color,
              fontSize: 11,
              fontFamily: FONT_MONO,
              formatter: (p: { value: number }) => fmt(p.value, 3),
            }
          : { show: false },
      }
    }),
  }
})

const currentChartOption = computed(() => {
  if (activeTab.value === 0) return trajectoryOption.value
  if (activeTab.value === 1) return lstOption.value
  return detectorOption.value
})

const currentChartLabel = computed(() => {
  if (activeTab.value === 0) return '1992至2021年四期建设用地面积与阶段扩张强度双轴图'
  if (activeTab.value === 1) return '1992至2021年城区、郊区地表温度与热岛强度折线图'
  return '三个扩张阶段五项驱动因子地理探测器q值变化图'
})

function downloadChart() {
  chartRef.value?.saveImage(`新都区四期演变_${tabs[activeTab.value]}`)
}

function downloadCsv() {
  if (activeTab.value === 0) {
    exportCsv('新都区_四期扩张轨迹与重心', [
      ['类型', '时期', '建设用地_km2', '净增_km2', '新增_km2', '减少_km2', '扩张强度_%/年', '新增斑块数', '最大新增斑块_km2', '重心东_km', '重心北_km', '椭圆长轴_km', '椭圆短轴_km'],
      ...props.data.district.series.map(s => [
        '年截面', s.year, s.built_km2, '', '', '', '', '', '',
        s.centroid_east_km, s.centroid_north_km, s.sde_major_km, s.sde_minor_km,
      ]),
      ...props.data.district.intervals.map(iv => [
        '阶段', `${iv.from}-${iv.to}`, '', iv.net_km2, iv.gain_km2, iv.loss_km2,
        iv.expansion_intensity_pct_per_year, iv.new_patches, iv.largest_new_patch_km2,
        '', '', '', '',
      ]),
    ])
  } else if (activeTab.value === 1) {
    exportCsv('新都区_四期地表热岛SUHI', [
      ['年份', '观测日期', '传感器', '城区均值_C', '郊区均值_C', 'SUHI_C', '城区热像元占比', '景号'],
      ...props.data.lst.years.map(r => [
        r.year, parseSceneDate(r.scene_id), parseSensor(r.scene_id),
        r.urban_mean_c, r.rural_mean_c, r.suhi_c, r.urban_hot_fraction, r.scene_id,
      ]),
    ])
  } else if (activeTab.value === 2) {
    const rows: (string | number | null)[][] = [['阶段', '类别', '因子或组合', 'q值', 'p值或交互类型', '样本数']]
    for (const p of props.data.detector.periods) {
      const label = periodLabel(p.from, p.to)
      for (const f of p.factors) {
        rows.push([label, '单因子', factorLabelMap.value[f.key] ?? f.key, f.q, f.p, p.n])
      }
      for (const it of p.interactions) {
        rows.push([label, '双因子交互', `${factorLabelMap.value[it.first] ?? it.first} × ${factorLabelMap.value[it.second] ?? it.second}`, it.q, it.type, p.n])
      }
    }
    exportCsv('新都区_多期地理探测器', rows)
  } else {
    exportCsv('新都区_九街镇四期建设用地', [
      ['单元编码', '街镇', '辖区面积_km2', '1992_km2', '2002_km2', '2015_km2', '2021_km2', '29年净增_km2', '1992-2002_km2', '2002-2015_km2', '2015-2021_km2', '核查标记'],
      ...sortedTownships.value.map(t => {
        const g0 = t.growth.find(g => g.from === 1992 && g.to === 2002)?.delta_km2 ?? null
        const g1 = t.growth.find(g => g.from === 2002 && g.to === 2015)?.delta_km2 ?? null
        const g2 = t.growth.find(g => g.from === 2015 && g.to === 2021)?.delta_km2 ?? null
        return [
          t.unit_id, t.name, t.total_area_km2,
          t.built['1992'] ?? null, t.built['2002'] ?? null, t.built['2015'] ?? null, t.built['2021'] ?? null,
          t.net_km2, g0, g1, g2,
          g1 != null && g1 < -5 ? '建议人工核查' : '',
        ]
      }),
    ])
  }
}

const maxFactorQ = computed(() => Math.max(...activePeriod.value.factors.map(f => f.q), 0.25))
</script>

<template>
  <section id="multiyear" class="atlas-section multiyear-section">
    <div class="atlas-container">
      <div class="atlas-grid section-intro" data-reveal>
        <div>
          <span class="part">06 / Multi-period evolution</span>
          <h2>二十九年四期，<br>建设用地从 <em>{{ fmt(firstPoint.built_km2) }}</em> 扩至 <em>{{ fmt(lastPoint.built_km2) }}</em> km²</h2>
        </div>
        <p class="prose">
          在 1992 与 2021 年人工样本基准之间补入 2002、2015 两期迁移分类（2010 年影像雪盖 99.98% 作废未入表），串起扩张速率、地表热岛与驱动因子的阶段演变。
        </p>
      </div>

      <div class="atlas-grid multiyear-grid">
        <div class="board">
          <div class="bars-title compare-controls">
            <div role="group" aria-label="四期演变视图" class="line-tabs">
              <button v-for="(label, idx) in tabs" :key="label" :aria-pressed="activeTab === idx" @click="activeTab = idx">
                {{ label }}
              </button>
            </div>
            <div v-if="activeTab === 3" class="switch-set" role="group" aria-label="街镇排序">
              <button :aria-pressed="sortBy === 'built_2021'" @click="sortBy = 'built_2021'">按 2021 面积</button>
              <button :aria-pressed="sortBy === 'net'" @click="sortBy = 'net'">按 29 年净增</button>
            </div>
            <button v-else class="flat-link chart-save" :disabled="!chartRef?.ready" @click="downloadChart">
              <Download :size="15" />保存图表
            </button>
          </div>

          <!-- Chart tabs 0-2 -->
          <div v-if="activeTab < 3" class="chart-stage">
            <AnalysisChart :key="activeTab" ref="chartRef" :option="currentChartOption" :label="currentChartLabel" :height="324" />
          </div>

          <!-- Tab 0: Trajectory tables -->
          <div v-if="activeTab === 0" class="tab-tables">
            <div class="table-head">
              <h3>三阶段扩张特征</h3>
              <span class="note">强度线对应各阶段末年</span>
            </div>
            <div class="table-scroll" tabindex="0" aria-label="三阶段扩张统计表">
              <table class="atlas-table">
                <thead>
                  <tr><th>阶段</th><th>净增 km²</th><th>新增 / 减少</th><th>年均强度</th><th>新增斑块</th><th>最大斑块 km²</th></tr>
                </thead>
                <tbody>
                  <tr v-for="iv in data.district.intervals" :key="iv.from + '-' + iv.to">
                    <th>{{ iv.from }}–{{ iv.to }} <small class="sub">{{ iv.gap_years }}年</small></th>
                    <td class="num-strong">{{ signed(iv.net_km2) }}</td>
                    <td>{{ fmt(iv.gain_km2) }} / {{ fmt(iv.loss_km2) }}</td>
                    <td class="num-accent">{{ fmt(iv.expansion_intensity_pct_per_year) }}%</td>
                    <td>{{ iv.new_patches.toLocaleString('zh-CN') }}</td>
                    <td>{{ fmt(iv.largest_new_patch_km2) }}</td>
                  </tr>
                </tbody>
              </table>
            </div>

            <div class="table-head second-head">
              <h3>重心迁移与标准差椭圆</h3>
              <span class="note">UTM 48N · 公里坐标</span>
            </div>
            <div class="table-scroll" tabindex="0" aria-label="四期重心与标准差椭圆表">
              <table class="atlas-table">
                <thead>
                  <tr><th>年份</th><th>建设 km²</th><th>重心东 (km)</th><th>重心北 (km)</th><th>长轴 (km)</th><th>短轴 (km)</th></tr>
                </thead>
                <tbody>
                  <tr v-for="s in data.district.series" :key="s.year">
                    <th class="mono">{{ s.year }}</th>
                    <td>{{ fmt(s.built_km2) }}</td>
                    <td class="mono">{{ fmt(s.centroid_east_km) }}</td>
                    <td class="mono">{{ fmt(s.centroid_north_km) }}</td>
                    <td>{{ fmt(s.sde_major_km) }}</td>
                    <td>{{ fmt(s.sde_minor_km) }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>

          <!-- Tab 1: LST / SUHI table -->
          <div v-else-if="activeTab === 1" class="tab-tables">
            <div class="table-head">
              <h3>四期夏季地表温度与热岛强度</h3>
              <span class="note">单通道法反演 · 城区 − 郊区</span>
            </div>
            <div class="table-scroll" tabindex="0" aria-label="四期地表热岛统计表">
              <table class="atlas-table">
                <thead>
                  <tr><th>年份</th><th>观测日期</th><th>传感器</th><th>城区 ℃</th><th>郊区 ℃</th><th>SUHI ℃</th><th>热像元占比</th></tr>
                </thead>
                <tbody>
                  <tr v-for="r in data.lst.years" :key="r.year">
                    <th class="mono">{{ r.year }}</th>
                    <td class="mono">{{ parseSceneDate(r.scene_id) }}</td>
                    <td>{{ parseSensor(r.scene_id) }}</td>
                    <td class="num-accent">{{ fmt(r.urban_mean_c) }}</td>
                    <td>{{ fmt(r.rural_mean_c) }}</td>
                    <td class="num-strong">{{ fmt(r.suhi_c) }}</td>
                    <td>{{ pct(r.urban_hot_fraction, 1) }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
            <p class="note table-footnote">
              注：热像元占比指城区内高于高温阈值的像元比例；1992 与 2021 同为盛夏晴空景，2015 年极端高温景拉高了当期 SUHI（{{ fmt(peakLst.suhi_c) }} ℃）。
            </p>
          </div>

          <!-- Tab 2: GeoDetector tables -->
          <div v-else-if="activeTab === 2" class="tab-tables">
            <div class="bars-title detector-bar">
              <h3>分期检验明细 <small class="mono">n = {{ activePeriod.n.toLocaleString('zh-CN') }}</small></h3>
              <div class="switch-set" role="group" aria-label="地理探测器阶段">
                <button v-for="(p, idx) in data.detector.periods" :key="p.from + '-' + p.to"
                  :aria-pressed="selectedPeriod === idx" @click="selectedPeriod = idx">
                  {{ p.from }}–{{ p.to }}
                </button>
              </div>
            </div>
            <div class="detector-split">
              <div class="table-scroll" tabindex="0" aria-label="单因子地理探测器结果">
                <table class="atlas-table compact">
                  <thead>
                    <tr><th>因子</th><th>解释力 q</th><th>置换 p</th></tr>
                  </thead>
                  <tbody>
                    <tr v-for="f in activePeriod.factors" :key="f.key">
                      <th>{{ factorLabelMap[f.key] ?? f.key }}</th>
                      <td class="q-cell">
                        <div class="q-wrap">
                          <span class="q-track"><i :class="{ slope: f.key === 'slope' }" :style="{ width: (f.q / maxFactorQ * 100).toFixed(1) + '%' }"></i></span>
                          <span class="mono">{{ fmt(f.q, 3) }}</span>
                        </div>
                      </td>
                      <td class="mono">{{ fmt(f.p, 3) }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
              <div class="table-scroll" tabindex="0" aria-label="双因子交互前三名">
                <table class="atlas-table compact">
                  <thead>
                    <tr><th>双因子交互（前三）</th><th>交互 q</th><th>类型</th></tr>
                  </thead>
                  <tbody>
                    <tr v-for="(it, idx) in activePeriod.interactions" :key="idx">
                      <th>{{ factorLabelMap[it.first] ?? it.first }} × {{ factorLabelMap[it.second] ?? it.second }}</th>
                      <td class="mono num-strong">{{ fmt(it.q, 3) }}</td>
                      <td><span class="kind-tag" :class="{ nonlinear: it.type.includes('非线性') }">{{ it.type }}</span></td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
            <p class="note table-footnote">{{ data.detector.note }}</p>
          </div>

          <!-- Tab 3: 9 Townships 4-period table -->
          <div v-else class="tab-tables towns-tab">
            <div class="table-head">
              <h3>九个街镇四期建设用地变化</h3>
              <span class="note">单位：km² · 按 30 m 像元统计</span>
            </div>
            <div class="table-scroll" tabindex="0" aria-label="九街镇四期建设用地统计表">
              <table class="atlas-table towns-matrix">
                <thead>
                  <tr>
                    <th>街镇</th>
                    <th>1992</th>
                    <th>2002</th>
                    <th>2015</th>
                    <th>2021</th>
                    <th>29年净增</th>
                    <th>92–02</th>
                    <th>02–15</th>
                    <th>15–21</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="t in sortedTownships" :key="t.unit_id">
                    <th>
                      {{ t.name }}
                      <span v-if="t.growth.some(g => isAnomaly2015(g.delta_km2, g.from, g.to))" class="anomaly-flag" title="2002–2015 骤降，建议人工核查">
                        <AlertTriangle :size="12" />建议人工核查
                      </span>
                    </th>
                    <td>{{ fmt(t.built['1992']) }}</td>
                    <td>{{ fmt(t.built['2002']) }}</td>
                    <td :class="{ 'cell-warn': t.growth.some(g => isAnomaly2015(g.delta_km2, g.from, g.to)) }">{{ fmt(t.built['2015']) }}</td>
                    <td class="num-strong">{{ fmt(t.built['2021']) }}</td>
                    <td class="num-strong">{{ signed(t.net_km2) }}</td>
                    <td v-for="g in t.growth" :key="g.from + '-' + g.to"
                      :class="{ 'num-accent': isAnomaly2015(g.delta_km2, g.from, g.to), 'num-mild-warn': isMildDrop2015(g.delta_km2, g.from, g.to) || g.delta_km2 < 0 }">
                      {{ signed(g.delta_km2) }}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
            <p v-if="flaggedTowns.length" class="note anomaly-note">
              <AlertTriangle :size="13" />
              <span>{{ flaggedTowns.map(t => t.name).join('、') }}在 2002→2015 年间出现大幅回落（可能受伪标签迁移及局部云影/有效像元覆盖差异影响），<b>建议人工核查</b>；其余负值多属小幅波动。</span>
            </p>
          </div>
        </div>

        <!-- Right contextual summary panel -->
        <aside class="balance" aria-live="polite">
          <template v-if="activeTab === 0">
            <span>全域 · {{ data.district.elapsed_years }} 年建设用地净增</span>
            <p class="number">{{ signed(data.district.net_added_km2) }} <small>km²</small></p>
            <div class="equation">
              <span>{{ fmt(firstPoint.built_km2) }} <small>1992</small></span>
              <ArrowRight :size="15" />
              <span>{{ fmt(lastPoint.built_km2) }} <small>2021</small></span>
            </div>
            <div class="stat-rows">
              <div><span>年均复合增长</span><b>{{ fmt(data.district.annual_growth_pct) }}%</b></div>
              <div><span>新增斑块数</span><b>{{ data.district.intervals[0].new_patches.toLocaleString('zh-CN') }} → {{ data.district.intervals[2].new_patches.toLocaleString('zh-CN') }}</b></div>
              <div><span>最大新增斑块</span><b>{{ fmt(data.district.intervals[0].largest_new_patch_km2) }} → {{ fmt(data.district.intervals[2].largest_new_patch_km2) }} km²</b></div>
            </div>
            <p class="note">扩张强度由早期 <b>{{ fmt(data.district.intervals[0].expansion_intensity_pct_per_year) }}%/年</b> 放缓至 <b>{{ fmt(data.district.intervals[data.district.intervals.length - 1].expansion_intensity_pct_per_year) }}%/年</b>，新增用地从大块集聚走向多点零星填充。</p>
          </template>

          <template v-else-if="activeTab === 1">
            <span>{{ firstLst.year }}—{{ lastLst.year }} · 地表热岛温差变化</span>
            <p class="number">{{ signed(suhiDelta) }} <small>℃</small></p>
            <div class="equation">
              <span>{{ fmt(firstLst.suhi_c) }}℃ <small>{{ firstLst.year }}</small></span>
              <ArrowRight :size="15" />
              <span>{{ fmt(lastLst.suhi_c) }}℃ <small>{{ lastLst.year }}</small></span>
            </div>
            <div class="stat-rows">
              <div><span>四期 SUHI 峰值</span><b>{{ fmt(peakLst.suhi_c) }} ℃（{{ peakLst.year }}）</b></div>
              <div><span>城区均值变化</span><b>{{ fmt(firstLst.urban_mean_c) }} → {{ fmt(lastLst.urban_mean_c) }} ℃</b></div>
              <div><span>郊区均值变化</span><b>{{ fmt(firstLst.rural_mean_c) }} → {{ fmt(lastLst.rural_mean_c) }} ℃</b></div>
            </div>
            <p class="note">城区升温幅度持续高于郊区，热岛温差在 {{ peakLst.year }} 年达峰值 {{ fmt(peakLst.suhi_c) }} ℃。</p>
          </template>

          <template v-else-if="activeTab === 2">
            <span>{{ activePeriod.from }}–{{ activePeriod.to }} · 主导因子 q 值</span>
            <p class="number">{{ fmt(activePeriod.factors[0].q, 3) }} <small>q</small></p>
            <div class="equation">
              <span>{{ factorLabelMap[activePeriod.factors[0].key] }}</span>
              <small>· p = {{ fmt(activePeriod.factors[0].p, 3) }}</small>
            </div>
            <div class="stat-rows">
              <div>
                <span>坡度约束衰减</span>
                <b class="accent-text">{{ slopeTrend.map(v => v == null ? '—' : fmt(v, 3)).join(' → ') }}</b>
              </div>
              <div>
                <span>最强交互组合</span>
                <b>{{ factorLabelMap[activePeriod.interactions[0].first] }} × {{ factorLabelMap[activePeriod.interactions[0].second] }}</b>
              </div>
              <div>
                <span>交互 q / 类型</span>
                <b>{{ fmt(activePeriod.interactions[0].q, 3) }} · {{ activePeriod.interactions[0].type }}</b>
              </div>
            </div>
            <p class="note">地形约束持续弱化，邻域建设占比与距建设用地始终位居解释力前列。</p>
          </template>

          <template v-else>
            <span>九街镇 · {{ topThreeTowns[0].name }} 29 年净增最多</span>
            <p class="number">{{ signed(topThreeTowns[0].net_km2) }} <small>km²</small></p>
            <div class="equation">
              <span>前三合计 {{ fmt(topThreeNet) }} km²</span>
              <small>占九街镇 {{ pct(topThreeNet / totalTownNet, 1) }}</small>
            </div>
            <div class="stat-rows">
              <div v-for="t in topThreeTowns" :key="t.unit_id">
                <span>{{ t.name }}</span>
                <b>{{ signed(t.net_km2) }} km²</b>
              </div>
            </div>
            <p v-if="flaggedTowns.length" class="note">
              {{ flaggedTowns.map(t => `${t.name}（${signed(t.growth.find(g => g.from === 2002 && g.to === 2015)?.delta_km2 ?? 0)} km²）`).join('、') }}在 2002→2015 年间出现显著负波动，表中已标注建议人工核查。
            </p>
            <p v-else class="note">九街镇均未出现 2002→2015 显著负增长异常。</p>
          </template>

          <button class="flat-link export-btn" @click="downloadCsv">
            <Download :size="16" />导出当前 CSV
          </button>

          <details open>
            <summary>方法与口径说明</summary>
            <ul>
              <li v-for="(line, idx) in data.notes.quality" :key="idx" class="note">{{ line }}</li>
              <li class="note">{{ data.lst.note }}</li>
              <li class="note">地理探测器仅反映空间统计关联，不代表因果机制。</li>
              <li v-if="data.source_note" class="note">{{ data.source_note }}</li>
              <li class="note">{{ data.notes.footnote }}</li>
            </ul>
          </details>
        </aside>
      </div>

      <StoryLink to="sources" question="查看五组科研组图，下载完整统计表与数据来源？" />
    </div>
  </section>
</template>

<style scoped>
.multiyear-section {
  background: var(--fog);
  border-top: 1px solid var(--hairline);
  padding-bottom: clamp(24px, 2.6vw, 40px);
}
.multiyear-section h2 em {
  font: 550 1.08em var(--sans);
  color: var(--pine);
  font-style: normal;
  line-height: 1.3;
}
.multiyear-grid { align-items: start; }
.board { grid-column: 1 / 8; }
.board .compare-controls {
  margin-bottom: 20px;
  padding: 0 0 11px;
  border-bottom: 1px solid var(--hairline);
  align-items: end;
  gap: 12px 16px;
}
.board .line-tabs {
  border: 0;
  margin-bottom: -11px;
  gap: clamp(14px, 1.8vw, 24px);
  flex-wrap: wrap;
}
.board .line-tabs button {
  padding-bottom: 17px;
  font-size: 15px;
  white-space: nowrap;
}
.chart-save { font-size: 13px; padding-bottom: 4px; }
.chart-stage { margin-bottom: 22px; }
.tab-tables { margin-top: 8px; }
.table-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 6px 14px;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--forest);
}
.table-head h3, .detector-bar h3 {
  font-size: 16px;
  font-weight: 620;
  letter-spacing: -0.01em;
}
.detector-bar {
  margin-bottom: 14px;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--forest);
  gap: 10px 14px;
}
.detector-bar h3 small {
  font-size: 12px;
  font-weight: 450;
  color: var(--faded);
  margin-left: 8px;
}
.second-head { margin-top: 26px; }
.mono { font-family: var(--mono); }
.sub {
  font: 11px var(--mono);
  color: var(--faded);
  margin-left: 4px;
  font-weight: 400;
}
.num-strong { font-weight: 640; color: var(--forest); }
.num-accent { font-weight: 640; color: var(--accent); }
.num-mild-warn { color: #8c5a38; }
.cell-warn { color: var(--accent); font-weight: 620; }
.table-footnote { margin-top: 12px !important; }
.detector-split {
  display: grid;
  grid-template-columns: 1fr 1.08fr;
  gap: 20px 24px;
  align-items: start;
}
.atlas-table.compact :is(th, td) {
  padding: 11px 8px;
  font-size: 13px;
}
.atlas-table.compact :is(th, td):first-child { padding-left: 0; }
.q-wrap {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
}
.q-track {
  width: 58px;
  height: 6px;
  background: #e1e8df;
  display: inline-block;
  flex: none;
  overflow: hidden;
}
.q-track i {
  display: block;
  height: 100%;
  background: var(--pine);
}
.q-track i.slope { background: var(--accent); }
.kind-tag {
  font-size: 11px;
  color: var(--pine);
  border-bottom: 1px solid #9ab8a6;
  padding-bottom: 1px;
}
.kind-tag.nonlinear {
  color: var(--accent);
  border-color: #d99f89;
}
.towns-matrix :is(th, td) {
  padding: 12px 7px;
  font-size: 13px;
}
.towns-matrix :is(th, td):first-child { padding-left: 0; }
.anomaly-flag {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  margin-left: 6px;
  font: 500 10px/1 var(--sans);
  color: var(--accent);
  vertical-align: middle;
}
.anomaly-note {
  display: flex;
  align-items: flex-start;
  gap: 7px;
  margin-top: 14px !important;
  color: #8f3c1e !important;
}
.anomaly-note svg { margin-top: 4px; flex: none; }

/* Right balance aside */
.balance {
  border-top: 2px solid var(--forest);
  padding-top: 22px;
  grid-column: 9 / -1;
}
.balance > span { color: var(--faded); font-size: 14px; }
.balance .number { margin: 6px 0 14px; color: var(--pine); }
.equation {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  font: 15px var(--mono);
  color: var(--forest);
}
.equation small { font: 11px var(--sans); color: var(--faded); }
.stat-rows {
  border-top: 1px solid var(--hairline);
  margin-block: 20px 14px;
  padding-top: 10px;
  display: grid;
  gap: 0;
}
.stat-rows > div {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 10px;
  padding: 9px 0;
  border-bottom: 1px solid #e1e8df;
  font-size: 13px;
}
.stat-rows span { color: var(--faded); }
.stat-rows b { color: var(--forest); font-weight: 600; text-align: right; }
.stat-rows b.accent-text { color: var(--accent); font-family: var(--mono); font-size: 12px; }
.export-btn { margin-top: 14px; font-size: 13px; }
.balance details {
  margin-top: 16px;
  padding-top: 14px;
  border-top: 1px solid var(--hairline);
}
.balance summary {
  font-size: 14px;
  font-weight: 580;
  cursor: pointer;
  padding-block: 6px;
}
.balance ul {
  margin: 8px 0 0;
  padding-left: 16px;
  display: grid;
  gap: 7px;
}
.balance ul li { line-height: 1.65; font-size: 12.5px; }

@media (max-width: 1170px) {
  .balance { grid-column: 8 / -1; margin-left: 18px; }
  .detector-split { grid-template-columns: 1fr; }
}
@media (max-width: 980px) {
  .board, .balance { grid-column: 1 / -1; margin: 0; }
  .multiyear-grid { row-gap: 36px; }
  .detector-split { grid-template-columns: 1fr 1fr; }
}
@media (max-width: 720px) {
  .board .compare-controls { gap: 14px; }
  .board .line-tabs {
    order: 2;
    flex-basis: 100%;
    gap: 12px 16px;
    justify-content: flex-start;
  }
  .board .line-tabs button {
    font-size: 13px;
    padding-bottom: 12px;
  }
  .chart-save { font-size: 12px; }
  .detector-split { grid-template-columns: 1fr; }
  .towns-matrix :is(th, td) { padding: 11px 6px; font-size: 12px; }
  .anomaly-flag { display: flex; margin: 3px 0 0; }
  .q-track { width: 42px; }
}
@media (max-width: 390px) {
  .board .line-tabs { gap: 8px 12px; }
  .board .line-tabs button { font-size: 12px; }
}
</style>
