<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ChevronDown, RefreshCw, ShieldAlert } from 'lucide-vue-next'
import {
  studyPlanApi, type LearningMemoryCoverage, type LearningMemoryNode,
  type MemoryAnchor, type MemoryConfidence,
} from '@/api/studyPlan'
import {
  coverageMethodText, coveragePercent, filterMemoryNodes, groupMemoryNodes,
  memoryAnchorLabel, memoryConfidenceLabels, memoryMethodLabel, memoryNodeEvidenceCount,
  memoryNodeTime, memoryStatusLabels, memoryTypeLabels,
} from './memoryDetail'

const props = defineProps<{ courseId: number | null }>()

const anchors = ref<MemoryAnchor[]>([])
const nodes = ref<LearningMemoryNode[]>([])
const coverage = ref<LearningMemoryCoverage | null>(null)
const loading = ref(false)
const error = ref('')
const notice = ref('')
const statusFilter = ref<'active' | 'all'>('active')
const methodFilter = ref('')
const query = ref('')
const evidenceOpen = ref<string | null>(null)
const editingId = ref<string | null>(null)
const editClaim = ref('')
const editConfidence = ref<MemoryConfidence>('medium')
const confirmDeleteId = ref<string | null>(null)
const busyId = ref<string | null>(null)

const methodOptions = computed(() => {
  const seen = new Map<string, string>()
  for (const anchor of anchors.value) {
    if (!seen.has(anchor.method)) seen.set(anchor.method, memoryMethodLabel(anchor.method))
  }
  return [...seen.entries()].map(([method, label]) => ({ method, label }))
})
const filtered = computed(() => filterMemoryNodes(nodes.value, anchors.value, {
  status: statusFilter.value, method: methodFilter.value, query: query.value,
}))
const groups = computed(() => groupMemoryNodes(filtered.value, anchors.value))
const activeCount = computed(() => nodes.value.filter(node => node.status === 'active').length)
const coverageMethods = computed(() => coverage.value?.by_method ?? [])

function resetState() {
  anchors.value = []
  nodes.value = []
  coverage.value = null
  error.value = ''
  notice.value = ''
  evidenceOpen.value = null
  editingId.value = null
  confirmDeleteId.value = null
}

async function load() {
  if (!props.courseId) {
    resetState()
    return
  }
  loading.value = true
  error.value = ''
  notice.value = ''
  try {
    const [anchorData, nodeData, coverageData] = await Promise.all([
      studyPlanApi.memoryAnchors(),
      studyPlanApi.memoryNodes(props.courseId, { limit: 200 }),
      studyPlanApi.memoryCoverage(props.courseId),
    ])
    anchors.value = anchorData.items
    nodes.value = nodeData.items
    coverage.value = coverageData
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : String(exc)
  } finally {
    loading.value = false
  }
}

function startEdit(node: LearningMemoryNode) {
  editingId.value = node.id
  editClaim.value = node.claim
  editConfidence.value = node.confidence
  confirmDeleteId.value = null
  notice.value = ''
}

function cancelEdit() {
  editingId.value = null
  editClaim.value = ''
}

async function saveEdit(node: LearningMemoryNode) {
  const claim = editClaim.value.trim()
  if (!claim || busyId.value) return
  busyId.value = node.id
  error.value = ''
  try {
    await studyPlanApi.supersedeMemoryNode(node.id, {
      claim, confidence: editConfidence.value, source_ref: 'student_correction',
    })
    editingId.value = null
    await load()
    notice.value = '已用新结论替代旧记忆；旧记录保留为已替代。'
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : String(exc)
  } finally {
    busyId.value = null
  }
}

async function remove(node: LearningMemoryNode) {
  if (confirmDeleteId.value !== node.id) {
    confirmDeleteId.value = node.id
    return
  }
  if (busyId.value) return
  busyId.value = node.id
  error.value = ''
  try {
    await studyPlanApi.deleteMemoryNode(node.id)
    confirmDeleteId.value = null
    editingId.value = null
    await load()
    notice.value = '已软删除该记忆；原始作答与学习账本不受影响。'
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : String(exc)
  } finally {
    busyId.value = null
  }
}

