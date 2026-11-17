<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import type {
  ChapterStatus, CourseStatus, EvidenceItem, NodeMastery, SectionStatus,
  StudyStatusExplanation,
} from '@/api/studyPlan'
import {
  bandForScore, evidenceCoverageText, evidenceStrengthLabels, evidenceStrengthTones,
  formatCapturedAt, formatPercent, formatPoints, masteryBandLabels, masteryBandTones,
  masteryScore, statusLabels, trendTone, verificationCoverageText,
} from './model'

const props = defineProps<{
  status: CourseStatus | null
  loading?: boolean
  error?: string
  windowDays?: number
  explanation?: StudyStatusExplanation | null
  explaining?: boolean
  explainError?: string
}>()
const emit = defineEmits<{
  retry: []
  route: []
  window: [days: number]
  open: [section: Pick<SectionStatus, 'section_uid' | 'chapter_uid' | 'capability_id'> & { method?: string }]
  explain: []
}>()

type FilterKind = 'all' | 'recorded' | 'weak' | 'verify' | 'difficulty'
const filter = ref<FilterKind>('all')
const selected = ref<SectionStatus | null>(null)
const windows = [30, 90, 365]

const learner = computed(() => props.status?.learner ?? null)
const conclusions = computed(() => props.status?.conclusions ?? [])
const sources = computed(() => (props.status?.sources ?? []).filter(source => source.count > 0))
const averageBand = computed(() => bandForScore(learner.value?.average_mastery))
const activeWindow = computed(() => props.windowDays ?? props.status?.window_days ?? 30)

const filters: Array<{ key: FilterKind; label: string }> = [
  { key: 'all', label: '全部' },
  { key: 'recorded', label: '有记录' },
  { key: 'weak', label: '薄弱/发展中' },
  { key: 'verify', label: '待验证/进行中' },
  { key: 'difficulty', label: '有困难' },
]

function matchesFilter(section: SectionStatus): boolean {
  if (filter.value === 'all') return true
  if (filter.value === 'recorded') return !section.flags.missing_records
  if (filter.value === 'weak') {
    return section.evidence.mastery_band === 'weak' || section.evidence.mastery_band === 'developing'
  }
  if (filter.value === 'verify') {
    return section.status === 'pending_verification' || section.status === 'in_progress'
      || section.flags.pending_verification || section.flags.in_progress
  }
  return section.flags.observed_difficulty
}

const visibleChapters = computed(() => (props.status?.chapters ?? [])
  .map(chapter => ({ ...chapter, visibleSections: chapter.sections.filter(matchesFilter) }))
  .filter(chapter => chapter.visibleSections.length > 0))

const visibleCount = computed(() => visibleChapters.value
  .reduce((sum, chapter) => sum + chapter.visibleSections.length, 0))

function sectionItems(section: SectionStatus): EvidenceItem[] {
  return [...section.evidence.wrong_items, ...section.evidence.mistake_items, ...section.evidence.stuck_items]
}
function hasItems(section: SectionStatus): boolean {
  return sectionItems(section).length > 0
}
function recordedMethods(section: SectionStatus) {
  return (section.methods ?? []).filter(item => item.progress.run_id)
}
function methodStatus(item: NonNullable<SectionStatus['methods']>[number]): string {
  if (item.progress.verification_status === 'verified') return '已独立验证'
  if (item.progress.status === 'in_progress') return '进行中'
  if (!item.can_verify) return item.progress.status === 'completed' ? '阅读完成' : '可阅读'
  return '待独立验证'
}
function chapterStats(chapter: ChapterStatus): string {
  const parts = [
    `${chapter.evidence_sections}/${chapter.sections.length} 节有记录`,
    `独立通过 ${chapter.progress.verified}`,
    `平均掌握度 ${masteryScore(chapter.average_mastery)}`,
    `近期正确率 ${formatPercent(chapter.recent_accuracy)}`,
  ]
  return parts.join(' · ')
}
function heatClass(section: SectionStatus): string {
  if (section.flags.missing_records) return 'heat-empty'
  if (section.flags.observed_difficulty) return 'heat-problem'
  const band = section.evidence.mastery_band
  if (band === 'untracked') return 'heat-recorded'
  return `heat-${band}`
}
function heatLabel(section: SectionStatus): string {
  const band = section.evidence.mastery_band === 'untracked'
    ? '暂无掌握度'
    : section.evidence.mastery_label
  return `${section.section_name} · ${band} · ${statusLabels[section.status]}`
}
function nodeSummary(nodes: NodeMastery[]): string {
  return nodes.map(node => `${node.node_name} ${masteryScore(node.mastery_degree)}`).join('；')
}
function closeDrawer() {
  selected.value = null
}
function onKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape' && selected.value) closeDrawer()
}
onMounted(() => document.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => document.removeEventListener('keydown', onKeydown))
</script>

