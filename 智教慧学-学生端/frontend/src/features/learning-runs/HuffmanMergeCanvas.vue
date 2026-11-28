<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import DraggableCanvasCard from './DraggableCanvasCard.vue'

const props = defineProps<{ weights: number[]; disabled?: boolean }>()
interface Node {
  id: number
  label: string
  weight: number
}
const candidates = ref<Node[]>([])
const history = ref<{ left: Node; right: Node; parent: Node }[]>([])
const area = ref<HTMLElement>()
const selected = ref<number>()
const target = ref<number>()
const error = ref('')
const ordered = computed(() => [...candidates.value].sort((a, b) => a.weight - b.weight || a.id - b.id))

function reset() {
  candidates.value = props.weights.map((weight, index) => ({ id: index, label: String.fromCharCode(65 + index), weight }))
  history.value = []
  selected.value = undefined
  error.value = ''
}
watch(() => props.weights.join(','), reset, { immediate: true })

function hit({ x, y }: { x: number; y: number }) {
  const card = document.elementFromPoint(x, y)?.closest<HTMLElement>('[data-huffman-node]')
  return card && area.value?.contains(card) ? Number(card.dataset.huffmanNode) : undefined
}

function merge(from: number, to: number) {
  if (from === to || props.disabled) return
  const [left, right] = ordered.value
  if (!right) return
  if (![from, to].includes(left.id) || ![from, to].includes(right.id)) {
    error.value = '请选择权值最小的两项，同权值时先取较早入队的。'
    return
  }
  const parent = { id: props.weights.length + history.value.length, label: `${left.label}${right.label}`, weight: left.weight + right.weight }
  candidates.value = [...candidates.value.filter(item => item.id !== from && item.id !== to), parent]
  history.value.push({ left, right, parent })
  selected.value = undefined
  error.value = ''
}

function select(id: number) {
  if (selected.value !== undefined && selected.value !== id) {
    const from = selected.value
    selected.value = undefined
    merge(from, id)
  } else {
    selected.value = selected.value === id ? undefined : id
    error.value = ''
  }
}

function drop(id: number, point: { x: number; y: number }) {
  const destination = hit(point)
  target.value = undefined
  if (destination !== undefined) merge(id, destination)
}
</script>

<template>
  <section class="merge-canvas" aria-label="哈夫曼合并">
    <header><strong>合并权值</strong>
      <button v-if="history.length" type="button" :disabled="disabled" @click="reset">重新合并</button>
    </header>
    <p v-if="ordered.length > 1">拖一张卡片到另一张上，合并权值最小的两项。也可以依次点选。</p>
    <div ref="area" class="merge-candidates">
      <DraggableCanvasCard v-for="item in ordered" :key="item.id" :data-huffman-node="item.id"
        :label="`${item.label} · ${item.weight}`" :aria-pressed="selected === item.id"
        :class="{ 'merge-target': item.id === target }" :disabled="disabled || ordered.length < 2"
        @select="select(item.id)" @drag="target = hit($event)" @drop="drop(item.id, $event)" @cancel="target = undefined" />
    </div>
    <ol v-if="history.length" class="merges" aria-label="已合并的权值">
      <li v-for="{ left, right, parent } in history" :key="parent.id">
        {{ left.label }}（{{ left.weight }}）＋{{ right.label }}（{{ right.weight }}）→ {{ parent.label }}（{{ parent.weight }}）
      </li>
    </ol>
    <p v-if="error" class="merge-error" role="alert">{{ error }}</p>
  </section>
</template>

<style scoped>
.merge-canvas { display: grid; gap: 7px; padding: 9px; border: 1px solid var(--bg-divider); border-radius: 9px; }
header, .merge-candidates { display: flex; flex-wrap: wrap; align-items: center; gap: 7px; }
p { margin: 0; color: var(--text-secondary); }
.merge-error { color: var(--red); }
.merges { display: grid; gap: 3px; margin: 0; padding-inline-start: 22px; }
.merge-target { border-color: var(--color-primary); }
header button { padding: 4px 8px; border: 1px solid var(--bg-divider); border-radius: 6px; background: transparent; color: inherit; font: inherit; }
</style>
