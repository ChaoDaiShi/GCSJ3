import { onMounted, onUnmounted, ref, type Ref } from 'vue'
import { gsap } from 'gsap'
import { ScrollTrigger } from 'gsap/ScrollTrigger'

gsap.registerPlugin(ScrollTrigger)

// The cover and reading stage use the same grid. Record only the two endpoints
// on resize. During a scroll, move one sheet with a single transform.
export function useFlight(root: Ref<HTMLElement | null>, split: Ref<number>, manual: Ref<boolean>, aspect: number) {
  const progress = ref(0)
  const media = gsap.matchMedia()
  onMounted(() => {
    const element = root.value!
    const stage = element.querySelector<HTMLElement>('.scene-origin')!
    const sheet = element.querySelector<HTMLElement>('.orbital-sheet')!
    const lens = element.querySelector<HTMLElement>('.survey-lens')!
    const windowEl = element.querySelector<HTMLElement>('.scene-window')!
    const dock = element.querySelector<HTMLElement>('.scene-dock')!
    const intro = element.querySelector<HTMLElement>('.atlas-cover')!
    const text = element.querySelector<HTMLElement>('.scene-step')!
    const geography = element.querySelector<HTMLElement>('#geography')!
    const shade = element.querySelector<HTMLElement>('.cover-shade')!
    const artwork = element.querySelector<HTMLElement>('.cover-picture')!
    const title = element.querySelector<HTMLElement>('.cover-core')!
    media.add({ desktop: '(min-width: 981px) and (min-height: 660px)',
      mobile: '(max-width: 980px), (max-height: 659px)', reduce: '(prefers-reduced-motion: reduce)' }, context => {
      const animated = !context.conditions?.reduce
      const wide = context.conditions?.desktop
      const motion = wide && animated
      let width = 0, height = 0, dx = 0, dy = 0, startScale = 1, endScale = 1, tx = 0, ty = 0
      const measure = () => {
        width = stage.clientWidth
        height = stage.clientHeight
        const paper = windowEl.getBoundingClientRect()
        const anchor = dock.getBoundingClientRect()
        // Start with the real Xindu observation near the editorial lens.
        startScale = Math.max(width * 1.18, height * aspect)
        endScale = paper.width
        dx = Math.min(0, Math.max(width - startScale, (wide ? .735 : .69)*width - .602*startScale))
        dy = Math.min(0, Math.max(height - startScale/aspect, (wide ? .464 : .565)*height - .48*startScale/aspect))
        tx = paper.left
        ty = parseFloat(getComputedStyle(dock).top) + paper.top - anchor.top
        sheet.style.width = startScale + 'px'
        sheet.style.transform = 'translate3d('+dx+'px,'+dy+'px,0)'
        const radius = Math.min(width*(wide ? .119 : .19), height*(wide ? .212 : .108))
        lens.style.setProperty('--radius', radius+'px')
        setLens(width*(wide ? .739 : .728), height*(wide ? .465 : .633))
      }
      function setLens(x: number, y: number) {
        lens.style.setProperty('--lens-x', (x-dx)+'px')
        lens.style.setProperty('--lens-y', (y-dy)+'px')
      }
      function follow(e: PointerEvent) {
        if (!wide || !animated || e.pointerType !== 'mouse' || window.scrollY > height*.3) return
        const px = Math.max(-1,Math.min(1,(e.clientX / width - .74)*4))
        const py = Math.max(-1,Math.min(1,(e.clientY / height - .46)*3))
        setLens(width*(.74+px*.055), height*(.46+py*.084))
      }
      function draw(t: number) {
        const v = 1 - Math.pow(1-t, 2)
        sheet.style.transform = 'translate3d('+(dx+(tx-dx)*v)+'px,'+(dy+(ty-dy)*v)+'px,0) scale('+(1+(endScale/startScale-1)*v)+')'
        lens.style.opacity = String(Math.max(0,1-t*2.4))
        stage.style.opacity = String(Math.max(0,Math.min(1,(1-t)*8)))
        dock.style.opacity = String(Math.min(1, Math.max(0, (t-.84)*7)))
        text.style.opacity = String(Math.min(1, Math.max(0, (t-.26)*3)))
        artwork.style.opacity = String(Math.max(0,1-t*1.7))
        shade.style.opacity = String(Math.max(0,1-t*1.2))
        title.style.transform = 'translate3d(0,'+(-60*t)+'px,0)'
        progress.value = t
      }
      measure()
      if (motion) {
        ScrollTrigger.create({
          trigger: intro, start:'top top', endTrigger: geography,
          end: () => 'top ' + getComputedStyle(document.documentElement).getPropertyValue('--nav-height').trim(),
          onRefresh(self) { measure(); draw(self.progress) },
          onUpdate: self => draw(self.progress),
        })
        ScrollTrigger.create({
          trigger: text, start:'top 23%', end:'bottom 31%',
          onUpdate: self => {
            if (!manual.value) split.value = Math.round(55 - 34 * Math.sin(self.progress * Math.PI) - self.progress*5)
          },
        })
      } else {
        ScrollTrigger.addEventListener('refresh', measure)
      }
      intro.addEventListener('pointermove', follow, { passive:true })
      return () => {
        intro.removeEventListener('pointermove', follow)
        ScrollTrigger.removeEventListener('refresh', measure)
        for (const el of [stage, lens, title, text, dock, artwork, shade]) el.style.removeProperty('opacity')
        title.style.removeProperty('transform')
        progress.value = 0
      }
    }, element)
  })
  onUnmounted(() => media.revert())
  return progress
}