function toggleEvidence(id: string) {
  evidenceOpen.value = evidenceOpen.value === id ? null : id
}

watch(() => props.courseId, load, { immediate: true })
</script>

<template>
  <section class="memory-detail" aria-label="细节记忆">
    <header class="detail-head">
      <div>
        <p class="eyebrow mono">细节记忆</p>
        <h4>检查点级学习记忆</h4>
        <p class="sub">按小节、方法和检查点记录；错答写证据，独立通过写事实。它不是掌握度，也不替代教材证据。</p>
      </div>
      <button class="aly-btn-ghost" type="button" :disabled="loading || !courseId" @click="load">
        <RefreshCw :size="13" /> {{ loading ? '读取中…' : '刷新' }}
      </button>
    </header>

    <div v-if="coverage" class="coverage-strip">
      <div class="coverage-main">
        <span>已覆盖检查点</span>
        <strong class="mono">{{ coverage.covered }}/{{ coverage.registered }}</strong>
        <span class="coverage-ratio mono">{{ coveragePercent(coverage) }}</span>
      </div>
      <div class="coverage-methods">
        <span
          v-for="method in coverageMethods"
          :key="method.method"
          class="method-pill"
          :class="{ covered: method.covered > 0 }"
        >
          {{ method.label }} <b class="mono">{{ coverageMethodText(method) }}</b>
        </span>
      </div>
      <span class="coverage-nodes">{{ coverage.active_nodes }} 条有效记忆 · 当前 {{ activeCount }} 条可见</span>
    </div>

    <div class="detail-toolbar">
      <input v-model="query" class="search-input" type="search" placeholder="搜索断言、检查点或小节" aria-label="搜索细节记忆">
      <select v-model="methodFilter" class="filter-select" aria-label="按方法筛选">
        <option value="">全部方法</option>
        <option v-for="item in methodOptions" :key="item.method" :value="item.method">{{ item.label }}</option>
      </select>
      <select v-model="statusFilter" class="filter-select" aria-label="按状态筛选">
        <option value="active">仅看有效</option>
        <option value="all">全部状态</option>
      </select>
    </div>

    <p v-if="error" class="detail-error" role="alert">{{ error }}</p>
    <p v-if="notice" class="detail-notice" role="status">{{ notice }}</p>
    <p v-if="loading && !nodes.length" class="detail-muted">正在读取细节记忆…</p>

    <div v-else-if="!groups.length" class="detail-empty">
      <ShieldAlert :size="16" />
      <p>暂无细节记忆。完成一次快排、BFS、循环队列或 KMP 的检查点作答后，系统会自动记录；无记录不代表不会。</p>
    </div>

    <template v-else>
      <section v-for="group in groups" :key="group.method" class="detail-group">
        <h5>{{ group.label }} <span class="mono">{{ group.items.length }}</span></h5>
        <article
          v-for="node in group.items"
          :key="node.id"
          class="detail-item"
          :class="{ inactive: node.status !== 'active' }"
        >
        <div class="item-head">
          <span class="type-badge" :class="node.node_type">{{ memoryTypeLabels[node.node_type] ?? node.node_type }}</span>
          <span class="item-anchor">{{ memoryAnchorLabel(node.detail_key, anchors) }}</span>
          <span class="item-meta">置信度 {{ memoryConfidenceLabels[node.confidence] ?? node.confidence }}</span>
          <span v-if="node.status !== 'active'" class="status-badge">{{ memoryStatusLabels[node.status] ?? node.status }}</span>
        </div>
        <p class="item-claim">{{ node.claim }}</p>
        <div class="item-foot">
          <span v-if="node.section_uid" class="mono">{{ node.section_uid }}</span>
          <span>{{ memoryNodeTime(node) }}</span>
          <span>{{ memoryNodeEvidenceCount(node) }} 条证据引用</span>
          <span v-if="node.method" class="mono">{{ memoryMethodLabel(node.method) }}</span>
        </div>
        <div class="item-actions">
          <button
            v-if="node.evidence_refs.length"
            class="text-btn"
            type="button"
            @click="toggleEvidence(node.id)"
          >
            {{ evidenceOpen === node.id ? '收起证据' : '查看证据' }}
            <ChevronDown :size="11" :class="{ rotated: evidenceOpen === node.id }" />
          </button>
          <button
            v-if="node.node_type !== 'evidence' && node.status === 'active'"
            class="text-btn"
            type="button"
            @click="startEdit(node)"
          >
            纠正
          </button>
          <button
            v-if="node.status !== 'deleted'"
            class="text-btn danger"
            type="button"
            :disabled="busyId === node.id"
            @click="remove(node)"
          >
            {{ confirmDeleteId === node.id ? '确认删除' : '删除' }}
          </button>
          <button
            v-if="confirmDeleteId === node.id"
            class="text-btn"
            type="button"
            @click="confirmDeleteId = null"
          >
            取消
          </button>
        </div>

        <div v-if="evidenceOpen === node.id" class="evidence-list">
          <span v-for="ref in node.evidence_refs" :key="ref" class="mono">{{ ref }}</span>
        </div>

        <form v-if="editingId === node.id" class="edit-form" @submit.prevent="saveEdit(node)">
          <label>
            <span>新结论</span>
            <textarea v-model="editClaim" rows="3" maxlength="2000" />
          </label>
          <label class="confidence-field">
            <span>置信度</span>
            <select v-model="editConfidence">
              <option value="low">低</option>
              <option value="medium">中</option>
              <option value="high">高</option>
            </select>
          </label>
          <div class="edit-actions">
            <button class="aly-btn-ghost" type="submit" :disabled="busyId === node.id || !editClaim.trim()">
              {{ busyId === node.id ? '保存中…' : '保存替代' }}
            </button>
            <button class="text-btn" type="button" @click="cancelEdit">取消</button>
          </div>
        </form>
        </article>
      </section>
    </template>

    <p class="detail-boundary">{{ coverage?.boundary || '覆盖率只统计已登记检查点；没有记录不代表学生不会，记忆不是掌握度结论。' }}</p>
  </section>
