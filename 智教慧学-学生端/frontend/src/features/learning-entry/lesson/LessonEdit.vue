<script setup lang="ts">
import { ref } from 'vue'
import type { EditField } from './layout'

const props = defineProps<{ fields: EditField[]; disabled?: boolean; label?: string }>()
const emit = defineEmits<{ apply: [changes: Record<string, unknown>]; preview: [changes: Record<string, unknown>] }>()
const open = ref(false)
const error = ref('')
const draft = ref<Record<string, string>>({})

function initial() {
  draft.value = Object.fromEntries(props.fields.map(field => [field.key, field.value]))
  error.value = ''
}
function toggle() {
  open.value = !open.value
  if (open.value) initial()
}
function read(value: string, key = ''): unknown {
  const text = value.trim()
  if (!text) return ''
  if (/^-?\d+$/.test(text)) return Number(text)
  if (/^(true|false)$/i.test(text)) return text.toLowerCase() === 'true'
  if (/^[[{]/.test(text)) return JSON.parse(text)
  if (key === 'values' || key === 'weights') {
    const items = text.split(/[\s,，、]+/).filter(Boolean).map(Number)
    if (items.every(Number.isInteger)) return items
  }
  return value
}
function changes(): Record<string, unknown> {
  const result: Record<string, unknown> = {}
  for (const field of props.fields) {
    const next = read(draft.value[field.key] ?? '', field.key)
    const before = read(field.value, field.key)
    if (JSON.stringify(next) !== JSON.stringify(before)) result[field.key] = next
  }
  return result
}
function preview() {
  try {
    error.value = ''
    const patch = changes()
    emit('preview', patch)
  } catch {
    error.value = '请保留方括号、引号和逗号格式。'
  }
}
function submit() {
  if (props.disabled) return
  try {
    const patch = changes()
    if (!Object.keys(patch).length) {
      error.value = '请先修改至少一个条件。'
      return
    }
    emit('apply', patch)
    open.value = false
  } catch {
    error.value = '请保留方括号、引号和逗号格式。'
  }
}
</script>

<template>
  <div class="lesson-edit">
    <button type="button" class="toggle" :disabled="disabled" :aria-expanded="open" @click="toggle">
      {{ label || '从此版本改一个条件' }}
    </button>
    <form v-if="open" @submit.prevent="submit" @input="preview">
      <label v-for="field in fields" :key="field.key">
        <span>{{ field.label }}</span>
        <select v-if="field.options" v-model="draft[field.key]">
          <option v-for="option in field.options" :key="option" :value="option">{{ option }}</option>
        </select>
        <input v-else v-model="draft[field.key]" :aria-label="field.label" maxlength="1200" autocomplete="off" />
        <small v-if="field.hint">{{ field.hint }}</small>
      </label>
      <p class="note" role="note">未应用：本地只做可丢弃的预览，提交后由后端复算；不改判分和掌握度。</p>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <div class="actions">
        <button type="submit" class="apply" :disabled="disabled">应用并生成新版本</button>
        <button type="button" class="cancel" @click="open=false">取消</button>
      </div>
    </form>
  </div>
</template>

<style scoped>
.lesson-edit { margin-top: 10px; font-size: 13px; color: var(--text-primary); }
.toggle { padding: 5px 9px; border: 1px solid var(--border-subtle); border-radius: 8px; background: none; color: var(--color-primary); font: 600 13px var(--font-sans); cursor: pointer; }
.toggle:disabled { opacity: .45; cursor: default; }
form { display: grid; gap: 8px; margin-top: 8px; padding: 10px; border: 1px solid var(--border-subtle); border-radius: 10px; background: var(--bg-secondary); }
label { display: grid; gap: 3px; }
label > span { font-weight: 600; }
input, select { min-height: 32px; padding: 4px 8px; border: 1px solid var(--bg-divider); border-radius: 7px; background: var(--bg-card); color: inherit; font: inherit; }
small { color: var(--text-secondary); }
.note { margin: 0; color: var(--text-secondary); }
.error { margin: 0; color: var(--orange); }
.actions { display: flex; gap: 8px; }
.actions button { min-height: 32px; padding: 4px 10px; border-radius: 8px; font: 600 13px var(--font-sans); cursor: pointer; }
.apply { border: 0; background: var(--color-primary); color: var(--color-on-primary); }
.cancel { border: 1px solid var(--border-subtle); background: none; color: var(--text-secondary); }
</style>
