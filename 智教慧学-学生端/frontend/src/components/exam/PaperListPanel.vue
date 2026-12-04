<script setup lang="ts">
/**
 * 试卷与统计面板 —— M1 的确认流 + 单卷统计。
 * 清单负责选择/删除，详情子组件负责确认、统计、校对、改挂与入库。
 */
import { onActivated, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { deleteExamPaper, fetchPaperList, type PaperListItem } from '@/api/exam'
import { fetchGraphList, type KgGraphInfo } from '@/api/knowledge'
import { extractError } from './paperModel'
import PaperListView from './PaperListView.vue'
import PaperDetailPanel from './PaperDetailPanel.vue'

const emit = defineEmits<{ (e: 'goUpload'): void; (e: 'goPath'): void }>()

const loading = ref(true)
const errorText = ref('')
const papers = ref<PaperListItem[]>([])
const graphs = ref<KgGraphInfo[]>([])
const selectedId = ref<number | null>(null)
const refreshKey = ref(0)

async function load() {
  loading.value = true
  errorText.value = ''
  try {
    papers.value = await fetchPaperList()
    try {
      graphs.value = await fetchGraphList()
    } catch {
      graphs.value = []
    }
  } catch (error: any) {
    errorText.value = extractError(error, '试卷清单获取失败')
  } finally {
    loading.value = false
  }
}
onMounted(load)
// KeepAlive 缓存下面板切换不重挂载：每次切到本 tab 强制刷新清单，
// 否则上传完成切过来看到的是上传前的旧列表（新卷"消失"）
onActivated(load)

function openPaper(paper: PaperListItem) {
  selectedId.value = paper.id
  refreshKey.value += 1
}

function closeDetail() {
  selectedId.value = null
}

async function onDelete(paper: PaperListItem) {
  try {
    await ElMessageBox.confirm(
      `确定删除试卷「${paper.original_filename || paper.id}」？解析结果与挂接确认将一并清除（已入库的题目不受影响）。`,
      '删除试卷',
      { confirmButtonText: '删除', cancelButtonText: '取消', type: 'warning' },
    )
  } catch {
    return
  }
  try {
    await deleteExamPaper(paper.id)
    ElMessage.success('试卷已删除')
    if (selectedId.value === paper.id) closeDetail()
    await load()
  } catch (error: any) {
    ElMessage.error(extractError(error, '删除失败'))
  }
}
</script>

<template>
  <div class="panel-body">
    <PaperListView
      :loading="loading"
      :error-text="errorText"
      :papers="papers"
      :selected-id="selectedId"
      @retry="load"
      @open="openPaper"
      @delete="onDelete"
      @go-upload="emit('goUpload')"
    />

    <PaperDetailPanel
      v-if="selectedId"
      :paper-id="selectedId"
      :refresh-key="refreshKey"
      :graphs="graphs"
      @close="closeDetail"
      @changed="load"
      @go-path="emit('goPath')"
    />
  </div>
</template>

<style scoped lang="scss">
.panel-body {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
</style>
