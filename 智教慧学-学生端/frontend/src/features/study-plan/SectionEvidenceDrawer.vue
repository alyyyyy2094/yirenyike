<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import {
  AlertTriangle, ArrowRight, BookOpen, CheckCircle2, RotateCcw, Sparkles, Target, X,
} from 'lucide-vue-next'
import DiagnosticPracticePanel from './DiagnosticPracticePanel.vue'
import MasteryEvidenceDrawer from './MasteryEvidenceDrawer.vue'
import type {
  DiagnosticCheck, EvidenceItem, EvidenceSnapshot, MethodProgress, NodeMastery,
  SectionStatus, StudyStatusExplanation,
} from '@/api/studyPlan'
import {
  accuracyTrendText, actionLabels, canShowMastery, formatCapturedAt, formatPercent,
  masteryScore, statusLabels,
} from './model'

const props = defineProps<{
  open: boolean
  section: SectionStatus | null
  courseId: number | null
  diagnostics?: DiagnosticCheck[] | null
  capturedAt?: string | null
  windowDays?: number | null
  snapshot?: EvidenceSnapshot | null
  snapshotLoading?: boolean
  snapshotError?: string
  explanation?: StudyStatusExplanation | null
  explaining?: boolean
  explainError?: string
}>()
const emit = defineEmits<{
  close: []
  openSection: [section: SectionStatus, method?: string | null]
  practice: [nodeName: string]
  review: []
  stuck: [id: string]
  mistakes: []
  archive: []
  explain: []
  route: []
}>()

const closeBtn = ref<HTMLButtonElement>()
const evidenceNode = ref<NodeMastery | null>(null)
const evidenceOpen = ref(false)
let lastFocused: HTMLElement | null = null
const section = computed(() => props.section)
const methods = computed(() => (section.value?.methods ?? []).slice(0, 6))
const nodes = computed(() => (section.value?.evidence.nodes ?? []).slice(0, 6))
const weakNodes = computed(() => (section.value?.evidence.weak_nodes ?? []).slice(0, 3))
const evidenceItems = computed<EvidenceItem[]>(() => section.value
  ? [...section.value.evidence.wrong_items, ...section.value.evidence.stuck_items,
      ...section.value.evidence.mistake_items].slice(0, 8)
  : [])
const stuckItem = computed(() => section.value?.evidence.stuck_items?.[0] ?? null)
const showMastery = computed(() => Boolean(section.value
  && canShowMastery(section.value.evidence.answered,
    section.value.progress.verification_status === 'verified')))
const recentAccuracy = computed(() => {
  if (!section.value || section.value.evidence.answered < 3) return '样本不足'
  if (section.value.evidence.recent_accuracy == null) return '近期无判分'
  return formatPercent(section.value.evidence.recent_accuracy)
})
const primaryLabel = computed(() => {
  const current = section.value
  if (!current) return '去处理'
  if (current.progress.status === 'in_progress') return '继续任务'
  if (current.progress.verification_status === 'verified') {
    return current.evidence.review_due ? '去复习' : '再巩固'
  }
  return current.recommendation ? actionLabels[current.recommendation.action] : '去学习'
})
const masteryText = computed(() => {
  if (!section.value) return ''
  return showMastery.value
    ? `${section.value.evidence.mastery_label} ${masteryScore(section.value.evidence.mastery_degree)}`
    : '掌握度记录不足'
})
const evidenceMeta = computed(() => {
  const current = section.value
  if (!current) return ''
  const parts = []
  if (props.capturedAt) parts.push(`采集于 ${formatCapturedAt(props.capturedAt)}`)
  if (props.windowDays) parts.push(`近 ${props.windowDays} 天窗口`)
  parts.push(`${current.evidence.sources.length} 类来源 · ${current.evidence.refs.length} 条引用`)
  return parts.join(' · ')
})
const sectionUnknowns = computed(() => {
  const uid = section.value?.section_uid
  return (props.snapshot?.unknowns ?? []).filter(item => !uid || item.section_uid === uid).slice(0, 3)
})
const topFacts = computed(() => (props.snapshot?.facts ?? []).slice(0, 3))
const topHypotheses = computed(() => (props.snapshot?.hypotheses ?? []).slice(0, 2))

function methodStatus(item: MethodProgress): string {
  if (item.progress.verification_status === 'verified') return '已独立验证'
  if (item.progress.status === 'in_progress') return '进行中'
  if (!item.can_verify) return item.progress.status === 'completed' ? '阅读完成' : '可阅读'
  return '待独立验证'
}

