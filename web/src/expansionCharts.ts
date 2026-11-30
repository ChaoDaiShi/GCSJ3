import { axisLabel, axisLine, colors, diverging, expansionMetrics, fmt, tooltip, valueAxis } from './chartOptions'
import type { AssociationFactor, AssociationResult, ExpansionMetric, ExpansionRow } from './types/api'

export const associationFactors: Record<AssociationFactor, { name: string; unit: string; scale: number }> = {
  total_area_km2: { name: '辖区面积', unit: 'km²', scale: 1 },
  built_1992_km2: { name: '期初建设用地', unit: 'km²', scale: 1 },
  valid_ratio: { name: '有效观测覆盖率', unit: '%', scale: 100 },
}

const townAxis = (names: string[]) => ({ type: 'category', inverse: true, data: names, axisLabel, axisLine, axisTick: { show: false } })
const areaAxis = { ...valueAxis, name: '建设用地面积（km²）', nameLocation: 'middle', nameGap: 29, splitLine: { show: false } }

export function districtLandUse(row: ExpansionRow | undefined, years: [number, number]) {
  if (row?.persistent_km2 == null || row.added_km2 == null || row.lost_km2 == null) return null
  const series = [
    { name: '持续建设', data: [row.persistent_km2, row.persistent_km2], color: colors[0] },
    { name: '此后减少', data: [row.lost_km2, null], color: colors[1] },
    { name: '期间新增', data: [null, row.added_km2], color: colors[2] },
  ]
  return {
    grid: { left: 55, right: 22, top: 29, bottom: 69 },
    legend: { bottom: 5 },
    tooltip: { ...tooltip, trigger: 'axis', valueFormatter: (value: number | null) => value == null ? '—' : `${fmt(value)} km²` },
    xAxis: { type: 'category', data: years.map(String), axisLine, axisLabel: { ...axisLabel, fontWeight: 600 } },
    yAxis: { ...valueAxis, name: '面积（km²）' },
    series: series.map(({ name, data, color }) => ({ name, type: 'bar', stack: 'built', barMaxWidth: 70, itemStyle: { color },
      label: { show: true, color: '#fff', fontSize: 12, formatter: ({ value }: { value: number | null }) => value == null ? '' : fmt(value) }, data })),
  }
}

export function constructionChange(rows: ExpansionRow[], years: [number, number], focus: string | null) {
  const paired = rows.filter((row) => row.built_1992_km2 != null && row.built_2021_km2 != null)
  if (!paired.length) return null
  const periodNames = years.map((year) => `${year} 年`)
  return {
    color: colors,
    grid: { left: 79, right: 23, top: 16, bottom: 74 },
    legend: { bottom: 4, data: periodNames },
    tooltip: { ...tooltip, formatter: ({ data }: { data: { name: string; value: number[]; period: string } }) =>
      `${data.name} · ${data.period}\n建设用地 ${fmt(data.value[0])} km²` },
    xAxis: areaAxis,
    yAxis: townAxis(paired.map((row) => row.name)),
    series: [{
      id: 'span', type: 'custom', silent: true, encode: { x: [1, 2], y: 0 },
      data: paired.map((row, index) => [index, row.built_1992_km2, row.built_2021_km2]),
      renderItem: (_params: unknown, api: { value: (dimension: number) => number; coord: (point: number[]) => number[] }) => {
        const start = api.coord([api.value(1), api.value(0)])
        const end = api.coord([api.value(2), api.value(0)])
        return { type: 'line', shape: { x1: start[0], y1: start[1], x2: end[0], y2: end[1] },
          style: { stroke: '#a4b7c8', lineWidth: 2.5 } }
      },
    }, ...(['built_1992_km2', 'built_2021_km2'] as const).map((key, index) => ({
      id: key, type: 'scatter', name: periodNames[index], symbol: index ? 'diamond' : 'emptyCircle',
      itemStyle: { color: colors[index] }, z: 3,
      data: paired.map((row, y) => ({ name: row.name, period: periodNames[index], value: [row[key], y],
        symbolSize: row.name === focus ? 16 : 10, itemStyle: { opacity: focus && row.name !== focus ? 0.40 : 1 } })),
    }))],
  }
}

export function expansionGains(rows: ExpansionRow[], focus: string | null) {
  const names = rows.map((row) => row.name)
  return {
    grid: { left: 79, right: 21, top: 16, bottom: 74 },
    legend: { bottom: 4 },
    tooltip: { ...tooltip, trigger: 'axis', axisPointer: { type: 'shadow' },
      valueFormatter: (value: number) => `${fmt(Math.abs(value))} km²` },
    xAxis: { ...areaAxis, name: '减少  ←  变化面积（km²）  →  新增', axisLabel: { ...axisLabel, formatter: (value: number) => String(Math.abs(value)) } },
    yAxis: { ...townAxis(names), axisLabel: { ...axisLabel }, axisLine: { ...axisLine, onZero: false } },
    series: [
      { id: 'added', name: '新增', key: 'added_km2', sign: 1, color: colors[0] },
      { id: 'lost', name: '减少', key: 'lost_km2', sign: -1, color: colors[1] },
    ].map(({ id, name, key, sign, color }) => ({
      id, name, type: 'bar', stack: 'changes', barMaxWidth: 20, itemStyle: { color, borderRadius: 2 },
      data: rows.map((row) => {
        const value = row[key as 'added_km2' | 'lost_km2']
        return { name: row.name, value: value == null ? null : sign * value,
          itemStyle: { opacity: focus && row.name !== focus ? 0.42 : 1 } }
      }),
    })),
  }
}

