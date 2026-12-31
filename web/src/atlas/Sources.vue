<script setup lang="ts">
import { computed, ref } from 'vue'
import { ArrowUp, ArrowUpRight, Check, Download, FileSpreadsheet, Maximize2, RefreshCw, Settings2, X } from '@lucide/vue'
import { useReleaseStore } from '../stores/release'
import { resourceUrl } from '../services/api'
import { exportCsv, figureUrl, fmt, townTable, type Area, type Atlas } from './data'

const props = defineProps<{ atlas: Atlas; area: Area }>()
const emit = defineEmits<{ settings: [] }>()
import LandSelector from '../components/LandSelector.vue'
import { useLandStore } from '../stores/land'
const land = useLandStore()
const release = useReleaseStore()
const batch = release.manifest!.run_id!
const plates = props.atlas.plates
const selected = ref(0)
const current = computed(() => plates[selected.value])
const dialog = ref<HTMLDialogElement | null>(null)
const enlarged = ref(false)
const formats = ['pdf','svg','png']
const src = (suffix: string) => figureUrl(batch,current.value.id+suffix)
const dataFiles = [
  {key:'atlas', name:'影像、实验与区位资料'},
  {key:'method_comparison', name:'原交付精度与街镇统计'},
  {key:'accuracy',name:'全部分类实验及精度'},
  {key:'model_analysis',name:'11 种分类方案的空间分析'},
]
const references = [
  ['USGS · Landsat 地表反射率','https://www.usgs.gov/landsat-missions/landsat-collection-2-level-2-science-products'],
  ['USGS · 像元质量标志','https://www.usgs.gov/landsat-missions/landsat-collection-2-quality-assessment-bands'],
  ['NASA · 四川城市扩展示例','https://science.nasa.gov/earth/earth-observatory/urban-growth-in-sichuan-china-4039/'],
  ['Nature · 科研制图规范','https://research-figure-guide.nature.com/figures/preparing-figures-our-specifications/'],
]
const stamps = computed(() => new Date(release.manifest!.published_at!).toLocaleString('zh-CN',{ hour12:false }))
function preview() {
  enlarged.value=false
  dialog.value?.showModal()
}
</script>