</template>

<style scoped lang="scss">
.memory-detail {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding-bottom: 14px;
  border-bottom: 1px dashed var(--bg-divider);
}

.detail-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.eyebrow {
  margin: 0 0 3px;
  font-size: 9px;
  letter-spacing: .08em;
  color: var(--color-primary);
}

.detail-head h4 {
  margin: 0;
  font-size: 13px;
  color: var(--text-primary);
}

.sub {
  margin: 4px 0 0;
  max-width: 720px;
  font-size: 10px;
  line-height: 1.65;
  color: var(--text-tertiary);
}

.coverage-strip {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  padding: 9px 11px;
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-sm);
  background: var(--bg-content);
}

.coverage-main {
  display: flex;
  align-items: baseline;
  gap: 6px;
  font-size: 10px;
  color: var(--text-tertiary);
}

.coverage-main strong {
  font-size: 14px;
  color: var(--text-primary);
}

.coverage-ratio {
  padding: 1px 6px;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--color-primary);
  font-size: 10px;
}

.coverage-methods {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
}

.method-pill {
  padding: 3px 7px;
  border: 1px solid var(--bg-divider);
  border-radius: 999px;
  font-size: 10px;
  color: var(--text-tertiary);
}

.method-pill.covered {
  border-color: var(--accent-border);
  color: var(--text-secondary);
  background: var(--bg-secondary);
}

.coverage-nodes {
  margin-left: auto;
  font-size: 10px;
  color: var(--text-tertiary);
}

.detail-toolbar {
  display: flex;
  gap: 7px;
  flex-wrap: wrap;
}

