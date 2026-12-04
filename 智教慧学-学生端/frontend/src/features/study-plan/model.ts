import type {
  CourseStatusLearner, EvidenceStrength, MasteryBand, NavigationAction,
  NavigationStage, PlanStatus, SectionStatusKind, StudyPlanRead, StudyPlanStep,
} from '@/api/studyPlan'
import { masteryRatio, masteryScore as formatMasteryScore } from '@/utils/mastery'
import { STUDENT_PLAN, STUDENT_REVIEW, STUDENT_ROUTE } from '@/router/paths'

export const statusLabels: Record<SectionStatusKind, string> = {
  verified: '已独立验证',
  in_progress: '进行中',
  observed_difficulty: '观察到困难',
  pending_verification: '待独立验证',
  unevaluated: '尚未评估',
}

export const actionLabels: Record<NavigationAction, string> = {
  start: '开始学习',
  continue: '继续学习',
  review: '复习巩固',
  verify: '完成独立验证',
}

export const stageLabels: Record<NavigationStage, string> = {
  continue: '继续进行中',
  weak: '薄弱与到期优先',
  new: '新小节',
  verify: '巩固验证',
}

export const planStatusLabels: Record<PlanStatus, string> = {
  draft: '草案',
  active: '当前路线',
  superseded: '已被新草案替代',
  archived: '已归档',
  ended: '已结束',
}

export const masteryBandLabels: Record<MasteryBand, string> = {
  untracked: '暂无记录',
  weak: '薄弱',
  developing: '发展中',
  solid: '基本掌握',
  proficient: '熟练',
}

export const masteryBandTones: Record<MasteryBand, string> = {
  untracked: 'muted',
  weak: 'orange',
  developing: 'blue',
  solid: 'pink',
  proficient: 'green',
}

export const evidenceStrengthLabels: Record<EvidenceStrength, string> = {
  strong: '证据强',
  medium: '证据中',
  weak: '证据弱',
  insufficient: '证据不足',
}

export const evidenceStrengthTones: Record<EvidenceStrength, string> = {
  strong: 'green',
  medium: 'pink',
  weak: 'orange',
  insufficient: 'muted',
}

export function formatPercent(value: number | null | undefined): string {
  return value == null ? '—' : `${Math.round(value * 100)}%`
}

export function bandForScore(value: number | null | undefined): MasteryBand {
  const ratio = masteryRatio(value, '0-5')
  if (ratio == null) return 'untracked'
  if (ratio < 0.3) return 'weak'
  if (ratio < 0.6) return 'developing'
  if (ratio < 0.8) return 'solid'
  return 'proficient'
}

export function masteryScore(value: number | null | undefined): string {
  return formatMasteryScore(value)
}

export function formatPoints(delta: number | null | undefined): string {
  if (delta == null) return '暂无对比'
  const points = Math.round(delta * 100)
  if (Math.abs(points) < 1) return '与上一时段持平'
  return `较上一时段${points > 0 ? '提升' : '下降'} ${Math.abs(points)} 个百分点`
}

/** 低样本门槛：本节至少 3 题或已独立验证才展示掌握度。 */
export function canShowMastery(answered: number, verified: boolean): boolean {
  return answered >= 3 || verified
}

/** 低样本门槛：前后两段各至少 5 题才比较正确率趋势。 */
export function canShowTrend(recentAnswered: number, previousAnswered: number): boolean {
  return recentAnswered >= 5 && previousAnswered >= 5
}

export function accuracyTrendText(
  delta: number | null | undefined,
  recentAnswered: number,
  previousAnswered: number,
): string {
  return canShowTrend(recentAnswered, previousAnswered)
    ? formatPoints(delta)
    : '样本不足，暂不比较趋势'
}

export function trendTone(delta: number | null | undefined): string {
  if (delta == null) return 'muted'
  const points = Math.round(delta * 100)
  if (Math.abs(points) < 1) return 'muted'
  return points > 0 ? 'green' : 'orange'
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return '未设置'
  const date = new Date(value.includes('T') ? value : `${value}T00:00:00`)
  if (Number.isNaN(date.getTime())) return value
  return new Intl.DateTimeFormat('zh-CN', {
    year: 'numeric', month: '2-digit', day: '2-digit',
  }).format(date)
}

export function scheduleTone(onTime: boolean | null | undefined): string {
  if (onTime == null) return 'muted'
  return onTime ? 'green' : 'orange'
}

export function evidenceCoverageText(learner: CourseStatusLearner): string {
  return `${learner.evidence_coverage}/${learner.total} 节有记录`
}

export function verificationCoverageText(learner: CourseStatusLearner): string {
  return `${learner.verified}/${learner.total} 节独立通过`
}

export interface CategoryCard {
  key: keyof Pick<CourseStatusLearner,
    'verified' | 'in_progress' | 'observed_difficulty' | 'pending_verification' | 'unevaluated'>
  label: string
  value: number
  tone: 'green' | 'pink' | 'orange' | 'blue' | 'muted'
}

export function categoryCards(learner: CourseStatusLearner): CategoryCard[] {
  return [
    { key: 'verified', label: '已独立验证', value: learner.verified, tone: 'green' },
    { key: 'in_progress', label: '进行中', value: learner.in_progress, tone: 'pink' },
    { key: 'observed_difficulty', label: '观察到困难', value: learner.observed_difficulty, tone: 'orange' },
    { key: 'pending_verification', label: '待独立验证', value: learner.pending_verification, tone: 'blue' },
    { key: 'unevaluated', label: '尚无记录', value: learner.unevaluated, tone: 'muted' },
  ]
}

