import type { DriverQuery, ExpansionMetric, ExpansionRow, MethodAccuracy, MethodResult } from './types/api'

export const colors = ['#245fa8', '#b95428', '#087f75', '#80639b', '#90813d', '#577892']
export const diverging = ['#204e89', '#8ebad0', '#f4f5f4', '#e3ab78', '#a54027']
export const classColor = (code: number) => ['#b55a30', '#b88a2d', '#168278', '#286da3'][code - 1] ?? '#727b8d'
export const axisLabel = { color: '#4c5c6b', fontSize: 11, margin: 8 }
export const axisLine = { show: true, lineStyle: { color: '#8b99a6' } }
export const valueAxis = { type: 'value', axisLine, axisTick: { show: true, length: 4 }, axisLabel, splitNumber: 4,
  nameTextStyle: { color: '#304456', fontSize: 11 }, splitLine: { lineStyle: { color: '#e0e6eb' } } }
export const tooltip = { renderMode: 'richText', confine: true, backgroundColor: '#fff', borderColor: '#d6dee6', textStyle: { color: '#203345', fontSize: 12 } }
export const expansionMetrics: Record<ExpansionMetric, { label: string; unit: string }> = {
  net_km2: { label: '净增面积', unit: 'km²' },
  added_km2: { label: '新增建设', unit: 'km²' },
  lost_km2: { label: '减少建设', unit: 'km²' },
  annual_intensity_pct: { label: '年均扩张强度', unit: '%/年' },
}

export function fmt(value: number | null | undefined, digits = 2) {
  return typeof value === 'number' ? value.toFixed(digits) : '—'
}

export function percent(value: number | null | undefined) {
  return value == null ? '—' : `${fmt(value * 100)}%`
}

export function shortLabel(label: string) {
  return label === '城镇及建设用地' ? '建设用地' : label
}

export function predictedClasses(method: MethodResult, score: MethodAccuracy) {
  return (score.confusion_columns ?? method.classes.map((item) => item.code)).map((code) => (
    { code, name: code === 'unclassified' ? '未分类' : method.classes.find((item) => item.code === code)?.name ?? String(code) }
  ))
}

export function truthClasses(method: MethodResult, score: MethodAccuracy) {
  return score.truth_codes?.flatMap((code) => method.classes.find((item) => item.code === code) ?? []) ?? method.classes
}

export function classMetrics(method: MethodResult, score: MethodAccuracy) {
  const columns = predictedClasses(method, score)
  return truthClasses(method, score).map((item, index) => {
    const reviewed = score.class_metrics?.find(({ code }) => code === item.code)
    if (reviewed) return { ...item, ...reviewed }
    const column = columns.findIndex((entry) => entry.code === item.code)
    const matrix = score.confusion ?? []
    const support = matrix[index]?.reduce((sum, value) => sum + value, 0) ?? 0
    const hits = matrix[index]?.[column] ?? 0
    const predicted = matrix.reduce((sum, row) => sum + (row[column] ?? 0), 0)
    return {
      ...item, support, precision: predicted ? hits / predicted : null,
      recall: support ? hits / support : null, f1: support + predicted ? 2 * hits / (support + predicted) : null,
    }
  })
}

