<script setup lang="ts">
import { computed, ref } from 'vue'

type Unit = { unit_id: string; name: string }
type Transition = { unit_id: string; comparable_area_km2: number; coverage_pct?: number; matrix_km2: number[][] }
type Zone = { unit_id: string; zone_id: string; added_km2: number; share_pct: number | null }
type FloodRow = {
  unit_id: string; buffer_m: number; zone_type: string; comparable_area_ha: number
  added_ha: number | null; built_share_1992_pct: number | null; built_share_2021_pct: number | null
}
type Pattern = {
  unit_id: string; year: number; class_id: number; patch_count: number
  patch_density_per_km2: number | null; largest_patch_index_pct: number | null
}
type Factor = { factor: string; q: number; p_permutation: number | null; strata_n: number }
type Interaction = { first: string; second: string; q: number }
type Policy = { event_id: string; title: string; start_year: number; description: string; source_url: string }
type TopicData = {
  units?: Unit[]
  rows?: Transition[]
  zone_stats?: Zone[]
  zone_labels?: Record<string, string>
  centroids?: { year: number; coordinates: [number, number] }[]
  displacement_m?: number
  bearing_deg?: number
  conversion?: { unit_id: string; cropland_to_built_km2: number; share_of_added_pct: number | null }[]
  patterns?: Pattern[]
  factors?: Factor[]
  factor_labels?: Record<string, string>
  interactions?: Interaction[]
  stratification_sensitivity?: { factor: string; bins: number; q: number }[]
  strata_profiles?: Record<string, { lower: number; upper: number; grids: number; mean_added_share_pct: number }[]>
  sample_count?: number
  events?: Policy[]
  overlay_note?: string
}

const props = defineProps<{ topic: string; payload: Record<string, unknown> }>()
const data = computed(() => props.payload as TopicData)
const classes = ['建设用地', '耕地', '林草植被', '水体']
const unit = ref('510114')
const year = ref(2021)
const radius = ref(200)
const terrainTab = ref<'zones' | 'flood' | 'centroids'>('zones')
// 河流缓冲统计与地形共用当前模型，切换时保留街镇与缓冲半径。
const flood = computed(() => props.payload.flood as { rows: FloodRow[]; twi_threshold: number } | undefined)

const transition = computed(() => data.value.rows?.find(row => row.unit_id === unit.value))
const flows = computed(() => {
  const matrix = transition.value?.matrix_km2 ?? []
  return matrix.map((row, i) => {
    const into = matrix.reduce((sum, source, j) => sum + (i === j ? 0 : source[i]), 0)
    const out = row.reduce((sum, value, j) => sum + (i === j ? 0 : value), 0)
    return { name: classes[i], into, out, net: into - out, stable: row[i] }
  })
})
const maxTransition = computed(() => Math.max(1, ...(transition.value?.matrix_km2.flat() || [])))
const conversion = computed(() => data.value.conversion?.find(row => row.unit_id === unit.value))
const zones = computed(() => data.value.zone_stats?.filter(row => row.unit_id === unit.value) || [])
const floodRows = computed(() => flood.value?.rows.filter(row => row.unit_id === unit.value && row.buffer_m === radius.value) || [])
const patterns = computed(() => data.value.patterns?.filter(row => row.unit_id === unit.value && row.year === year.value) || [])
const number = (value: number | null | undefined, digits = 2) => value == null ? '—' : value.toFixed(digits)
const factorLabel = (key: string) => data.value.factor_labels?.[key] || key
const jointValue = (first: Factor, second: Factor) => first.factor === second.factor ? first.q :
  data.value.interactions?.find(row => [row.first, row.second].includes(first.factor) &&
    [row.first, row.second].includes(second.factor))?.q
</script>

