import { gsap } from './vendor/gsap/index.js'
export const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)')

export function animateIn(element: Element, done?: () => void) {
  gsap.killTweensOf(element)
  if (reducedMotion.matches) {
    done?.()
    return
  }
  gsap.fromTo(element, { opacity: 0.75, y: 11 }, {
    opacity: 1, y: 0, duration: 0.34, ease: 'power2.out',
    clearProps: 'opacity,transform', onComplete: done,
  })
}

export function cancelMotion(element: Element) {
  gsap.killTweensOf(element)
  if (element instanceof HTMLElement) {
    element.style.removeProperty('opacity')
    element.style.removeProperty('transform')
  }
}

export function animateOut(element: Element, done: () => void) {
  gsap.killTweensOf(element)
  if (reducedMotion.matches) {
    done()
    return
  }
  gsap.fromTo(element, { opacity: 1, y: 0 }, {
    opacity: 0.28, y: -5, duration: 0.13, ease: 'power1.in', onComplete: done,
  })
}