export function confusionOption(method: MethodResult, score: MethodAccuracy, normalized: boolean, maxCount: number) {
  const columns = predictedClasses(method, score)
  const rows = truthClasses(method, score).map((item) => item.name)
  const max = normalized ? 100 : Math.max(maxCount, 1)
  const cells = (score.confusion ?? []).flatMap((row, y) => {
    const support = row.reduce((sum, count) => sum + count, 0)
    return row.map((count, x) => {
      const rate = support ? count / support * 100 : null
      const value = normalized ? rate : count
      return {
        value: [x, y, value], count, rate,
        label: { color: (value ?? 0) > max * 0.68 ? '#fff' : '#182e43' },
      }
    })
  })
  return {
    grid: { left: 71, right: 18, top: 38, bottom: 52 },
    tooltip: {
      ...tooltip,
      formatter: ({ data }: { data: typeof cells[number] }) => {
        const [x, y] = data.value
        return `真值 ${rows[y!] ?? ''}\n预测 ${columns[x!]?.name ?? ''}\n${data.count} 像元 · ${data.rate === null ? '无真值样本' : `${fmt(data.rate, 1)}%`}`
      },
    },
    xAxis: { type: 'category', position: 'top', data: columns.map((item) => shortLabel(item.name)),
      axisLabel: { ...axisLabel, interval: 0, fontWeight: 650, fontSize: 10 }, axisLine: { show: false }, axisTick: { show: false } },
    yAxis: { type: 'category', inverse: true, data: rows.map(shortLabel), axisLabel: { ...axisLabel, fontSize: 10 },
      axisLine: { show: false }, axisTick: { show: false } },
    visualMap: { min: 0, max, dimension: 2, orient: 'horizontal', left: 'center', bottom: 7, itemHeight: 135, itemWidth: 10,
      text: [normalized ? '100%' : String(max), '0'], textStyle: { fontSize: 11 }, inRange: { color: ['#f1f5f8', '#b7d9e9', '#5e9bc0', '#275789', '#173b68'] } },
    series: [{ id: 'confusion', type: 'heatmap', data: cells, itemStyle: { borderColor: '#fff', borderWidth: 1.25 },
      emphasis: { itemStyle: { borderColor: '#b95428', borderWidth: 2 } },
      label: { show: true, fontSize: 12, formatter: ({ data }: { data: typeof cells[number] }) => normalized
        ? (data.rate === null ? '—' : `${fmt(data.rate, data.rate > 0 && data.rate < 1 ? 1 : 0)}%`) : String(data.count) } }],
  }
}

export function radarOption(metrics: ReturnType<typeof classMetrics>) {
  const series = [
    { key: 'precision', name: '用户精度 UA', symbol: 'circle', style: 'solid', color: colors[0] },
    { key: 'recall', name: '生产者精度 PA', symbol: 'diamond', style: 'dashed', color: colors[1] },
    { key: 'f1', name: 'F1', symbol: 'triangle', style: 'solid', color: colors[2] },
  ] as const
  const legend = { bottom: 5, itemWidth: 14, itemHeight: 8, itemGap: 14,
    data: series.map(({ name, symbol, color }) => ({ name, icon: symbol, itemStyle: { color } })),
    textStyle: { color: '#33495b', fontSize: 12 } }
  if (metrics.length < 3) return {
    grid: { left: 82, right: 26, top: 20, bottom: 67 }, legend, color: colors,
    tooltip: { ...tooltip, trigger: 'axis', valueFormatter: (value: number) => `${fmt(value, 1)}%` },
    xAxis: { ...valueAxis, max: 100, axisLabel: { ...axisLabel, formatter: '{value}%' } },
    yAxis: { type: 'category', axisLabel, data: metrics.map((item) => shortLabel(item.name)) },
    series: series.map(({ name, key }) => ({ name, type: 'bar', barMaxWidth: 14,
      data: metrics.map((item) => item[key] == null ? null : item[key] * 100) })),
  }
  return {
    legend,
    tooltip: {
      ...tooltip,
      formatter: ({ name, value }: { name: string; value: (number | null)[] }) =>
        [name, ...metrics.map((item, index) => `${shortLabel(item.name)}  ${value[index] == null ? '—' : `${fmt(value[index], 1)}%`}`)].join('\n'),
    },
    radar: {
      shape: 'circle', startAngle: 90,
      indicator: metrics.map((item) => ({ name: shortLabel(item.name), max: 100 })),
      center: ['50%', '46%'], radius: 86, splitNumber: 4, axisNameGap: 12,
      axisName: { color: '#233c53', fontWeight: 650, fontSize: 13 },
      splitArea: { areaStyle: { color: ['#fff', '#f5f8fc', '#fff', '#f0f5fa'] } },
      splitLine: { lineStyle: { color: '#c4d4e3', width: 1, type: 'dashed' } },
      axisLine: { lineStyle: { color: '#a5bad0' } },
    },
    series: [{ id: 'class-metrics', type: 'radar', symbolSize: 8,
      data: [...series].reverse().map(({ key, name, symbol, style, color }) => ({
        name, symbol, lineStyle: { color, type: style, width: key === 'f1' ? 1.8 : 2.3 },
        itemStyle: { color: '#fff', borderColor: color, borderWidth: 2 },
        areaStyle: { color, opacity: key === 'f1' ? 0.14 : 0 },
        value: metrics.map((item) => item[key] == null ? null : item[key] * 100),
      })),
    }],
  }
}

