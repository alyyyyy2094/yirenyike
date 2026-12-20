<script setup lang="ts">
import VisualLab from '@/features/visual-apps/VisualLab.vue'
/**
 * 我的资料 —— 合并笔记的原文存档（source_documents）。
 * 合并上传时自动存档原文；这里可回看原版（markdown 渲染）、删除资料。
 * 删除语义：删原文存档 + 删该资料的检索切片；已并入图谱的知识保留。
 */
import { onActivated, onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { marked } from 'marked'
import { accountSnapshot, isCurrentAccount, privateImageHtml } from '@/utils/accountSession'
import {
  materialPreviewIssue,
  selectionHint as buildSelectionHint,
} from '@/features/visual-entry-sources/entrySources'
import { ReplayGuard } from '@/features/visual-entry-sources/sourceLifecycle'
import {
  confirmAttachment,
  deleteMaterial,
  fetchAttachments,
  fetchMaterials,
  getMaterial,
  rejectAttachment,
  suggestAttachments,
  type MaterialAttachment,
  type MaterialItem,
} from '@/api/materials'

const items = ref<MaterialItem[]>([])
const loading = ref(false)
const loadError = ref('')
const viewLoading = ref(false)
const viewing = ref<{ id:number; filename: string; html: string } | null>(null)
const selectionHint = ref('')
const attachmentMaterial = ref<MaterialItem | null>(null)
const attachments = ref<MaterialAttachment[]>([])
const attachmentLoading = ref(false)
const attachmentBusyId = ref<number | null>(null)
const session = accountSnapshot()
const loads = new ReplayGuard()
const views = new ReplayGuard()

function itemVisible(id: number) {
  return items.value.some(item => item.id === id)
}

async function load() {
  if (!isCurrentAccount(session)) {
    loading.value = false
    loadError.value = '账号已在其他标签页切换，请刷新页面。'
    return
  }
  const token = loads.begin()
  loading.value = true
  loadError.value = ''
  try {
    const resp = await fetchMaterials()
    if (!loads.isCurrent(token) || !isCurrentAccount(session)) return
    items.value = resp.items
    // 资料被删除后，迟到的打开响应也不能复活旧预览和旧实验。
    if (viewing.value && !itemVisible(viewing.value.id)) closeView()
  } catch (e: any) {
    if (!loads.isCurrent(token)) return
    items.value = []
    loadError.value = e?.response?.data?.detail || e?.message || '读取资料失败'
  } finally {
    if (loads.isCurrent(token)) loading.value = false
  }
}

function onStorage() {
  if (isCurrentAccount(session)) return
  loads.invalidate()
  views.invalidate()
  items.value = []
  viewing.value = null
  selectionHint.value = ''
  loadError.value = '账号已在其他标签页切换，请刷新页面。'
  loading.value = false
  viewLoading.value = false
}

onMounted(() => {
  window.addEventListener('storage', onStorage)
  void load()
})
onActivated(load)
onBeforeUnmount(() => window.removeEventListener('storage', onStorage))

async function loadAttachments(item: MaterialItem) {
  attachmentMaterial.value = item
  attachmentLoading.value = true
  try {
    const resp = await fetchAttachments(item.id)
    attachments.value = resp.items
  } catch (e: any) {
    attachments.value = []
    ElMessage.error(e?.response?.data?.detail || e?.message || '读取挂接失败')
  } finally {
    attachmentLoading.value = false
  }
}

async function onSuggest(item: MaterialItem) {
  attachmentMaterial.value = item
  attachmentLoading.value = true
  try {
    await suggestAttachments(item.id)
    const resp = await fetchAttachments(item.id)
    attachments.value = resp.items
    ElMessage.success('已生成挂接建议，请逐条确认或拒绝')
    load()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || e?.message || '生成挂接建议失败')
  } finally {
    attachmentLoading.value = false
  }
}

async function onConfirmAttachment(row: MaterialAttachment) {
  attachmentBusyId.value = row.id
  try {
    await confirmAttachment(row.id)
    ElMessage.success(`已挂接到「${row.base_node_name}」`)
    if (attachmentMaterial.value) await loadAttachments(attachmentMaterial.value)
    load()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || e?.message || '确认挂接失败')
  } finally {
    attachmentBusyId.value = null
  }
}