<template>
  <section class="aly-panel course-status" aria-label="课程学情">
    <div v-if="loading && !status" class="status-state">
      <span class="spinner" />
      <p>正在读取课程学情…</p>
    </div>
    <div v-else-if="error" class="status-state" role="alert">
      <p>{{ error }}</p>
      <button class="aly-btn-ghost" @click="emit('retry')">重新读取</button>
    </div>
    <template v-else-if="status">
      <div class="status-head">
        <div>
          <p class="status-eyebrow mono">课程学情 · {{ status.course_name }}</p>
          <h2 class="status-title">先看清证据，再决定下一步。</h2>
        </div>
        <div class="status-meta">
          <span class="status-time mono">采集于 {{ formatCapturedAt(status.captured_at) }}</span>
          <span class="aly-badge">{{ learner?.total ?? 0 }} 个小节</span>
        </div>
      </div>

      <div v-if="conclusions.length" class="conclusion-card">
        <div class="block-head">
          <h3>学情结论</h3>
          <span class="block-note">由当前证据生成，不写回评级或掌握度</span>
        </div>
        <ul class="conclusion-list">
          <li v-for="(item, index) in conclusions" :key="index">{{ item }}</li>
        </ul>
        <div class="explain-actions">
          <button class="aly-btn-ghost" :disabled="explaining" @click="emit('explain')">
            {{ explaining ? '正在生成只读解释…' : '让 AI 解释这份学情' }}
          </button>
          <span class="block-note">只解释已有证据，不写回评级或掌握度</span>
        </div>
        <div v-if="explanation" class="ai-explain" role="status">
          <p class="ai-explain-label mono">AI 只读解释</p>
          <p class="ai-explain-text">{{ explanation.explanation }}</p>
        </div>
        <p v-else-if="explainError" class="ai-explain-error" role="alert">{{ explainError }}</p>
      </div>

      <div v-if="learner" class="metric-grid" aria-label="整课指标">
        <div class="metric-card">
          <span class="metric-label">证据覆盖</span>
          <strong class="metric-value mono">{{ evidenceCoverageText(learner) }}</strong>
          <span class="metric-note">有作答、任务或复习记录</span>
        </div>
        <div class="metric-card">
          <span class="metric-label">独立验证</span>
          <strong class="metric-value mono">{{ verificationCoverageText(learner) }}</strong>
          <span class="metric-note">已通过的小节才计入</span>
        </div>
        <div class="metric-card">
          <span class="metric-label">平均掌握度</span>
          <strong class="metric-value mono">{{ masteryScore(learner.average_mastery) }}</strong>
          <span class="aly-badge" :class="`tone-${masteryBandTones[averageBand]}`">
            {{ masteryBandLabels[averageBand] }} · 账本口径
          </span>
        </div>
        <div class="metric-card">
          <span class="metric-label">近期正确率（{{ activeWindow }} 天）</span>
          <strong class="metric-value mono">{{ formatPercent(learner.recent_accuracy) }}</strong>
          <span class="metric-note">{{ learner.recent_answered }} 题判分作答</span>
          <span class="aly-badge" :class="`tone-${trendTone(learner.accuracy_delta)}`">
            {{ formatPoints(learner.accuracy_delta) }}
          </span>
        </div>
        <div class="metric-card">
          <span class="metric-label">复习稳定度</span>
          <strong class="metric-value mono">{{ formatPercent(learner.review_stability) }}</strong>
          <span class="metric-note">{{ learner.review_due }} 个到期 / 共 {{ learner.review_total }} 个</span>
        </div>
        <div class="metric-card">
          <span class="metric-label">证据强度</span>
          <strong class="metric-value">
            <span class="aly-badge" :class="`tone-${evidenceStrengthTones[learner.evidence_strength]}`">
              {{ evidenceStrengthLabels[learner.evidence_strength] }}
            </span>
          </strong>
          <span class="metric-note">强/中/弱只表示证据多少</span>
        </div>
      </div>

      <div v-if="sources.length" class="source-row" aria-label="证据来源">
        <span class="source-label">依据</span>
        <span v-for="source in sources" :key="source.id" class="source-chip">
          {{ source.label }} {{ source.count }}
        </span>
      </div>

      <div class="toolbar">
        <div class="range-tabs" aria-label="时间窗">
          <button v-for="days in windows" :key="days" class="range-tab"
            :class="{ active: activeWindow === days }" @click="emit('window', days)">
            近 {{ days }} 天
          </button>
        </div>
        <div class="filter-tabs" aria-label="小节筛选">
          <button v-for="item in filters" :key="item.key" class="filter-tab"
            :class="{ active: filter === item.key }" @click="filter = item.key">
            {{ item.label }}
          </button>
        </div>
        <span class="toolbar-count">显示 {{ visibleCount }} 节</span>
      </div>

      <div class="heatmap-block">
        <div class="block-head">
          <h3>整课掌握热力图</h3>
          <span class="block-note">每格一节；点格子查看证据，颜色按账本分档</span>
        </div>
        <div class="heat-legend">
          <span><i class="heat-dot heat-empty" />无记录</span>
          <span><i class="heat-dot heat-recorded" />有记录</span>
          <span><i class="heat-dot heat-weak" />薄弱</span>
          <span><i class="heat-dot heat-developing" />发展中</span>
          <span><i class="heat-dot heat-solid" />基本掌握</span>
          <span><i class="heat-dot heat-proficient" />熟练</span>
          <span><i class="heat-dot heat-problem" />有困难</span>
        </div>
        <div class="heat-grid">
          <template v-for="chapter in status.chapters" :key="chapter.chapter_uid">
            <div class="heat-chapter" :title="chapter.chapter_name">{{ chapter.chapter_name }}</div>
            <div class="heat-cells">
              <button v-for="section in chapter.sections" :key="section.section_uid"
                class="heat-cell" :class="heatClass(section)" :title="heatLabel(section)"
                :aria-label="heatLabel(section)" @click="selected = section" />
            </div>
          </template>
        </div>
      </div>

      <div class="chapter-block">
        <div class="block-head">
          <h3>章节掌握画像</h3>
          <span class="block-note">点章节查看小节证据；动作请到学习路线页</span>
        </div>
        <p v-if="!visibleChapters.length" class="empty-filter">当前筛选下没有小节；切回“全部”或调整时间窗。</p>
        <section v-for="chapter in visibleChapters" :key="chapter.chapter_uid" class="chapter-card">
          <div class="chapter-head">
            <div class="chapter-title-row">
              <h4 class="chapter-name">{{ chapter.chapter_name }}</h4>
              <span class="aly-badge" :class="`tone-${evidenceStrengthTones[chapter.evidence_strength]}`">
                {{ evidenceStrengthLabels[chapter.evidence_strength] }}
              </span>
            </div>
            <span class="chapter-stats mono">{{ chapterStats(chapter) }}</span>
          </div>
          <p class="chapter-conclusion">{{ chapter.conclusion }}</p>
          <div v-if="chapter.focus_items.length" class="focus-row">
            <span class="focus-label">重点问题</span>
            <span v-for="item in chapter.focus_items" :key="item" class="focus-chip">{{ item }}</span>
          </div>

          <details class="section-details">
            <summary>查看 {{ chapter.visibleSections.length }} 个小节证据</summary>
            <ul class="section-list">
              <li v-for="section in chapter.visibleSections" :key="section.section_uid" class="section-item">
                <div class="section-head">
                  <div class="section-title-row">
                    <button class="section-name" @click="selected = section">{{ section.section_name }}</button>
                    <span class="aly-badge" :class="`status-${section.status}`">
                      {{ statusLabels[section.status] }}
                    </span>
                    <span class="aly-badge" :class="`tone-${masteryBandTones[section.evidence.mastery_band]}`">
                      {{ section.evidence.mastery_label }}
                    </span>
                    <span class="aly-badge" :class="`tone-${evidenceStrengthTones[section.evidence.evidence_strength]}`">
                      {{ evidenceStrengthLabels[section.evidence.evidence_strength] }}
                    </span>
                  </div>
                  <span class="section-degree mono">
                    掌握度 {{ masteryScore(section.evidence.mastery_degree) }}
                  </span>
                </div>
                <div class="mastery-track" aria-hidden="true">
                  <div class="mastery-fill" :style="{ width: Math.min(100, section.evidence.mastery_degree / 5 * 100) + '%' }" />
                </div>
                <div class="section-metrics">
                  <span>近期 {{ formatPercent(section.evidence.recent_accuracy) }}（{{ section.evidence.recent_answered }} 题）</span>
                  <span class="trend" :class="`tone-${trendTone(section.evidence.accuracy_delta)}`">
                    {{ formatPoints(section.evidence.accuracy_delta) }}
                  </span>
                  <span>错题 {{ section.evidence.wrong_total }}</span>
                  <span>卡点 {{ section.evidence.open_stuck }}</span>
                  <span>错题共性 {{ section.evidence.active_mistakes }}</span>
                  <span>到期复习 {{ section.evidence.review_due }}/{{ section.evidence.review_total }}</span>
                </div>
                <div v-if="section.evidence.weak_nodes.length" class="node-row">
                  <span class="node-label">薄弱知识点</span>
                  <span v-for="node in section.evidence.weak_nodes" :key="node.node_name"
                    class="node-chip tone-orange">
                    {{ node.node_name }} {{ masteryScore(node.mastery_degree) }}
                  </span>
                </div>
                <div v-if="section.evidence.strong_nodes.length" class="node-row">
                  <span class="node-label">已掌握</span>
                  <span v-for="node in section.evidence.strong_nodes" :key="node.node_name"
                    class="node-chip tone-green">
                    {{ node.node_name }} {{ masteryScore(node.mastery_degree) }}
                  </span>
                </div>
                <p class="section-conclusion">{{ section.conclusion }}</p>
                <div v-if="recordedMethods(section).length" class="focus-row" aria-label="方法级进展">
                  <span v-for="item in recordedMethods(section)" :key="item.capability_id" class="focus-chip">
                    {{ item.label }} · {{ methodStatus(item) }}
                  </span>
                </div>
                <ul v-if="hasItems(section)" class="evidence-items">
                  <li v-for="item in sectionItems(section)" :key="item.id">
                    <span class="evidence-title">{{ item.title }}</span>
                    <span class="evidence-detail">{{ item.detail }}</span>
                  </li>
                </ul>
              </li>
            </ul>
          </details>
        </section>
      </div>

      <div class="status-footer">
        <p>这里只解释已有证据；开始、继续、复习和本周安排在学习路线页。</p>
        <button class="aly-btn" @click="emit('route')">查看学习路线</button>
      </div>
    </template>

    <Teleport to="body">
      <div v-if="selected" class="drawer-backdrop" @click.self="closeDrawer">
        <aside class="drawer" role="dialog" aria-modal="true" :aria-label="selected.section_name">
          <header class="drawer-head">
            <div>
              <p class="drawer-eyebrow mono">{{ selected.chapter_name }}</p>
              <h3 class="drawer-title">{{ selected.section_name }}</h3>
            </div>
            <button class="drawer-close" aria-label="关闭" @click="closeDrawer">×</button>
          </header>
          <div class="drawer-badges">
            <span class="aly-badge" :class="`status-${selected.status}`">{{ statusLabels[selected.status] }}</span>
            <span class="aly-badge" :class="`tone-${masteryBandTones[selected.evidence.mastery_band]}`">
              {{ selected.evidence.mastery_label }} {{ masteryScore(selected.evidence.mastery_degree) }}
            </span>
            <span class="aly-badge" :class="`tone-${evidenceStrengthTones[selected.evidence.evidence_strength]}`">
              {{ evidenceStrengthLabels[selected.evidence.evidence_strength] }}
            </span>
          </div>
          <p class="drawer-conclusion">{{ selected.conclusion }}</p>
          <div v-if="selected.evidence.checkpoint_feedback" class="section-conclusion">
            <strong>最近一次可定位的偏差</strong>
            <p>{{ selected.evidence.checkpoint_feedback.label }} · {{ selected.evidence.checkpoint_feedback.hint }}</p>
          </div>
          <section v-if="selected.methods?.length" class="drawer-block">
            <h4>方法进度</h4>
            <div class="focus-row">
              <button v-for="item in selected.methods" :key="item.capability_id" class="focus-chip" type="button"
                @click="emit('open', { section_uid: selected.section_uid, chapter_uid: selected.chapter_uid, capability_id: item.capability_id, method: item.method }); closeDrawer()">
                {{ item.label }} · {{ methodStatus(item) }}
              </button>
            </div>
          </section>
          <div class="drawer-metrics">
            <span>近期正确率 {{ formatPercent(selected.evidence.recent_accuracy) }}（{{ selected.evidence.recent_answered }} 题）</span>
            <span :class="`trend tone-${trendTone(selected.evidence.accuracy_delta)}`">
              {{ formatPoints(selected.evidence.accuracy_delta) }}
            </span>
            <span>错题 {{ selected.evidence.wrong_total }}</span>
            <span>开放卡点 {{ selected.evidence.open_stuck }}</span>
            <span>错题共性 {{ selected.evidence.active_mistakes }}</span>
            <span>到期复习 {{ selected.evidence.review_due }}/{{ selected.evidence.review_total }}</span>
          </div>

          <section v-if="selected.evidence.nodes.length" class="drawer-block">
            <h4>知识点掌握</h4>
            <ul class="node-list">
              <li v-for="node in selected.evidence.nodes" :key="node.node_name">
                <span class="node-name">{{ node.node_name }}</span>
                <span class="node-value mono">{{ masteryScore(node.mastery_degree) }}</span>
                <span class="node-meta">{{ node.answered }} 题 · 正确率 {{ formatPercent(node.accuracy) }}</span>
              </li>
            </ul>
            <p v-if="selected.evidence.weak_nodes.length" class="drawer-note">
              薄弱：{{ nodeSummary(selected.evidence.weak_nodes) }}
            </p>
            <p v-if="selected.evidence.strong_nodes.length" class="drawer-note">
              已掌握：{{ nodeSummary(selected.evidence.strong_nodes) }}
            </p>
          </section>

          <section v-if="hasItems(selected)" class="drawer-block">
            <h4>证据明细</h4>
            <ul class="drawer-items">
              <li v-for="item in sectionItems(selected)" :key="item.id">
                <span class="evidence-title">{{ item.title }}</span>
                <span class="evidence-detail">{{ item.detail }}</span>
              </li>
            </ul>
          </section>
          <p v-else class="drawer-note">当前没有可展开的错题、卡点或错题共性；可先完成一次练习或任务。</p>

          <footer class="drawer-actions">
            <button class="aly-btn" @click="emit('open', selected); closeDrawer()">去对话工作台</button>
            <button class="aly-btn-ghost" @click="emit('route'); closeDrawer()">看学习路线</button>
          </footer>
        </aside>
      </div>
    </Teleport>
  </section>