function evidenceKind(item: EvidenceItem): string {
  if (item.id.startsWith('wrong:')) return '错题'
  if (item.id.startsWith('stuck:')) return '卡点'
  if (item.id.startsWith('mistake:')) return '错题共性'
  return '证据'
}

function nodeTone(node: NodeMastery): string {
  return `band-${node.mastery_band}`
}

function close() {
  emit('close')
}

function primary() {
  if (!section.value) return
  if (primaryLabel.value === '去复习'
    || (section.value.recommendation?.action === 'review' && section.value.evidence.review_due)) {
    emit('review')
    return
  }
  emit('openSection', section.value)
}

function openMethod(item: MethodProgress) {
  if (!section.value) return
  emit('openSection', section.value, item.method)
}

function practiceFirst() {
  const node = weakNodes.value[0] ?? nodes.value[0]
  if (node) emit('practice', node.node_name)
}

function openNodeEvidence(node: NodeMastery) {
  if (!node.node_uid) return
  evidenceNode.value = node
  evidenceOpen.value = true
}

function openStuck() {
  if (!stuckItem.value) return
  emit('stuck', stuckItem.value.id.replace(/^stuck:/, ''))
}

function onKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape' && props.open) close()
}

let previousOverflow = ''
watch(() => props.open, async value => {
  if (value) {
    lastFocused = document.activeElement as HTMLElement | null
    await nextTick()
    closeBtn.value?.focus()
    previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
  } else {
    document.body.style.overflow = previousOverflow
    await nextTick()
    lastFocused?.focus()
  }
})

onMounted(() => document.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => {
  document.removeEventListener('keydown', onKeydown)
  document.body.style.overflow = previousOverflow
})
</script>

