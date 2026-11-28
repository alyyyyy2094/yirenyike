<script setup lang="ts">
import { computed, ref, useId } from 'vue'
import { useResizeObserver } from '@vueuse/core'
import type { CanvasNode, CanvasLink } from './structureCanvas'

const props = defineProps<{
  nodes: CanvasNode[]
  links: CanvasLink[]
  directed: boolean
  weighted: boolean
  anchor: string
  anchorLabel: string
  goal?: string
  selectedNode: string
  selectedLink: number | null
  source: string
  disabled: boolean
}>()
const emit = defineEmits<{
  move: [id: string, x: number, y: number]
  selectNode: [id: string]
  selectLink: [id: number]
  clear: []
}>()

const surface = ref<HTMLElement>()
const marker = useId()
const size = ref({ width: 0, height: 0 })
const inset = 24
const radius = 18
const drag = ref<{ pointer: number; id: string; clientX: number; clientY: number; x: number; y: number; moved: boolean }>()
let ignoreClick = ''
useResizeObserver(surface, ([entry]) => {
  const { width, height } = entry.contentRect
  size.value = { width, height }
})

const span = computed(() => ({
  width: Math.max(1, size.value.width - inset * 2),
  height: Math.max(1, size.value.height - inset * 2),
}))
const positions = computed(() => new Map(props.nodes.map(node => [node.id, {
  x: inset + node.x * span.value.width,
  y: inset + node.y * span.value.height,
}])))

const lines = computed(() => props.links.map(link => {
  const source = positions.value.get(link.source)!
  const target = positions.value.get(link.target)!
  const dx = target.x - source.x
  const dy = target.y - source.y
  const distance = Math.hypot(dx, dy)
  const vx = distance > 0 ? dx / distance : 0
  const vy = distance > 0 ? dy / distance : -1
  const reverse = props.links.some(other => other.source === link.target && other.target === link.source)
  const offset = reverse ? 8 : 0
  const gap = Math.min(distance / 2, radius)
  const label = link.side ? (link.side === 'left' ? '左' : '右') : (props.weighted ? link.weight : '')
  return {
    ...link, label,
    x1: source.x + vx * gap - vy * offset,
    y1: source.y + vy * gap + vx * offset,
    x2: target.x - vx * gap - vy * offset,
    y2: target.y - vy * gap + vx * offset,
    midX: (source.x + target.x) / 2 - vy * (offset + 10),
    midY: (source.y + target.y) / 2 + vx * (offset + 10),
  }
}))

function move(id: string, x: number, y: number) {
  if (!props.disabled) emit('move', id, Math.min(1, Math.max(0, x)), Math.min(1, Math.max(0, y)))
}

function startDrag(event: PointerEvent, node: CanvasNode) {
  if (props.disabled || event.button !== 0 || drag.value) return
  ignoreClick = ''
  drag.value = {
    pointer: event.pointerId, id: node.id, clientX: event.clientX, clientY: event.clientY,
    x: node.x, y: node.y, moved: false,
  }
  const button = event.currentTarget as HTMLButtonElement
  button.setPointerCapture(event.pointerId)
}

function dragTo(event: PointerEvent) {
  const current = drag.value
  if (!current || current.pointer !== event.pointerId || props.disabled) return
  const dx = event.clientX - current.clientX
  const dy = event.clientY - current.clientY
  if (!current.moved && Math.hypot(dx, dy) < 4) return
  current.moved = true
  move(current.id, current.x + dx / span.value.width, current.y + dy / span.value.height)
}

function stopDrag(event: PointerEvent) {
  if (drag.value?.pointer !== event.pointerId) return
  if (drag.value.moved) ignoreClick = drag.value.id
  drag.value = undefined
}

function selectNode(event: MouseEvent, id: string) {
  if (event.detail && ignoreClick === id) {
    ignoreClick = ''
    return
  }
  emit('selectNode', id)
}

const directions: Record<string, [number, number]> = {
  ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1],
}

function keyMove(event: KeyboardEvent, node: CanvasNode) {
  const direction = directions[event.key]
  if (!direction) return
  event.preventDefault()
  move(node.id, node.x + direction[0] * 12 / span.value.width, node.y + direction[1] * 12 / span.value.height)
}
</script>

