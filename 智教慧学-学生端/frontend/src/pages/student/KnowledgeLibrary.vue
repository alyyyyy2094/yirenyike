<script setup lang="ts">
/**
 * 知识库 —— 资料的导入中枢（aly 风格）。
 * 资料导入的过程中知识图谱随之形成，因此「导入侧」的四个工具收敛为一页：
 *   导入建图（上传文档→构建图谱）/ 图谱清单（基准图+质量报告）/
 *   笔记合并（个人层并入基准图）/ OCR 解析（PDF/图片→Markdown）/ 视频导入（视频→笔记）。
 * 查看侧在「知识图谱」页。面板用 KeepAlive 保活，任务轮询不因切标签中断。
 * 视频笔记一键合并（2026-10-11）：VideoNotePanel 发起后 emit task_id，切到「笔记合并」tab
 * 由 MergePanel.startFromTask 接管轮询与确认预览（确认制不变）。
 */
import { nextTick, ref, shallowRef, watch, type Component } from 'vue'
import ImportPanel from '@/components/knowledge/ImportPanel.vue'
import GraphListPanel from '@/components/knowledge/GraphListPanel.vue'
import MergePanel from '@/components/knowledge/MergePanel.vue'
import OcrPanel from '@/components/knowledge/OcrPanel.vue'
import MaterialsPanel from '@/components/knowledge/MaterialsPanel.vue'
import VideoNotePanel from '@/components/knowledge/VideoNotePanel.vue'

interface LibTab {
  key: string
  label: string
  comp: Component
}

const tabs: LibTab[] = [
  { key: 'import', label: '导入建图', comp: ImportPanel },
  { key: 'graphs', label: '图谱清单', comp: GraphListPanel },
  { key: 'merge', label: '笔记合并', comp: MergePanel },
  { key: 'materials', label: '我的资料', comp: MaterialsPanel },
  { key: 'video', label: '视频导入', comp: VideoNotePanel },
  { key: 'ocr', label: 'OCR 解析', comp: OcrPanel },
]

const activeKey = ref('import')
const activeComp = shallowRef<Component>(ImportPanel)
const activePanelRef = ref<{ startFromTask?: (taskId: string) => void } | null>(null)
// 视频笔记一键合并的中转：切到 merge tab 后（组件挂载/唤醒）由 watcher 移交 startFromTask
const pendingMergeTask = ref('')

function switchTab(t: LibTab) {
  activeKey.value = t.key
  activeComp.value = t.comp
}

function goImport() {
  switchTab(tabs[0])
}

function onMergeStarted(taskId: string) {
  pendingMergeTask.value = taskId
  switchTab(tabs.find(t => t.key === 'merge')!)
}

watch(activeKey, async () => {
  if (activeKey.value === 'merge' && pendingMergeTask.value) {
    const taskId = pendingMergeTask.value
    pendingMergeTask.value = ''
    await nextTick() // 等动态组件挂载/唤醒后 ref 绑定
    activePanelRef.value?.startFromTask?.(taskId)
  }
})
</script>

<template>
  <div class="aly-page dotgrid">
    <div class="aly-container narrow">
      <header class="page-head">
        <h1 class="page-title">知识库</h1>
      </header>

      <!-- 标签行 -->
      <div class="tab-row">
        <button
          v-for="t in tabs"
          :key="t.key"
          class="tab-pill"
          :class="{ active: activeKey === t.key }"
          @click="switchTab(t)"
        >
          {{ t.label }}
        </button>
      </div>

      <KeepAlive>
        <component :is="activeComp" ref="activePanelRef" @import="goImport" @merge-started="onMergeStarted" />
      </KeepAlive>
    </div>
  </div>
</template>

<style scoped lang="scss">
.narrow {
  max-width: 860px;
}

.page-head {
  .page-title {
    font-size: 20px;
    font-weight: 700;
    color: var(--text-primary);
  }
}

.tab-row {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.tab-pill {
  padding: 7px 16px;
  border-radius: 999px;
  font-size: 13px;
  font-weight: 600;
  color: var(--text-tertiary);
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  transition: all 0.2s ease;

  &:hover {
    color: var(--text-primary);
  }

  &.active {
    color: var(--color-primary);
    background: var(--accent-soft);
    border-color: var(--accent-border);
  }
}
</style>