<template>
  <Teleport to="body">
    <div v-if="open && section" class="drawer-backdrop" @click.self="close">
        <aside class="drawer" role="dialog" aria-modal="true" :aria-label="section.section_name">
          <header class="drawer-head">
            <div>
              <p class="drawer-eyebrow mono">{{ section.chapter_name }}</p>
              <h2 class="drawer-title">{{ section.section_name }}</h2>
              <div class="drawer-badges">
                <span class="status-badge" :class="`status-${section.status}`">
                  {{ statusLabels[section.status] }}
                </span>
                <span class="soft-badge" :class="{ muted: !showMastery }">{{ masteryText }}</span>
                <span v-if="section.evidence.evidence_strength" class="soft-badge muted">
                  {{ section.evidence.evidence_strength === 'strong' ? '证据较强'
                    : section.evidence.evidence_strength === 'medium' ? '证据中等'
                      : '记录有限' }}
                </span>
              </div>
            </div>
            <button ref="closeBtn" class="drawer-close" type="button" aria-label="关闭" @click="close">
              <X :size="20" />
            </button>
          </header>

          <div class="drawer-scroll">
            <p class="drawer-conclusion">{{ section.conclusion }}</p>
            <p class="drawer-meta">{{ evidenceMeta }}</p>

            <div class="drawer-primary">
              <button class="aly-btn" type="button" @click="primary">
                {{ primaryLabel }} <ArrowRight :size="15" />
              </button>
              <button v-if="weakNodes.length" class="aly-btn-ghost" type="button" @click="practiceFirst">
                <Target :size="14" /> 练薄弱知识点
              </button>
            </div>

            <div class="drawer-ai">
              <button class="more-link" type="button" :disabled="explaining" @click="emit('explain')">
                <Sparkles :size="13" /> {{ explaining ? '正在生成只读解释…' : '让 AI 解释这份学情' }}
              </button>
              <p class="drawer-ai-note">只把已有规则结论交给模型；不新增证据、不写评级或掌握度。</p>
              <p v-if="explainError" class="drawer-ai-error" role="alert">{{ explainError }}</p>
              <p v-else-if="explanation" class="drawer-ai-result">{{ explanation.explanation }}</p>
            </div>

            <div class="drawer-metrics">
              <div class="metric">
                <span>近期正确率</span>
                <strong>{{ recentAccuracy }}</strong>
                <small>
                  {{ section.evidence.answered }} 题记录 ·
                  {{ accuracyTrendText(section.evidence.accuracy_delta,
                    section.evidence.recent_answered, section.evidence.previous_answered) }}
                </small>
              </div>
              <div class="metric">
                <span>错题</span>
                <strong>{{ section.evidence.wrong_total }}</strong>
                <small>其中近期 {{ section.evidence.wrong_recent }}</small>
              </div>
              <div class="metric">
                <span>开放卡点</span>
                <strong>{{ section.evidence.open_stuck }}</strong>
                <small>待确认解决</small>
              </div>
              <div class="metric">
                <span>到期复习</span>
                <strong>{{ section.evidence.review_due }}</strong>
                <small>共 {{ section.evidence.review_total }} 项</small>
              </div>
            </div>

            <section v-if="nodes.length" class="drawer-block">
              <div class="block-head">
                <h3>知识点掌握</h3>
                <span>点知识点去练同类题</span>
              </div>
              <div class="node-grid">
                <div
                  v-for="node in nodes"
                  :key="node.node_name"
                  class="node-card"
                  :class="nodeTone(node)"
                >
                  <button
                    type="button"
                    class="node-main"
                    :title="`去练「${node.node_name}」同类题`"
                    @click="emit('practice', node.node_name)"
                  >
                    <span class="node-name">{{ node.node_name }}</span>
                    <small>{{ showMastery ? `${node.mastery_label} · ${node.answered} 题` : `${node.answered} 题记录` }}</small>
                  </button>
                  <button
                    v-if="node.node_uid"
                    type="button"
                    class="node-evidence"
                    :aria-label="`查看「${node.node_name}」掌握度依据`"
                    @click="openNodeEvidence(node)"
                  >看依据</button>
                </div>
              </div>
            </section>

            <section v-if="methods.length" class="drawer-block">
              <div class="block-head">
                <h3>方法进度</h3>
                <span>只核对本人同方法、同版本任务</span>
              </div>
              <div class="method-list">
                <button
                  v-for="item in methods"
                  :key="item.capability_id"
                  type="button"
                  class="method-chip"
                  @click="openMethod(item)"
                >
                  <span>{{ item.label }}</span>
                  <small>{{ methodStatus(item) }}</small>
                </button>
              </div>
            </section>

            <details v-if="evidenceItems.length" class="drawer-details">
              <summary>证据明细（{{ evidenceItems.length }}）</summary>
              <ul>
                <li v-for="item in evidenceItems" :key="item.id">
                  <span class="evidence-tag">{{ evidenceKind(item) }}</span>
                  <span class="evidence-title">{{ item.title }}</span>
                  <span class="evidence-detail">{{ item.detail }}</span>
                </li>
              </ul>
            </details>
            <p v-else class="drawer-note">
              当前没有可展开的错题、卡点或错题共性；可先完成一次练习或任务。
            </p>

            <details class="drawer-details">
              <summary>事实 / 假设 / 未知（整课快照）</summary>
              <p v-if="snapshotLoading" class="drawer-note">正在读取证据快照…</p>
              <p v-else-if="snapshotError" class="drawer-note" role="alert">{{ snapshotError }}</p>
              <template v-else-if="snapshot">
                <div class="snapshot-group">
                  <strong>事实</strong>
                  <ul v-if="topFacts.length">
                    <li v-for="fact in topFacts" :key="fact.ref">{{ fact.label }}<span v-if="fact.detail"> · {{ fact.detail }}</span></li>
                  </ul>
                  <p v-else class="drawer-note">暂无已落库事实。</p>
                </div>
                <div class="snapshot-group">
                  <strong>观察假设</strong>
                  <ul v-if="topHypotheses.length">
                    <li v-for="item in topHypotheses" :key="item.id">{{ item.claim }}</li>
                  </ul>
                  <p v-else class="drawer-note">暂无观察假设。</p>
                </div>
                <div class="snapshot-group">
                  <strong>本节未知</strong>
                  <ul v-if="sectionUnknowns.length">
                    <li v-for="item in sectionUnknowns" :key="`${item.section_uid}:${item.method || ''}`">
                      {{ item.section_name }}<span v-if="item.method"> · {{ item.method }}</span>：{{ item.reason }}
                    </li>
                  </ul>
                  <p v-else class="drawer-note">本节没有登记未知项。</p>
                </div>
                <button class="more-link" type="button" @click="emit('archive')">
                  查看完整证据与学习档案 <ArrowRight :size="13" />
                </button>
              </template>
              <p v-else class="drawer-note">证据快照暂不可用。</p>
            </details>

            <div class="drawer-more">
              <button v-if="section.evidence.review_due" type="button" class="more-link" @click="emit('review')">
                <RotateCcw :size="13" /> 去复习
              </button>
              <button v-if="stuckItem" type="button" class="more-link" @click="openStuck">
                <AlertTriangle :size="13" /> 看卡点
              </button>
              <button v-if="section.evidence.mistake_items.length" type="button" class="more-link" @click="emit('mistakes')">
                <BookOpen :size="13" /> 看错题共性
              </button>
              <button type="button" class="more-link" @click="emit('route')">
                <CheckCircle2 :size="13" /> 看学习路线
              </button>
            </div>
          </div>

          <footer class="drawer-footer">
            <button class="aly-btn" type="button" @click="primary">
              {{ primaryLabel }} <ArrowRight :size="15" />
            </button>
            <span class="footer-note">只解释已有证据；不写评级或掌握度。</span>
          </footer>
          <DiagnosticPracticePanel v-if="courseId && diagnostics" :course-id="courseId" :checks="diagnostics"
            :section-uid="section.section_uid" :section-name="section.section_name" />
        </aside>
      </div>
  </Teleport>

  <MasteryEvidenceDrawer
    :open="evidenceOpen"
    :course-id="courseId"
    :node-name="evidenceNode?.node_name ?? ''"
    :node-uid="evidenceNode?.node_uid ?? null"
    @close="evidenceOpen = false"
  />
