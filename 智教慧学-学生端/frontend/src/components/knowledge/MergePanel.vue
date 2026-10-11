<script setup lang="ts">
/**
 * 笔记合并面板 —— 个人笔记/讲义并入基准图（改善项 1，已接通）。
 * 流程：选择目标基准图 → 上传 → 后台抽取 → 合并预览（将合并/将新建清单）
 * → 用户确认才落库（MERGE upsert + 描述融合）；放弃则不写任何内容。
 */
import { computed, onUnmounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  confirmMerge,
  discardMerge,
  getMergePreview,
  submitMergeUpload,
  type MergePlan,
} from '@/api/kgPipeline'
import { fetchGraphList, type KgGraphInfo } from '@/api/knowledge'

const dragging = ref(false)
const fileInput = ref<HTMLInputElement | null>(null)
const pickedFile = ref<File | null>(null)

// 目标基准图
const graphs = ref<KgGraphInfo[]>([])
const targetGraphId = ref<number | null>(null)
const targetLoading = ref(false)

async function loadGraphs() {
  targetLoading.value = true
  try {
    // 合并目标是基准图（改善项 3 分级）：无 base 图时回退全量清单，避免入口死路
    const baseGraphs = await fetchGraphList('base')
    graphs.value = baseGraphs.length ? baseGraphs : await fetchGraphList()
    const completed = graphs.value.filter(g => g.status === 'completed')
    if (completed.length && targetGraphId.value == null) {
      targetGraphId.value = completed[0].id
    }
  } catch {
    graphs.value = []
  } finally {
    targetLoading.value = false
  }
}
loadGraphs()

const completedGraphs = computed(() => graphs.value.filter(g => g.status === 'completed'))

// 合并流程状态机：idle → processing → preview → confirming → done
type Phase = 'idle' | 'processing' | 'preview' | 'confirming' | 'done'
const phase = ref<Phase>('idle')
const taskId = ref('')
const plan = ref<MergePlan | null>(null)
const processingSeconds = ref(0)
const resultSummary = ref<{
  created: number
  merged: number
  total_nodes: number
  total_edges: number
  chunks_ingested: number
  description_fused: number
  aliases_written: number
  annexation_blocked: number
} | null>(null)
const errorMsg = ref('')
let pollTimer: number | null = null

// "疑似同义并入已有"裁决：{待并入节点名: 是否并入}
const aliasChecks = ref<Record<string, boolean>>({})
const checkedAliasMerges = computed(() =>
  Object.entries(aliasChecks.value)
    .filter(([, checked]) => checked)
    .map(([alias]) => {
      const node = plan.value?.new_nodes.find(n => n.name === alias)
      return { alias, target: node?.suggest_name ?? '' }
    })
    .filter(item => !!item.target),
)
// 确认计数：勾选并入的"将新建"实际走合并
const effectiveNewCount = computed(() => plan.value ? plan.value.new_nodes.length - checkedAliasMerges.value.length : 0)
const effectiveMergeCount = computed(() => plan.value ? plan.value.merge_nodes.length + checkedAliasMerges.value.length : 0)

const canSubmit = computed(() => !!pickedFile.value && !!targetGraphId.value && phase.value === 'idle')

function pick() {
  if (phase.value === 'idle') fileInput.value?.click()
}

function onPick(e: Event) {
  const input = e.target as HTMLInputElement
  pickedFile.value = input.files?.[0] ?? null
  input.value = ''
}

function onDrop() {
  dragging.value = false
}

async function onDropFile(e: DragEvent) {
  dragging.value = false
  if (phase.value !== 'idle') return
  const file = e.dataTransfer?.files?.[0]
  if (file) pickedFile.value = file
}

async function startMerge() {
  if (!canSubmit.value || !pickedFile.value) return
  errorMsg.value = ''
  resultSummary.value = null
  phase.value = 'processing'
  processingSeconds.value = 0
  try {
    const resp = await submitMergeUpload(pickedFile.value, targetGraphId.value ?? undefined)
    taskId.value = resp.task_id
    pollTimer = window.setInterval(pollPreview, 3000)
    pollPreview()
  } catch (e: any) {
    phase.value = 'idle'
    errorMsg.value = e?.response?.data?.detail || e?.message || '提交失败'
    ElMessage.error(errorMsg.value)
  }
}

async function pollPreview() {
  if (!taskId.value) return
  try {
    const resp = await getMergePreview(taskId.value)
    if (resp.status === 'processing' || resp.status === 'pending') {
      processingSeconds.value += 3
      return
    }
    stopPoll()
    if (resp.status === 'pending_confirm' && resp.plan) {
      plan.value = resp.plan
      aliasChecks.value = {}
      phase.value = 'preview'
    } else if (resp.status === 'failed') {
      phase.value = 'idle'
      errorMsg.value = resp.error || '抽取失败'
      ElMessage.error(errorMsg.value)
    } else if (resp.status === 'discarded') {
      phase.value = 'idle'
    }
  } catch {
    // 网络抖动：保留轮询，下个周期重试
  }
}

function stopPoll() {
  if (pollTimer !== null) {
    clearInterval(pollTimer)
    pollTimer = null
  }
}

