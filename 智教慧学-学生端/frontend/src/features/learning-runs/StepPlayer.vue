<script setup lang="ts">
import { ref, watch } from 'vue'
import { ChevronLeft, ChevronRight, Pause, Play, RotateCcw } from 'lucide-vue-next'

const props = defineProps<{ count: number }>()
const index = defineModel<number>({ required: true })
const emit = defineEmits<{ manual: [] }>()
const playing = ref(false)

function apply(value: number) {
  index.value = Math.min(props.count - 1, Math.max(0, value))
}
function seek(value: number) {
  playing.value = false
  apply(value)
}
function userSeek(value: number) {
  seek(value)
  emit('manual')
}
defineExpose({ seek })
function toggle() {
  emit('manual')
  if (index.value >= props.count - 1) index.value = 0
  playing.value = !playing.value
}
watch([playing, index, () => props.count], (_, __, cleanup) => {
  if (!playing.value) return
  if (index.value >= props.count - 1) {
    playing.value = false
    return
  }
  const timer = window.setTimeout(() => index.value++, 2000)
  cleanup(() => window.clearTimeout(timer))
})
</script>

<template>
  <div v-if="count > 1" class="player" role="group" aria-label="演示步骤">
    <input type="range" min="0" :max="count - 1" :value="index" aria-label="演示进度"
      :aria-valuetext="`第 ${index + 1} 步，共 ${count} 步`" @input="userSeek(($event.target as HTMLInputElement).valueAsNumber)" />
    <div class="controls">
      <button class="restart" type="button" :disabled="index === 0" @click="userSeek(0)" aria-label="从头看" title="从头看">
        <RotateCcw :size="15" />
      </button>
      <button type="button" :disabled="index === 0" @click="userSeek(index - 1)" aria-label="上一步">
        <ChevronLeft :size="17" /><span>上一步</span>
      </button>
      <button class="play" type="button" @click="toggle">
        <Pause v-if="playing" :size="15" /><RotateCcw v-else-if="index === count - 1" :size="15" /><Play v-else :size="15" />
        {{ playing ? '暂停' : index === count - 1 ? '重播' : '播放' }}
      </button>
      <button type="button" :disabled="index >= count - 1" @click="userSeek(index + 1)" aria-label="下一步">
        <span>下一步</span><ChevronRight :size="17" />
      </button>
      <output>{{ index + 1 }} / {{ count }}</output>
    </div>
  </div>
</template>

<style scoped>
.player { display: grid; grid-template-columns: minmax(0, 1fr); gap: 8px; container-type: inline-size; }
.player input { width: 100%; margin: 0; height: 18px; accent-color: var(--color-primary); cursor: pointer; }
.controls { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.controls button {
  display: inline-flex; justify-content: center; align-items: center; gap: 4px; min-height: 36px;
  padding: 6px 11px; border-radius: 9px; border: 1px solid var(--bg-divider);
  font: 600 13px var(--font-sans); background: var(--bg-secondary); color: var(--text-primary);
}
.controls button:not(:disabled):hover { border-color: var(--color-primary); }
.controls button:disabled { opacity: .42; cursor: default; }
.controls .play { background: var(--color-primary); color: var(--color-on-primary); border-color: transparent; }
.controls output { margin-left: auto; font-size: 13px; color: var(--text-secondary); font-variant-numeric: tabular-nums; }
@container (max-width: 320px) { .controls .restart { display: none; } }
@container (max-width: 420px) {
  .controls button span { display: none; }
  .controls button { min-width: 36px; padding: 6px 8px; }
}
</style>