</template>

<style scoped lang="scss">
.drawer-backdrop {
  position: fixed;
  inset: 0;
  z-index: 80;
  display: flex;
  justify-content: flex-end;
  background: rgba(5, 5, 5, .58);
  backdrop-filter: blur(3px);
}

.drawer {
  display: flex;
  flex-direction: column;
  width: min(520px, 100%);
  height: 100%;
  overflow: hidden;
  border-left: 1px solid var(--border-strong);
  background: var(--bg-secondary);
  box-shadow: -22px 0 60px rgba(0, 0, 0, .38);
}

.drawer-head {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  padding: 24px 24px 16px;
  border-bottom: 1px solid var(--bg-divider);
}

.drawer-eyebrow {
  margin: 0 0 5px;
  font-size: 11px;
  color: var(--text-tertiary);
}

.drawer-title {
  margin: 0;
  font-size: 22px;
  line-height: 1.35;
  font-weight: 800;
  color: var(--text-primary);
}

.drawer-badges {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  margin-top: 9px;
}

.status-badge,
.soft-badge {
  display: inline-flex;
  align-items: center;
  padding: 3px 9px;
  border-radius: 999px;
  font-size: 10px;
  font-weight: 700;
}

.status-verified { color: var(--green); background: rgba(69, 208, 158, .12); }
.status-in_progress { color: var(--color-primary); background: var(--accent-soft); }
.status-observed_difficulty { color: var(--orange); background: rgba(216, 102, 77, .12); }
.status-pending_verification { color: #6aaee8; background: rgba(91, 155, 213, .12); }
.status-unevaluated { color: var(--text-tertiary); background: var(--bg-content); }

.soft-badge {
  color: var(--text-secondary);
  background: var(--bg-content);
  font-weight: 600;
}

.soft-badge.muted {
  color: var(--text-tertiary);
}

.drawer-close {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  flex: 0 0 34px;
  border: 1px solid var(--bg-divider);
  border-radius: 50%;
  background: var(--bg-content);
  color: var(--text-secondary);
}

.drawer-close:hover {
  color: var(--color-primary);
  border-color: var(--accent-border);
}

.drawer-scroll {
  flex: 1;
  overflow-y: auto;
  padding: 18px 24px 24px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.drawer-conclusion {
  margin: 0;
  font-size: 13px;
  line-height: 1.8;
  color: var(--text-secondary);
}

.drawer-meta {
  margin: -8px 0 0;
  font-size: 10px;
  line-height: 1.6;
  color: var(--text-tertiary);
}

.drawer-primary {
  display: flex;
  gap: 9px;
  flex-wrap: wrap;
}

.drawer-ai {
  display: flex;
  flex-direction: column;
  gap: 5px;
  padding: 10px 12px;
  border: 1px dashed var(--bg-divider);
  border-radius: var(--radius-sm);
  background: var(--bg-container);
}

.drawer-ai-note {
  margin: 0;
  font-size: 10px;
  line-height: 1.6;
  color: var(--text-tertiary);
}

.drawer-ai-result {
  margin: 4px 0 0;
  padding-top: 7px;
  border-top: 1px dashed var(--bg-divider);
  font-size: 11px;
  line-height: 1.75;
  color: var(--text-secondary);
  white-space: pre-wrap;
}

.drawer-ai-error {
  margin: 4px 0 0;
  color: var(--red);
  font-size: 11px;
  line-height: 1.6;
}

.snapshot-group {
  display: flex;
  flex-direction: column;
  gap: 3px;
  margin-top: 9px;
}

.snapshot-group strong {
  font-size: 11px;
  color: var(--text-primary);
}

.snapshot-group ul {
  margin: 0;
  padding-left: 16px;
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.snapshot-group li {
  font-size: 10px;
  line-height: 1.6;
  color: var(--text-secondary);
}

.snapshot-group .more-link {
  margin-top: 8px;
}

.drawer-metrics {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
}

.metric {
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding: 10px 11px;
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-sm);
  background: var(--bg-container);
}

.metric span {
  font-size: 10px;
  color: var(--text-tertiary);
}

.metric strong {
  font-size: 17px;
  color: var(--text-primary);
}

.metric small {
  font-size: 9px;
  color: var(--text-tertiary);
}

.drawer-block {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.block-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}

.block-head h3 {
  margin: 0;
  font-size: 13px;
  color: var(--text-primary);
}

.block-head span {
  font-size: 10px;
  color: var(--text-tertiary);
}

.node-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 7px;
}

.node-card {
  display: flex;
  align-items: stretch;
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-sm);
  background: var(--bg-container);
  overflow: hidden;
  transition: border-color .16s ease, background .16s ease, transform .16s ease;
}