async function onRejectAttachment(row: MaterialAttachment) {
  attachmentBusyId.value = row.id
  try {
    await rejectAttachment(row.id)
    ElMessage.info('已拒绝该挂接建议')
    if (attachmentMaterial.value) await loadAttachments(attachmentMaterial.value)
    load()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || e?.message || '拒绝挂接失败')
  } finally {
    attachmentBusyId.value = null
  }
}

function attachmentStatusLabel(status: string): string {
  if (status === 'confirmed') return '已挂接'
  if (status === 'suggested') return '待确认'
  if (status === 'rejected') return '已拒绝'
  if (status === 'stale') return '已失效'
  return status
}

function fmtTime(iso: string | null): string {
  if (!iso) return '—'
  return iso.replace('T', ' ').slice(0, 16)
}

async function onView(item: MaterialItem) {
  const blocked = materialPreviewIssue(item)
  if (blocked) {
    ElMessage.info(blocked)
    return
  }
  // 切换到另一份资料时先收起旧预览和旧实验，避免加载期间继续沿用旧选区。
  if (viewing.value && viewing.value.id !== item.id) closeView()
  const token = views.begin()
  viewLoading.value = true
  selectionHint.value = ''
  try {
    const detail = await getMaterial(item.id)
    if (!views.isCurrent(token) || !isCurrentAccount(session) || !itemVisible(item.id)) return
    const empty = materialPreviewIssue(item, detail.content ?? '')
    if (empty) {
      viewing.value = null
      ElMessage.info(empty)
      return
    }
    const html = marked.parse(detail.content || '', { breaks: true, gfm: true })
    const rendered = await privateImageHtml(String(html))
    if (!views.isCurrent(token) || !isCurrentAccount(session) || !itemVisible(item.id)) return
    viewing.value = { id: item.id, filename: detail.filename, html: rendered }
  } catch (e: any) {
    if (!views.isCurrent(token)) return
    viewing.value = null
    ElMessage.error(e?.response?.data?.detail || e?.message || '读取资料失败，资料可能已删除或无权访问')
  } finally {
    if (views.isCurrent(token)) viewLoading.value = false
  }
}

function closeView() {
  views.invalidate()
  viewing.value = null
  selectionHint.value = ''
  viewLoading.value = false
}

function onPreviewMouseUp(event: MouseEvent) {
  const text = (window.getSelection()?.toString() ?? '').trim()
  const card = event.currentTarget as HTMLElement | null
  selectionHint.value = text ? buildSelectionHint(card?.textContent, text) : ''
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
    if (!isCurrentAccount(session)) return
    const resp = await deleteMaterial(item.id)
    if (!isCurrentAccount(session)) return
    // 列表刷新可能慢于旧原文响应，删除成功后立即撤销本地可见性。
    items.value = items.value.filter(row => row.id !== item.id)
    ElMessage.success(`已删除资料（移除检索切片 ${resp.deleted_chunks} 条，图谱知识保留）`)
    if (viewing.value?.id === item.id) closeView()
    if (attachmentMaterial.value?.id === item.id) { attachmentMaterial.value = null; attachments.value = [] }
    load()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || e?.message || '删除失败')
  }
}
</script>