<template>
  <div ref="surface" class="canvas-surface" role="group" aria-label="结构画布" @click.self="!disabled && emit('clear')">
    <p v-if="!nodes.length" class="canvas-empty">添加一个节点开始绘制</p>
    <svg v-if="size.width" class="canvas-links" role="group" aria-label="连线" :width="size.width" :height="size.height">
      <defs>
        <marker :id="marker" markerUnits="userSpaceOnUse" markerWidth="8" markerHeight="8"
          refX="8" refY="4" orient="auto">
          <path d="M0 0L8 4L0 8Z" fill="context-stroke" />
        </marker>
      </defs>
      <g v-for="line in lines" :key="line.id" class="canvas-link"
        :class="{ selected: selectedLink === line.id }" role="button"
        :tabindex="disabled ? -1 : 0" :aria-disabled="disabled"
        :aria-label="`${line.source}${directed ? ' 指向 ' : ' 连接 '}${line.target}${line.label ? `，${line.label}` : ''}`"
        :aria-pressed="selectedLink === line.id"
        @click="emit('selectLink', line.id)" @keydown.enter.prevent="emit('selectLink', line.id)"
        @keydown.space.prevent="emit('selectLink', line.id)">
        <line class="link-stroke" :x1="line.x1" :y1="line.y1" :x2="line.x2" :y2="line.y2"
          :marker-end="directed ? `url(#${marker})` : undefined" />
        <line class="link-hit" :x1="line.x1" :y1="line.y1" :x2="line.x2" :y2="line.y2" />
        <text v-if="line.label" :x="line.midX" :y="line.midY" text-anchor="middle"
          dominant-baseline="central">{{ line.label }}</text>
      </g>
    </svg>
    <button v-for="node in nodes" :key="node.id" type="button" class="canvas-node"
      :class="{ selected: selectedNode === node.id, source: source === node.id, anchor: anchor === node.id, dragging: drag?.id === node.id }"
      :style="{ left: `${positions.get(node.id)?.x}px`, top: `${positions.get(node.id)?.y}px` }"
      :aria-label="`节点 ${node.id}`" :aria-pressed="selectedNode === node.id"
      :disabled="disabled" @click="selectNode($event, node.id)"
      @pointerdown="startDrag($event, node)" @pointermove="dragTo" @pointerup="stopDrag"
      @pointercancel="stopDrag" @lostpointercapture="stopDrag" @keydown="keyMove($event, node)">
      {{ node.id }}
      <span v-if="anchor === node.id || goal === node.id" class="node-badge" aria-hidden="true">
        {{ anchor === node.id && goal === node.id ? '起/终' : anchor === node.id ? anchorLabel : '终' }}
      </span>
    </button>
  </div>
</template>

<style scoped>
.canvas-surface {
  --canvas-color: var(--color-primary, #ec4899);
  position: relative;
  min-width: 0;
  height: clamp(250px, 48dvh, 400px);
  overflow: hidden;
  box-shadow: inset 0 0 0 1px var(--bg-divider);
  border-radius: 12px;
  background-color: var(--bg-content);
  background-image: radial-gradient(var(--bg-divider) 1px, transparent 1px);
  background-size: 18px 18px;
}
.canvas-empty {
  position: absolute;
  inset: 0;
  display: grid;
  place-items: center;
  margin: 0;
  pointer-events: none;
  color: var(--text-secondary);
}
.canvas-links { position: absolute; inset: 0; pointer-events: none; }
.canvas-link { cursor: pointer; outline: none; }
.link-stroke { stroke: var(--text-secondary); stroke-width: 2; }
.link-hit { stroke: transparent; stroke-width: 22; pointer-events: stroke; }
.canvas-link text {
  fill: var(--text-primary);
  stroke: var(--bg-content);
  stroke-width: 4px;
  paint-order: stroke;
  font-size: 12px;
  font-weight: 600;
  pointer-events: all;
}
.canvas-link.selected .link-stroke, .canvas-link:hover .link-stroke, .canvas-link:focus-visible .link-stroke {
  stroke: var(--canvas-color);
  stroke-width: 3;
}
.canvas-node {
  position: absolute;
  display: grid;
  place-items: center;
  width: 36px;
  height: 36px;
  padding: 0;
  border: 1.5px solid var(--text-secondary);
  border-radius: 50%;
  transform: translate(-50%, -50%);
  background: var(--bg-secondary);
  color: var(--text-primary);
  font: inherit;
  font-size: 14px;
  font-weight: 700;
  cursor: grab;
  touch-action: none;
  user-select: none;
}
.canvas-node.selected, .canvas-node.anchor { border-color: var(--canvas-color); }
.canvas-node.selected, .canvas-node.source {
  z-index: 1;
  box-shadow: 0 0 0 3px var(--accent-soft, #f5c2e744);
}
.canvas-node.source { outline: 2px dashed var(--canvas-color); outline-offset: 3px; }
.canvas-node.dragging { z-index: 2; cursor: grabbing; }
.canvas-node:focus-visible { outline: 2px solid var(--canvas-color); outline-offset: 3px; }
.node-badge {
  position: absolute;
  top: -5px;
  right: -7px;
  color: var(--text-primary);
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  border-radius: 5px;
  padding: 0 3px;
  font-size: 10px;
  pointer-events: none;
}
</style>