<template>
  <section id="sources" class="atlas-section assets">
    <div class="atlas-container">
      <div class="atlas-grid section-intro" data-reveal>
        <div><span class="part">07 / Research plates</span><h2>把结论带回图上</h2></div>
        <p class="prose">从两期卫星观测到九个街镇，再到分类误差。{{ plates.length }} 张科研图分别注明统计范围、单位和样本量，适合报告排版与答辩展示。</p>
      </div>
      <div class="atlas-model-row">
        <LandSelector label="下载算法"/>
        <button class="flat-link" @click="exportCsv(land.model+'_全区与街镇',townTable([area.district,...area.townships]))">
          <FileSpreadsheet :size="17"/> 导出全区及街镇 CSV
        </button>
        <RouterLink class="flat-link" to="/results">两期栅格、变化图与专题表 ↗</RouterLink>
      </div>
      <p class="note archive-scope">下列五张组图记录原交付实验，保留原统计口径，不随模型切换。上方导出使用当前算法。</p>
      <div class="atlas-grid plate-layout">
        <aside>
          <div class="plate-choices" role="group" aria-label="选择科研组图">
            <button v-for="(plate,i) in plates" :key="plate.id" :aria-pressed="selected===i" @click="selected=i">
              <span>0{{ i + 1 }}</span>{{ plate.label }}<ArrowUpRight :size="17"/>
            </button>
          </div>
          <p class="prose" aria-live="polite">{{ current.note }}</p>
          <div class="downloads">
            <a v-for="format in formats" :key="format" :href="src('.'+format)" :download="current.label+'.'+format" :aria-label="'下载'+current.label+' '+format">
              <Download :size="15"/> {{ format.toUpperCase() }}
            </a>
          </div>
          <p class="note">PDF 适合打印，SVG 保留可编辑文字，PNG 适合直接放入答辩幻灯片。</p>

        </aside>
        <figure class="plate-figure">
          <button class="paper" aria-label="放大当前科研图" @click="preview">
            <img :key="current.id" :alt="current.label" :src="src('-preview.png')" loading="lazy">
            <span><Maximize2 :size="16"/>放大</span>
          </button>
          <figcaption><span>FIG. 0{{ selected+1 }}　{{ current.label }}</span><span>新都区　1992 — 2021</span></figcaption>
        </figure>
      </div>
      <div class="archive">
        <h3>数据来源与复核</h3>
        <details>
          <summary>卫星产品与处理方法 <small>Landsat Collection 2 · Level 2</small></summary>
          <div class="record">
            <p>两景均为美国地质调查局 USGS 的 Landsat 地表反射率产品，经 Microsoft Planetary Computer 公共目录读取。影像显示窗口为 {{ atlas.scenes[0].width }} × {{ atlas.scenes[0].height }} 像元，投影为 {{ atlas.scenes[0].crs }}。点击产品号可查阅原始目录记录。</p>
            <a v-for="(s,i) in atlas.scenes" :key="s.year" :href="atlas.landsat.records[i].item" target="_blank" rel="noopener">
              {{ s.product_id }} <ArrowUpRight :size="14"/>
            </a>
            <p>反射率按 DN × 0.0000275 − 0.2 还原，使用 QA_PIXEL 和 QA_RADSAT 标记缺测。连续波段按双线性插值配准，质量掩膜使用最近邻。NDVI 显示范围为 −0.2 至 0.8，色带两端以外的像元使用端点色。取样返回未经显示拉伸的数值。</p>
            <p>矩形窗口内有 {{ fmt(atlas.landsat.cohort.pixels,0) }} 个两期共同有效的 NDVI 像元。两期中位数为 {{ fmt(atlas.landsat.cohort.medians[0],3) }} 与 {{ fmt(atlas.landsat.cohort.medians[1],3) }}。第 1 张科研图的二维联合分布两轴均为 −0.3 至 0.9，域外 {{ fmt(atlas.landsat.cohort.pixels-atlas.landsat.cohort.joint_plotted,0) }} 个像元仍参与中位数计算。三维联合分布聚焦于 1992 年 0 至 0.8、2021 年 −0.1 至 0.9 的范围。</p>
            <a :href="figureUrl(batch,'landsat.json')" download="影像显示参数.json">下载显示参数与来源 JSON <Download :size="14"/></a>
          </div>
        </details>
        <details>
          <summary>区划、地名与统计范围 <small>{{ Object.keys(atlas.geo.archives).length }} 份资料 · {{ atlas.geo.file_count }} 个文件</small></summary>
          <div class="record">
            <p>历史县界资料标称 1990 年，但新都县记录年份字段为 {{ atlas.geo.county_year_field }}。另一套截至 2008 年的资料具体年份待核。地图另含 {{ atlas.geo.city_year }} 年成都市轮廓和 {{ atlas.geo.version }} 版四川地名点。成都市界来自锐多宝、CTAMap，仅限非商业教学参考。</p>
            <p>历史县界和 {{ atlas.geo.points.length }} 个地名点用于定位，包含部分邻区。2021 年区界和九街镇的空间统计来自已交付报告，不使用旧县界或历史地名重新分摊。封面其他主题的背景为 AI 生成示意图，不参与分析。</p>
            <RouterLink to="/#reference">查看历史县界与三维地名 <ArrowUpRight :size="14"/></RouterLink>
            <p class="hash-title">原始压缩包及 SHA-256 校验值</p>
            <p v-for="(sha,name) in atlas.geo.archives" :key="name">{{ name }}<code>{{ sha }}</code></p>
          </div>
        </details>
        <details>
          <summary>分析报告与实验数据 <small>原始指标 · JSON</small></summary>
          <div class="record">
            <p>当前模型的面积与驱动因素来自两期 30 米分类图。精度复核采用同年冻结的留出地块。历史交付组图沿用原报告，独立列示。不透水面使用弱标签，不能当作人工验证精度。</p>
            <p v-for="(sha,name) in atlas.experiments.references" :key="name">{{ name }}<code>{{ sha }}</code></p>
            <a v-for="f in dataFiles" :key="f.key" :href="resourceUrl(release.manifest!.resources[f.key].path!)" :download="f.key+'.json'">{{ f.name }} JSON <Download :size="14"/></a>
          </div>
        </details>
        <details>
          <summary>制图参考与官方资料 <small>USGS · NASA · Nature</small></summary>
          <div class="record">
            <p>下列资料用于核对数据说明和设计图面。NASA 的四川示例使用不同观测年份。本图志中的具体数字和影像以项目报告、产品号及上列处理参数为准。</p>
            <a v-for="[name,url] in references" :key="url" :href="url" target="_blank" rel="noopener">{{ name }}<ArrowUpRight :size="14"/></a>
          </div>
        </details>
        <div class="connection">
          <span><Check :size="15"/>已连接 · {{ stamps }}</span><code>{{ batch }}</code>
          <button class="flat-link" :disabled="release.loading" @click="release.refresh()"><RefreshCw :size="14"/>刷新批次</button>
          <button class="flat-link" @click="emit('settings')"><Settings2 :size="14"/>接口设置</button>
        </div>
      </div>
    </div>
    <footer>
      <div class="atlas-container">
        <b>新都遥感图志</b>
        <small>1992 — 2021</small>
        <RouterLink to="/#intro">回到两次观测 <ArrowUp :size="17"/></RouterLink>
      </div>
    </footer>
    <dialog ref="dialog" aria-label="科研组图预览" @click.self="dialog?.close()">
      <header>
        <b>{{ current.label }}</b>
        <button class="flat-link" @click="enlarged=!enlarged">{{ enlarged?'适应窗口':'查看细节' }}</button>
        <button aria-label="关闭科研图" @click="dialog?.close()"><X :size="20"/></button>
      </header>
      <div class="full-figure" :class="{ enlarged }">
        <img v-if="dialog" :alt="current.label" :src="src('.png')" loading="lazy" @click="enlarged=!enlarged">
      </div>
    </dialog>
  </section>
