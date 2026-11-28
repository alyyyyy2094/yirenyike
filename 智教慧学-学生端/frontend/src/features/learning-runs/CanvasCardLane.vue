<script setup lang="ts">
import { nextTick, ref } from 'vue'
import DraggableCanvasCard from './DraggableCanvasCard.vue'

const props = defineProps<{
  items: { id: number; label: string; detail?: string }[]
  title: string
  empty: string
  selected: number | null
  linked?: boolean
  indexed?: boolean
  disabled?: boolean
}>()
const emit = defineEmits<{
  select: [id: number]
  move: [id: number, beforeIndex: number]
  paste: [event: ClipboardEvent]
}>()
const lane = ref<HTMLElement>()
const target = ref<number | null>(null)

function hit(point: { x: number; y: number }): number | null {
  const rect = lane.value?.getBoundingClientRect()
  if (!rect || point.x < rect.left || point.x > rect.right || point.y < rect.top || point.y > rect.bottom) return null
  const cards = lane.value!.querySelectorAll<HTMLElement>('[data-lane-card]')
  let nearest = null
  let distance = Infinity
  for (const card of cards) {
    const bounds = card.getBoundingClientRect()
    const current = Math.hypot(point.x - (bounds.left + bounds.width / 2), point.y - (bounds.top + bounds.height / 2))
    if (current < distance) {
      distance = current
      nearest = Number(card.dataset.laneCard)
    }
  }
  return nearest
}

function drop(id: number, point: { x: number; y: number }) {
  const destination = hit(point)
  target.value = null
  if (destination !== null) emit('move', id, destination)
}

function keyboardMove(id: number, index: number, movement: number) {
  if (!props.disabled && index + movement >= 0 && index + movement < props.items.length) {
    const destination = index + movement
    emit('move', id, destination)
    void nextTick(() => lane.value?.querySelector<HTMLElement>(`[data-lane-card="${destination}"]`)?.focus({ preventScroll: true }))
  }
}
</script>

<template>
  <section class="card-lane" role="group" :aria-label="title" @paste="emit('paste', $event)">
    <div class="lane-heading"><strong>{{ title }}</strong><slot name="tools" /></div>
    <div ref="lane" class="lane-items">
      <span v-if="!items.length" class="lane-empty">{{ empty }}</span>
      <span v-if="linked && items.length" class="lane-link">head →</span>
      <template v-for="(item, index) in items" :key="item.id">
        <DraggableCanvasCard :label="item.label" :data-lane-card="index" :disabled="disabled"
          :class="{ 'drop-target': index === target }"
          :aria-label="`${title}第 ${index + 1} 张：${item.label}`" :aria-pressed="item.id === selected"
          @select="emit('select', item.id)" @drag="target = hit($event)" @drop="drop(item.id, $event)"
          @cancel="target = null" @keydown.left.prevent="keyboardMove(item.id, index, -1)"
          @keydown.right.prevent="keyboardMove(item.id, index, 1)">
          <small v-if="item.detail || indexed">{{ item.detail || index }}</small>
          <span class="lane-value">{{ item.label }}</span>
        </DraggableCanvasCard>
        <span v-if="linked" class="lane-link" aria-hidden="true">→</span>
      </template>
      <span v-if="linked && items.length" class="lane-link">NULL</span>
    </div>
  </section>
</template>

<style scoped>
.card-lane { display: grid; gap: 6px; min-width: 0; }
.lane-heading { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.lane-items {
  display: flex;
  flex-wrap: wrap;
  align-content: flex-start;
  align-items: center;
  gap: 8px;
  min-height: 66px;
  padding: 10px;
  border: 1px solid var(--bg-divider);
  border-radius: 10px;
  background-color: var(--bg-content);
  background-image: radial-gradient(var(--bg-divider) 1px, transparent 1px);
  background-size: 16px 16px;
}
.lane-value { max-width: 13ch; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.lane-empty, .lane-link, small { color: var(--text-secondary); }
.drop-target { border-color: var(--color-primary); box-shadow: 0 0 0 2px var(--accent-soft); }
</style>
