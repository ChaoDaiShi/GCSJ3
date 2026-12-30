import type { Palette } from './surface'
import type { ExpansionRow } from '../types/api'
import { resourceUrl } from '../services/api'

export type Point = [number, number]
export type Shape = Point[][][]
export type Place = [number, number, string, string]
export interface Geography {
  crs: string
  version: string
  window: [number, number, number, number]
  points: Place[]
  cell_m: number
  counts: [number, number, number][]
  city: Shape
  city_year: number
  county: Shape
  county_year_field: number
  candidate: Shape
  neighbors: { name: string; geometry: Shape }[]
  archives: Record<string, string>
  file_count: number
}
export interface Survey {
  year: number
  sensor: string
  acquisition_date: string
  product_id: string
  valid_ratio: number
  valid_pixels: number
  total_aoi_pixels: number
  features: string[]
  training_pixels: number
  width: number
  height: number
  bounds: [number,number,number,number]
  crs: string
}
export interface Experiment {
  grids: { year: number; meters: number; groups: number; pixels: number; scores: (number | null)[]; built_f1: number }[]
  new_net: number
  difference: number
  weak: { model: string; counts: [number, number][]; coverage: number }[]
  references: Record<string, string>
}
export type Layer = 'ndvi' | 'visible' | 'infrared'
export type Probe = {
  column: number; row: number
  pair: ({ bands: number[]; ndvi: number | null } | null)[]
}
export interface Windows {
  cohort: { pixels:number; medians:number[]; joint_plotted:number }
  ndvi: { domain: number[]; colors: string[] }
  records: { year: number; item: string; id: string; valid_pixels: number }[]
}
export type Plate = { id: string; label: string; note: string }
export interface MultiYearPoint {
  year: number
  built_km2: number
  centroid_east_km: number
  centroid_north_km: number
  sde_major_km: number
  sde_minor_km: number
}
export interface MultiYearInterval {
  from: number
  to: number
  gap_years: number
  gain_km2: number
  loss_km2: number
  net_km2: number
  expansion_intensity_pct_per_year: number
  new_patches: number
  largest_new_patch_km2: number
}
export interface MultiYearTownship {
  unit_id: string
  name: string
  total_area_km2: number
  built: Record<string, number>
  net_km2: number
  growth: { from: number; to: number; delta_km2: number }[]
}
export interface MultiYearLstYear {
  year: number
  suhi_c: number
  urban_mean_c: number
  rural_mean_c: number
  urban_hot_fraction: number
  scene_id: string
}
export interface MultiYearDetectorFactor {
  key: string
  q: number
  p: number
}
export interface MultiYearDetectorInteraction {
  first: string
  second: string
  q: number
  type: string
}
export interface MultiYearDetectorPeriod {
  from: number
  to: number
  n: number
  factors: MultiYearDetectorFactor[]
  interactions: MultiYearDetectorInteraction[]
}
export interface MultiYearData {
  years: number[]
  grid_m: number
  district: {
    series: MultiYearPoint[]
    intervals: MultiYearInterval[]
    elapsed_years: number
    net_added_km2: number
    annual_growth_pct: number
  }
  townships: MultiYearTownship[]
  lst: {
    years: MultiYearLstYear[]
    note: string
  }
  detector: {
    factors: { key: string; label: string }[]
    periods: MultiYearDetectorPeriod[]
    note: string
  }
  notes: {
    quality: string[]
    footnote: string
  }
  run_id?: string
  source_note?: string
}
export type Atlas = { geo: Geography; scenes: Survey[]; experiments: Experiment; landsat: Windows; plates: Plate[]; palettes: Palette }
export const figureUrl = (batch: string, filename: string) => resourceUrl('runs/' + batch + '/figures/' + filename)
// 发布脚本在写入图集前校验每一列的面积闭合，缺测不按零处理。
export type Town = { [K in keyof ExpansionRow]-?: NonNullable<ExpansionRow[K]> }
export type Area = { district: Town; townships: Town[]; elapsed_years: number }

export const fmt = (v: number | null | undefined, digits = 2) =>
  v == null ? '—' : v.toLocaleString('zh-CN', { minimumFractionDigits: digits, maximumFractionDigits: digits })
export const pct = (v: number | null | undefined, digits = 2) => v == null ? '—' : fmt(v * 100, digits) + '%'
export const signed = (v: number, digits = 2) => (v > 0 ? '+' : '') + fmt(v, digits)

export const chapters = [
  { id: 'intro', name: '研究概览' },
  { id: 'geography', name: '卫星对照' },
  { id: 'change', name: '用地变化' },
  { id: 'towns', name: '街镇对比' },
  { id: 'methods', name: '算法对比' },
  { id: 'accuracy', name: '精度复核' },
  { id: 'multiyear', name: '四期演变' },
  { id: 'sources', name: '数据与成果' },
]
export const routeChapters: Record<string, string> = {
  overview: 'intro', map: 'geography', comparison: 'methods', accuracy: 'accuracy',
  impervious: 'experiments', workbench: 'towns', expansion: 'towns', transitions: 'change',
  drivers: 'towns', multiyear: 'multiyear', results: 'sources',
}

export function exportCsv(filename: string, rows: (string | number | null)[][]) {
  const text = rows.map(row => row.map(value =>
    '"' + String(value ?? '').replaceAll('"', '""') + '"').join(',')).join('\r\n')
  const file = new Blob(['\uFEFF' + text], { type: 'text/csv;charset=utf-8' })
  const anchor = document.createElement('a')
  anchor.href = URL.createObjectURL(file)
  anchor.download = filename + '.csv'
  anchor.click()
  setTimeout(() => URL.revokeObjectURL(anchor.href), 1000)
}

export const townTable = (rows: Town[]) => [
  ['单元编码', '单元名称', '辖区面积_km2', '共同有效面积_km2', '1992建设_km2', '2021建设_km2', '持续建设_km2', '新增_km2', '减少_km2', '净变化_km2', '年均扩张强度_百分比'],
  ...rows.map(t => [t.unit_id, t.name, t.total_area_km2, t.comparable_area_km2,
    t.built_1992_km2, t.built_2021_km2, t.persistent_km2, t.added_km2, t.lost_km2, t.net_km2, t.annual_intensity_pct]),
]
