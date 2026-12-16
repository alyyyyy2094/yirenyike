<script setup lang="ts">
import { ref } from 'vue'

const props = defineProps<{ modelValue: (number | string)[]; label?: string; disabled?: boolean; removable?: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [value: (number | string)[]]; remove: [index: number] }>()
const dragIndex = ref<number | null>(null)

function move(from: number, to: number) {
  if (props.disabled) return
  if (from === to || from < 0 || to < 0 || from >= props.modelValue.length || to >= props.modelValue.length) return
  const next = [...props.modelValue]
  const [item] = next.splice(from, 1)
  next.splice(to, 0, item!)
  emit('update:modelValue', next)
}
function drop(index: number) {
  if (dragIndex.value === null) return
  move(dragIndex.value, index)
  dragIndex.value = null
}
function keydown(index: number, event: KeyboardEvent) {
  if (event.key === 'ArrowLeft') { event.preventDefault(); move(index, index - 1) }
  if (event.key === 'ArrowRight') { event.preventDefault(); move(index, index + 1) }
}
</script>

<template>
  <div class="order-editor" role="list" :aria-label="label || '调整顺序，可拖拽或用方向键移动'" @dragover.prevent>
    <div v-for="(item, index) in modelValue" :key="`${index}-${item}`" class="order-item" role="listitem"
      :draggable="!disabled" :tabindex="disabled ? undefined : 0"
      :aria-label="`第 ${index + 1} 项 ${item}，可拖拽或用左右方向键调整顺序`"
      @dragstart="dragIndex = index" @dragend="dragIndex = null"
      @dragover.prevent @drop="drop(index)" @keydown="keydown(index, $event)">
      <span class="value">{{ item }}</span>
      <button type="button" :disabled="disabled || index === 0" :aria-label="`前移第 ${index + 1} 项`" @click="move(index, index - 1)">←</button>
      <button type="button" :disabled="disabled || index === modelValue.length - 1" :aria-label="`后移第 ${index + 1} 项`" @click="move(index, index + 1)">→</button>
      <button v-if="removable" type="button" :disabled="disabled" :aria-label="`移除第 ${index + 1} 项`" @click="emit('remove', index)">×</button>
    </div>
    <span v-if="!modelValue.length" class="empty">暂无数据</span>
  </div>
</template>

<style scoped>
.order-editor { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
.order-item { display: inline-flex; align-items: center; gap: 2px; padding: 3px 5px 3px 8px; border: 1px solid var(--border-subtle); border-radius: 8px; background: var(--bg-secondary); font-size: 13px; cursor: grab; }
.order-item:focus { outline: 2px solid var(--color-primary); outline-offset: 1px; }
.order-item button { border: 0; background: none; color: var(--text-secondary); padding: 2px 4px; border-radius: 4px; cursor: pointer; font: 12px var(--font-code); }
.order-item button:hover:not(:disabled) { background: var(--accent-soft); color: var(--color-primary); }
.order-item button:disabled { opacity: .3; cursor: default; }
.empty { color: var(--text-secondary); font-size: 12px; }
</style>