export function formatCapturedAt(value: string | null | undefined): string {
  if (!value) return '尚未读取'
  const date = new Date(value.endsWith('Z') ? value : `${value}Z`)
  if (Number.isNaN(date.getTime())) return value
  return new Intl.DateTimeFormat('zh-CN', {
    month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit',
  }).format(date)
}

export function planProgressText(plan: StudyPlanRead | null): string {
  if (!plan) return '尚未生成学习路线'
  return `${plan.progress.completed}/${plan.progress.total} 步已完成`
}

export function planNextStepText(plan: StudyPlanRead | null): string {
  if (!plan) return '先看课程学情，再生成一条可确认的路线。'
  if (plan.next_step) return `${plan.next_step.chapter_name} · ${planStepTitle(plan.next_step)}`
  if (plan.progress.total > 0) return '这条路线的小节都已完成独立验证。'
  return '草案里还没有可安排的小节。'
}

export function stepReadinessText(step: StudyPlanStep): string {
  if (!step.available) return '小节已不在当前课程图，需重新生成草案'
  if (step.completed) return '已完成独立验证'
  if (step.progress.status === 'in_progress') return '已有进行中的任务，可继续'
  if (step.flags.observed_difficulty) return '本人错题、卡点或到期复习集中在这里'
  if (step.flags.pending_verification) return '有学习记录，尚未独立验证'
  return step.reason_text || '按当前证据安排'
}

/** 路线步骤的下一句具体理由：优先用快照计数，避免每步重复同一句话。 */
export function stepReasonText(step: StudyPlanStep): string {
  if (!step.available) return '小节已不在当前课程图，需重新生成草案。'
  if (step.completed) return '已完成独立验证。'
  const evidence = step.evidence_snapshot?.evidence
  const parts = []
  if (evidence?.review_due) parts.push(`到期复习 ${evidence.review_due}`)
  if (evidence?.wrong_total) parts.push(`错题 ${evidence.wrong_total}`)
  if (evidence?.open_stuck) parts.push(`卡点 ${evidence.open_stuck}`)
  if (evidence?.active_mistakes) parts.push(`错题共性 ${evidence.active_mistakes}`)
  if (parts.length) return `本人${parts.join('、')}，优先处理这些。`
  if (step.progress.status === 'in_progress') return '已有进行中的任务，可继续。'
  if (step.reason_text) return step.reason_text
  if (step.flags.pending_verification) return '有学习记录，尚未独立验证。'
  return '按当前证据安排。'
}

export function hasAnyRecords(learner: CourseStatusLearner): boolean {
  return learner.has_records || learner.answered > 0 || learner.wrong_total > 0
    || learner.open_stuck > 0 || learner.active_mistakes > 0 || learner.review_due > 0
}

export function weeklyMinutesLabel(minutes: number): string {
  if (minutes < 60) return `每周 ${minutes} 分钟`
  const hours = Math.round((minutes / 60) * 10) / 10
  return `每周约 ${hours} 小时`
}

export const studyRoutePath = STUDENT_ROUTE

export function planStepTitle(step: StudyPlanStep) {
  return [step.section_name, step.method_label, step.reading_only ? '阅读' : null].filter(Boolean).join(' · ')
}

export function routePlanLocation() {
  return { path: studyRoutePath }
}

export function navigationLocation(plan: StudyPlanRead, step: StudyPlanStep) {
  return {
    path: STUDENT_PLAN,
    query: {
      course_id: String(plan.course_id),
      plan_id: String(plan.plan_id),
      step_id: String(step.id),
      chapter_uid: step.chapter_uid,
      section_uid: step.section_uid,
      ...(step.capability_id ? { capability_id: step.capability_id } : {}),
      ...(step.method ? { method: step.method } : {}),
    },
  }
}

/** 从证据引用里提取复习项 ID；入口只带稳定 ID，不带题面或作答正文。 */
export function reviewIdsFromRefs(refs: string[] | null | undefined): string[] {
  return (refs ?? [])
    .filter(ref => ref.startsWith('review:'))
    .map(ref => ref.slice('review:'.length))
    .filter(Boolean)
}

export function reviewLocationFromRefs(
  refs: string[] | null | undefined,
  sectionName?: string | null,
) {
  const ids = reviewIdsFromRefs(refs)
  return {
    path: STUDENT_REVIEW,
    query: {
      ...(ids.length ? { focus_items: ids.join(',') } : {}),
      ...(sectionName ? { section_name: sectionName } : {}),
    },
  }
}

/** 路线复习步骤优先去复习页；其余步骤仍进入对话工作台确认目标。 */
export function planStepLocation(plan: StudyPlanRead, step: StudyPlanStep) {
  if (step.action === 'review') {
    return reviewLocationFromRefs(step.evidence_snapshot?.evidence.refs, step.section_name)
  }
  return navigationLocation(plan, step)
}

/** 解析逗号分隔的路由查询；兼容重复参数和空值。 */
export function queryList(value: unknown): string[] {
  const rows = Array.isArray(value) ? value : [value]
  return rows
    .flatMap(row => typeof row === 'string' ? row.split(',') : [])
    .map(row => row.trim())
    .filter(Boolean)
}

export function quickVerificationAvailable(step: Pick<StudyPlanStep, 'completed' | 'available'>): boolean {
  return !step.completed && step.available
}

export function sectionNavigationLocation(courseId: number, section: {
  section_uid: string
  chapter_uid: string
  capability_id?: string | null
  method?: string | null
}) {
  return {
    path: STUDENT_PLAN,
    query: {
      course_id: String(courseId),
      chapter_uid: section.chapter_uid,
      section_uid: section.section_uid,
      ...(section.capability_id ? { capability_id: section.capability_id } : {}),
      ...(section.method ? { method: section.method } : {}),
    },
  }
}