.node-card:hover {
  transform: translateY(-1px);
  border-color: var(--accent-border);
  background: var(--bg-content);
}

.node-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 3px;
  padding: 9px 10px;
  border: 0;
  background: transparent;
  text-align: left;
  cursor: pointer;
}

.node-evidence {
  flex: 0 0 auto;
  padding: 0 8px;
  border: 0;
  border-left: 1px solid var(--bg-divider);
  background: transparent;
  font-size: 9px;
  color: var(--color-primary);
  cursor: pointer;
  white-space: nowrap;
}

.node-evidence:hover {
  background: var(--accent-soft);
}

.node-name {
  font-size: 11px;
  font-weight: 700;
  color: var(--text-primary);
  line-height: 1.4;
  overflow-wrap: anywhere;
}

.node-main small {
  font-size: 9px;
  color: var(--text-tertiary);
}

.node-card.band-weak { border-color: rgba(216, 102, 77, .3); }
.node-card.band-developing { border-color: rgba(91, 155, 213, .3); }
.node-card.band-solid { border-color: rgba(244, 114, 182, .25); }
.node-card.band-proficient { border-color: rgba(69, 208, 158, .28); }

.method-list {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}

.method-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 9px;
  border: 1px solid var(--bg-divider);
  border-radius: 999px;
  background: var(--bg-container);
  color: var(--text-secondary);
  font-size: 10px;
}

.method-chip:hover {
  border-color: var(--accent-border);
}

.method-chip small {
  color: var(--text-tertiary);
}

.drawer-details {
  border-top: 1px dashed var(--bg-divider);
  padding-top: 12px;
}

.drawer-details summary {
  cursor: pointer;
  font-size: 11px;
  color: var(--text-tertiary);
}

.drawer-details ul {
  display: flex;
  flex-direction: column;
  gap: 7px;
  margin: 10px 0 0;
  padding: 0;
  list-style: none;
}

.drawer-details li {
  display: flex;
  gap: 7px;
  align-items: baseline;
  font-size: 11px;
  line-height: 1.55;
}

.evidence-tag {
  flex-shrink: 0;
  padding: 1px 6px;
  border-radius: 999px;
  background: var(--bg-content);
  color: var(--text-tertiary);
  font-size: 9px;
}

.evidence-title {
  color: var(--text-secondary);
  overflow-wrap: anywhere;
}

.evidence-detail {
  color: var(--text-tertiary);
  flex-shrink: 0;
}

.drawer-note {
  margin: 0;
  font-size: 11px;
  line-height: 1.6;
  color: var(--text-tertiary);
}

.drawer-more {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
  padding-top: 2px;
}

.more-link {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--text-tertiary);
  font-size: 10px;
}

.more-link:hover {
  color: var(--color-primary);
}

.drawer-footer {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  padding: 14px 24px;
  border-top: 1px solid var(--bg-divider);
  background: var(--bg-container);
}

.footer-note {
  font-size: 10px;
  line-height: 1.5;
  color: var(--text-tertiary);
}

.drawer-enter-active,
.drawer-leave-active {
  transition: opacity .2s ease;
}

.drawer-enter-active .drawer,
.drawer-leave-active .drawer {
  transition: transform .24s ease;
}

.drawer-enter-from,
.drawer-leave-to {
  opacity: 0;
}

.drawer-enter-from .drawer,
.drawer-leave-to .drawer {
  transform: translateX(24px);
}

@media (max-width: 620px) {
  .drawer-head {
    padding: 18px 16px 14px;
  }

  .drawer-scroll {
    padding: 14px 16px 18px;
  }

  .drawer-footer {
    padding: 12px 16px;
  }

  .drawer-metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .drawer-title {
    font-size: 19px;
  }

  .node-grid {
    grid-template-columns: 1fr;
  }
}
</style>
