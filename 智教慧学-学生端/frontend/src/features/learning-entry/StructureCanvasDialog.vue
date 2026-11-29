<script setup lang="ts">
import { ref, useId } from 'vue'
import { X } from 'lucide-vue-next'
import type { VisualSpec } from '@/api/learningExamples'
import StructureCanvas from '@/features/learning-runs/StructureCanvas.vue'
import SequenceCanvas from '@/features/learning-runs/SequenceCanvas.vue'
import { sequenceKinds, type SequenceKind } from '@/features/learning-runs/sequenceCanvas'

const props = defineProps<{ disabled?: boolean }>()
const emit = defineEmits<{
  submit: [payload: { spec: VisualSpec; mode: 'practice' | 'demo' }]
}>()
const dialog = ref<HTMLDialogElement>()
const title = useId()
const graph = ref<InstanceType<typeof StructureCanvas>>()
const sequences = ref<InstanceType<typeof SequenceCanvas>[]>([])
const comparing = ref(false)
const opened = ref(false)
const selected = ref<'graph' | 'tree' | SequenceKind>('graph')

function open(seed?: VisualSpec) {
  if (!dialog.value || dialog.value.open) return
  comparing.value = !!seed
  if (seed?.kind === 'graph') {
    selected.value = 'graph'
    graph.value?.loadGraph(seed)
  } else if (seed?.structure === 'circular_queue') {
    selected.value = 'circular_queue'
    for (const canvas of sequences.value) canvas.loadQueue(seed)
  }
  dialog.value.showModal()
  opened.value = true
}

function close() {
  dialog.value?.close()
  opened.value = false
}

function submit(payload: { spec: VisualSpec; mode: 'practice' | 'demo' }) {
  if (!opened.value || props.disabled) return
  close()
  emit('submit', payload)
}

defineExpose({ open })
</script>

<template>
  <dialog ref="dialog" class="ws-reader-dialog structure-dialog" :aria-labelledby="title"
    @cancel="opened = false" @keydown.esc.stop>
    <header class="ws-reader-header">
      <h2 :id="title">绘图画布</h2>
      <button class="ws-icon-btn" type="button" aria-label="关闭画布" @click="close"><X :size="18" /></button>
    </header>
    <div class="structure-dialog-body">
      <nav v-if="!comparing" class="structure-types" aria-label="结构类型">
        <button type="button" :aria-pressed="selected === 'graph'" @click="selected = 'graph'">图</button>
        <button type="button" :aria-pressed="selected === 'tree'" @click="selected = 'tree'">二叉树</button>
        <button v-for="(label, kind) in sequenceKinds" :key="kind" type="button"
          :aria-pressed="selected === kind" @click="selected = kind">{{ label }}</button>
      </nav>
      <StructureCanvas v-show="selected === 'graph'" ref="graph" kind="graph" :comparing="comparing" :disabled="!opened || disabled || selected !== 'graph'" @submit="submit" />
      <StructureCanvas v-show="selected === 'tree'" kind="tree" :disabled="!opened || disabled || selected !== 'tree'" @submit="submit" />
      <SequenceCanvas v-for="(_, kind) in sequenceKinds" v-show="selected === kind" :key="kind" ref="sequences" :kind="kind" :comparing="comparing"
        :disabled="!opened || disabled || selected !== kind" @submit="submit" />
    </div>
  </dialog>
</template>

<style scoped>
.structure-dialog {
  --dialog-top: clamp(12px, 5dvh, 40px);
  width: min(800px, calc(100% - 24px));
  max-height: calc(100dvh - var(--dialog-top) - 12px);
  margin-block: var(--dialog-top) auto;
}
.structure-dialog-body { min-height: 0; overflow: auto; overscroll-behavior: contain; padding: 12px 16px 16px; }
.structure-types { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 12px; }
.structure-types button {
  padding: 6px 10px;
  border: 1px solid var(--bg-divider);
  border-radius: 999px;
  background: transparent;
  color: inherit;
  font: inherit;
  font-size: 13px;
  cursor: pointer;
}
.structure-types button[aria-pressed="true"] {
  border-color: var(--accent-border);
  background: var(--accent-soft);
  color: var(--color-primary);
}
@media (max-width: 480px) {
  .structure-dialog-body { padding: 10px; }
}
</style>
