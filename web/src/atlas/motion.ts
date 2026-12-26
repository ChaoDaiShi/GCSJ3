import { gsap } from 'gsap'
import { ScrollTrigger } from 'gsap/ScrollTrigger'
import { watch, type Ref } from 'vue'

gsap.registerPlugin(ScrollTrigger)

// 仅观察页面的原生滚动。鼠标、键盘与触屏使用同一阅读顺序。
export function useChapters(el: Ref<HTMLElement | null>) {
  watch(el, (root, _, onCleanup) => {
    if (!root) return
    const media = gsap.matchMedia()
    media.add('(prefers-reduced-motion: no-preference)', () => {
      const q = gsap.utils.selector(root)
      gsap.from(q('[data-opening]'), { y: 21, opacity: 0, duration: .85, stagger: .085,
        clearProps: 'opacity,transform', ease: 'power3.out' })
      gsap.to(q('.cover-picture'), { yPercent: 10, ease: 'none',
        scrollTrigger: { trigger: root.querySelector('.atlas-cover'), start: 'top top', end: 'bottom top', scrub: .5 } })
      q('[data-reveal]').forEach(section => {
        gsap.from(section, { y: 20, opacity: .1, ease: 'power2.out', duration: .65, clearProps: 'opacity,transform',
          scrollTrigger: { trigger: section, start: 'top 94%', once: true } })
      })
      q('[data-draw]').forEach(graph => {
        gsap.fromTo(graph, { clipPath: 'inset(0 100% 0 0)' }, { clipPath: 'inset(0 0% 0 0)', ease: 'none',
          scrollTrigger: { trigger: graph, start: 'top 93%', end: 'top 57%', scrub: .4, once: true } })
      })
    }, root)
    const sync = new ResizeObserver(() => ScrollTrigger.refresh())
    sync.observe(root)
    onCleanup(() => { sync.disconnect(); media.revert() })
    document.fonts.ready.then(() => { if (el.value) ScrollTrigger.refresh() })
  }, { flush: 'post' })
}