async function onConfirm() {
  if (!taskId.value) return
  phase.value = 'confirming'
  try {
    const resp = await confirmMerge(taskId.value, checkedAliasMerges.value)
    resultSummary.value = {
      created: resp.created,
      merged: resp.merged,
      total_nodes: resp.total_nodes,
      total_edges: resp.total_edges,
      chunks_ingested: resp.chunks_ingested ?? 0,
      description_fused: resp.description_fused ?? 0,
      aliases_written: resp.aliases_written ?? 0,
      annexation_blocked: resp.annexation_blocked ?? 0,
    }
    phase.value = 'done'
    ElMessage.success('合并已落库')
    loadGraphs()
  } catch (e: any) {
    phase.value = 'preview'
    errorMsg.value = e?.response?.data?.detail || e?.message || '落库失败'
    ElMessage.error(errorMsg.value)
  }
}

async function onDiscard() {
  if (!taskId.value) return
  try {
    await discardMerge(taskId.value)
    ElMessage.info('已放弃合并，未落库任何内容')
  } catch {
    ElMessage.warning('放弃请求失败，缓存将在 1 小时后自动过期')
  }
  resetFlow()
}

function resetFlow() {
  stopPoll()
  taskId.value = ''
  plan.value = null
  pickedFile.value = null
  errorMsg.value = ''
  phase.value = 'idle'
}

/** 外部发起（视频笔记一键合并）：已有 task_id 时跳过上传区直接轮询预览——确认制不变 */
function startFromTask(externalTaskId: string) {
  if (!externalTaskId) return
  resetFlow()
  taskId.value = externalTaskId
  phase.value = 'processing'
  processingSeconds.value = 0
  pollTimer = window.setInterval(pollPreview, 3000)
  pollPreview()
}

defineExpose({ startFromTask })

onUnmounted(stopPoll)
</script>

