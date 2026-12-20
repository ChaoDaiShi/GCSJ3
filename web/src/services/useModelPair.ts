import { computed, ref, watch, type ComputedRef } from 'vue'

// 切换年份、网格或拒判口径时，尽量保留当前选择，同时保证两侧都有可用且不同的方案。
export function useModelPair(choices: ComputedRef<string[]>, preferred: [string, string]) {
  const left = ref(preferred[0])
  const right = ref(preferred[1])
  const selected = computed(() => [left.value, right.value].filter(Boolean))

  watch(choices, ids => {
    const pick = (key: string, except: string) =>
      [key, ...preferred, ...ids].find(id => id !== except && ids.includes(id)) ?? ''
    if (!ids.includes(left.value)) left.value = pick(left.value, ids.length > 1 ? right.value : '')
    right.value = pick(right.value, left.value)
  }, { immediate: true, flush: 'sync' })

  function choose(side: number, id: string) {
    const [target, opposite] = side === 0 ? [left, right] : [right, left]
    if (opposite.value === id) opposite.value = target.value
    target.value = id
  }

  return { selected, choose }
}
