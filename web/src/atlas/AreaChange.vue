<script setup lang="ts">
import { computed, ref } from 'vue'
import { ArrowRight, ChevronDown } from '@lucide/vue'
import { fmt, pct, signed, type Area } from './data'
import FlowChart from './FlowChart.vue'
import LandSelector from '../components/LandSelector.vue'
import ChangeSets from './ChangeSets.vue'
import StoryLink from './StoryLink.vue'

const props = defineProps<{ area: Area }>()
const focus = defineModel<string>('focus', { required: true })
const variants = ['面积交集','土地流向','转移矩阵']
const variant = ref(0)
const d = computed(() => props.area.townships.find(t => t.unit_id === focus.value) ?? props.area.district)
const total = computed(() => d.value.comparable_area_km2)
const matrix = computed(() => {
  const { persistent_km2:keep, added_km2:gain, lost_km2:loss, built_1992_km2:a } = d.value
  return [[keep,loss,a],[gain,total.value-keep-loss-gain,total.value-a]]
})
const ratio = ref(false)
const format = (v:number) => ratio.value ? pct(v/total.value) : fmt(v)
</script>

<template>
  <section id="change" class="atlas-section change-section">
    <div class="atlas-container">
      <div class="atlas-grid section-intro" data-reveal>
        <div>
          <span class="part">02 / Land change</span>
          <h2>新增 <em>{{ fmt(d.added_km2) }}</em>，<br>净变化为 <em>{{ fmt(d.net_km2) }}</em>？</h2>
        </div>
        <p class="prose">在{{ d.name }}，两期都能看清的土地共 <b>{{ fmt(total) }} km²</b>。其中 {{ fmt(d.added_km2) }} km² 转为建设用地，另有 {{ fmt(d.lost_km2) }} km² 从建设用地转出。两者相减，才是 {{ area.elapsed_years }} 年间的净变化。</p>
      </div>
      <div class="atlas-model-row"><LandSelector label="用地变化算法"/><RouterLink class="flat-link" to="/transitions">查看四类转移与净转入 ↗</RouterLink></div>
      <div class="atlas-grid change-grid">
        <div class="board">
          <div class="bars-title compare-controls">
            <div role="group" aria-label="用地变化图表" class="line-tabs">
              <button v-for="(v,i) in variants" :key="v" :aria-pressed="variant===i" @click="variant=i">{{ v }}</button>
            </div>
            <label><select v-model="focus" aria-label="用地变化范围">
              <option value="">新都区全域</option>
              <option v-for="town in area.townships" :key="town.unit_id" :value="town.unit_id">{{ town.name }}</option>
            </select><ChevronDown :size="16"/></label>
          </div>
          <ChangeSets v-if="variant===0" :d="d"/>
          <FlowChart v-else-if="variant===1" :d="d"/>
          <figure v-else class="change-matrix">
            <div class="bars-title">
              <h3>1992 <ArrowRight :size="18"/> 2021</h3>
              <div class="switch-set" role="group" aria-label="转移矩阵数值">
                <button :aria-pressed="!ratio" @click="ratio=false">面积 km²</button>
                <button :aria-pressed="ratio" @click="ratio=true">可比区占比</button>
              </div>
            </div>
            <table aria-label="1992 年类别为行，2021 年类别为列">
              <thead><tr><th>1992 ↓</th><th>建设</th><th>非建设</th><th>行合计</th></tr></thead>
              <tbody>
                <tr v-for="(row,i) in matrix" :key="i"><th>{{ i===0?'建设':'非建设' }}</th>
                  <td v-for="(v,j) in row" :key="j" :class="i!==j && j<2 ? (i===1?'gain':'loss') : ''">
                    <small v-if="j<2">{{ j===i ? '保持' : i===1 ? '转入' : '转出' }}</small>{{ format(v) }}
                  </td>
                </tr>
              </tbody>
              <tfoot><tr><th>列合计</th><td>{{ format(d.built_2021_km2) }}</td><td>{{ format(total-d.built_2021_km2) }}</td><td>{{ format(total) }}</td></tr></tfoot>
            </table>
            <figcaption class="note">行是 1992 年地类，列是 2021 年地类。对角线上地类未变，另外两格对应转入和转出。总计基于未舍入面积。</figcaption>
          </figure>
        </div>
        <aside class="balance" aria-live="polite">
          <span>{{ d.name }} · 建设用地净变化</span>
          <p class="number">{{ signed(d.net_km2) }} <small>km²</small></p>
          <div class="equation">
            <span>{{ fmt(d.added_km2,3) }} <small>转入</small></span>−
            <span>{{ fmt(d.lost_km2,3) }} <small>转出</small></span>
            <span>= {{ fmt(d.net_km2,3) }} <small>km²</small></span>
          </div>
          <div class="area-shares">
            <span>1992 <b>{{ pct(d.built_1992_km2/total) }}</b></span>
            <ArrowRight :size="18"/>
            <span>2021 <b>{{ pct(d.built_2021_km2/total) }}</b></span>
          </div>
          <p class="note">建设用地占比变化 <b>{{ fmt(d.net_km2/total*100) }}</b> 个百分点。面积与比例均按未舍入值计算。</p>
          <details open>
            <summary>哪些地方没有计入？</summary>
            <p class="note" :class="{ warning:d.valid_ratio<.9 }">按 2021 年行政边界，{{ d.name }}面积为 {{ fmt(d.total_area_km2) }} km²，两期共同有效率 {{ pct(d.valid_ratio) }}。其余 {{ fmt(d.total_area_km2-total) }} km² 缺少可比观测，未计为新增或减少。</p>
          </details>
        </aside>
      </div>
      <StoryLink to="towns" :question="focus ? '把'+d.name+'放回九个街镇，排在第几？' : '这 '+fmt(d.net_km2)+' km² 主要集中在哪些街镇？'"/>
    </div>
  </section>
