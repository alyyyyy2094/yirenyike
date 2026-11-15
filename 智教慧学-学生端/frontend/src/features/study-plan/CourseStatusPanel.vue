<script setup lang="ts">
import { computed } from 'vue'
import type { ChapterStatus, CourseStatus, SectionStatus } from '@/api/studyPlan'
import {
  actionLabels, categoryCards, formatCapturedAt, stageLabels, statusLabels,
} from './model'

const props = defineProps<{ status: CourseStatus | null; loading?: boolean; error?: string }>()
const emit = defineEmits<{
  section: [section: SectionStatus]
  retry: []
}>()

const cards = computed(() => props.status ? categoryCards(props.status.learner) : [])
const sources = computed(() => (props.status?.sources ?? []).filter(source => source.count > 0))
function sectionHint(section: SectionStatus): string {
  const parts = []
  if (section.evidence.wrong_total) parts.push(`错题 ${section.evidence.wrong_total}`)
  if (section.evidence.open_stuck) parts.push(`卡点 ${section.evidence.open_stuck}`)
  if (section.evidence.review_due) parts.push(`到期复习 ${section.evidence.review_due}`)
  if (section.evidence.answered) parts.push(`作答 ${section.evidence.answered}`)
  return parts.join(' · ') || '暂无该小节记录'
}
function chapterAction(chapter: ChapterStatus): string {
  const counts = chapter.counts
  if (counts.in_progress) return `进行中 ${counts.in_progress}`
  if (counts.observed_difficulty) return `薄弱 ${counts.observed_difficulty}`
  if (counts.pending_verification) return `待验证 ${counts.pending_verification}`
  if (counts.unevaluated) return `未评估 ${counts.unevaluated}`
  return '已完成'
}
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
          <h2 class="status-title">{{ status.message }}</h2>
        </div>
        <div class="status-meta">
          <span class="status-time mono">采集于 {{ formatCapturedAt(status.captured_at) }}</span>
          <span class="aly-badge">{{ status.learner.total }} 个小节</span>
        </div>
      </div>

      <div class="category-grid" aria-label="学情分类">
        <div v-for="card in cards" :key="card.key" class="category-card" :class="`tone-${card.tone}`">
          <span class="category-value mono">{{ card.value }}</span>
          <span class="category-label">{{ card.label }}</span>
        </div>
      </div>

      <div v-if="sources.length" class="source-row" aria-label="证据来源">
        <span class="source-label">依据</span>
        <span v-for="source in sources" :key="source.id" class="source-chip">
          {{ source.label }} {{ source.count }}
        </span>
        <span v-if="!status.learner.has_records" class="source-chip muted">尚无作答记录，按起步路线安排</span>
      </div>

      <div v-if="status.suggestions.length" class="suggestion-block">
        <div class="block-head">
          <h3>建议优先</h3>
          <span class="block-note">按当前证据排序，不代表教学结论</span>
        </div>
        <ol class="suggestion-list">
          <li v-for="(section, index) in status.suggestions" :key="section.section_uid" class="suggestion-item">
            <span class="suggestion-rank mono">{{ index + 1 }}</span>
            <div class="suggestion-main">
              <p class="suggestion-title">{{ section.chapter_name }} · {{ section.section_name }}</p>
              <p class="suggestion-reason">
                {{ section.recommendation?.reason_text || '按当前证据安排。' }}
                <span v-if="section.recommendation?.stage" class="stage-tag">
                  {{ stageLabels[section.recommendation.stage] }}
                </span>
              </p>
              <p class="suggestion-evidence">{{ sectionHint(section) }}</p>
            </div>
            <button class="aly-btn-ghost suggestion-action" @click="emit('section', section)">
              {{ actionLabels[section.recommendation?.action || 'start'] }}
            </button>
          </li>
        </ol>
      </div>

      <div class="chapter-block">
        <div class="block-head">
          <h3>章节与可选小节</h3>
          <span class="block-note">点章节查看小节；点小节进入对话工作台</span>
        </div>
        <details v-for="chapter in status.chapters" :key="chapter.chapter_uid" class="chapter-item">
          <summary class="chapter-summary">
            <span class="chapter-name">{{ chapter.chapter_name }}</span>
            <span class="chapter-tag">{{ chapterAction(chapter) }}</span>
            <span class="chapter-progress mono">
              {{ chapter.progress.verified }}/{{ chapter.progress.total }} 已验证
            </span>
          </summary>
          <ul class="section-list">
            <li v-for="section in chapter.sections" :key="section.section_uid" class="section-item">
              <div class="section-main">
                <span class="section-name">{{ section.section_name }}</span>
                <span class="aly-badge" :class="`status-${section.status}`">
                  {{ statusLabels[section.status] }}
                </span>
              </div>
              <p class="section-hint">{{ sectionHint(section) }}</p>
              <div class="section-actions">
                <span v-if="section.recommendation" class="section-action-label">
                  {{ actionLabels[section.recommendation.action] }} · {{ stageLabels[section.recommendation.stage] }}
                </span>
                <button class="aly-btn-ghost" @click="emit('section', section)">进入学习</button>
              </div>
            </li>
          </ul>
        </details>
      </div>
    </template>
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
.category-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(110px, 1fr)); gap: 10px; }
.category-card { border: 1px solid var(--bg-divider); border-radius: var(--radius-sm); padding: 12px 14px; display: flex; flex-direction: column; gap: 4px; background: var(--bg-content); }
.category-value { font-size: 24px; font-weight: 800; line-height: 1.1; }
.category-label { font-size: 11px; color: var(--text-secondary); }
.tone-green .category-value { color: var(--green, #2f9e75); }
.tone-pink .category-value { color: var(--color-primary); }
.tone-orange .category-value { color: var(--orange); }
.tone-blue .category-value { color: #4b8bd6; }
.tone-muted .category-value { color: var(--text-tertiary); }
.source-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 11px; color: var(--text-tertiary); }
.source-label { font-weight: 700; color: var(--text-secondary); }
.source-chip { padding: 2px 8px; border-radius: 999px; background: var(--bg-content); border: 1px solid var(--bg-divider); }
.source-chip.muted { color: var(--text-tertiary); }
.block-head { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
.block-head h3 { margin: 0; font-size: 13px; color: var(--text-primary); }
.block-note { font-size: 10px; color: var(--text-tertiary); }
.suggestion-block, .chapter-block { display: flex; flex-direction: column; gap: 10px; }
.suggestion-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.suggestion-item { display: flex; gap: 10px; align-items: flex-start; border: 1px solid var(--bg-divider); border-radius: var(--radius-sm); padding: 10px 12px; }
.suggestion-rank { width: 22px; height: 22px; border-radius: 50%; background: var(--accent-soft); color: var(--color-primary); display: inline-flex; align-items: center; justify-content: center; font-size: 11px; font-weight: 800; flex-shrink: 0; }
.suggestion-main { flex: 1; min-width: 0; }
.suggestion-title { margin: 0; font-size: 13px; font-weight: 700; color: var(--text-primary); }
.suggestion-reason { margin: 3px 0 0; font-size: 12px; color: var(--text-secondary); line-height: 1.6; }
.suggestion-evidence { margin: 3px 0 0; font-size: 11px; color: var(--text-tertiary); }
.stage-tag { margin-left: 6px; padding: 1px 7px; border-radius: 999px; background: var(--bg-content); font-size: 10px; }
.suggestion-action { flex-shrink: 0; }
.chapter-item { border: 1px solid var(--bg-divider); border-radius: var(--radius-sm); padding: 0 12px; }
.chapter-summary { list-style: none; display: flex; align-items: center; gap: 10px; padding: 12px 0; cursor: pointer; flex-wrap: wrap; }
.chapter-summary::-webkit-details-marker { display: none; }
.chapter-name { font-size: 13px; font-weight: 700; color: var(--text-primary); flex: 1; min-width: 160px; }
.chapter-tag { font-size: 10px; padding: 2px 8px; border-radius: 999px; background: var(--accent-soft); color: var(--color-primary); }
.chapter-progress { font-size: 10px; color: var(--text-tertiary); }
.section-list { list-style: none; margin: 0; padding: 0 0 10px; display: flex; flex-direction: column; gap: 8px; }
.section-item { border-top: 1px dashed var(--bg-divider); padding-top: 8px; display: flex; flex-direction: column; gap: 4px; }
.section-main { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.section-name { font-size: 12px; font-weight: 600; color: var(--text-primary); }
.section-hint { margin: 0; font-size: 11px; color: var(--text-tertiary); }
.section-actions { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.section-action-label { font-size: 10px; color: var(--text-tertiary); }
.status-verified { background: rgba(47, 158, 117, .14); color: var(--green, #2f9e75); }
.status-in_progress { background: var(--accent-soft); color: var(--color-primary); }
.status-observed_difficulty { background: rgba(230, 145, 56, .14); color: var(--orange); }
.status-pending_verification { background: rgba(75, 139, 214, .14); color: #4b8bd6; }
.status-unevaluated { background: var(--bg-content); color: var(--text-tertiary); }
.spinner { width: 22px; height: 22px; border-radius: 50%; border: 2px solid var(--bg-divider); border-top-color: var(--color-primary); animation: spin .9s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
@media (max-width: 700px) {
  .status-head { flex-direction: column; }
  .suggestion-item { flex-wrap: wrap; }
  .suggestion-action { width: 100%; }
}
</style>
