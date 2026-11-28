<script setup lang="ts">
import { ref, useId } from 'vue'
import { X } from 'lucide-vue-next'
import type { VisualSpec } from '@/api/learningExamples'
import StructureCanvas from '@/features/learning-runs/StructureCanvas.vue'
import StructureTableEditor from '@/features/learning-runs/StructureTableEditor.vue'
import ManualExampleForm from './ManualExampleForm.vue'
import type { ManualExamplePayload } from './manualExample'

const props = defineProps<{ disabled?: boolean }>()
const emit = defineEmits<{
  submit: [payload: { spec: VisualSpec; mode: 'practice' | 'demo' }]
  manual: [payload: ManualExamplePayload]
}>()
const dialog = ref<HTMLDialogElement>()
const title = useId()
const opened = ref(false)
const selected = ref<'graph' | 'tree' | 'structure'>('graph')

function open() {
  if (!dialog.value || dialog.value.open) return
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

function submitManual(payload: ManualExamplePayload) {
  if (!opened.value || props.disabled) return
  close()
  emit('manual', payload)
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
      <nav class="structure-types" aria-label="结构类型">
        <button type="button" :aria-pressed="selected === 'graph'" @click="selected = 'graph'">图</button>
        <button type="button" :aria-pressed="selected === 'tree'" @click="selected = 'tree'">二叉树</button>
        <button type="button" :aria-pressed="selected === 'structure'" @click="selected = 'structure'">线性／数组</button>
      </nav>
      <StructureCanvas v-show="selected === 'graph'" kind="graph" :disabled="!opened || disabled || selected !== 'graph'" @submit="submit" />
      <StructureCanvas v-show="selected === 'tree'" kind="tree" :disabled="!opened || disabled || selected !== 'tree'" @submit="submit" />
      <StructureTableEditor v-if="opened && selected === 'structure'" :disabled="disabled" @submit="submit" />
      <details class="structure-manual">
        <summary>用表单输入演算数据</summary>
        <ManualExampleForm v-if="opened" :disabled="disabled" @submit="submitManual" />
      </details>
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
.structure-manual { margin-top: 12px; color: var(--text-secondary); font-size: 12px; }
.structure-manual summary { cursor: pointer; }
@media (max-width: 480px) {
  .structure-dialog-body { padding: 10px; }
}
</style>
