import { axisLabel, axisLine, classColor, colors, diverging, fmt, predictedClasses, shortLabel, tooltip, truthClasses, valueAxis } from './chartOptions'
import type { MethodAccuracy, MethodResult } from './types/api'

export const accuracyMetrics = [
  { key: 'oa', label: '总体精度 OA', ratio: true, symbol: 'emptyCircle', style: 'solid' },
  { key: 'kappa', label: 'Kappa 系数', ratio: false, symbol: 'emptyRect', style: 'dashed' },
  { key: 'built_up_f1', label: '建设用地 F1', ratio: false, symbol: 'emptyTriangle', style: 'dotted' },
] as const

export function accuracyYears(method: MethodResult, selectedYear: number) {
  const observations = [...method.accuracy].sort((a, b) => a.year - b.year)
  const labels = observations.map(({ year }) => String(year))
  return {
    color: colors,
    grid: { left: 57, right: 24, top: 29, bottom: 77 },
    legend: { bottom: 5, itemWidth: 21, textStyle: { color: '#33495b', fontSize: 11 } },
    tooltip: { ...tooltip, trigger: 'axis', valueFormatter: (value: number) => fmt(value, 3) },
    xAxis: { type: 'category', data: labels, axisLine,
      axisLabel: { ...axisLabel, fontWeight: 600 }, axisTick: { alignWithLabel: true } },
    yAxis: { ...valueAxis, min: (values: { min: number }) => Math.max(-1, Math.floor((values.min - 0.025) * 20) / 20), max: 1,
      name: '系数', nameGap: 13, axisLabel: { ...axisLabel, formatter: (value: number) => fmt(value, 2) } },
    series: accuracyMetrics.map((metric) => ({
      id: metric.key, name: metric.label, type: 'line', symbol: metric.symbol, lineStyle: { width: 2.5, type: metric.style },
      data: observations.map((row) => ({ value: row[metric.key], symbolSize: row.year === selectedYear ? 12 : 8 })),
      emphasis: { focus: 'series' },
    })),
  }
}

export function errorFlow(method: MethodResult, score: MethodAccuracy, focus: number | null) {
  const predictions = predictedClasses(method, score)
  const actualClasses = truthClasses(method, score)
  const links = (score.confusion ?? []).flatMap((row, y) => row.flatMap((count, x) => {
    const actual = actualClasses[y]
    const predicted = predictions[x]
    if (!actual || !predicted || count <= 0 || actual.code === predicted.code) return []
    return [{
      source: `真值 · ${shortLabel(actual.name)}`, target: `预测 · ${shortLabel(predicted.name)}`,
      value: count, sourceCode: actual.code, targetColor: typeof predicted.code === 'number' ? classColor(predicted.code) : '#727b8d',
      lineStyle: { opacity: focus == null || focus === actual.code ? 0.54 : 0.13 },
    }]
  }))
  const nodes = new Map<string, { name: string; depth: number; itemStyle: { color: string } }>()
  for (const link of links) {
    nodes.set(link.source, { name: link.source, depth: 0, itemStyle: { color: classColor(link.sourceCode) } })
    nodes.set(link.target, { name: link.target, depth: 1, itemStyle: { color: link.targetColor } })
  }
  return {
    total: links.reduce((sum, link) => sum + link.value, 0),
    option: {
      tooltip: { ...tooltip, valueFormatter: (value: number) => `${value} 像元` },
      series: [{
        id: 'error-flow', type: 'sankey', left: 18, right: 18, top: 13, bottom: 14, nodeWidth: 10, nodeGap: 25,
        nodeAlign: 'justify', draggable: false, data: [...nodes.values()], links,
        label: { color: '#24384a', fontSize: 11, textBorderWidth: 3, textBorderColor: '#fff' },
        lineStyle: { color: 'gradient', curveness: 0.52 },
        levels: [{ depth: 0, label: { position: 'right' } }, { depth: 1, label: { position: 'left' } }],
        emphasis: { focus: 'adjacency' },
      }],
    },
  }
}

export function accuracyDrift(method: MethodResult) {
  const [firstYear, lastYear] = method.years
  const first = method.accuracy.find((item) => item.year === firstYear)
  const last = method.accuracy.find((item) => item.year === lastYear)
  if (!first?.confusion || !last?.confusion || firstYear === lastYear) return null
  const oldColumns = predictedClasses(method, first)
  const newColumns = predictedClasses(method, last)
  const columns = [...new Map([...oldColumns, ...newColumns].map((entry) => [entry.code, entry])).values()]
  const beforeTruth = truthClasses(method, first)
  const afterTruth = truthClasses(method, last)
  const rowNames = afterTruth.map((item) => shortLabel(item.name))
  const cells = last.confusion.flatMap((row, y) => {
    const before = first.confusion?.[beforeTruth.findIndex((entry) => entry.code === afterTruth[y]?.code)]
    const countBefore = before?.reduce((sum, value) => sum + value, 0)
    const countAfter = row.reduce((sum, value) => sum + value, 0)
    if (!before || !countBefore || !countAfter) return []
    return columns.flatMap((entry, x) => {
      const columnBefore = oldColumns.findIndex((column) => column.code === entry.code)
      const columnAfter = newColumns.findIndex((column) => column.code === entry.code)
      // Older reports can omit the unclassified column if there were no such predictions.
      if ((columnBefore < 0 || columnAfter < 0) && entry.code !== 'unclassified') return []
      const oldRate = (before[columnBefore] ?? 0) / countBefore * 100
      const newRate = (row[columnAfter] ?? 0) / countAfter * 100
      return [{ value: [x, y, newRate - oldRate], oldRate, newRate,
        from: rowNames[y], to: shortLabel(entry.name) }]
    })
  })
  if (!cells.length) return null
  const limit = Math.max(1, Math.ceil(Math.max(...cells.map((cell) => Math.abs(cell.value[2]!))) / 5) * 5)
  return {
    grid: { left: 73, right: 20, top: 34, bottom: 56 },
    tooltip: { ...tooltip, formatter: ({ data }: { data: typeof cells[number] }) =>
      `${data.from} → ${data.to}\n${firstYear} 年 ${fmt(data.oldRate, 2)}%\n${lastYear} 年 ${fmt(data.newRate, 2)}%\n差值 ${fmt(data.value[2], 2)} 个百分点` },
    xAxis: { type: 'category', position: 'top', data: columns.map((item) => shortLabel(item.name)),
      axisLabel: { ...axisLabel, interval: 0, fontSize: 10, fontWeight: 650 }, axisLine: { show: false }, axisTick: { show: false } },
    yAxis: { type: 'category', inverse: true, data: rowNames, axisLabel: { ...axisLabel, fontSize: 10 }, axisLine: { show: false }, axisTick: { show: false } },
    visualMap: { min: -limit, max: limit, dimension: 2, orient: 'horizontal', left: 'center', bottom: 4, itemHeight: 134, itemWidth: 10,
      text: [`+${limit} pp`, `−${limit} pp`], inRange: { color: diverging } },
    series: [{ id: 'drift', type: 'heatmap', data: cells.map((cell) => ({
      ...cell, label: { color: Math.abs(cell.value[2]!) >= limit * 0.64 ? '#fff' : '#18314b' },
    })), itemStyle: { borderColor: '#fff', borderWidth: 1.2 },
    label: { show: true, fontSize: 11, formatter: ({ value }: { value: number[] }) => {
      const change = Number(value[2]!.toFixed(1))
      return `${change > 0 ? '+' : ''}${change.toFixed(1)}`
    } } }],
  }
}
