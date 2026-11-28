<script setup lang="ts">
import { ref } from 'vue'

const props = defineProps<{ label: string; disabled?: boolean }>()
const emit = defineEmits<{
  select: []
  drag: [point: { x: number; y: number; dx: number }]
  drop: [point: { x: number; y: number }]
  cancel: []
}>()
let gesture: { pointerId: number; x: number; y: number } | undefined
let ignoreClick = false
const ghost = ref<{ x: number; y: number }>()

function start(event: PointerEvent) {
  if (props.disabled || event.button !== 0 || gesture) return
  ignoreClick = false
  gesture = { pointerId: event.pointerId, x: event.clientX, y: event.clientY }
  const button = event.currentTarget as HTMLButtonElement
  button.setPointerCapture(event.pointerId)
}

function drag(event: PointerEvent) {
  if (gesture?.pointerId !== event.pointerId || props.disabled) return
  const point = { x: event.clientX, y: event.clientY }
  if (!ghost.value && Math.hypot(point.x - gesture.x, point.y - gesture.y) < 5) return
  ghost.value = point
  emit('drag', { ...point, dx: point.x - gesture.x })
}

function end(event: PointerEvent, dropped = false) {
  if (gesture?.pointerId !== event.pointerId) return
  gesture = undefined
  if (!ghost.value) return
  ghost.value = undefined
  ignoreClick = true
  if (dropped && !props.disabled) emit('drop', { x: event.clientX, y: event.clientY })
  else emit('cancel')
}

function select(event: MouseEvent) {
  if (!ignoreClick || !event.detail) emit('select')
  ignoreClick = false
}
</script>

<template>
  <button type="button" class="drag-card" :class="{ dragging: ghost }" :disabled="disabled"
    @pointerdown="start" @pointermove="drag" @pointerup="end($event, true)"
    @pointercancel="end($event)" @lostpointercapture="end($event)" @click="select">
    <slot>{{ label }}</slot>
    <span v-if="ghost" class="drag-ghost" aria-hidden="true"
      :style="{ left: `${ghost.x}px`, top: `${ghost.y}px` }">{{ label }}</span>
  </button>
</template>

<style scoped>
.drag-card {
  position: relative;
  min-width: 39px;
  min-height: 42px;
  display: inline-grid;
  place-content: center;
  justify-items: center;
  gap: 2px;
  padding: 4px 8px;
  border: 1px solid var(--bg-divider);
  border-radius: 8px;
  background: var(--bg-container);
  color: var(--text-primary);
  font: inherit;
  cursor: grab;
  touch-action: none;
  user-select: none;
}
.drag-card[aria-pressed="true"] { border-color: var(--color-primary); background: var(--accent-soft); }
.drag-card.dragging { cursor: grabbing; border-style: dashed; }
.drag-card:disabled { opacity: .5; cursor: default; }
.drag-ghost {
  position: fixed;
  z-index: 5;
  pointer-events: none;
  transform: translate(-50%, calc(-100% - 8px));
  padding: 6px 10px;
  border: 1px solid var(--color-primary);
  border-radius: 8px;
  background: var(--bg-container);
  box-shadow: 0 4px 16px #0003;
  white-space: nowrap;
}
</style>