</template>

<style scoped>
.change-section { padding-bottom:clamp(18px,2vw,34px); }
.change-section h2 em { font:550 1.1em var(--sans); color:var(--pine); line-height:1.3; }
.change-grid { align-items:start; }
.board { grid-column:1/8; }
.board .compare-controls { margin-bottom:23px; padding:0 0 11px; border-bottom:1px solid var(--hairline); align-items:end; }
.board .line-tabs { border:0; margin-bottom:-11px; }
.board .line-tabs button { padding-bottom:18px; }
.compare-controls label { position:relative; }
.compare-controls select { padding:8px 36px 8px 12px; border:1px solid #a7b7ae; border-radius:4px; appearance:none; background:transparent; color:var(--forest); font-size:14px; font-weight:560; }
.compare-controls svg { position:absolute; top:50%; right:10px; transform:translateY(-50%); pointer-events:none; }
.balance { border-top:2px solid var(--forest); padding-top:22px; grid-column:9/-1; }
.balance > span { color:var(--faded); font-size:14px; }
.balance .number { margin:6px 0 14px; color:var(--pine); }
.equation { display:flex; align-items:baseline; flex-wrap:wrap; gap:10px; font:15px var(--mono); }
.equation small { font:11px var(--sans); color:var(--faded); }
.area-shares { border-top:1px solid var(--hairline); margin-block:22px 15px; padding-top:22px; display:flex; gap:21px; align-items:center; }
.area-shares span { display:grid; gap:2px; color:var(--faded); font:12px var(--mono); }
.area-shares b { font:600 clamp(20px,1.7vw,26px) var(--sans); color:var(--forest); }
.balance details { margin-top:17px; padding-top:15px; border-top:1px solid var(--hairline); }
.balance summary { font-size:14px; font-weight:580; cursor:pointer; padding-block:6px; }
.balance .warning { color:#963a1d; }
.change-matrix table { width:100%; text-align:center; margin:25px 0 18px; font-size:clamp(14px,1.1vw,20px); }
.change-matrix td,.change-matrix th { padding:19px 3px; }
.change-matrix th { font-size:13px; font-weight:520; color:var(--faded); }
.change-matrix small { display:block; font-size:12px; margin-bottom:4px; }
.change-matrix tbody td:not(:last-child) { background:#e5ede3; font-weight:650; }
.change-matrix .gain { color:white; background:#17674e!important; }
.change-matrix .loss { color:white; background:#a94728!important; }
@media(max-width:1170px) {
  .balance { grid-column:8/-1; margin-left:18px; }
}
@media(max-width:980px) {
  .balance,.board { grid-column:1/-1; margin:0; }
  .change-grid { row-gap:36px; }
}
@media(max-width:720px) {
  .compare-controls select { padding:7px 27px 7px 9px; font-size:12px; }
  .board .compare-controls { gap:17px; }
  .board .line-tabs { order:2; flex-basis:100%; justify-content:space-between; }
  .board .line-tabs button { padding-bottom:13px; }
  .change-matrix table { font-size:12px; }
  .change-matrix td,.change-matrix th { padding:15px 2px; }
  .change-matrix th { font-size:11px; }
  .change-matrix .switch-set button { font-size:11px; }
  .change-matrix h3 { font-size:15px; }
}
</style>
