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
  submitMergeText,
  submitMergeUpload,
  type MergePlan,
} from '@/api/kgPipeline'
import { fetchGraphList, type KgGraphInfo } from '@/api/knowledge'

const dragging = ref(false)
const fileInput = ref<HTMLInputElement | null>(null)
const pickedFile = ref<File | null>(null)
const textFilename = ref('粘贴笔记.md')
const textContent = ref('')

// 目标基准图
const graphs = ref<KgGraphInfo[]>([])
const targetGraphId = ref<number | null>(null)
const targetLoading = ref(false)

async function loadGraphs() {
  targetLoading.value = true
  try {
    // 个人资料是本人私有图（is_public=False）：优先资料图，避免误选共享/基准图
    const personal = (await fetchGraphList()).filter(g => !g.is_public)
    const materialGraphs = personal.filter(g => g.scope === 'material' && g.status === 'completed')
    const completedPersonal = personal.filter(g => g.status === 'completed')
    graphs.value = materialGraphs.length ? materialGraphs : (completedPersonal.length ? completedPersonal : personal)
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
  excluded_nodes: number
  attachment_suggestions?: number
} | null>(null)
const errorMsg = ref('')
let pollTimer: number | null = null

// "疑似同义并入已有"裁决：{待并入节点名: 是否并入}
const aliasChecks = ref<Record<string, boolean>>({})
// 预览中用户剔除的节点名（2026-10-11 反馈：杂质节点可直接删除不落库）
const excludedNames = ref<Set<string>>(new Set())

/** 预览到达：命中"默认并入"门槛的建议（类型一致 + ≥0.80 + 名字互含）自动勾选，
 * 其余疑似建议只展示不默认勾——防止"树的度→树的深度"这类高分错配被顺手确认 */
function acceptPreviewPlan(p: MergePlan) {
  plan.value = p
  const defaults: Record<string, boolean> = {}
  for (const n of p.new_nodes) {
    if (n.suggest_name && n.suggest_default) defaults[n.name] = true
  }
  aliasChecks.value = defaults
  excludedNames.value = new Set()
}

const checkedAliasMerges = computed(() =>
  Object.entries(aliasChecks.value)
    .filter(([, checked]) => checked)
    .map(([alias]) => {
      const node = plan.value?.new_nodes.find(n => n.name === alias)
      return { alias, target: node?.suggest_name ?? '' }
    })
    .filter(item => !!item.target),
)
// 剔除只作用于预览清单展示与确认请求，命中名字的行隐藏、可整体撤销
const visibleMergeNodes = computed(() =>
  plan.value?.merge_nodes.filter(n => !excludedNames.value.has(n.name)) ?? [])
const visibleNewNodes = computed(() =>
  plan.value?.new_nodes.filter(n => !excludedNames.value.has(n.name)) ?? [])
const excludedMergeCount = computed(() =>
  plan.value ? plan.value.merge_nodes.filter(n => excludedNames.value.has(n.name)).length : 0)
const excludedNewCount = computed(() =>
  plan.value ? plan.value.new_nodes.filter(n => excludedNames.value.has(n.name)).length : 0)
// 确认计数：勾选并入的"将新建"实际走合并，剔除的不再落库
const effectiveNewCount = computed(() =>
  plan.value ? plan.value.new_nodes.length - checkedAliasMerges.value.length - excludedNewCount.value : 0)
const effectiveMergeCount = computed(() =>
  plan.value ? plan.value.merge_nodes.length - excludedMergeCount.value + checkedAliasMerges.value.length : 0)

function excludeNode(name: string) {
  const next = new Set(excludedNames.value)
  next.add(name)
  excludedNames.value = next
  delete aliasChecks.value[name] // 剔除的节点不再参与并入裁决
}

function restoreExcluded() {
  const restored = excludedNames.value
  excludedNames.value = new Set()
  // 撤销剔除的"将新建"恢复默认并入勾选
  for (const n of plan.value?.new_nodes ?? []) {
    if (n.suggest_name && restored.has(n.name)) aliasChecks.value[n.name] = true
  }
}

const canSubmit = computed(() => !!pickedFile.value && !!targetGraphId.value && phase.value === 'idle')
const canSubmitText = computed(() => !!textContent.value.trim() && !!targetGraphId.value && phase.value === 'idle')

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

async function startTextMerge() {
  if (!canSubmitText.value) return
  errorMsg.value = ''
  resultSummary.value = null
  pickedFile.value = null
  phase.value = 'processing'
  processingSeconds.value = 0
  try {
    const resp = await submitMergeText(
      textFilename.value.trim() || '粘贴笔记.md',
      textContent.value,
      targetGraphId.value ?? undefined,
    )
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
      acceptPreviewPlan(resp.plan)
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
    const resp = await confirmMerge(taskId.value, checkedAliasMerges.value, [...excludedNames.value])
    resultSummary.value = {
      created: resp.created,
      merged: resp.merged,
      total_nodes: resp.total_nodes,
      total_edges: resp.total_edges,
      chunks_ingested: resp.chunks_ingested ?? 0,
      description_fused: resp.description_fused ?? 0,
      aliases_written: resp.aliases_written ?? 0,
      annexation_blocked: resp.annexation_blocked ?? 0,
      excluded_nodes: resp.excluded_nodes ?? 0,
      attachment_suggestions: resp.attachment_suggestions,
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
  textContent.value = ''
  errorMsg.value = ''
  excludedNames.value = new Set()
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
        <span v-if="!completedGraphs.length && !targetLoading" class="target-empty">请先构建个人图谱；共享教材不能合并修改</span>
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

      <div class="paste-box">
        <div class="paste-head">
          <span class="aly-section-title">粘贴文字 / Markdown</span>
          <input v-model="textFilename" class="paste-name" placeholder="文件名，例如 第6章笔记.md" :disabled="phase !== 'idle'" />
        </div>
        <textarea
          v-model="textContent"
          class="paste-area"
          rows="4"
          maxlength="20000"
          placeholder="粘贴你的课堂笔记或 Markdown 内容（最多 20000 字）；确认后才合并，不会自动挂接"
          :disabled="phase !== 'idle'"
        />
        <div class="action-row">
          <button class="aly-btn" :disabled="!canSubmitText" @click="startTextMerge">粘贴内容合并预览</button>
          <span class="up-sub">{{ textContent.length }} / 20000 字</span>
        </div>
      </div>
      <p v-if="errorMsg" class="err-text">{{ errorMsg }}</p>
    </section>

    <section v-if="(phase === 'preview' || phase === 'confirming') && plan" class="section">
      <div class="aly-section-title">
        合并预览 —— 将新建 {{ effectiveNewCount }} 个节点 · 将合并增强 {{ effectiveMergeCount }} 个节点 · 预计新增关系 {{ plan.new_edges }} 条
      </div>
      <div class="preview-card">
        <div v-for="node in visibleMergeNodes" :key="'m-' + node.name" class="preview-row">
          <span class="p-name mono">{{ node.name }}</span>
          <span class="aly-badge aly-badge-green">合并增强</span>
          <span class="p-detail">
            <template v-if="node.match_type === 'alias'">别名命中——基准图已有「{{ node.canonical_name }}」（{{ node.existing_type }}），将并入该节点并回写别名</template>
            <template v-else>基准图已有（{{ node.existing_type }}）· 新描述将融合追加</template>
          </span>
          <button class="row-del" :disabled="phase === 'confirming'" title="本次合并跳过该节点" @click="excludeNode(node.name)">✕</button>
        </div>
        <div v-for="node in visibleNewNodes" :key="'n-' + node.name" class="preview-row">
          <span class="p-name mono">{{ node.name }}</span>
          <span class="aly-badge aly-badge-accent">新建节点</span>
          <span class="p-detail">{{ node.type }} · {{ node.description || '基准图中不存在' }}</span>
          <!-- 勾选框独立于截断的描述区——放进去会被省略号裁掉看不见（2026-10-11 用户反馈） -->
          <label
            v-if="node.suggest_name"
            class="alias-check"
            title="向量疑似同义建议：类型一致、名字互含且相似度 ≥0.75 才默认勾选并入，其余请人工判断后手动勾选"
          >
            <input v-model="aliasChecks[node.name]" type="checkbox" />
            并入「{{ node.suggest_name }}」{{ node.suggest_similarity?.toFixed(2) }}
          </label>
          <button class="row-del" :disabled="phase === 'confirming'" title="本次合并跳过该节点" @click="excludeNode(node.name)">✕</button>
        </div>
        <div v-if="!visibleMergeNodes.length && !visibleNewNodes.length" class="preview-row">
          <span class="p-detail">{{ excludedNames.size ? '清单已全部剔除——确认将不落库任何节点' : '没有可合并的内容' }}</span>
        </div>
        <div v-if="excludedNames.size" class="excluded-line">
          已剔除 {{ excludedNames.size }} 个节点（确认后不落库，相关关系一并丢弃）·
          <button class="link-btn" :disabled="phase === 'confirming'" @click="restoreExcluded">撤销全部</button>
        </div>
        <div class="preview-actions">
          <button class="aly-btn" :disabled="phase === 'confirming'" @click="onConfirm">
            {{ phase === 'confirming' ? '落库中…' : `确认合并（新建 ${effectiveNewCount} · 合并 ${effectiveMergeCount}）` }}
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
          <span class="p-detail">合并增强 {{ resultSummary.merged }} 个节点<template v-if="resultSummary.excluded_nodes > 0"> · 按你的剔除操作 {{ resultSummary.excluded_nodes }} 个节点未落库</template></span>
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
        <div v-if="resultSummary.attachment_suggestions !== undefined" class="preview-row">
          <span class="p-name">挂接建议</span>
          <span class="aly-badge aly-badge-green">{{ resultSummary.attachment_suggestions }} 条</span>
          <span class="p-detail">已生成待确认建议，请到「我的资料」逐条确认或拒绝；未确认不会挂接</span>
        </div>
        <div class="preview-actions">
          <button class="aly-btn-ghost" @click="resetFlow">再合并一份</button>
        </div>
      </div>
    </section>

  </div>
</template>

<style scoped lang="scss">
.paste-box {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px;
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-md);
  background: var(--bg-secondary);
}
.paste-head { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.paste-name {
  flex: 1;
  min-width: 180px;
  padding: 5px 8px;
  border: 1px solid var(--bg-divider);
  border-radius: 6px;
  background: var(--bg-container, transparent);
  color: var(--text-primary);
  font-size: 12px;
}
.paste-area {
  width: 100%;
  min-height: 92px;
  resize: vertical;
  padding: 8px 10px;
  border: 1px solid var(--bg-divider);
  border-radius: 8px;
  background: var(--bg-container, transparent);
  color: var(--text-primary);
  font-family: inherit;
  font-size: 12.5px;
  line-height: 1.7;
}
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
  flex-shrink: 0;
  max-width: 300px;
  color: var(--color-primary);
  cursor: pointer;
  white-space: nowrap;

  input[type='checkbox'] {
    accent-color: var(--color-primary);
    flex-shrink: 0;
  }
}

.row-del {
  flex-shrink: 0;
  width: 22px;
  height: 22px;
  line-height: 1;
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-sm, 6px);
  background: transparent;
  color: var(--text-tertiary);
  font-size: 12px;
  cursor: pointer;
  transition: all 0.15s ease;

  &:hover:not(:disabled) {
    border-color: var(--color-error, #ff4155);
    color: var(--color-error, #ff4155);
    background: rgba(255, 65, 85, 0.08);
  }

  &:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }
}

.excluded-line {
  padding: 10px 18px;
  font-size: 12px;
  color: var(--text-tertiary);
  border-top: 1px dashed var(--bg-divider);
}

.link-btn {
  border: none;
  background: none;
  padding: 0;
  color: var(--color-primary);
  cursor: pointer;
  font-size: 12px;

  &:hover:not(:disabled) {
    text-decoration: underline;
  }

  &:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }
}
</style>
