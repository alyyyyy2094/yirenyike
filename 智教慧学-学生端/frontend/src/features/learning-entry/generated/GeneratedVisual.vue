<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { GeneratedScene } from '../lesson/layout'
import { buildSandboxDocument, clampVisualHeight, isGeneratedHtmlValid } from './sandboxDocument'

const props = defineProps<{
  scene: GeneratedScene
  active: boolean
}>()
const emit = defineEmits<{ toggle: [] }>()

function newChannel() {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') return crypto.randomUUID()
  return `${Date.now()}-${Math.random().toString(16).slice(2)}`
}

const channel = newChannel()
const iframe = ref<HTMLIFrameElement>()
const height = ref(clampVisualHeight(props.scene.height))

const valid = computed(() => isGeneratedHtmlValid(props.scene.html))
const theme = (() => (typeof document !== 'undefined' ? document.documentElement.dataset.theme || 'light' : 'light'))()
const sandboxDocument = computed(() => (
  valid.value ? buildSandboxDocument(props.scene.html, { channel, theme }) : ''
))

function onMessage(event: MessageEvent) {
  if (!props.active || !iframe.value || event.source !== iframe.value.contentWindow) return
  const data = event.data as Record<string, unknown> | null
  if (!data || data.channel !== channel) return
  if (data.type === 'ready') {
    height.value = clampVisualHeight(props.scene.height)
    return
  }
  if (data.type === 'resize' && typeof data.height === 'number') {
    height.value = clampVisualHeight(data.height)
  }
}

function toggle() {
  emit('toggle')
}

watch(() => props.scene.height, value => { height.value = clampVisualHeight(value) })
onMounted(() => window.addEventListener('message', onMessage))
onBeforeUnmount(() => window.removeEventListener('message', onMessage))
</script>

<template>
  <section class="generated-visual">
    <button type="button" class="generated-entry" :aria-expanded="active" @click="toggle">
      <span class="generated-title">{{ scene.title }}</span>
      <span v-if="scene.illustrative" class="generated-badge">示意</span>
      <span class="generated-toggle">{{ active ? '收起' : '展开' }}</span>
    </button>
    <div v-if="active" class="generated-frame" :style="{ height: height + 'px' }">
      <iframe
        v-if="valid"
        ref="iframe"
        sandbox="allow-scripts"
        referrerpolicy="no-referrer"
        loading="lazy"
        :title="scene.title"
        :srcdoc="sandboxDocument"
      />
      <p v-else class="generated-error">互动图内容不可用。</p>
    </div>
  </section>
</template>

<style scoped>
.generated-visual { margin: 12px 0 16px; border: 1px solid var(--border-subtle); border-radius: 12px; background: var(--bg-secondary); overflow: hidden; }
.generated-entry { width: 100%; display: flex; align-items: center; gap: 8px; padding: 9px 12px; border: 0; background: transparent; color: var(--text-primary); font: 600 14px/1.5 var(--font-sans); text-align: left; cursor: pointer; }
.generated-entry:hover { background: var(--accent-soft); }
.generated-title { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.generated-badge { flex: 0 0 auto; padding: 1px 6px; border-radius: 999px; font-size: 11px; color: var(--orange); background: var(--bg-content); }
.generated-toggle { flex: 0 0 auto; color: var(--color-primary); font-size: 12px; }
.generated-frame { border-top: 1px solid var(--border-subtle); background: var(--bg-primary); }
.generated-frame iframe { display: block; width: 100%; height: 100%; border: 0; background: transparent; }
.generated-error { margin: 0; padding: 14px; color: var(--text-secondary); font-size: 13px; }
</style>
