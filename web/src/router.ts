import { createRouter, createWebHistory } from 'vue-router'
import OverviewView from './views/OverviewView.vue'
import AnalysisView from './views/AnalysisView.vue'
import ResultsView from './views/ResultsView.vue'

const router = createRouter({
  history: createWebHistory(),
  scrollBehavior(to, from, saved) {
    if (document.querySelector('.atlas') && (from.hash || to.hash)) {
      if (to.fullPath === from.fullPath && to.hash) {
        document.getElementById(to.hash.slice(1))?.scrollIntoView({
          behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth',
        })
      }
      return
    }
    return saved ?? (to.name !== from.name ? { top: 0 } : undefined)
  },
  routes: [
    { path: '/overview', name: 'summary', component: OverviewView, meta: { title: '项目总览', section: '项目' } },
    { path: '/impervious', name: 'impervious', component: () => import('./views/ImperviousView.vue'), meta: { title: '不透水面分类', section: '模型评价' } },
    { path: '/workbench', name: 'workbench', component: () => import('./views/WorkbenchView.vue'), meta: { title: '分析工作台', section: '工作台' } },
    { path: '/', name: 'overview', component: OverviewView, meta: { title: '项目总览', section: '工作台' } },
    { path: '/comparison', name: 'comparison', component: () => import('./views/ComparisonView.vue'), meta: { title: '算法对比', section: '模型评价', resource: 'accuracy' } },
    { path: '/map', name: 'map', component: () => import('./views/MapView.vue'), meta: { title: '时空地图', section: '空间分析' } },
    { path: '/expansion', name: 'expansion', component: AnalysisView, meta: { title: '街镇扩张', section: '空间分析', resource: 'expansion' } },
    { path: '/accuracy', name: 'accuracy', component: AnalysisView, meta: { title: '分类精度', section: '模型评价', resource: 'accuracy' } },
    { path: '/transitions', name: 'transitions', component: AnalysisView, meta: { title: '地类转移', section: '模型评价', resource: 'transitions' } },
    { path: '/drivers', name: 'drivers', component: AnalysisView, meta: { title: '驱动因素', section: '专题分析', resource: 'drivers' } },
    { path: '/multiyear', name: 'multiyear', redirect: to => ({ path: '/', hash: '#multiyear', query: to.query }) },
    { path: '/terrain', name: 'terrain', component: AnalysisView, meta: { title: '地形与洪涝', section: '专题分析', resource: 'terrain' } },
    { path: '/landscape', name: 'landscape', component: AnalysisView, meta: { title: '耕地与景观', section: '专题分析', resource: 'landscape' } },
    { path: '/policies', name: 'policies', component: AnalysisView, meta: { title: '政策叠加', section: '专题分析', resource: 'policies' } },
    { path: '/results', name: 'results', component: ResultsView, meta: { title: '成果中心', section: '项目成果' } },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})

// 导航和刷新都携带两期分析的算法选择，显式指定的模型链接优先。
router.beforeEach((to, from) => {
  const query = { ...to.query }
  for (const key of ['model', 'compare']) {
    if (from.query[key] && !query[key]) query[key] = from.query[key]
  }
  if (query.model && query.model === query.compare) query.compare = from.query.model
  if (query.model !== to.query.model || query.compare !== to.query.compare) {
    return { path: to.path, hash: to.hash, query }
  }
})

export default router
