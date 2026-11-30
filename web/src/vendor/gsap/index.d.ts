export const gsap: {
  fromTo(target: Element, from: object, to: object): { kill(): void }
  killTweensOf(target: Element): void
}
