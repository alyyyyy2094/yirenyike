<script setup lang="ts">
import { computed } from 'vue'
import DraggableCanvasCard from './DraggableCanvasCard.vue'

const props = defineProps<{
  text: string
  pattern: string
  offset: number
  textIndex?: number | null
  patternIndex?: number | null
  editable?: boolean
  disabled?: boolean
}>()
const emit = defineEmits<{ shift: [offset: number] }>()
const cell = 34
const textChars = computed(() => Array.from(props.text))
const patternChars = computed(() => Array.from(props.pattern))
const maxOffset = computed(() => Math.max(0, textChars.value.length - 1))
const width = computed(() => Math.max(textChars.value.length, props.offset + patternChars.value.length))
const shown = computed(() => width.value > 0)
let dragStart: number | undefined

function shift(value: number) {
  emit('shift', Math.max(0, Math.min(maxOffset.value, value)))
}

function drag(dx: number) {
  dragStart ??= props.offset
  shift(dragStart + Math.round(dx / cell))
}
</script>

<template>
  <section v-if="shown" class="kmp-alignment" aria-label="主串与模式串对齐">
    <div v-if="editable && patternChars.length" class="shift-tools">
      <DraggableCanvasCard label="拖动模式串" :disabled="disabled || !maxOffset"
        @drag="drag($event.dx)" @drop="dragStart = undefined" @cancel="dragStart = undefined"
        @keydown.left.prevent="shift(offset - 1)" @keydown.right.prevent="shift(offset + 1)" />
      <span>对齐下标 {{ offset }}</span>
    </div>
    <div class="kmp-scroll" tabindex="0" aria-label="对齐字符格">
      <div class="kmp-grid" :style="{ gridTemplateColumns: `repeat(${width}, ${cell}px)` }">
        <span v-for="(char, i) in textChars" :key="`text-${i}`" class="char"
          :class="{ current: i === textIndex }" :style="{ gridColumn: i + 1, gridRow: 1 }">{{ char }}</span>
        <span v-for="(char, j) in patternChars" :key="`pattern-${j}`" class="char pattern"
          :class="{ current: j === patternIndex, mismatch: editable && textChars[offset + j] !== char }"
          :style="{ gridColumn: offset + j + 1, gridRow: 2 }">{{ char }}</span>
      </div>
    </div>
  </section>
</template>

<style scoped>
.kmp-alignment { display: grid; gap: 6px; min-width: 0; }
.shift-tools { display: flex; align-items: center; gap: 8px; color: var(--text-secondary); }
.kmp-scroll { overflow-x: auto; padding: 4px; }
.kmp-grid { display: grid; grid-auto-rows: 32px; width: max-content; }
.char { display: grid; place-items: center; margin: 2px; border: 1px solid var(--bg-divider); border-radius: 5px; white-space: pre; }
.pattern { background: var(--accent-soft); }
.char.current { border-color: var(--color-primary); }
.char.mismatch { background: transparent; color: var(--text-secondary); border-style: dashed; }
</style>
