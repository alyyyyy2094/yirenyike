import request from '@/utils/request'

export type MasteryBand = 'untracked' | 'weak' | 'developing' | 'solid' | 'proficient'
export type EvidenceStrength = 'strong' | 'medium' | 'weak' | 'insufficient'
export type WeaknessScope = 'section' | 'method' | 'node'
export type WeaknessStatus = 'active' | 'pending' | 'resolved'
export type WeaknessSeverity = 'low' | 'medium' | 'high'
export type WeaknessConfidence = 'low' | 'medium' | 'high'
export type SpineActionKind = 'continue_task' | 'start_task' | 'review' | 'verify' | 'plan' | 'none'
export type SpineNextKind = 'task' | 'review' | 'verify' | 'plan' | 'none'
export type SpinePlanStatus = 'active' | 'draft' | 'none'

export interface StrategyAttributionRow {
  strategy: string
  attempts: number
  followup_attempts: number
  followup_correct: number
  independent_followup_correct: number
  retention_reviews: number
  retention_good: number
  followup_accuracy: number | null
  independent_followup_rate: number | null
  retention_rate: number | null
}

export interface StrategyAttributionLongTerm {
  course_id: number
  window_days: number
  sample_size: number
  by_strategy: StrategyAttributionRow[]
  note: string
}

export interface LearnerMasteryItem {
  node_name: string
  section_uid: string
  section_name: string
  belief: number
  uncertainty: number
  mastery_degree: number
  mastery_band: MasteryBand
  mastery_label: string
  answered: number
  correct: number
  accuracy: number | null
  last_answered_at: string | null
  evidence_refs: string[]
  calibration: 'heuristic_projection'
}

export interface LearnerWeakness {
  weakness_id: string
  scope: WeaknessScope
  status: WeaknessStatus
  severity: WeaknessSeverity
  confidence: WeaknessConfidence
  claim: string
  basis: string
  section_uid: string
  section_name: string
  method: string | null
  method_label: string | null
  node_name: string | null
  evidence_refs: string[]
  first_seen: string | null
  last_seen: string | null
  next_probe: string
  resolved_by: string | null
}

export interface LearnerMisconception {
  id: string
  description: string
  suggestion: string
  node_name: string | null
  question_type: string | null
  evidence: string
  status: 'active' | 'resolved'
  first_seen: string | null
  last_seen: string | null
  created_at: string | null
  updated_at: string | null
}

export interface LearnerStuckPoint {
  id: string
  node_name: string | null
  description: string
  section_uid: string
  section_name: string
  source: string
  created_at: string | null
}

export interface LearnerReviewItem {
  id: number
  target_type: 'question' | 'node' | 'card'
  node_name: string | null
  question_stem: string | null
  due_date: string
  overdue_days: number
  reps: number
  interval_days: number
  ease_factor: number
  course_scoped: boolean
}

export interface LearnerHintDependence {
  window_days: number
  total_attempts: number
  assisted_attempts: number
  assisted_rate: number | null
  note: string
}

export interface LearnerEngagement {
  recent_answered: number
  recent_accuracy: number | null
  active_runs: number
  paused_runs: number
  completed_runs_7d: number
}

export interface LearnerPreferences {
  explanation_style: string
  strictness: string
  answer_policy: 'full' | 'hints_only'
  examples_first: boolean
  pace: 'slow' | 'normal' | 'fast'
  personalization: boolean
  goal: string | null
  exam_date: string | null
}

export interface LearnerStrategyAttempt {
  strategy: string
  scaffold_level: number
  hint_rung: number
  outcome: string
  evidence_ref: string
  created_at: string | null
}

export interface LearnerStateSnapshot {
  status: 'resolved' | 'rejected'
  message: string
  course_id: number
  course_name: string
  captured_at: string
  evidence_version: string
  window_days: number
  personalization_enabled: boolean
  weak_nodes: LearnerMasteryItem[]
  strong_nodes: LearnerMasteryItem[]
  weaknesses: LearnerWeakness[]
  misconceptions: LearnerMisconception[]
  stuck_points: LearnerStuckPoint[]
  review_due_total: number
  review_due_items: LearnerReviewItem[]
  next_section_uid: string | null
  next_section_name: string | null
  next_chapter_uid: string | null
  next_action: 'start' | 'continue' | 'review' | 'verify' | null
  next_reason: string
  next_minutes: number | null
  next_run_id: string | null
  hint_dependence: LearnerHintDependence
  engagement: LearnerEngagement
  preferences: LearnerPreferences
  strategy_history: LearnerStrategyAttempt[]
  strategy_history_available: boolean
  reflections: ReflectionRecord[]
  reflection_available: boolean
  note: string
}