<template>
  <div class="topic-content">
    <div v-if="data.units" class="topic-controls">
      <label>统计单元 <select v-model="unit" aria-label="统计单元"><option v-for="item in data.units" :key="item.unit_id" :value="item.unit_id">{{ item.name }}</option></select></label>
      <label v-if="topic === 'landscape'">观测年份 <select v-model.number="year" aria-label="观测年份"><option :value="1992">1992 年</option><option :value="2021">2021 年</option></select></label>
      <div v-if="topic === 'terrain'" class="segmented" aria-label="地形分析内容">
        <button :class="{ selected: terrainTab === 'zones' }" :aria-pressed="terrainTab === 'zones'" @click="terrainTab = 'zones'">地形分带</button>
        <button :class="{ selected: terrainTab === 'flood' }" :aria-pressed="terrainTab === 'flood'" @click="terrainTab = 'flood'">河流缓冲与 TWI</button>
        <button :class="{ selected: terrainTab === 'centroids' }" :aria-pressed="terrainTab === 'centroids'" @click="terrainTab = 'centroids'">区级重心</button>
      </div>
    </div>

    <template v-if="topic === 'transitions' && transition">
      <div class="transfer-summary" aria-live="polite">
        <strong>建设用地{{ flows[0].net >= 0 ? '净转入' : '净转出' }} {{ number(Math.abs(flows[0].net)) }} km²</strong>
        <span>转入 {{ number(flows[0].into) }} km²，其中耕地转入 {{ number(transition.matrix_km2[1][0]) }} km²</span>
        <span>转出 {{ number(flows[0].out) }} km²</span>
      </div>
      <h2>土地覆盖转移矩阵</h2>
      <p class="topic-note">行是 1992 年，列是 2021 年。对角线表示地类保持。两期共同有效面积 {{ number(transition.comparable_area_km2) }} km²<template v-if="transition.coverage_pct != null">，占所选区域的 {{ number(transition.coverage_pct) }}%</template>。缺测格子不计入转移。</p>
      <div class="data-table-wrap"><table class="data-table topic-matrix">
        <thead><tr><th>1992 → 2021 · km²</th><th v-for="name in classes" :key="name">{{ name }}</th></tr></thead>
        <tbody><tr v-for="(row, index) in transition.matrix_km2" :key="index">
          <th scope="row">{{ classes[index] }}</th>
          <td v-for="(value, column) in row" :key="column" :style="{ background: `rgba(45, 126, 98, ${0.5 * value / maxTransition})` }">{{ number(value) }}</td>
        </tr></tbody>
      </table></div>
      <h3>各地类转入与转出</h3>
      <p class="topic-note">转入按列汇总，转出按行汇总，两项都扣除对角线上的保留面积。净转入用未取整的转入减去转出，结果保留两位小数。</p>
      <div class="data-table-wrap"><table class="data-table flow-table">
        <thead><tr><th>地类</th><th>保留 km²</th><th>转入 km²</th><th>转出 km²</th><th>净转入 km²</th></tr></thead>
        <tbody><tr v-for="row in flows" :key="row.name">
          <td>{{ row.name }}</td><td>{{ number(row.stable) }}</td><td>{{ number(row.into) }}</td>
          <td>{{ number(row.out) }}</td><td>{{ number(row.net) }}</td>
        </tr></tbody>
      </table></div>
    </template>

    <template v-else-if="topic === 'terrain'">
      <template v-if="terrainTab === 'zones'">
        <h2>新增建设用地地形分布</h2>
        <p class="topic-note">基于 Copernicus GLO-30 地表模型。按共同有效区内 30 m 像元中心统计。</p>
        <div class="data-table-wrap"><table class="data-table"><thead><tr><th>地形带</th><th>新增建设 km²</th><th>占所选单元的新增建设</th></tr></thead>
          <tbody><tr v-for="row in zones" :key="row.zone_id"><td>{{ data.zone_labels?.[row.zone_id] }}</td><td>{{ number(row.added_km2) }}</td>
            <td><meter v-if="row.share_pct != null" min="0" max="100" :value="row.share_pct"></meter> {{ number(row.share_pct, 1) }}%</td></tr></tbody>
        </table></div>
      </template>
      <template v-else-if="terrainTab === 'flood'">
        <h2>建设用地水系暴露</h2>
        <div class="topic-controls"><label>距河流中心线 <select v-model.number="radius" aria-label="距河流中心线"><option :value="200">200 m</option><option :value="500">500 m</option></select></label></div>
        <p class="topic-note">基于 HydroRIVERS 与 TWI。高 TWI 取研究区共同有效像元的第 80 百分位 {{ number(flood?.twi_threshold) }}。指标用于地形敏感性筛查，缺少水位、降雨和水动力资料。</p>
        <div v-if="floodRows.length" class="data-table-wrap"><table class="data-table"><thead><tr><th>范围</th><th>可比面积 ha</th><th>新增建设 ha</th><th>1992 建设占比 %</th><th>2021 建设占比 %</th></tr></thead>
          <tbody><tr v-for="row in floodRows" :key="row.zone_type"><td>{{ row.zone_type === 'buffer' ? '距河缓冲带' : '缓冲带与高 TWI 交集' }}</td>
            <td>{{ number(row.comparable_area_ha) }}</td><td>{{ number(row.added_ha) }}</td><td>{{ number(row.built_share_1992_pct) }}</td><td>{{ number(row.built_share_2021_pct) }}</td></tr></tbody>
        </table></div>
        <p v-else class="topic-note">该单元没有已发布的河流缓冲统计。</p>
      </template>
      <template v-else>
        <h2>全区建设用地面积重心</h2>
        <p class="topic-note">共同观测范围内按建设用地面积加权。重心位移 {{ number((data.displacement_m || 0) / 1000) }} km，方向从正北顺时针 {{ number(data.bearing_deg, 1) }}°。</p>
        <div class="data-table-wrap"><table class="data-table"><thead><tr><th>观测年</th><th>经度</th><th>纬度</th></tr></thead>
          <tbody><tr v-for="point in data.centroids" :key="point.year"><td>{{ point.year }}</td><td>{{ number(point.coordinates[0], 5) }}°</td><td>{{ number(point.coordinates[1], 5) }}°</td></tr></tbody>
        </table></div>
      </template>
    </template>

    <template v-else-if="topic === 'landscape'">
      <h2>耕地转建设与斑块格局</h2>
      <p class="topic-note">1992—2021 年耕地转建设 {{ number(conversion?.cropland_to_built_km2) }} km²，占新增建设 {{ number(conversion?.share_of_added_pct, 1) }}%。地类来自遥感分类。正式基本农田边界尚缺。</p>
      <div class="data-table-wrap"><table class="data-table"><thead><tr><th>地类 · {{ year }} 年</th><th>斑块数</th><th>斑块密度 个/km²</th><th>最大斑块指数 %</th></tr></thead>
        <tbody><tr v-for="row in patterns" :key="row.class_id"><td>{{ classes[row.class_id - 1] }}</td>
          <td>{{ row.patch_count }}</td><td>{{ number(row.patch_density_per_km2) }}</td><td>{{ number(row.largest_patch_index_pct) }}</td></tr></tbody>
      </table></div>
      <p class="topic-note">30 m 共同观测像元，8 邻接。街镇边界将跨界斑块分开计数。</p>
    </template>

    <template v-else-if="topic === 'drivers'">
      <h2>地理探测器 · 单因子解释力</h2>
      <p class="topic-note">{{ data.sample_count }} 个 500 m 格网。响应为新增建设面积占共同有效面积的比例，因子按分位数分层。q 值描述空间关联。</p>
      <div class="data-table-wrap"><table class="data-table"><thead><tr><th>因子</th><th>q 值</th><th>置换检验 p</th><th>实际分层数</th></tr></thead>
        <tbody><tr v-for="row in data.factors" :key="row.factor"><td>{{ factorLabel(row.factor) }}</td>
          <td><meter min="0" max="1" :value="row.q"></meter> {{ number(row.q, 3) }}</td><td>{{ number(row.p_permutation, 3) }}</td><td>{{ row.strata_n }}</td></tr></tbody>
      </table></div>
      <h3>双因子联合解释力</h3>
      <div class="data-table-wrap"><table class="data-table topic-matrix"><thead><tr><th>联合 q</th><th v-for="row in data.factors" :key="row.factor">{{ factorLabel(row.factor) }}</th></tr></thead>
        <tbody><tr v-for="a in data.factors" :key="a.factor"><th scope="row">{{ factorLabel(a.factor) }}</th>
          <td v-for="b in data.factors" :key="b.factor" :style="{ background: `rgba(45, 126, 98, ${0.6 * (jointValue(a, b) || 0)})` }">{{ number(jointValue(a, b), 3) }}</td></tr></tbody>
      </table></div>
      <p class="topic-note">置换 p 值未校正空间自相关。道路、地铁和规划功能区等因子尚无核验后的空间数据。</p>
      <template v-if="data.stratification_sensitivity?.length">
        <h3>分层数敏感性</h3>
        <p class="topic-note">固定同一批格网，只调整分位分层级数。q 值随划分变化，可用此表检查排序是否稳定。</p>
        <div class="data-table-wrap"><table class="data-table"><thead><tr><th>因子</th><th v-for="bins in [4, 5, 6]" :key="bins">{{ bins }} 级 q</th></tr></thead>
          <tbody><tr v-for="factor in data.factors" :key="factor.factor"><th scope="row">{{ factorLabel(factor.factor) }}</th>
            <td v-for="bins in [4, 5, 6]" :key="bins">{{ number(data.stratification_sensitivity?.find(row => row.factor === factor.factor && row.bins === bins)?.q, 3) }}</td>
          </tr></tbody>
        </table></div>
      </template>
      <template v-if="data.strata_profiles?.river_distance">
        <h3>不同河距格网的新增建设比例</h3>
        <p class="topic-note">逐格计算新增建设占可比面积的比例，在每个河距分层内取均值。该表补充 q 值，描述空间关联的方向。</p>
        <div class="data-table-wrap"><table class="data-table"><thead><tr><th>格网平均河距区间 m</th><th>格网数</th><th>新增建设占比均值 %</th></tr></thead>
          <tbody><tr v-for="row in data.strata_profiles.river_distance" :key="row.lower"><td>{{ number(row.lower, 1) }}—{{ number(row.upper, 1) }}</td><td>{{ row.grids }}</td><td>{{ number(row.mean_added_share_pct) }}</td></tr></tbody>
        </table></div>
      </template>
    </template>

    <template v-else-if="topic === 'policies'">
      <h2>与研究区有关的政策及交通节点</h2>
      <ol class="policy-events"><li v-for="event in data.events" :key="event.event_id">
        <time>{{ event.start_year }} 年</time><div><h3>{{ event.title }}</h3><p>{{ event.description }}</p>
        <a class="text-link" :href="event.source_url" target="_blank" rel="noopener noreferrer">查看来源 ↗</a></div>
      </li></ol>
      <div class="comparison-notice">空间叠加待补。{{ data.overlay_note }}</div>
    </template>
  </div>
</template>