.search-input,
.filter-select {
  min-height: 30px;
  border: 1px solid var(--bg-divider);
  border-radius: 999px;
  background: var(--bg-content);
  color: var(--text-primary);
  font-family: var(--font-sans);
  font-size: 11px;
}

.search-input {
  flex: 1 1 220px;
  padding: 5px 11px;
}

.filter-select {
  padding: 5px 9px;
}

.search-input:focus,
.filter-select:focus {
  outline: none;
  border-color: var(--accent-border);
}

.detail-error,
.detail-notice,
.detail-muted,
.detail-boundary {
  margin: 0;
  font-size: 10px;
  line-height: 1.6;
}

.detail-error { color: var(--red); }
.detail-notice { color: var(--green); }
.detail-muted,
.detail-boundary { color: var(--text-tertiary); }

.detail-empty {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 12px;
  border: 1px dashed var(--bg-divider);
  border-radius: var(--radius-sm);
  color: var(--text-tertiary);
}

.detail-empty p {
  margin: 0;
  font-size: 10px;
  line-height: 1.7;
}

.detail-group {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.detail-group h5 {
  display: flex;
  align-items: center;
  gap: 6px;
  margin: 0;
  font-size: 11px;
  color: var(--text-primary);
}

.detail-group h5 span {
  font-size: 9px;
  font-weight: 400;
  color: var(--text-tertiary);
}

.detail-item {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 10px 11px;
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-sm);
  background: var(--bg-container);
}

.detail-item.inactive {
  opacity: .72;
}

.item-head {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.type-badge,
.status-badge {
  padding: 2px 6px;
  border-radius: 999px;
  font-size: 9px;
}

.type-badge.evidence { background: color-mix(in srgb, var(--orange) 16%, transparent); color: var(--orange); }
.type-badge.fact { background: color-mix(in srgb, var(--green) 16%, transparent); color: var(--green); }
.type-badge.abstract { background: color-mix(in srgb, var(--blue) 16%, transparent); color: var(--blue); }
.status-badge { background: var(--bg-secondary); color: var(--text-tertiary); }

.item-anchor {
  font-size: 11px;
  font-weight: 600;
  color: var(--text-primary);
}

.item-meta,
.item-foot {
  font-size: 9px;
  color: var(--text-tertiary);
}

.item-foot {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.item-claim {
  margin: 0;
  font-size: 11px;
  line-height: 1.65;
  color: var(--text-secondary);
}

.item-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}

.text-btn {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--color-primary);
  font-family: var(--font-sans);
  font-size: 10px;
  cursor: pointer;
}

.text-btn:hover { text-decoration: underline; text-underline-offset: 2px; }
.text-btn.danger { color: var(--red); }
.text-btn:disabled { opacity: .5; cursor: default; }

.rotated { transform: rotate(180deg); }

.evidence-list {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  padding: 7px 8px;
  border-radius: var(--radius-sm);
  background: var(--bg-content);
}

.evidence-list span {
  padding: 2px 5px;
  border-radius: 4px;
  background: var(--bg-secondary);
  font-size: 9px;
  color: var(--text-tertiary);
}

.edit-form {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 9px;
  border: 1px solid var(--accent-border);
  border-radius: var(--radius-sm);
  background: var(--bg-content);
}

.edit-form label {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 10px;
  color: var(--text-tertiary);
}

.edit-form textarea,
.edit-form select {
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-sm);
  padding: 6px 8px;
  background: var(--bg-container);
  color: var(--text-primary);
  font-family: var(--font-sans);
  font-size: 11px;
}

.edit-form textarea:focus,
.edit-form select:focus {
  outline: none;
  border-color: var(--accent-border);
}

.confidence-field { max-width: 120px; }

.edit-actions {
  display: flex;
  align-items: center;
  gap: 10px;
}

@media (max-width: 720px) {
  .coverage-nodes { margin-left: 0; }
  .detail-toolbar > * { flex: 1 1 100%; }
}
</style>