export function expansionPareto(rows: ExpansionRow[], focus: string | null) {
  const ranked = rows.filter((row) => (row.added_km2 ?? 0) > 0).sort((a, b) => b.added_km2! - a.added_km2!)
  const total = ranked.reduce((sum, row) => sum + row.added_km2!, 0)
  if (!total) return null
  let cumulative = 0
  return {
    color: [colors[0], colors[1]],
    grid: { left: 52, right: 54, top: 35, bottom: 86 },
    legend: { bottom: 3 },
    tooltip: { ...tooltip, trigger: 'axis' },
    xAxis: { type: 'category', data: ranked.map((row) => row.name), axisLine, axisLabel: { ...axisLabel, interval: 0, rotate: 32, fontSize: 10 } },
    yAxis: [
      { ...valueAxis, name: '新增 km²', min: 0 },
      { ...valueAxis, name: '累计占比', max: 100, axisLabel: { ...axisLabel, formatter: '{value}%' }, splitLine: { show: false } },
    ],
    series: [
      { id: 'added-area', type: 'bar', name: '新增建设', barMaxWidth: 30, itemStyle: { borderRadius: [3, 3, 0, 0] },
        tooltip: { valueFormatter: (value: number) => `${fmt(value)} km²` },
        data: ranked.map((row) => ({ name: row.name, value: row.added_km2,
          itemStyle: { opacity: focus && row.name !== focus ? 0.43 : 0.86 } })) },
      { id: 'cumulative', type: 'line', yAxisIndex: 1, name: '累计占比', symbol: 'emptyDiamond', symbolSize: 8, lineStyle: { width: 2.3 },
        tooltip: { valueFormatter: (value: number) => `${fmt(value, 1)}%` },
        data: ranked.map((row) => (cumulative += row.added_km2!) / total * 100) },
    ],
  }
}

export function associationMatrix(result: AssociationResult) {
  const metrics = ['Pearson r', 'Spearman ρ']
  const names = result.analyses.map(({ factor }) => associationFactors[factor].name)
  const cells = result.analyses.flatMap((row, index) => [row.pearson, row.spearman].flatMap((value, column) =>
    value == null ? [] : [{ value: [column, index, value], label: { color: Math.abs(value) > 0.67 ? '#fff' : '#1a344e' } }],
  ))
  if (!cells.length) return null
  return {
    grid: { left: 110, right: 28, top: 35, bottom: 60 },
    tooltip: { ...tooltip, formatter: ({ value }: { value: number[] }) => `${names[value[1]!]}\n${metrics[value[0]!]} = ${fmt(value[2], 3)}\n样本 n = ${result.n}` },
    xAxis: { type: 'category', position: 'top', data: metrics, axisLabel: { ...axisLabel, fontWeight: 650 }, axisLine: { show: false }, axisTick: { show: false } },
    yAxis: { ...townAxis(names), axisLine: { show: false } },
    visualMap: { min: -1, max: 1, dimension: 2, orient: 'horizontal', left: 'center', bottom: 7, itemWidth: 10, itemHeight: 134, text: ['+1', '−1'],
      inRange: { color: diverging } },
    series: [{ id: 'coefficients', type: 'heatmap', data: cells, itemStyle: { borderColor: '#fff', borderWidth: 1.2 },
      label: { show: true, fontSize: 13, formatter: ({ value }: { value: number[] }) => fmt(value[2], 2) } }],
  }
}

export function associationScatter(analysis: AssociationResult['analyses'][number], metric: ExpansionMetric, focus: string | null) {
  const field = associationFactors[analysis.factor]
  const response = expansionMetrics[metric]
  const groups = [
    { type: 'street', name: '街道', symbol: 'rect', color: colors[0] },
    { type: 'town', name: '镇', symbol: 'triangle', color: colors[1] },
  ]
  return {
    grid: { left: 54, right: 21, top: 36, bottom: 77 },
    legend: { bottom: 5, data: [...groups.filter((group) => analysis.points.some((point) => point[3] === group.type)).map((group) => group.name), ...(analysis.line ? ['线性拟合'] : [])] },
    tooltip: { ...tooltip, formatter: ({ value }: { value: [number, number, string] }) =>
      `${value[2]}\n${field.name} ${fmt(value[0])} ${field.unit}\n${response.label} ${fmt(value[1], 3)} ${response.unit}` },
    xAxis: { ...valueAxis, scale: true, splitLine: { show: false },
      name: `${field.name}（${field.unit}）`, nameLocation: 'middle', nameGap: 26 },
    yAxis: { ...valueAxis, name: response.unit, nameGap: 11 },
    series: [
      ...groups.map((group) => ({ id: group.type, type: 'scatter', name: group.name, symbol: group.symbol,
        itemStyle: { color: group.color, borderColor: '#fff', borderWidth: 1 }, z: 3,
        emphasis: { scale: 1.3, label: { show: true, formatter: '{b}', position: 'top' } },
        data: analysis.points.filter((point) => point[3] === group.type).map(([x, y, name]) => ({
          name, value: [x * field.scale, y, name], symbolSize: name === focus ? 15 : 10,
          itemStyle: { opacity: focus && name !== focus ? 0.35 : 0.9 },
        })) })),
      ...(analysis.line ? [{ id: 'fit', type: 'line', name: '线性拟合', symbol: 'none', silent: true, tooltip: { show: false },
        itemStyle: { color: colors[2] }, lineStyle: { type: 'dashed', width: 1.8, color: colors[2] },
        data: analysis.line.map(([x, y]) => [x * field.scale, y]) }] : []),
    ],
  }
}
