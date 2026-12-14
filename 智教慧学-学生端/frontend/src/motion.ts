import { computed, ref, watch, type ObjectDirective } from 'vue'
import { usePreferredReducedMotion } from '@vueuse/core'

export const systemMotion = usePreferredReducedMotion()
const key = 'student-reduce-motion'
export const motionChoices = [
  { value: 'auto', label: '跟随系统' },
  { value: 'full', label: '完整动效' },
  { value: 'off', label: '关闭动效' },
] as const
type MotionMode = typeof motionChoices[number]['value']
function initialMode(): MotionMode {
  try {
    const saved = localStorage.getItem(key)
    if (saved === '1' || saved === 'off') return 'off'
    if (saved === 'full') return 'full'
  } catch { /* 隐私模式只在本页生效 */ }
  return 'auto'
}

export const motionMode = ref<MotionMode>(initialMode())
export const quietMode = computed(() => motionMode.value === 'off'
  || (motionMode.value === 'auto' && systemMotion.value === 'reduce'))

watch(quietMode, quiet => {
  if (typeof document !== 'undefined') document.documentElement.toggleAttribute('data-quiet', quiet)
}, { immediate: true, flush: 'sync' })
watch(motionMode, mode => {
  try { localStorage.setItem(key, mode) } catch { /* 存储不可用 */ }
})

export function allowsMotion() {
  return !quietMode.value
}

// 仅移动选中项的装饰层，保持链接、文字与键盘焦点原位。
const indicator = (root: HTMLElement) =>
  root.querySelector<HTMLElement>('.active, [aria-current="page"]')
const previous = new WeakMap<HTMLElement, HTMLElement>()
export const vIndicator: ObjectDirective<HTMLElement> = {
  mounted(root) {
    const item = indicator(root)
    if (item) previous.set(root, item)
  },
  updated(root) {
    const from = previous.get(root)
    const to = indicator(root)
    if (to) previous.set(root, to)
    else previous.delete(root)
    if (!from || !to || from === to || !from.isConnected || !to.animate || !allowsMotion()) return
    const a = from.getBoundingClientRect()
    const b = to.getBoundingClientRect()
    if (!a.width || !b.width || !b.height || typeof KeyframeEffect === 'undefined'
      || !('pseudoElement' in KeyframeEffect.prototype)) return
    const x = a.left - b.left + (a.width - b.width) / 2
    const y = a.top - b.top + (a.height - b.height) / 2
    to.animate([
      { transform: `translate(${x}px, ${y}px) scale(${a.width / b.width}, ${a.height / b.height})` },
      { transform: 'none' },
    ], { pseudoElement: '::after', duration: 285, easing: 'cubic-bezier(.22,.9,.3,1.08)' })
  },
}
