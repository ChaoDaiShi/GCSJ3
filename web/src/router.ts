import { createRouter, createWebHistory } from 'vue-router'
import OverviewView from './views/OverviewView.vue'

export default createRouter({
  history: createWebHistory(),
  scrollBehavior(to, from, saved) {
    return saved ?? (to.name !== from.name ? { top: 0 } : undefined)
  },
  routes: [
    { path: '/', name: 'overview', component: OverviewView, meta: { title: '项目总览', section: '工作台' } },
    { path: '/comparison', name: 'comparison', component: () => import('./views/ComparisonView.vue'), meta: { title: '分析工作台', section: '工作台' } },
    { path: '/map', name: 'map', component: () => import('./views/MapView.vue'), meta: { title: '时空地图', section: '空间分析' } },
    { path: '/expansion', redirect: { name: 'comparison', query: { tab: 'expansion' } } },
    { path: '/accuracy', redirect: { name: 'comparison', query: { tab: 'accuracy' } } },
    { path: '/drivers', redirect: { name: 'comparison', query: { tab: 'drivers' } } },
    { path: '/:resource(transitions|terrain|landscape|policies)', redirect: { name: 'results' } },
    { path: '/results', name: 'results', component: () => import('./views/ResultsView.vue'), meta: { title: '成果中心', section: '项目成果' } },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})
