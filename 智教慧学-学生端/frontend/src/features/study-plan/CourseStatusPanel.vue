<script setup lang="ts">
import { computed } from 'vue'
import type {
  ChapterStatus, CourseStatus, EvidenceItem, SectionStatus,
} from '@/api/studyPlan'
import {
  bandForScore, evidenceCoverageText, evidenceStrengthLabels, evidenceStrengthTones,
  formatCapturedAt, formatPercent, masteryBandLabels, masteryBandTones, masteryScore,
  statusLabels, verificationCoverageText,
} from './model'

const props = defineProps<{ status: CourseStatus | null; loading?: boolean; error?: string }>()
const emit = defineEmits<{ retry: []; route: [] }>()

const learner = computed(() => props.status?.learner ?? null)
const conclusions = computed(() => props.status?.conclusions ?? [])
const sources = computed(() => (props.status?.sources ?? []).filter(source => source.count > 0))
const averageBand = computed(() => bandForScore(learner.value?.average_mastery))

function sectionItemsWithCount(section: SectionStatus): EvidenceItem[] {
  return [...section.evidence.wrong_items, ...section.evidence.mistake_items, ...section.evidence.stuck_items]
}
function hasItems(section: SectionStatus): boolean {
  return sectionItemsWithCount(section).length > 0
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
          <span class="metric-label">近期正确率（{{ status.window_days }} 天）</span>
          <strong class="metric-value mono">{{ formatPercent(learner.recent_accuracy) }}</strong>
          <span class="metric-note">{{ learner.recent_answered }} 题判分作答</span>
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

      <div class="chapter-block">
        <div class="block-head">
          <h3>章节掌握画像</h3>
          <span class="block-note">点章节查看小节证据；动作请到学习路线页</span>
        </div>
        <section v-for="chapter in status.chapters" :key="chapter.chapter_uid" class="chapter-card">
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
            <summary>查看 {{ chapter.sections.length }} 个小节证据</summary>
            <ul class="section-list">
              <li v-for="section in chapter.sections" :key="section.section_uid" class="section-item">
                <div class="section-head">
                  <div class="section-title-row">
                    <span class="section-name">{{ section.section_name }}</span>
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
                  <span>错题 {{ section.evidence.wrong_total }}</span>
                  <span>卡点 {{ section.evidence.open_stuck }}</span>
                  <span>错题共性 {{ section.evidence.active_mistakes }}</span>
                  <span>到期复习 {{ section.evidence.review_due }}/{{ section.evidence.review_total }}</span>
                </div>
                <p class="section-conclusion">{{ section.conclusion }}</p>
                <ul v-if="hasItems(section)" class="evidence-items">
                  <li v-for="item in sectionItemsWithCount(section)" :key="item.id">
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
.metric-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(145px, 1fr)); gap: 10px; }
.metric-card { border: 1px solid var(--bg-divider); border-radius: var(--radius-sm); padding: 10px 12px; display: flex; flex-direction: column; gap: 4px; background: var(--bg-content); min-height: 88px; }
.metric-label { font-size: 10px; color: var(--text-tertiary); }
.metric-value { font-size: 16px; font-weight: 800; color: var(--text-primary); line-height: 1.2; }
.metric-note { font-size: 10px; color: var(--text-tertiary); line-height: 1.5; }
.source-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 11px; color: var(--text-tertiary); }
.source-label { font-weight: 700; color: var(--text-secondary); }
.source-chip { padding: 2px 8px; border-radius: 999px; background: var(--bg-content); border: 1px solid var(--bg-divider); }
.chapter-block { display: flex; flex-direction: column; gap: 10px; }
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
.section-name { font-size: 12px; font-weight: 700; color: var(--text-primary); }
.section-degree { font-size: 10px; color: var(--text-tertiary); white-space: nowrap; }
.mastery-track { height: 5px; border-radius: 999px; background: var(--bg-divider); overflow: hidden; }
.mastery-fill { height: 100%; border-radius: 999px; background: var(--color-primary); }
.section-metrics { display: flex; gap: 10px; flex-wrap: wrap; font-size: 10px; color: var(--text-tertiary); }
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
@media (max-width: 700px) {
  .status-head { flex-direction: column; }
  .status-footer { flex-direction: column; align-items: stretch; }
}
</style>