export function shareOption(items: { name: string; value: number; color: string }[]) {
  const total = items.reduce((sum, item) => sum + item.value, 0)
  return {
    title: { text: total.toLocaleString('zh-CN'), subtext: '总像元', left: 'center', top: '38%',
      itemGap: 4, textStyle: { color: '#153856', fontSize: 24, fontWeight: 650 }, subtextStyle: { color: '#50647a', fontSize: 11 } },
    tooltip: { ...tooltip, formatter: '{b}\n{c} · {d}%' },
    legend: { bottom: 0, itemWidth: 9, itemHeight: 9, textStyle: { fontSize: 11 } },
    series: [{ id: 'share', type: 'pie', radius: ['48%', '72%'], center: ['50%', '45%'], avoidLabelOverlap: true,
      itemStyle: { borderWidth: 3, borderColor: '#fff', borderRadius: 5 }, label: { show: false },
      emphasis: { scaleSize: 7 },
      data: items.map((item) => ({ name: shortLabel(item.name), value: item.value, itemStyle: { color: item.color, opacity: 0.78 } })) }],
  }
}

export type ExpansionSeries = { id: string; name: string; rows: ExpansionRow[] }

export function expansionBars(groups: ExpansionSeries[], names: string[], metric: ExpansionMetric, focus?: string | null) {
  const { unit } = expansionMetrics[metric]
  return {
    color: colors, grid: { left: 84, right: 20, top: 17, bottom: 53 },
    legend: { bottom: 0, show: groups.length > 1 },
    tooltip: { ...tooltip, trigger: 'axis', axisPointer: { type: 'shadow' }, valueFormatter: (value: number) => `${fmt(value, 3)} ${unit}` },
    xAxis: { ...valueAxis, name: unit, nameLocation: 'middle', nameGap: 27, nameTextStyle: { fontSize: 10 } },
    yAxis: { type: 'category', inverse: true, data: names, axisLabel: { ...axisLabel, interval: 0 }, axisLine, axisTick: { show: false } },
    series: groups.map((group) => ({ id: group.id, name: group.name, type: 'bar', barMaxWidth: 19,
      itemStyle: { borderRadius: 2 }, emphasis: { focus: 'series' },
      data: names.map((name) => ({ name, value: group.rows.find((row) => row.name === name)?.[metric] ?? null,
        itemStyle: { opacity: focus && name !== focus ? 0.46 : 1 } })) })),
  }
}

export function townshipScatter(groups: ExpansionSeries[], metric: ExpansionMetric, focus?: string | null) {
  return {
    color: colors, grid: { left: 58, right: 20, top: 36, bottom: 61 },
    tooltip: { ...tooltip, formatter: ({ value }: { value: [number, number, string] }) => (
      `${value[2]}\n辖区面积 ${fmt(value[0])} km²\n${expansionMetrics[metric].label} ${fmt(value[1], 3)} ${expansionMetrics[metric].unit}`
    ) },
    legend: { bottom: 0, show: groups.length > 1 },
    xAxis: { ...valueAxis, splitLine: { show: false }, name: '辖区面积（km²）', nameLocation: 'middle', nameGap: 28 },
    yAxis: { ...valueAxis, name: expansionMetrics[metric].unit, nameGap: 14 },
    series: groups.map((group, index) => ({ id: group.id, type: 'scatter', name: group.name, symbol: index ? 'diamond' : 'circle',
      emphasis: { scale: 1.45, label: { show: true, formatter: '{b}', position: 'top' } },
      data: group.rows.flatMap((row) => row[metric] == null ? [] : [{ name: row.name, value: [row.total_area_km2, row[metric], row.name],
        symbolSize: row.name === focus ? 15 : 10, itemStyle: { borderColor: '#fff', borderWidth: 1, opacity: focus && row.name !== focus ? 0.4 : 0.92 } }]) })),
  }
}

const driverLabels: Record<string, string> = {
  elevation: '高程', slope: '坡度', twi: '地形湿度指数',
  river_distance: '距河流', road_distance: '距道路', metro_distance: '距地铁站',
  protected_land: '保护区占比', planning_zone: '规划区占比',
}
export const factorLabel = (factor: string) => driverLabels[factor] ?? factor

