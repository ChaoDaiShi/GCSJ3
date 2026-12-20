<script setup lang="ts">
import { dimensions, featureBreakdown, featureLabel, modelPrinciple, type ModelInput } from '../services/modelInputs'
import { resourceUrl } from '../services/api'
import { Download } from '@lucide/vue'
defineProps<{ id: string; input: ModelInput }>()
</script>

<template>
  <div class="model-inputs">
    <div class="input-line">
      <strong>{{ input.member_dims ? '各成员输入' : '输入' }} {{ dimensions(input) }}</strong>
      <span v-if="input.meta_features">融合层 {{ input.meta_features.length }} 维</span>
      <a v-if="input.raster_path" :href="resourceUrl(input.raster_path)" download><Download :size="13"/>GeoTIFF</a>
    </div>
    <p v-if="input.feature_names?.length" class="feature-parts">{{ featureBreakdown(input.feature_names) }}</p>
    <p v-if="modelPrinciple(id)">{{ modelPrinciple(id) }}</p>
    <details v-if="input.feature_names?.length">
      <summary>查看输入字段</summary>
      <ol>
        <li v-for="field in input.feature_names" :key="field">{{ featureLabel(field) }} <code>{{ field }}</code></li>
      </ol>
      <p v-if="input.meta_features">融合层按 RF、LightGBM、CatBoost 各 4 个类别概率排列。</p>
      <p v-if="input.crf_bands">DenseCRF 使用 4 类概率、像元位置和 {{ input.crf_bands.map(featureLabel).join('、') }} 通道。</p>
    </details>
  </div>
</template>

<style scoped>
.model-inputs { margin:0 17px 12px; font-size:12px; line-height:1.6; color:#52665c; }
.input-line { display:flex; gap:6px 12px; flex-wrap:wrap; align-items:center; }
.input-line strong { color:#245b45; font-size:13px; }
.input-line a { display:inline-flex; align-items:center; gap:4px; margin-left:auto; color:var(--green-dark); }
.model-inputs p { margin:5px 0; }
.model-inputs .feature-parts { color:#274e41; font-weight:500; }
summary { width:fit-content; cursor:pointer; color:var(--green-dark); font-weight:600; }
ol { padding-left:22px; margin-bottom:4px; columns:2 180px; }
li { break-inside:avoid; }
code { color:#52665c; font-size:11px; overflow-wrap:anywhere; }
</style>