<template>
  <div class="panel-body">
    <section class="section">
      <div class="target-row">
        <span class="target-label">目标基准图</span>
        <select v-model.number="targetGraphId" class="target-select" :disabled="phase !== 'idle'">
          <option v-for="g in completedGraphs" :key="g.id" :value="g.id">
            {{ g.original_filename }}（{{ g.node_count }} 节点 / {{ g.edge_count }} 边）
          </option>
        </select>
        <span v-if="!completedGraphs.length && !targetLoading" class="target-empty">还没有已完成的基准图</span>
      </div>

      <div
        class="upload-box"
        :class="{ dragging, disabled: phase !== 'idle' }"
        @dragover.prevent="dragging = true"
        @dragleave.prevent="onDrop"
        @drop.prevent="onDropFile"
        @click="pick"
      >
        <input ref="fileInput" type="file" hidden accept=".md,.txt,.pdf" @change="onPick" />
        <svg viewBox="0 0 24 24" class="up-icon"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M17 8l-5-5-5 5M12 3v12" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" /></svg>
        <span class="up-title">
          {{ pickedFile ? pickedFile.name : '拖入或点击选择笔记 / 讲义（MD / TXT / PDF）' }}
        </span>
        <span class="up-sub">先出合并预览——将合并 / 将新建的节点清单，你确认后才落库</span>
      </div>

      <div class="action-row">
        <button class="aly-btn" :disabled="!canSubmit" @click="startMerge">
          {{ phase === 'processing' ? `抽取中…（${processingSeconds}s）` : '开始合并预览' }}
        </button>
        <button v-if="phase === 'processing'" class="aly-btn-ghost" @click="resetFlow">取消等待</button>
      </div>
      <p v-if="errorMsg" class="err-text">{{ errorMsg }}</p>
    </section>

    <section v-if="(phase === 'preview' || phase === 'confirming') && plan" class="section">
      <div class="aly-section-title">
        合并预览 —— 将新建 {{ effectiveNewCount }} 个节点 · 将合并增强 {{ effectiveMergeCount }} 个节点 · 新增关系 {{ plan.new_edges }} 条
      </div>
      <div class="preview-card">
        <div v-for="node in plan.merge_nodes" :key="'m-' + node.name" class="preview-row">
          <span class="p-name mono">{{ node.name }}</span>
          <span class="aly-badge aly-badge-green">合并增强</span>
          <span class="p-detail">
            <template v-if="node.match_type === 'alias'">别名命中——基准图已有「{{ node.canonical_name }}」（{{ node.existing_type }}），将并入该节点并回写别名</template>
            <template v-else>基准图已有（{{ node.existing_type }}）· 新描述将融合追加</template>
          </span>
        </div>
        <div v-for="node in plan.new_nodes" :key="'n-' + node.name" class="preview-row">
          <span class="p-name mono">{{ node.name }}</span>
          <span class="aly-badge aly-badge-accent">新建节点</span>
          <span class="p-detail">
            {{ node.type }} · {{ node.description || '基准图中不存在' }}
            <template v-if="node.suggest_name">
              · 疑似已有：<label class="alias-check">
                <input v-model="aliasChecks[node.name]" type="checkbox" />
                并入「{{ node.suggest_name }}」（相似度 {{ node.suggest_similarity?.toFixed(2) }}）
              </label>
            </template>
          </span>
        </div>
        <div v-if="!plan.merge_nodes.length && !plan.new_nodes.length" class="preview-row">
          <span class="p-detail">没有可合并的内容</span>
        </div>
        <div class="preview-actions">
          <button class="aly-btn" :disabled="phase === 'confirming'" @click="onConfirm">
            {{ phase === 'confirming' ? '落库中…' : `确认合并（新建 ${effectiveNewCount} · 合并 ${effectiveMergeCount} · 新边 ${plan.new_edges}）` }}
          </button>
          <button class="aly-btn-ghost" :disabled="phase === 'confirming'" @click="onDiscard">放弃——不做任何落库</button>
        </div>
      </div>
    </section>

    <section v-if="phase === 'done' && resultSummary" class="section">
      <div class="aly-section-title">合并完成</div>
      <div class="preview-card">
        <div class="preview-row">
          <span class="p-name">新建节点</span>
          <span class="aly-badge aly-badge-accent">{{ resultSummary.created }}</span>
          <span class="p-detail">合并增强 {{ resultSummary.merged }} 个节点</span>
        </div>
        <div class="preview-row">
          <span class="p-name">合并后全图</span>
          <span class="aly-badge aly-badge-green">{{ resultSummary.total_nodes }} 节点 / {{ resultSummary.total_edges }} 边</span>
          <span class="p-detail">可在「知识图谱」页查看合并效果</span>
        </div>
        <div class="preview-row">
          <span class="p-name">检索切片</span>
          <span v-if="resultSummary.chunks_ingested > 0" class="aly-badge aly-badge-green">+{{ resultSummary.chunks_ingested }} 条</span>
          <span v-else class="aly-badge aly-badge-accent">未入库</span>
          <span class="p-detail">
            {{ resultSummary.chunks_ingested > 0 ? '笔记内容已进入 RAG 检索域，AI 深度解答可引用本笔记出处' : '向量服务不可用或切片已存在，deep 问答暂无法引用本笔记（可重传触发）' }}
          </span>
        </div>
        <div class="preview-row">
          <span class="p-name">描述融合</span>
          <span class="aly-badge aly-badge-green">{{ resultSummary.description_fused }} 个节点</span>
          <span class="p-detail">
            {{ resultSummary.description_fused > 0 ? '长描述由 LLM 融合为摘要，其余节点按纯追加去重' : '描述按纯追加去重融合（无超长候选或 LLM 不可用）' }}
          </span>
        </div>
        <div v-if="resultSummary.aliases_written > 0" class="preview-row">
          <span class="p-name">别名回写</span>
          <span class="aly-badge aly-badge-green">{{ resultSummary.aliases_written }} 条</span>
          <span class="p-detail">同名变体已登记为别名，下次合并自动并入规范节点</span>
        </div>
        <div class="preview-row">
          <span class="p-name">跨章收编拦截</span>
          <span class="aly-badge" :class="resultSummary.annexation_blocked > 0 ? 'aly-badge-orange' : 'aly-badge-green'">
            {{ resultSummary.annexation_blocked }} 条
          </span>
          <span class="p-detail">
            笔记章节不再"收编"图谱已有知识点进自己的章节子树——已归属其他章节的知识点保持原归属（防题库跨章串味）
          </span>
        </div>
        <div class="preview-actions">
          <button class="aly-btn-ghost" @click="resetFlow">再合并一份</button>
        </div>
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

.target-row {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 12px;

  .target-label {
    color: var(--text-tertiary);
    flex-shrink: 0;
  }

  .target-select {
    flex: 1;
    max-width: 420px;
    padding: 6px 10px;
    border-radius: var(--radius-md);
    border: 1px solid var(--bg-divider);
    background: var(--bg-secondary);
    color: var(--text-primary);
    font-size: 12px;
  }

  .target-empty {
    color: var(--text-tertiary);
  }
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

  &:hover:not(.disabled),
  &.dragging {
    border-color: var(--accent-border);
    background: var(--accent-soft);

    .up-icon {
      color: var(--color-primary);
    }
  }

  &.disabled {
    opacity: 0.6;
    cursor: not-allowed;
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
    word-break: break-all;
  }

  .up-sub {
    font-size: 11px;
    color: var(--text-tertiary);
  }
}

.action-row {
  display: flex;
  gap: 10px;
  align-items: center;
}

.err-text {
  font-size: 12px;
  color: #f87171;
}

.preview-card {
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-md);
  overflow: hidden;
  max-height: 420px;
  overflow-y: auto;
}

.preview-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 18px;
  border-bottom: 1px solid var(--bg-divider);
  font-size: 12px;

  .p-name {
    width: 170px;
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
}

.preview-actions {
  display: flex;
  gap: 10px;
  padding: 12px 18px;
  position: sticky;
  bottom: 0;
  background: var(--bg-secondary);
}

.alias-check {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--color-primary);
  cursor: pointer;
  white-space: nowrap;

  input[type='checkbox'] {
    accent-color: var(--color-primary);
  }
}
</style>
