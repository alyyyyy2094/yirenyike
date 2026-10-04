<script setup lang="ts">
/**
 * 笔记合并面板 —— 个人笔记/讲义并入基准图（改善项 1/4，待接入）。
 * 界面先行：上传区 + 合并预览确认制的交互形态。
 * 核心语义：个人资料并入基准图的个人层，引用而不覆盖权威描述。
 * 原「个人资料」页的主体。
 */
import { ref } from 'vue'
import { ElMessage } from 'element-plus'
import ApiPanel from '@/components/aly/ApiPanel.vue'
import { MATERIALS_ENDPOINTS } from '@/api/planned'

const dragging = ref(false)
const fileInput = ref<HTMLInputElement | null>(null)

function pick() {
  fileInput.value?.click()
}

function onDrop() {
  dragging.value = false
  ElMessage.info('上传通道 POST /kg/merge/upload 待接入——接入后进入合并预览确认流程')
}

function onPick() {
  ElMessage.info('上传通道 POST /kg/merge/upload 待接入——接入后进入合并预览确认流程')
}

const previewRows = [
  { name: '红黑树', action: '合并增强', detail: '新增描述 2 条 · 与基准节点类型一致' },
  { name: '跳表', action: '新建节点', detail: '基准图中不存在 · 挂载到「数据结构-查找」章节' },
  { name: 'B 树 / B-树', action: '别名归并', detail: '候选别名 · 需确认（裁决回写别名表）' },
]
</script>

<template>
  <div class="panel-body">
    <section class="section">
      <div class="upload-box" :class="{ dragging }" @dragover.prevent="dragging = true" @dragleave="dragging = false" @drop.prevent="onDrop" @click="pick">
        <input ref="fileInput" type="file" multiple hidden accept=".md,.txt,.pdf" @change="onPick" />
        <svg viewBox="0 0 24 24" class="up-icon"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M17 8l-5-5-5 5M12 3v12" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" /></svg>
        <span class="up-title">拖入或点击选择笔记 / 讲义（MD / TXT / PDF）<span class="aly-badge aly-badge-orange">待接入</span></span>
        <span class="up-sub">上传后先出合并预览——将合并 / 将新建的节点清单，你确认后才落库</span>
      </div>
    </section>

    <section class="section">
      <div class="aly-section-title">合并预览形态</div>
      <div class="preview-card">
        <div v-for="row in previewRows" :key="row.name" class="preview-row">
          <span class="p-name mono">{{ row.name }}</span>
          <span class="aly-badge" :class="row.action === '合并增强' ? 'aly-badge-green' : row.action === '新建节点' ? 'aly-badge-accent' : 'aly-badge-orange'">
            {{ row.action }}
          </span>
          <span class="p-detail">{{ row.detail }}</span>
        </div>
        <div class="preview-actions">
          <button class="aly-btn" @click="ElMessage.info('POST /kg/merge/confirm/{task_id} 待接入')">确认合并</button>
          <button class="aly-btn-ghost" @click="ElMessage.info('取消——不做任何落库')">取消</button>
        </div>
      </div>
    </section>

    <ApiPanel :endpoints="MATERIALS_ENDPOINTS" title="个人资料接口" />
  </div>
</template>

<style scoped lang="scss">
.section {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.upload-box {
  border: 1px dashed var(--bg-divider);
  border-radius: var(--radius-lg);
  padding: 40px 24px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  cursor: pointer;
  transition: all 0.2s ease;

  &:hover,
  &.dragging {
    border-color: var(--accent-border);
    background: var(--accent-soft);

    .up-icon {
      color: var(--color-primary);
    }
  }

  .up-icon {
    width: 32px;
    height: 32px;
    color: var(--text-tertiary);
  }

  .up-title {
    font-size: 13px;
    font-weight: 600;
    color: var(--text-secondary);
    display: flex;
    align-items: center;
    gap: 8px;
  }

  .up-sub {
    font-size: 11px;
    color: var(--text-tertiary);
  }
}

.preview-card {
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-md);
  overflow: hidden;
}

.preview-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 18px;
  border-bottom: 1px solid var(--bg-divider);
  font-size: 12px;

  .p-name {
    width: 140px;
    color: var(--text-primary);
    font-weight: 700;
    flex-shrink: 0;
  }

  .p-detail {
    flex: 1;
    color: var(--text-tertiary);
  }
}

.preview-actions {
  display: flex;
  gap: 10px;
  padding: 12px 18px;
}
</style>