</template>

<style scoped lang="scss">
.course-status { display: flex; flex-direction: column; gap: 16px; }
.status-state { display: flex; flex-direction: column; align-items: center; gap: 10px; padding: 30px 16px; color: var(--text-secondary); }
.status-head { display: flex; justify-content: space-between; gap: 16px; align-items: flex-start; flex-wrap: wrap; }
.status-eyebrow { margin: 0 0 6px; font-size: 11px; color: var(--text-tertiary); letter-spacing: .04em; }
.status-title { margin: 0; font-size: 15px; line-height: 1.7; color: var(--text-primary); font-weight: 600; }
.status-meta { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.status-time { font-size: 11px; color: var(--text-tertiary); }
.block-head { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
.block-head h3 { margin: 0; font-size: 13px; color: var(--text-primary); }
.block-note { font-size: 10px; color: var(--text-tertiary); }
.conclusion-card { border: 1px solid var(--accent-border); border-radius: var(--radius-sm); padding: 12px 14px; background: var(--accent-soft); display: flex; flex-direction: column; gap: 8px; }
.conclusion-list { margin: 0; padding-left: 18px; display: flex; flex-direction: column; gap: 5px; }
.conclusion-list li { font-size: 12px; line-height: 1.7; color: var(--text-primary); }
.explain-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.ai-explain { border: 1px solid var(--bg-divider); border-radius: var(--radius-sm); padding: 10px 12px; background: var(--bg-content); display: flex; flex-direction: column; gap: 4px; }
.ai-explain-label { margin: 0; font-size: 10px; color: var(--text-tertiary); }
.ai-explain-text { margin: 0; font-size: 12px; line-height: 1.8; color: var(--text-secondary); white-space: pre-wrap; }
.ai-explain-error { margin: 0; font-size: 11px; color: var(--orange); }
.metric-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(145px, 1fr)); gap: 10px; }
.metric-card { border: 1px solid var(--bg-divider); border-radius: var(--radius-sm); padding: 10px 12px; display: flex; flex-direction: column; gap: 4px; background: var(--bg-content); min-height: 88px; }
.metric-label { font-size: 10px; color: var(--text-tertiary); }
.metric-value { font-size: 16px; font-weight: 800; color: var(--text-primary); line-height: 1.2; }
.metric-note { font-size: 10px; color: var(--text-tertiary); line-height: 1.5; }
.source-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 11px; color: var(--text-tertiary); }
.source-label { font-weight: 700; color: var(--text-secondary); }
.source-chip { padding: 2px 8px; border-radius: 999px; background: var(--bg-content); border: 1px solid var(--bg-divider); }
.toolbar { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; border-top: 1px dashed var(--bg-divider); padding-top: 12px; }
.range-tabs, .filter-tabs { display: inline-flex; gap: 4px; flex-wrap: wrap; }
.range-tab, .filter-tab { border: 1px solid var(--bg-divider); background: var(--bg-content); color: var(--text-secondary); border-radius: 999px; padding: 4px 10px; font-size: 10px; cursor: pointer; }
.range-tab.active, .filter-tab.active { border-color: var(--accent-border); background: var(--accent-soft); color: var(--color-primary); font-weight: 700; }
.toolbar-count { margin-left: auto; font-size: 10px; color: var(--text-tertiary); }
.heatmap-block { display: flex; flex-direction: column; gap: 8px; }
.heat-legend { display: flex; gap: 10px; flex-wrap: wrap; font-size: 10px; color: var(--text-tertiary); }
.heat-legend span { display: inline-flex; align-items: center; gap: 4px; }
.heat-dot { width: 10px; height: 10px; border-radius: 3px; display: inline-block; border: 1px solid transparent; }
.heat-grid { display: grid; grid-template-columns: 112px minmax(0, 1fr); gap: 5px 8px; align-items: center; }
.heat-chapter { font-size: 10px; color: var(--text-tertiary); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.heat-cells { display: flex; gap: 3px; flex-wrap: wrap; }
.heat-cell { width: 18px; height: 18px; border-radius: 4px; border: 1px solid transparent; padding: 0; cursor: pointer; }
.heat-cell:hover, .heat-cell:focus-visible { outline: 2px solid var(--color-primary); outline-offset: 1px; }
.heat-empty { background: var(--bg-content); border-color: var(--bg-divider); }
.heat-recorded { background: rgba(75, 139, 214, .18); border-color: rgba(75, 139, 214, .35); }
.heat-weak { background: rgba(230, 145, 56, .55); }
.heat-developing { background: rgba(75, 139, 214, .55); }
.heat-solid { background: rgba(214, 93, 143, .5); }
.heat-proficient { background: rgba(47, 158, 117, .55); }
.heat-problem { background: rgba(230, 145, 56, .85); }
.chapter-block { display: flex; flex-direction: column; gap: 10px; }
.empty-filter { margin: 0; padding: 16px; font-size: 12px; color: var(--text-tertiary); text-align: center; }
.chapter-card { border: 1px solid var(--bg-divider); border-radius: var(--radius-sm); padding: 12px 14px; display: flex; flex-direction: column; gap: 8px; }
.chapter-head { display: flex; flex-direction: column; gap: 4px; }
.chapter-title-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.chapter-name { margin: 0; font-size: 13px; font-weight: 700; color: var(--text-primary); }
.chapter-stats { font-size: 10px; color: var(--text-tertiary); line-height: 1.5; }
.chapter-conclusion { margin: 0; font-size: 12px; line-height: 1.7; color: var(--text-secondary); }
.focus-row { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.focus-label { font-size: 10px; color: var(--text-tertiary); }
.focus-chip { font-size: 10px; padding: 2px 8px; border-radius: 999px; background: rgba(230, 145, 56, .10); color: var(--orange); }
.section-details summary { cursor: pointer; font-size: 11px; color: var(--text-tertiary); padding: 4px 0; }
.section-list { list-style: none; margin: 6px 0 0; padding: 0; display: flex; flex-direction: column; gap: 10px; }
.section-item { border-top: 1px dashed var(--bg-divider); padding-top: 10px; display: flex; flex-direction: column; gap: 6px; }
.section-head { display: flex; justify-content: space-between; gap: 10px; flex-wrap: wrap; align-items: flex-start; }
.section-title-row { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.section-name { border: 0; background: transparent; padding: 0; font-size: 12px; font-weight: 700; color: var(--text-primary); cursor: pointer; text-align: left; }
.section-name:hover { color: var(--color-primary); text-decoration: underline; }
.section-degree { font-size: 10px; color: var(--text-tertiary); white-space: nowrap; }
.mastery-track { height: 5px; border-radius: 999px; background: var(--bg-divider); overflow: hidden; }
.mastery-fill { height: 100%; border-radius: 999px; background: var(--color-primary); }
.section-metrics { display: flex; gap: 10px; flex-wrap: wrap; font-size: 10px; color: var(--text-tertiary); }
.section-metrics .trend { padding: 0 6px; border-radius: 999px; }
.node-row { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.node-label { font-size: 10px; color: var(--text-tertiary); }
.node-chip { font-size: 10px; padding: 2px 8px; border-radius: 999px; }
.section-conclusion { margin: 0; font-size: 12px; line-height: 1.7; color: var(--text-secondary); }
.evidence-items { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 4px; }
.evidence-items li { display: flex; gap: 8px; align-items: baseline; font-size: 11px; line-height: 1.5; }
.evidence-title { color: var(--text-secondary); overflow-wrap: anywhere; }
.evidence-detail { color: var(--text-tertiary); flex-shrink: 0; }
.status-footer { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; border-top: 1px dashed var(--bg-divider); padding-top: 12px; }
.status-footer p { margin: 0; font-size: 11px; color: var(--text-tertiary); line-height: 1.6; }
.status-verified { background: rgba(47, 158, 117, .14); color: var(--green, #2f9e75); }
.status-in_progress { background: var(--accent-soft); color: var(--color-primary); }
.status-observed_difficulty { background: rgba(230, 145, 56, .14); color: var(--orange); }
.status-pending_verification { background: rgba(75, 139, 214, .14); color: #4b8bd6; }
.status-unevaluated { background: var(--bg-content); color: var(--text-tertiary); }
.tone-green { background: rgba(47, 158, 117, .14); color: var(--green, #2f9e75); }
.tone-pink { background: var(--accent-soft); color: var(--color-primary); }
.tone-blue { background: rgba(75, 139, 214, .14); color: #4b8bd6; }
.tone-orange { background: rgba(230, 145, 56, .14); color: var(--orange); }
.tone-muted { background: var(--bg-content); color: var(--text-tertiary); }
.spinner { width: 22px; height: 22px; border-radius: 50%; border: 2px solid var(--bg-divider); border-top-color: var(--color-primary); animation: spin .9s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
.drawer-backdrop { position: fixed; inset: 0; z-index: 80; background: rgba(8, 8, 12, .58); display: flex; justify-content: flex-end; }
.drawer { width: min(460px, 100%); height: 100%; overflow-y: auto; background: var(--bg-panel, #15151b); border-left: 1px solid var(--bg-divider); padding: 20px; display: flex; flex-direction: column; gap: 12px; box-shadow: -18px 0 40px rgba(0, 0, 0, .35); }
.drawer-head { display: flex; justify-content: space-between; gap: 12px; align-items: flex-start; }
.drawer-eyebrow { margin: 0 0 4px; font-size: 10px; color: var(--text-tertiary); }
.drawer-title { margin: 0; font-size: 17px; color: var(--text-primary); }
.drawer-close { border: 0; background: transparent; color: var(--text-tertiary); font-size: 24px; line-height: 1; cursor: pointer; }
.drawer-badges { display: flex; gap: 6px; flex-wrap: wrap; }
.drawer-conclusion { margin: 0; font-size: 12px; line-height: 1.8; color: var(--text-secondary); }
.drawer-metrics { display: flex; gap: 8px; flex-wrap: wrap; font-size: 10px; color: var(--text-tertiary); }
.drawer-metrics span { padding: 3px 8px; border-radius: 999px; background: var(--bg-content); border: 1px solid var(--bg-divider); }
.drawer-block { border-top: 1px dashed var(--bg-divider); padding-top: 10px; display: flex; flex-direction: column; gap: 6px; }
.drawer-block h4 { margin: 0; font-size: 12px; color: var(--text-primary); }
.node-list, .drawer-items { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 5px; }
.node-list li, .drawer-items li { display: flex; gap: 8px; align-items: baseline; font-size: 11px; line-height: 1.5; }
.node-name { color: var(--text-secondary); flex: 1; min-width: 0; overflow-wrap: anywhere; }
.node-value { color: var(--text-primary); font-weight: 700; }
.node-meta { color: var(--text-tertiary); flex-shrink: 0; }
.drawer-note { margin: 0; font-size: 11px; line-height: 1.7; color: var(--text-tertiary); }
.drawer-actions { display: flex; gap: 10px; flex-wrap: wrap; border-top: 1px dashed var(--bg-divider); padding-top: 12px; margin-top: auto; }
@media (max-width: 700px) {
  .status-head { flex-direction: column; }
  .status-footer { flex-direction: column; align-items: stretch; }
  .heat-grid { grid-template-columns: 88px minmax(0, 1fr); }
  .heat-cell { width: 16px; height: 16px; }
  .metric-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .toolbar-count { margin-left: 0; }
}
@media (max-width: 420px) {
  .metric-grid { grid-template-columns: 1fr; }
  .heat-grid { grid-template-columns: 1fr; }
  .heat-chapter { white-space: normal; }
  .drawer { padding: 16px; }
}
</style>
