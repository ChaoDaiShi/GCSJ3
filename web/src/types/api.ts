export type ResourceRef = {
  status: 'ready' | 'not_available'
  path: string | null
  reason: 'missing_input' | 'not_computed' | 'not_verified' | null
}

export type Manifest = {
  contract_version: string
  profile: string
  project_id: string
  project_name: string
  years: [number, number]
  boundary_year: number
  expected_township_count: number
  release_state: 'not_published' | 'published'
  run_id: string | null
  published_at: string | null
  data_origin: 'observed' | 'mock' | null
  analysis_version?: number
  resources: Record<string, ResourceRef>
}

export type ApiEnvelope<T> = {
  run_id: string
  data: T
}

export type ExpansionRow = {
  unit_id: string
  name: string
  unit_type: 'district' | 'street' | 'town'
  total_area_km2: number
  comparable_area_km2: number
  valid_ratio: number
  added_km2: number | null
  lost_km2: number | null
  net_km2: number | null
  annual_intensity_pct: number | null
  built_1992_km2?: number | null
  built_2021_km2?: number | null
  persistent_km2?: number | null
}

export type ExpansionData = {
  elapsed_years: number
  district: ExpansionRow
  townships: ExpansionRow[]
}

export type AccuracyEvaluation = {
  year: number
  resolution_m: number
  model_id: string
  holdout_id: string
  sample_count: number
  group_count: number
  oa: number | null
  group_equal_oa?: number
  group_counts?: { correct: number; total: number }[]
  macro_f1?: number | null
  map_path?: string
  raster_path?: string
  feature_names?: string[]
  meta_features?: string[]
  crf_bands?: string[]
  kappa: number | null
  class_metrics: { class_id: number; f1: number | null; precision?: number | null; recall?: number | null; support?: number }[]
  confusion_matrix: number[][] | null
}

export type ClassificationPair = {
  disagree: number
  only_correct: Record<string, number>
}

export type ModelChange = {
  unit_id: string
  name: string
  matrix_km2: number[][]
  comparable_area_km2: number
  coverage_pct: number
  added_km2: number
  lost_km2: number
  net_km2: number
}

export type LandAccuracy = {
  evaluations: AccuracyEvaluation[]
  change_by_model?: Record<string, ModelChange[]>
  transition_csv_by_model?: Record<string, string>
  metrics_csv?: string
  pairs?: Record<string, ClassificationPair[]>
}

export type MethodId = string

export type ModelDriver = {
  factors: NonNullable<DriverQuery['factors']>
  interactions: NonNullable<DriverQuery['interactions']>
  sample_count: number
  grid_ids: string[]
  grid_values: Record<string, number[]>
  added_share_pct: number[]
  factor_labels: Record<string, string>
}

export type ModelAnalysis = {
  classes: MethodResult['classes']
  grid_sha256: string
  boundary_sha256: string
  models: Record<string, {
    comparison_mask_sha256: string
    expansion: ExpansionData
    drivers: ModelDriver
    terrain: Record<string, unknown>
    flood: Record<string, unknown>
    landscape: Record<string, unknown>
    layers: MapLayerEntry[]
    associations: Record<ExpansionMetric, AssociationResult>
    files: Record<string, string>
  }>
}

export type MethodAccuracy = {
  year: number
  holdout_sha256: string | null
  oa: number | null
  kappa: number | null
  built_up_f1: number | null
  confusion: number[][] | null
  confusion_columns?: (number | 'unclassified')[]
  coverage?: number | null
  n?: number
  feature_names?: string[]
  truth_codes?: number[]
  errors?: number
  class_metrics?: { code: number; support: number; precision: number | null; recall: number | null; f1: number | null }[]
}

export type MethodResult = {
  id: MethodId
  model_name: string
  source?: string
  class_schema: string | null
  classes: { code: number; name: string; color: string }[]
  years: [number, number]
  boundary_sha256: string | null
  grid_sha256: string | null
  comparison_mask_sha256: string | null
  accuracy: MethodAccuracy[]
  expansion: ExpansionData | null
  maps: { year: number; path: string; legend: { name: string; color: string }[] }[]
  drivers: { name: string; q: number; p_value: number | null }[]
}

export type MethodComparisonData = {
  methods: MethodResult[]
}

export type MapBounds = [west: number, south: number, east: number, north: number]

export type MapLayerEntry = {
  layer_id: string
  title: string
  kind: 'geojson' | 'image'
  year: number | null
  legend_id: 'class' | 'change' | null
  bounds_lonlat: MapBounds
  ref: ResourceRef
}

export type MapLayerIndex = {
  layers: MapLayerEntry[]
  class_legend: { code: number; label: string; color: string }[]
  change_legend: { code: number; label: string; color: string }[]
}

export type MapOverlay = {
  id: string
  bounds: MapBounds
  image?: string
  geometry?: GeoJSON.FeatureCollection
}

export type AccuracyReview = {
  methods: Partial<Record<MethodId, MethodAccuracy[]>>
  classes: number[] | null
}

export type ExpansionMetric = 'net_km2' | 'added_km2' | 'lost_km2' | 'annual_intensity_pct'

export type AnalysisOptions = {
  methods: { id: MethodId; label: string; factors: string[]; has_expansion: boolean; association_factors?: AssociationFactor[] }[]
  units: { id: string; name: string }[]
}

export type ExpansionQuery = {
  metric: ExpansionMetric
  groups: Partial<Record<MethodId, { rows: ExpansionRow[]; aggregate: number | null }>>
}

export type AssociationFactor = 'total_area_km2' | 'built_1992_km2' | 'valid_ratio'

export type AssociationResult = {
  method: MethodId
  metric: ExpansionMetric
  n: number
  dropped: number
  analyses: {
    factor: AssociationFactor
    pearson: number | null
    spearman: number | null
    points: [number, number, string, ExpansionRow['unit_type']][]
    line: [number, number][] | null
  }[]
}

export type DriverQuery = {
  status: 'computed' | 'undefined'
  method: MethodId
  selected: string[]
  scatter_factor: string
  n: number
  dropped_grids?: number
  permutations?: number
  factors?: { factor: string; q: number; p_permutation: number | null }[]
  interactions?: { first: string; second: string; q: number; type: string; singleton_strata: number }[]
  scatter: [number, number, string][]
}