export interface SpineGoal {
  goal_id: string | null
  outcome: string
  source: 'contract' | 'plan' | 'course'
  success_evidence: string[]
  constraints: string[]
}

export interface SpinePlan {
  plan_id: number | null
  status: SpinePlanStatus
  position: number | null
  total: number | null
  step_id: number | null
  section_uid: string | null
  section_name: string | null
  chapter_uid: string | null
  capability_id: string | null
  method: string | null
  method_label: string | null
  message: string
}

export interface SpineTask {
  run_id: string | null
  goal: string | null
  status: string | null
  current_activity_id: string | null
  next_activity_mode: string | null
  independent_passed: number
  minutes: number | null
}

export interface SpineAction {
  kind: SpineActionKind
  title: string
  description: string
  minutes: number
  section_uid: string | null
  chapter_uid: string | null
  capability_id: string | null
  method: string | null
  run_id: string | null
  why: string
  evidence_refs: string[]
}

export interface SpineNext {
  kind: SpineNextKind
  title: string
  due_at: string | null
  success_criteria: string
}

export interface SpineMetacognition {
  before: string
  during: string
  after: string
  question_quality: string
}

export interface LearningSpine {
  status: 'resolved' | 'rejected'
  message: string
  course_id: number
  course_name: string
  captured_at: string
  evidence_version: string
  goal: SpineGoal
  plan: SpinePlan
  task: SpineTask
  primary_action: SpineAction | null
  review_due: number
  next: SpineNext | null
  why: string[]
  metacognition: SpineMetacognition
  note: string
}

export type ReflectionPhase = 'before' | 'during' | 'after'

export interface ReflectionCheck {
  item: string
  met: boolean
}

export interface ReflectionFeedback {
  score: number
  checklist: ReflectionCheck[]
  suggestion: string
  next_prompt: string
}

export interface ReflectionRecord {
  id: number
  course_id: number
  phase: ReflectionPhase
  run_id: string | null
  section_uid: string | null
  prompt: string
  response: string
  feedback: ReflectionFeedback
  self_rating: number | null
  created_at: string
}

export interface WeaknessContest {
  id: number
  course_id: number
  weakness_id: string
  section_uid: string | null
  claim: string
  reason: string
  status: 'open' | 'verified' | 'upheld' | 'rejected'
  resolution: string
  next_probe: string
  created_at: string
  updated_at: string | null
}

export const personalizationApi = {
  learnerState: (courseId: number, windowDays = 30) => request.get<LearnerStateSnapshot>(
    '/learning/learner-state',
    { params: { course_id: courseId, window_days: windowDays }, timeout: 30000 },
  ),
  learningSpine: (courseId: number, windowDays = 30) => request.get<LearningSpine>(
    '/learning/learning-spine',
    { params: { course_id: courseId, window_days: windowDays }, timeout: 30000 },
  ),
  strategyAttempts: (courseId: number, limit = 20) => request.get(
    '/learning/strategy-attempts', { params: { course_id: courseId, limit }, timeout: 30000 },
  ),
  strategyAttribution: (courseId: number) => request.get(
    '/learning/strategy-attribution', { params: { course_id: courseId }, timeout: 30000 },
  ),
  strategyAttributionLongTerm: (courseId: number, windowDays = 30) =>
    request.get<StrategyAttributionLongTerm>(
      '/learning/strategy-attribution/long-term',
      { params: { course_id: courseId, window_days: windowDays }, timeout: 30000 },
    ),
  createWeaknessContest: (data: { course_id: number; weakness_id: string; reason: string }) =>
    request.post<WeaknessContest>('/learning/weakness-contests', data, { timeout: 30000 }),
  weaknessContests: (courseId: number) => request.get<{ course_id: number; items: WeaknessContest[]; total: number }>(
    '/learning/weakness-contests', { params: { course_id: courseId }, timeout: 30000 },
  ),
  createReflection: (data: {
    course_id: number
    phase: ReflectionPhase
    response: string
    run_id?: string | null
    section_uid?: string | null
    self_rating?: number | null
  }) => request.post<ReflectionRecord>('/learning/reflections', data, { timeout: 30000 }),
  reflections: (courseId: number, params: { runId?: string; phase?: ReflectionPhase; limit?: number } = {}) =>
    request.get<{ course_id: number; items: ReflectionRecord[]; total: number }>(
      '/learning/reflections',
      { params: { course_id: courseId, run_id: params.runId, phase: params.phase, limit: params.limit ?? 20 }, timeout: 30000 },
    ),
}