</template>

<style scoped>
.assets { padding-bottom:0; }
.plate-layout { align-items:start; }
.plate-layout aside { grid-column:1/5; }
.plate-choices { border-top:2px solid var(--forest); }
.plate-choices button { display:flex; align-items:center; width:100%; padding:20px 0; font-size:clamp(15px,1.18vw,21px); font-weight:530; background:transparent; border:0; border-bottom:1px solid var(--hairline); text-align:left; color:#53665b; gap:15px; }
.plate-choices button svg { margin-left:auto; opacity:0; }
.plate-choices button span { font:13px var(--mono); color:var(--faded); }
.plate-choices button:is([aria-pressed=true],:hover) { color:var(--pine); font-weight:640; border-color:var(--pine); }
.plate-choices button[aria-pressed=true] svg { opacity:1; }
.plate-layout .prose { margin-top:24px; font-size:15px; }
.downloads { display:flex; flex-wrap:wrap; gap:8px; margin:22px 0 14px; }
.downloads a { background:#e2eade; padding:11px 15px; display:flex; gap:7px; align-items:center; border-radius:24px; font:13px var(--mono); color:var(--forest); }
.downloads a:first-child,.downloads a:hover { background:var(--pine); color:white; }
.plate-layout aside .flat-link { margin-top:19px; }
.plate-figure { grid-column:6/-1; }
.paper { border:1px solid #d7ddd3; display:grid; width:100%; background:white; height:clamp(420px,39vw,580px); place-items:center; padding:18px; position:relative; grid-template-rows:minmax(0,1fr); }
.paper img { width:100%; height:100%; object-fit:contain; display:block; animation:show-plate .4s; }
@keyframes show-plate { from { opacity:.3; } }
.paper span { position:absolute; right:9px; top:9px; display:flex; gap:7px; align-items:center; background:var(--forest); padding:8px 12px; color:white; font-size:12px; opacity:0; }
.paper:is(:focus-visible,:hover) span { opacity:1; }
.plate-figure figcaption { display:flex; gap:9px; flex-wrap:wrap; justify-content:space-between; margin-top:16px; font-size:12px; color:var(--faded); }
.archive { margin-block:var(--section) clamp(48px,5.5vw,100px); }
.archive h3 { border-bottom:2px solid var(--forest); padding-bottom:18px; }
.archive details { border-bottom:1px solid var(--hairline); }
.archive summary { display:flex; align-items:center; gap:12px; cursor:pointer; font-size:16px; padding:23px 0; font-weight:540; }
.archive summary small { margin-left:auto; font-size:12px; color:var(--faded); font-weight:460; }
.archive summary::after { content:'+'; font:20px var(--mono); color:var(--pine); }
.archive details[open] summary::after { content:'−'; }
.record { display:grid; width:min(100%,900px); padding:0 0 25px; gap:13px; font-size:14px; line-height:1.85; color:var(--faded); overflow-wrap:anywhere; }
.record a { color:var(--pine); width:fit-content; border-bottom:1px solid #7da58d; }
.record code { display:block; font:12px/1.8 var(--mono); }
.record .hash-title { font-weight:640; }
.connection { padding-top:24px; display:flex; flex-wrap:wrap; gap:15px 24px; align-items:center; font-size:13px; color:var(--pine); }
.connection code { color:var(--faded); margin-right:auto; }
.connection button { font-size:13px; }
footer { background:var(--forest); color:white; }
footer .atlas-container { display:flex; align-items:center; gap:24px; padding-block:43px; }
footer small { font:14px var(--mono); }
footer a { margin-left:auto; color:var(--lime); display:flex; gap:8px; align-items:center; font-size:14px; }
dialog { margin:auto; border:0; padding:0; width:min(96vw,1350px); height:94dvh; max-width:none; max-height:none; background:white; }
dialog::backdrop { background:#021711d6; }
dialog header { display:flex; align-items:center; height:58px; gap:16px; border-bottom:1px solid var(--hairline); padding-inline:18px; color:var(--forest); }
dialog header b { margin-right:auto; font-size:15px; }
dialog header button { background:none; border:0; padding:6px 0; }
.full-figure { height:calc(100% - 58px); overflow:auto; }
.full-figure img { width:100%; height:100%; display:block; object-fit:contain; cursor:zoom-in; }
.full-figure.enlarged img { min-width:1250px; width:175%; max-width:none; height:auto; cursor:zoom-out; }
@media(max-width:1100px) {
  .plate-layout aside { grid-column:1/6; margin-right:14px; }
}
@media(max-width:800px) {
  .plate-layout aside,.plate-figure { grid-column:1/-1; margin:0; }
  .plate-choices button { font-size:15px; padding:16px 0; }
  .plate-layout .prose { font-size:14px; margin-top:18px; }
  .plate-layout aside .flat-link { margin-top:12px; font-size:13px; }
  .downloads { margin:13px 0; }
  .paper { padding:7px; height:auto; aspect-ratio:1.16; }
  .plate-figure figcaption { margin-top:9px; font-size:11px; }
  .archive summary { font-size:14px; padding-block:18px; }
  .archive summary small { display:none; }
  .archive summary::after { margin-left:auto; }
  .connection { gap:6px 16px; }
  .connection code { flex-basis:100%; font-size:12px; }
  .record { font-size:13px; }
  footer small { display:none; }
  footer a { font-size:13px; }
  dialog header { padding-inline:10px; gap:12px; }
  dialog header b,dialog header .flat-link { font-size:12px; }
}
</style>
