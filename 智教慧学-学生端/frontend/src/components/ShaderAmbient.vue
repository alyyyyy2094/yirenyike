<script setup lang="ts">
/**
 * 通用 shader 氛围层 —— shaders.com 组件库（WebGPU）的统一封装，纯装饰。
 *
 * 设计纪律（简约高级感）：
 * - 只做"叠加的极淡光层"，永远不承载信息；父容器需 position:relative，本层 absolute 铺满；
 * - 三道降级，缺一不渲染（父容器本就有 CSS 静态底，降级 = 只是少了动效，不穿帮）：
 *   ① prefers-reduced-motion ② WebGPU 不可用（requestAdapter 探测）
 *   ③ 运行中 GPU 永久失败（Shader @unavailable 事件）；
 * - 懒加载：动态 import('shaders/vue')，只有走到渲染这一步才付出下载成本，不进主包；
 * - 页面隐藏即 pause（visibilitychange），回可见 resume（省电，与 useStudyTimer 同思路）；
 * - 深浅双主题给不同档位的极淡透明度（品牌粉在浅色下更浅）。
 */
import { computed, onMounted, onUnmounted, shallowRef, ref, watch, type Component } from 'vue'

const props = withDefaults(
  defineProps<{
    /** mesh=主页 Hero 氛围 / flow=空态流云 / leak=判定横幅扫光 / sparkle=达成星芒 / edge=核销描边流光 */
    variant: 'mesh' | 'flow' | 'leak' | 'sparkle' | 'edge'
    /** 覆盖默认透明度（0~1）；缺省按 variant + 深浅主题给极淡档 */
    opacity?: number
    /**
     * 待命开关（闪效类用）：false 时图层隐藏并暂停渲染，true 立即亮起——
     * 让父组件提前挂载完成 GPU 初始化，触发时不再吃首帧延迟。缺省 true（常驻氛围层）。
     */
    active?: boolean
  }>(),
  { active: true },
)

const ShaderHost = shallowRef<Component | null>(null)
const LayerComp = shallowRef<Component | null>(null)
/** true = 任何降级命中：不渲染 shader 层（CSS 静态底自然露出） */
const disabled = ref(false)
const shaderRef = ref<{ pause: () => void; resume: () => void } | null>(null)

// ── 主题感知（深/浅透明度分档；aly.scss 用 html.dark 切换主题） ──
const isDark = ref(document.documentElement.classList.contains('dark'))
let themeObserver: MutationObserver | null = null

const DEFAULT_OPACITY: Record<string, { dark: number; light: number }> = {
  mesh: { dark: 0.16, light: 0.07 },
  flow: { dark: 0.1, light: 0.05 },
  leak: { dark: 0.5, light: 0.4 },
  sparkle: { dark: 0.6, light: 0.5 },
  edge: { dark: 0.55, light: 0.45 },
}
const layerOpacity = computed(() => {
  if (props.opacity !== undefined) return props.opacity
  const tier = DEFAULT_OPACITY[props.variant]
  return isDark.value ? tier.dark : tier.light
})

// ── 各 variant 的图层组件与极简参数（品牌粉 + 邻近紫，动效都压到"慢而淡"） ──
type ShadersModule = typeof import('shaders/vue')
const LAYER_FACTORY: Record<string, (mod: ShadersModule) => { comp: Component; props: Record<string, unknown> }> = {
  mesh: (mod) => ({
    comp: mod.MeshGradient as Component,
    props: { colorA: '#f472b6', colorB: '#8b5cf6', count: 3, smoothness: 0.6, variation: 0.4, drift: 0.25, blendMode: 'screen' },
  }),
  flow: (mod) => ({
    comp: mod.FlowingGradient as Component,
    props: { colorA: '#f472b6', colorB: '#a78bfa', speed: 0.12, blendMode: 'screen' },
  }),
  leak: (mod) => ({
    comp: mod.LightLeak as Component,
    props: { colorA: '#f472b6', colorB: '#fbbf24', intensity: 1.2, spread: 0.7, flicker: 0.15, streaks: 2, blendMode: 'screen' },
  }),
  sparkle: (mod) => ({
    comp: mod.Sparkle as Component,
    props: { intensity: 1.0, speed: 0.9 },
  }),
  edge: (mod) => ({
    comp: mod.LightEdge as Component,
    props: { colorA: '#f472b6', colorB: '#fbbf24', intensity: 1.1, speed: 0.8, scale: 1.0, blendMode: 'screen' },
  }),
}
const layerProps = ref<Record<string, unknown>>({})

/** 待命开关合入图层 visible prop（false 时该层不渲染） */
const layerVisible = computed(() => props.active)
watch(layerVisible, (on) => {
  // 待命时暂停整个渲染循环（省电），触发时恢复
  if (!shaderRef.value) return
  if (on && !document.hidden) shaderRef.value.resume()
  else shaderRef.value.pause()
})

// 页面隐藏期间触发过 flash：回可见时若 active 已回 true 需要恢复渲染
function onVisibilityChange() {
  if (!shaderRef.value) return
  if (document.hidden) shaderRef.value.pause()
  else if (props.active) shaderRef.value.resume()
}

onMounted(async () => {
  themeObserver = new MutationObserver(() => {
    isDark.value = document.documentElement.classList.contains('dark')
  })
  themeObserver.observe(document.documentElement, { attributes: true, attributeFilter: ['class'] })

  // ① 系统减弱动效：直接静态降级。
  //    开发调试逃生口：?shader-force=1 可绕过（仅 DEV 构建），供在系统级
  //    "减弱动态效果"开启的机器上点验 shader 真实渲染效果。
  const forceDev =
    import.meta.env.DEV && new URLSearchParams(location.search).has('shader-force')
  if (!forceDev && window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    disabled.value = true
    return
  }
  // ② WebGPU 不可用：静态降级（requestAdapter 探测，比裸 'gpu' in navigator 更诚实）
  try {
    const gpu = (navigator as Navigator & { gpu?: { requestAdapter: () => Promise<unknown> } }).gpu
    if (!gpu || !(await gpu.requestAdapter())) {
      disabled.value = true
      return
    }
  } catch {
    disabled.value = true
    return
  }
  // ③ 懒加载库与图层
  try {
    const mod = await import('shaders/vue')
    const factory = LAYER_FACTORY[props.variant]
    ShaderHost.value = mod.Shader as Component
    LayerComp.value = factory(mod).comp
    layerProps.value = { ...factory(mod).props, visible: layerVisible.value }
  } catch (err) {
    console.warn('shader 氛围层加载失败，走静态降级:', err)
    disabled.value = true
  }
})

onMounted(() => document.addEventListener('visibilitychange', onVisibilityChange))
onUnmounted(() => {
  document.removeEventListener('visibilitychange', onVisibilityChange)
  themeObserver?.disconnect()
})
</script>

<template>
  <div v-if="!disabled && ShaderHost && LayerComp" class="shader-ambient" aria-hidden="true">
    <component
      :is="ShaderHost"
      ref="shaderRef"
      :disable-telemetry="true"
      @unavailable="disabled = true"
    >
      <component
        :is="LayerComp"
        :opacity="layerOpacity"
        :visible="layerVisible"
        v-bind="layerProps"
      />
    </component>
  </div>
</template>

<style scoped lang="scss">
/* 纯装饰层：铺满父容器、不吃事件、贴父容器圆角；父容器需 position:relative */
.shader-ambient {
  position: absolute;
  inset: 0;
  overflow: hidden;
  border-radius: inherit;
  pointer-events: none;
  z-index: 0;
}
</style>
