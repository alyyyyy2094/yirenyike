import { ref, watch, type ObjectDirective } from 'vue'
import { usePreferredReducedMotion } from '@vueuse/core'

const systemMotion = usePreferredReducedMotion()
const key = 'student-reduce-motion'
export const quietMode = ref(false)
try { quietMode.value = localStorage.getItem(key) === '1' } catch { /* 隐私模式只在本页生效 */ }
watch(quietMode, value => {
  if (typeof document === 'undefined') return
  document.documentElement.toggleAttribute('data-quiet', value)
  try { localStorage.setItem(key, value ? '1' : '0') } catch { /* 存储不可用 */ }
}, { immediate: true })

export function allowsMotion() {
  return !quietMode.value && systemMotion.value !== 'reduce'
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