<template>
  <div class="panel-body">
    <section class="section">
      <div class="aly-section-title">我的资料（{{ items.length }}）</div>
      <p class="hint-text">
        通过「笔记合并」导入的资料会保留原文，可随时回看或删除；已并入知识图谱的内容不受影响。
      </p>
      <div class="preview-card stagger">
        <div v-if="loading" class="preview-row"><span class="p-detail">加载中…</span></div>
        <div v-else-if="loadError" class="preview-row">
          <span class="p-detail">{{ loadError }}</span>
          <button class="aly-btn-ghost" @click="load">重试</button>
        </div>
        <div v-else-if="!items.length" class="preview-row">
          <span class="p-detail">还没有资料。先去「笔记合并」导入一份笔记。</span>
        </div>
        <div v-for="item in items" v-else :key="item.id" class="preview-row">
          <span class="p-name mono">{{ item.filename }}</span>
          <span :class="item.has_content ? 'aly-badge aly-badge-green' : 'aly-badge aly-badge-accent'">
            {{ item.has_content ? '原文可查看' : '二进制不可预览' }}
          </span>
          <span class="aly-badge" :class="(item.attached_count ?? 0) > 0 ? 'aly-badge-green' : ''">
            {{ (item.attached_count ?? 0) > 0 ? `已挂接 ${item.attached_count}` : '未挂接' }}
            <template v-if="(item.pending_attachment_count ?? 0) > 0"> · 待确认 {{ item.pending_attachment_count }}</template>
          </span>
          <span class="p-detail">并入时间 {{ fmtTime(item.created_at) }}</span>
          <span class="row-actions">
            <button class="aly-btn-ghost" :disabled="viewLoading" @click="onView(item)">查看原文</button>
            <button class="aly-btn-ghost" :disabled="attachmentLoading" @click="onSuggest(item)">生成挂接建议</button>
            <button class="aly-btn-ghost" :disabled="attachmentLoading" @click="loadAttachments(item)">查看挂接</button>
            <button class="aly-btn-ghost danger" @click="onDelete(item)">删除</button>
          </span>
        </div>
      </div>
    </section>

    <section v-if="attachmentMaterial" class="section" data-testid="material-attachments">
      <div class="aly-section-title">
        挂接建议 —— {{ attachmentMaterial.filename }}
      </div>
      <p class="hint-text">
        只有你确认后的标准知识点才会进入对话个人资料引用；拒绝、未确认或失效都不会被引用。
      </p>
      <div class="preview-card">
        <div v-if="attachmentLoading" class="preview-row"><span class="p-detail">读取中…</span></div>
        <div v-else-if="!attachments.length" class="preview-row">
          <span class="p-detail">未挂接——没有可挂接的标准知识点建议。</span>
        </div>
        <div v-for="row in attachments" v-else :key="row.id" class="preview-row attach-row">
          <span class="p-name mono">{{ row.base_node_name }}</span>
          <span
            class="aly-badge"
            :class="row.status === 'confirmed' ? 'aly-badge-green' : (row.status === 'suggested' ? 'aly-badge-accent' : '')"
          >{{ attachmentStatusLabel(row.status) }}</span>
          <span class="p-detail attach-quote">
            {{ row.entity_text }} · {{ row.match_type }}
            <template v-if="row.quote"> · 原文：{{ row.quote }}</template>
          </span>
          <span v-if="row.status === 'suggested'" class="row-actions">
            <button class="aly-btn-ghost" :disabled="attachmentBusyId === row.id" @click="onConfirmAttachment(row)">确认挂接</button>
            <button class="aly-btn-ghost danger" :disabled="attachmentBusyId === row.id" @click="onRejectAttachment(row)">拒绝</button>
          </span>
        </div>
      </div>
    </section>

    <section v-if="viewing" class="section">
      <div class="aly-section-title">原版预览 —— {{ viewing.filename }}</div>
      <p v-if="selectionHint" class="hint-text" role="status">{{ selectionHint }}</p>
      <div class="md-card" v-html="viewing.html" @mouseup="onPreviewMouseUp" />
      <VisualLab kind="material" :id="String(viewing.id)" :key="viewing.id" />
      <div class="action-row">
        <button class="aly-btn-ghost" @click="closeView">收起预览</button>
      </div>
    </section>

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
  padding: 16px 20px;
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

  .attach-row {
    align-items: flex-start;
    flex-wrap: wrap;
  }

  .attach-quote {
    white-space: normal;
    overflow: visible;
    line-height: 1.6;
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
.md-card { animation: rise 260ms var(--out); line-height: 1.8; }
.md-card :deep(p) { max-width: 44em; }

@media (max-width: 640px) {
  .preview-row {
    flex-wrap: wrap;
    gap: 8px;
    padding: 12px 14px;
  }

  .preview-row .p-name {
    width: 100%;
  }

  .preview-row .p-detail {
    flex-basis: 100%;
    white-space: normal;
  }

  .preview-row .row-actions {
    flex-wrap: wrap;
  }

  .md-card {
    padding: 14px 16px;
  }
}
</style>
