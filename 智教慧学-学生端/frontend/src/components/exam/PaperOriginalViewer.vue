<script setup lang="ts">
/** 原卷只读查看：详情页用弹窗，题面校对用左右对照的左侧内嵌区域。 */
import { onBeforeUnmount, ref, watch } from 'vue'
import { fetchPaperSource } from '@/api/exam'
import { extractError } from './paperModel'

const props = defineProps<{
  paperId: number | null
  filename: string
  open: boolean
  mode?: 'dialog' | 'inline'
  initialPage?: number
}>()

const emit = defineEmits<{ close: []; loaded: [ready: boolean] }>()

const url = ref('')
const text = ref('')
const error = ref('')
const loading = ref(false)
const page = ref(1)
const kind = ref<'pdf' | 'text'>('pdf')
let seq = 0
let objectUrl = ''

function isPdf() {
  return props.filename.toLowerCase().endsWith('.pdf')
}

function clear() {
  seq += 1
  if (objectUrl) URL.revokeObjectURL(objectUrl)
  objectUrl = ''
  url.value = ''
  text.value = ''
  error.value = ''
  loading.value = false
  emit('loaded', false)
}

async function load(targetPage = 1) {
  if (!props.paperId || loading.value) return
  const id = props.paperId
  const token = localStorage.getItem('token')
  const version = ++seq
  loading.value = true
  error.value = ''
  page.value = Math.max(1, targetPage || 1)
  try {
    const blob = await fetchPaperSource(id)
    const nextText = isPdf() ? '' : await blob.text()
    if (version !== seq || props.paperId !== id || localStorage.getItem('token') !== token) return
    if (objectUrl) URL.revokeObjectURL(objectUrl)
    objectUrl = URL.createObjectURL(blob)
    url.value = objectUrl
    kind.value = isPdf() ? 'pdf' : 'text'
    text.value = nextText
    emit('loaded', true)
  } catch (e: any) {
    if (version === seq) {
      error.value = extractError(e, '原卷读取失败，请重新上传')
      emit('loaded', false)
    }
  } finally {
    if (version === seq) loading.value = false
  }
}

watch(
  () => [props.open, props.paperId, props.initialPage] as const,
  ([open, paperId]) => {
    if (open && paperId) void load(props.initialPage ?? 1)
    else if (!open) clear()
  },
  { immediate: true },
)

onBeforeUnmount(clear)
</script>

<template>
  <el-dialog
    v-if="mode !== 'inline'"
    :model-value="open"
    title="原卷对照"
    width="85%"
    @close="emit('close')"
  >
    <p v-if="loading" class="aly-empty">正在读取原卷…</p>
    <div v-else-if="error" class="error-box">
      <span>{{ error }}</span>
      <button class="aly-btn-ghost" @click="load(page)">重试</button>
    </div>
    <iframe
      v-else-if="url && kind === 'pdf'"
      :src="`${url}#page=${page}`"
      title="原始试卷"
      class="dialog-pdf"
    />
    <pre v-else class="source-text">{{ text }}</pre>
  </el-dialog>

  <section v-else class="source-original" aria-label="原卷原题">
    <div class="source-toolbar">
      <strong>原卷原题</strong>
      <label v-if="kind === 'pdf'">第 <input v-model.number="page" type="number" min="1" aria-label="原卷页码" /> 页</label>
    </div>
    <p v-if="loading" class="aly-empty">正在读取原卷…</p>
    <div v-else-if="error" class="error-box">
      <span>原卷读取失败，请重试或重新上传。</span>
      <button class="aly-btn-ghost" @click="load(page)">重试</button>
    </div>
    <iframe
      v-else-if="url && kind === 'pdf'"
      :key="page"
      :src="`${url}#page=${Math.max(1, page || 1)}`"
      title="原卷原题"
      class="source-pdf"
    />
    <pre v-else-if="url" class="source-text">{{ text }}</pre>
  </section>
</template>

<style scoped lang="scss">
.source-original {
  display: flex;
  flex-direction: column;
  min-width: 0;
  height: 74vh;
  overflow: auto;
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-md);
}

.source-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 12px;
  gap: 10px;

  input { width: 60px; }
}

.source-pdf {
  width: 100%;
  flex: 1;
  min-height: 400px;
  border: 0;
  background: white;
}

.source-text {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  padding: 12px;
  margin: 0;
}

.dialog-pdf {
  width: 100%;
  height: 70vh;
  border: 0;
}

.error-box {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  border: 1px solid var(--orange);
  border-radius: var(--radius-md);
  padding: 14px 18px;
  color: var(--text-secondary);
  font-size: 13px;
}

@media (max-width: 900px) {
  .source-original {
    height: 50vh;
  }
}
</style>