export function driverBars(rows: { name: string; q: number; p_value: number | null }[], maximum = 1) {
  return {
    color: colors, grid: { left: 94, right: 45, top: 10, bottom: 42 },
    tooltip: { ...tooltip, formatter: ({ data }: { data: { name: string; value: number; p: number | null } }) =>
      `${data.name}\nq = ${fmt(data.value, 3)}\n置换 p ${data.p === null ? '未计算' : `= ${fmt(data.p, 3)}`}` },
    xAxis: { ...valueAxis, max: maximum, name: 'q', nameLocation: 'middle', nameGap: 23 },
    yAxis: { type: 'category', inverse: true, data: rows.map((row) => factorLabel(row.name)), axisLabel: { fontSize: 11 }, axisTick: { show: false } },
    series: [{ id: 'factor-ranks', type: 'bar', barMaxWidth: 19, itemStyle: { borderRadius: 2 },
      label: { show: true, position: 'right', formatter: ({ value }: { value: number }) => fmt(value, 3) },
      data: rows.map((row, index) => ({ name: factorLabel(row.name), value: row.q, p: row.p_value, itemStyle: { color: colors[index % colors.length] } })) }],
  }
}

export function driverScatter(result: DriverQuery, addedShare = false) {
  const name = factorLabel(result.scatter_factor)
  const response = addedShare ? '新增建设占比' : '年均扩张强度'
  return {
    color: colors, grid: { left: 60, right: 20, top: 33, bottom: 64 },
    tooltip: { ...tooltip, formatter: ({ data }: { data: DriverQuery['scatter'][number] }) =>
      `网格 ${data[2]}\n${name} ${fmt(data[0], 3)}\n${response} ${fmt(data[1], 3)} %` },
    xAxis: { ...valueAxis, name, nameLocation: 'middle', nameGap: 26, scale: true },
    yAxis: { ...valueAxis, name: addedShare ? '%' : '%/年', nameGap: 10 },
    dataZoom: [{ type: 'inside', xAxisIndex: 0, zoomOnMouseWheel: 'ctrl', moveOnMouseWheel: false }, { type: 'slider', xAxisIndex: 0, height: 10, bottom: 3 }],
    series: [{ id: 'grid-points', type: 'scatter', symbolSize: 6, itemStyle: { opacity: 0.54 }, data: result.scatter }],
  }
}

const interactionLabels: Record<string, string> = {
  nonlinear_weaken: '非线性减弱', univariate_weaken: '单因子减弱', independent: '独立',
  nonlinear_enhance: '非线性增强', bivariate_enhance: '双因子增强', no_enhancement: '无增强',
}
export const interactionLabel = (type: string) => interactionLabels[type] ?? type

export function driverInteractions(result: DriverQuery) {
  const labels = result.selected.map(factorLabel)
  const cells = (result.interactions ?? []).flatMap((row) => {
    const a = result.selected.indexOf(row.first)
    const b = result.selected.indexOf(row.second)
    return [[a, b], [b, a]].map(([x, y]) => ({ value: [x, y, row.q], ...row, label: { color: row.q > 0.62 ? '#fff' : '#213d36' } }))
  })
  return {
    grid: { left: 84, right: 16, top: 14, bottom: 72 },
    tooltip: { ...tooltip, formatter: ({ data }: { data: typeof cells[number] }) =>
      `${factorLabel(data.first)} × ${factorLabel(data.second)}\n联合 q = ${fmt(data.q, 3)}\n${interactionLabel(data.type)} · 单样本分层 ${data.singleton_strata} 个` },
    xAxis: { type: 'category', data: labels, axisTick: { show: false }, axisLabel: { interval: 0, rotate: 27, fontSize: 10 } },
    yAxis: { type: 'category', inverse: true, data: labels, axisTick: { show: false }, axisLabel: { fontSize: 10 } },
    visualMap: { min: 0, max: 1, dimension: 2, orient: 'horizontal', left: 'center', bottom: 0, itemHeight: 80, itemWidth: 7,
      text: ['1', '0'], inRange: { color: ['#f9efe5', '#d89767', '#9c3e27'] } },
    series: [{ id: 'interactions', type: 'heatmap', data: cells, itemStyle: { borderColor: '#fff', borderWidth: 2, borderRadius: 3 },
      label: { show: true, fontSize: 10, formatter: ({ data }: { data: typeof cells[number] }) => fmt(data.q, 2) } }],
  }
}
