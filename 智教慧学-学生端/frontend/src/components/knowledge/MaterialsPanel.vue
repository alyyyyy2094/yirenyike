<script setup lang="ts">
/**
 * 我的资料 —— 合并笔记的原文存档（source_documents）。
 * 合并上传时自动存档原文；这里可回看原版（markdown 渲染）、删除资料。
 * 删除语义：删原文存档 + 删该资料的检索切片；已并入图谱的知识保留。
 */
import { onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { marked } from 'marked'
import ApiPanel from '@/components/aly/ApiPanel.vue'
import { MATERIALS_ENDPOINTS } from '@/api/planned'
import {
  deleteMaterial,
  fetchMaterials,
  getMaterial,
  type MaterialItem,
} from '@/api/materials'

const items = ref<MaterialItem[]>([])
const loading = ref(false)
const viewLoading = ref(false)
const viewing = ref<{ filename: string; html: string } | null>(null)

async function load() {
  loading.value = true
  try {
    const resp = await fetchMaterials()
    items.value = resp.items
  } catch {
    items.value = []
  } finally {
    loading.value = false
  }
}
onMounted(load)

function fmtTime(iso: string | null): string {
  if (!iso) return '—'
  return iso.replace('T', ' ').slice(0, 16)
}

async function onView(item: MaterialItem) {
  if (!item.has_content) {
    ElMessage.info('该资料为二进制文件（PDF/图片），暂不支持在线预览原版')
    return
  }
  viewLoading.value = true
  try {
    const detail = await getMaterial(item.id)
    const html = marked.parse(detail.content || '', { breaks: true, gfm: true })
    viewing.value = { filename: detail.filename, html: String(html) }
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || e?.message || '读取资料失败')
  } finally {
    viewLoading.value = false
  }
}

async function onDelete(item: MaterialItem) {
  try {
    await ElMessageBox.confirm(
      `删除「${item.filename}」将移除原文存档与它的检索切片（deep 问答不再引用它）；已并入图谱的知识内容保留。`,
      '删除资料',
      { confirmButtonText: '删除', cancelButtonText: '取消', type: 'warning' },
    )
  } catch {
    return
  }
  try {
    const resp = await deleteMaterial(item.id)
    ElMessage.success(`已删除资料（移除检索切片 ${resp.deleted_chunks} 条，图谱知识保留）`)
    if (viewing.value?.filename === item.filename) viewing.value = null
    load()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || e?.message || '删除失败')
  }
}
</script>

<template>
  <div class="panel-body">
    <section class="section">
      <div class="aly-section-title">我的资料 —— 合并笔记原文存档（{{ items.length }}）</div>
      <p class="hint-text">
        通过「笔记合并」并入基准图的资料会自动存档原文；删除资料只移除原文与检索切片，已并入图谱的知识保留。
        存量功能上线前合并的笔记无原文可补。
      </p>
      <div class="preview-card">
        <div v-if="loading" class="preview-row"><span class="p-detail">加载中…</span></div>
        <div v-else-if="!items.length" class="preview-row">
          <span class="p-detail">还没有已存档的资料——先去「笔记合并」并入一份笔记</span>
        </div>
        <div v-for="item in items" v-else :key="item.id" class="preview-row">
          <span class="p-name mono">{{ item.filename }}</span>
          <span :class="item.has_content ? 'aly-badge aly-badge-green' : 'aly-badge aly-badge-accent'">
            {{ item.has_content ? '原文可查看' : '二进制不可预览' }}
          </span>
          <span class="p-detail">并入时间 {{ fmtTime(item.created_at) }}</span>
          <span class="row-actions">
            <button class="aly-btn-ghost" :disabled="viewLoading" @click="onView(item)">查看原文</button>
            <button class="aly-btn-ghost danger" @click="onDelete(item)">删除</button>
          </span>
        </div>
      </div>
    </section>

    <section v-if="viewing" class="section">
      <div class="aly-section-title">原版预览 —— {{ viewing.filename }}</div>
      <div class="md-card" v-html="viewing.html" />
      <div class="action-row">
        <button class="aly-btn-ghost" @click="viewing = null">收起预览</button>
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

.hint-text {
  font-size: 12px;
  color: var(--text-tertiary);
  line-height: 1.7;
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
  padding: 10px 18px;
  border-bottom: 1px solid var(--bg-divider);
  font-size: 12px;

  .p-name {
    width: 200px;
    color: var(--text-primary);
    font-weight: 700;
    flex-shrink: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .p-detail {
    flex: 1;
    color: var(--text-tertiary);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .row-actions {
    display: flex;
    gap: 8px;
    flex-shrink: 0;

    .danger {
      color: #f87171;
    }
  }
}

.action-row {
  display: flex;
  gap: 10px;
}

.md-card {
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-md);
  padding: 20px 24px;
  font-size: 13px;
  line-height: 1.8;
  color: var(--text-secondary);
  max-height: 480px;
  overflow-y: auto;

  :deep(h1),
  :deep(h2),
  :deep(h3) {
    color: var(--text-primary);
    margin: 14px 0 8px;
  }

  :deep(h1) { font-size: 18px; }
  :deep(h2) { font-size: 16px; }
  :deep(h3) { font-size: 14px; }

  :deep(p) { margin: 8px 0; }

  :deep(ul),
  :deep(ol) {
    padding-left: 22px;
    margin: 8px 0;
  }

  :deep(code) {
    background: var(--bg-tertiary, rgba(255, 255, 255, 0.08));
    border-radius: 4px;
    padding: 1px 6px;
    font-size: 12px;
  }

  :deep(pre) {
    background: var(--bg-tertiary, rgba(255, 255, 255, 0.06));
    border-radius: var(--radius-md);
    padding: 12px 16px;
    overflow-x: auto;

    code {
      background: transparent;
      padding: 0;
    }
  }

  :deep(blockquote) {
    border-left: 3px solid var(--accent-border);
    margin: 8px 0;
    padding: 4px 14px;
    color: var(--text-tertiary);
  }

  :deep(table) {
    border-collapse: collapse;
    margin: 10px 0;

    th,
    td {
      border: 1px solid var(--bg-divider);
      padding: 6px 12px;
      font-size: 12px;
    }
  }
}
</style>
