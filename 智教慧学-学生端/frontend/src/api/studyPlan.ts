import request from '@/utils/request'

export type SectionStatusKind =
  | 'verified' | 'in_progress' | 'observed_difficulty'
  | 'pending_verification' | 'unevaluated'
export type NavigationAction = 'start' | 'continue' | 'review' | 'verify'
export type NavigationStage = 'continue' | 'weak' | 'new' | 'verify'
export type PlanStatus = 'draft' | 'active' | 'superseded' | 'archived' | 'ended'
export type MasteryBand = 'untracked' | 'weak' | 'developing' | 'solid' | 'proficient'
export type EvidenceStrength = 'strong' | 'medium' | 'weak' | 'insufficient'
export type AttentionKind = 'continue_task' | 'review_due' | 'weak' | 'verify' | 'start'
export type AttentionTarget = 'workbench' | 'review' | 'practice' | 'stuck' | 'mistakes' | 'route'

export interface EvidenceFlags {
  verified: boolean
  in_progress: boolean
  observed_difficulty: boolean
  pending_verification: boolean
  missing_records: boolean
}

export interface EvidenceItem {
  id: string
  title: string
  detail: string
  count: number
}

export interface NodeMastery {
  node_name: string
  node_uid?: string | null
  mastery_degree: number
  mastery_band: MasteryBand
  mastery_label: string
  answered: number
  correct: number
  accuracy: number | null
  last_answered_at: string | null
}

export interface SectionEvidence {
  checkpoint_feedback?: { method: string; label: string; attempt_id: string; hint: string; submitted_at: string } | null
  answered: number
  correct: number
  wrong_total: number
  wrong_recent: number
  recent_answered: number
  recent_correct: number
  recent_accuracy: number | null
  previous_answered: number
  previous_correct: number
  previous_accuracy: number | null
  accuracy_delta: number | null
  open_stuck: number
  active_mistakes: number
  review_total: number
  review_due: number
  mastery_degree: number
  mastery_band: MasteryBand
  mastery_label: string
  evidence_strength: EvidenceStrength
  nodes: NodeMastery[]
  weak_nodes: NodeMastery[]
  strong_nodes: NodeMastery[]
  wrong_items: EvidenceItem[]
  stuck_items: EvidenceItem[]
  mistake_items: EvidenceItem[]
  last_evidence_at: string | null
  run_ids: string[]
  refs: string[]
  sources: string[]
  operation_total?: number
  operation_correct?: number
  operation_wrong?: number
  exam_question_total?: number
  study_time_seconds?: number
  study_time_capped_total?: number
  review_grade_total?: number
  reflection_total?: number
  strategy_attempt_total?: number
  process_event_total?: number
  process_event_counts?: Record<string, number>
  personal_evidence_total?: number
  personal_items?: EvidenceItem[]
  source_counts?: Record<string, number>
}

export interface SectionRecommendation {
  action: NavigationAction
  stage: NavigationStage
  reason_code: string
  reason_text: string
  priority: number
  estimated_minutes: number
  can_verify: boolean
}

export interface MethodProgress {
  method: string
  label: string
  capability_id: string
  can_verify: boolean
  progress: SectionStatus['progress']
}

export interface SectionStatus {
  methods?: MethodProgress[]
  section_uid: string
  section_name: string
  chapter_uid: string
  chapter_name: string
  capability_id: string | null
  readiness: {
    can_study: boolean
    can_practice: boolean
    can_verify: boolean
    textbook_chunks: number
    textbook_total: number
    bank_questions: number
    bank_total: number
    practice_questions: number
    practice_total: number
    verification_rule: string | null
    planned_verification_rule: string | null
    gaps: string[]
  }
  status: SectionStatusKind
  flags: EvidenceFlags
  evidence: SectionEvidence
  progress: {
    status: 'not_started' | 'in_progress' | 'completed'
    verification_status: 'not_available' | 'not_started' | 'learned' | 'verified'
    run_id: string | null
    run_status: string | null
    completion_mode: string | null
    independent_passed: number
    required_checks: number
  }
  conclusion: string
  recommendation: SectionRecommendation | null
}

export interface StudyCategoryCounts {
  total: number
  verified: number
  in_progress: number
  observed_difficulty: number
  pending_verification: number
  unevaluated: number
}

export interface CourseStatusLearner extends StudyCategoryCounts {
  answered: number
  correct: number
  wrong_total: number
  wrong_recent: number
  recent_answered: number
  recent_correct: number
  recent_accuracy: number | null
  previous_answered: number
  previous_correct: number
  previous_accuracy: number | null
  accuracy_delta: number | null
  open_stuck: number
  active_mistakes: number
  review_total: number
  review_due: number
  review_stability: number | null
  evidence_coverage: number
  average_mastery: number | null
  mastery_sections: number
  evidence_strength: EvidenceStrength
  has_records: boolean
  operation_total?: number
  operation_correct?: number
  operation_wrong?: number
  exam_question_total?: number
  study_time_seconds?: number
  study_time_capped_total?: number
  review_grade_total?: number
  reflection_total?: number
  strategy_attempt_total?: number
  process_event_total?: number
  personal_evidence_total?: number
}

export interface EvidenceSource {
  id: string
  label: string
  count: number
  last_at: string | null
  truncated?: boolean
}

export interface ChapterStatus {
  chapter_uid: string
  chapter_name: string
  progress: {
    total: number
    completed: number
    in_progress: number
    not_started: number
    verified: number
  }
  counts: StudyCategoryCounts
  sections: SectionStatus[]
  recommended_section_uid: string | null
  evidence_sections: number
  recent_answered: number
  recent_correct: number
  recent_accuracy: number | null
  previous_answered: number
  previous_correct: number
  previous_accuracy: number | null
  accuracy_delta: number | null
  average_mastery: number | null
  mastery_sections: number
  evidence_strength: EvidenceStrength
  focus_items: string[]
  conclusion: string
}

export interface CourseAttentionItem {
  kind: AttentionKind
  priority: number
  title: string
  section_uid: string | null
  chapter_uid: string | null
  capability_id: string | null
  method: string | null
  reason: string
  action_label: string
  target: AttentionTarget
  run_id: string | null
  minutes: number | null
  evidence_refs: string[]
  sample_size: number
}

export interface CourseStatus {
  status: 'resolved' | 'rejected'
  message: string
  course_id: number
  course_name: string
  captured_at: string
  evidence_version: string
  window_days: number
  learner: CourseStatusLearner
  sources: EvidenceSource[]
  chapters: ChapterStatus[]
  conclusions: string[]
  suggestions: SectionStatus[]
  next_step: SectionStatus | null
  headline?: string
  attention?: CourseAttentionItem[]
  source_counts?: Record<string, number>
  truncated?: boolean
  truncated_sources?: string[]
  study_time_days?: Record<string, number>
  route_version: string
}

export interface NavigationSection {
  section_uid: string
  section_name: string
  status: SectionStatusKind
  capability_id: string | null
  progress: SectionStatus['progress']
  has_run: boolean
  run_id: string | null
}

export interface NavigationTarget {
  section_uid: string
  section_name: string
  chapter_uid: string
  chapter_name: string
  capability_id: string | null
  method?: string | null
  method_label?: string | null
  reading_only?: boolean
  action: NavigationAction
  goal_text: string
}

export interface NavigationResponse {
  status: 'resolved' | 'needs_selection' | 'rejected'
  message: string
  course_id: number
  course_name: string
  chapter_uid: string | null
  chapter_name: string | null
  section: NavigationSection | null
  chapter_sections: NavigationSection[]
  target: NavigationTarget | null
  existing_run: { id: string; status: string; updated_at: string | null } | null
}

export interface StudyPlanStep {
  id: number
  position: number
  chapter_uid: string
  chapter_name: string
  section_uid: string
  section_name: string
  capability_id: string | null
  method?: string | null
  method_label?: string | null
  reading_only?: boolean
  action: NavigationAction
  stage: NavigationStage
  reason_code: string
  reason_text: string
  estimated_minutes: number
  status: SectionStatusKind
  flags: EvidenceFlags
  progress: SectionStatus['progress']
  run_id: string | null
  completed: boolean
  available: boolean
  evidence_snapshot: {
    captured_at: string
    status: SectionStatusKind
    flags: EvidenceFlags
    evidence: SectionEvidence
  } | null
}

export interface StudyPlanProgress {
  total: number
  completed: number
  in_progress: number
  pending: number
}

export interface StudyScheduleWeek {
  week: number
  start_date: string
  minutes: number
  step_positions: number[]
  focus: string[]
}

export interface StudySchedule {
  remaining_steps: number
  remaining_minutes: number
  weeks_needed: number
  estimated_finish_date: string | null
  deadline: string | null
  on_time: boolean | null
  margin_days: number | null
  weeks: StudyScheduleWeek[]
  note: string
}

export interface StudyPlanRead {
  plan_id: number
  status: PlanStatus
  plan_version: number | null
  course_id: number
  course_name: string
  goal_text: string
  deadline: string | null
  weekly_minutes: number
  summary: string
  rationale: string
  evidence_version: string
  evidence_captured_at: string | null
  confirmed_at: string | null
  ended_at: string | null
  evidence_changed: boolean
  steps: StudyPlanStep[]
  progress: StudyPlanProgress
  schedule: StudySchedule
  this_week: StudyPlanStep[]
  later: StudyPlanStep[]
  next_step: StudyPlanStep | null
  message: string
  plan_version_label: string
}

export interface StudyPlanListResponse {
  status: 'resolved' | 'none'
  message: string
  current: StudyPlanRead | null
  draft: StudyPlanRead | null
}

export interface StudyStatusExplanation {
  explanation: string
  model: string
  read_only: boolean
}

export interface StudyPlanDraftRequest {
  course_id: number
  goal?: string
  deadline?: string | null
  weekly_minutes?: number
  request_id?: string | null
}

export interface StudyPlanDiff {
  against_plan_id: number | null
  against_version: number | null
  added: string[]
  removed: string[]
  kept: number
  summary: string
}

export interface StudyPlanHistoryItem {
  plan_id: number
  status: PlanStatus
  plan_version: number | null
  goal_text: string
  deadline: string | null
  weekly_minutes: number
  created_at: string | null
  confirmed_at: string | null
  ended_at: string | null
  step_count: number
  completed_count: number
  diff: StudyPlanDiff
}

export interface StudyPlanHistoryResponse {
  status: 'resolved' | 'none'
  message: string
  items: StudyPlanHistoryItem[]
}

export type EvidenceFactKind =
  | 'verified_section' | 'verified_method' | 'learned_section' | 'learned_method'
  | 'completed_run' | 'in_progress_run' | 'attempt_record' | 'review_due'

export interface EvidenceFact {
  kind: EvidenceFactKind
  ref: string
  label: string
  detail: string
  method: string | null
  count: number
}

export interface EvidenceHypothesis {
  id: string
  claim: string
  basis: string
  status: 'observed' | 'insufficient' | 'contradicted'
  confidence: 'low' | 'medium' | 'high'
  evidence_refs: string[]
  scope: string
}

export interface EvidenceUnknown {
  section_uid: string
  section_name: string
  method: string | null
  reason: string
}

export interface DiagnosticTopic {
  id: string
  label: string
  section: string
}

export interface DiagnosticCheck {
  skill_id: string
  topic: string
  form: string
  label: string
  section: string
  section_uid?: string | null
  status: 'independent' | 'pending' | 'observed'
  next_probe: string
  convention: string
  observable: string
  independent_shapes: number
  latest: {
    ref: string
    rule_version: string
    catalog_version: string
    turn_id?: string
    conversation_id?: string
    run_id?: string
    section_uid?: string
    at: string
    assisted: boolean
    difference: string
  }
  hypothesis?: { claim: string; status: 'mixed' | 'tentative'; support: string[]; counter: string[] } | null
  candidates?: Array<{
    id: string
    claim: string
    status: 'mixed' | 'tentative'
    support: string[]
    counter: string[]
    probe?: string
    next_form?: string
    next_field?: string
  }>
  matched_candidates?: string[]
}

export interface EvidenceSnapshot {
  course_id: number
  captured_at: string
  evidence_version: string
  personalization_enabled: boolean
  facts: EvidenceFact[]
  hypotheses: EvidenceHypothesis[]
  unknowns: EvidenceUnknown[]
  counts: {
    verified_sections: number
    verified_methods: number
    learned_methods: number
    observed_difficulty: number
    pending_verification: number
    unknown_sections: number
  }
  note: string
  diagnostics?: DiagnosticCheck[]
}

export type RevisionChangeKind = 'remove_verified' | 'keep_weak' | 'keep' | 'add_weak' | 'stale'

export interface PlanRevisionChange {
  diagnostic_skill?: string | null
  kind: RevisionChangeKind
  section_uid: string
  section_name: string
  method: string | null
  reason: string
  evidence_refs: string[]
}

export interface PlanRevisionProposal {
  status: 'resolved' | 'none'
  message: string
  course_id: number
  plan_id: number | null
  plan_version: number | null
  evidence_version: string
  requires_confirmation: boolean
  changes: PlanRevisionChange[]
  summary: string
  note: string
}

export interface WeaknessEvidenceSummary {
  answered: number
  wrong_total: number
  recent_answered: number
  recent_accuracy: number | null
  open_stuck: number
  active_mistakes: number
  review_due: number
  mastery_degree: number
  mastery_band: 'untracked' | 'weak' | 'developing' | 'solid' | 'proficient'
  evidence_strength: 'strong' | 'medium' | 'weak' | 'insufficient'
}

export interface WeaknessItem {
  weakness_id: string
  scope: 'section' | 'method' | 'node'
  status: 'active' | 'pending' | 'resolved' | 'insufficient'
  severity: 'low' | 'medium' | 'high'
  confidence: 'low' | 'medium' | 'high'
  claim: string
  basis: string
  section_uid: string
  section_name: string
  method: string | null
  method_label: string | null
  node_name: string | null
  evidence_refs: string[]
  evidence: WeaknessEvidenceSummary
  first_seen: string | null
  last_seen: string | null
  next_probe: string
  resolved_by: string | null
}

export interface WeaknessStrength {
  strength_id: string
  scope: 'section' | 'method' | 'node'
  claim: string
  section_uid: string
  section_name: string
  method: string | null
  method_label: string | null
  node_name: string | null
  evidence_refs: string[]
  evidence: WeaknessEvidenceSummary
}

export interface WeaknessUnknown {
  section_uid: string
  section_name: string
  method: string | null
  method_label: string | null
  reason: string
}

export interface WeaknessTeachingNote {
  note_id: string
  section_uid: string
  section_name: string
  method: string | null
  note: string
  source: 'checkpoint_feedback' | 'mistake_pattern' | 'stuck_point' | 'review_due'
  evidence_ref: string
}

export interface WeaknessProfile {
  schema_version: string
  status: 'resolved' | 'rejected'
  message: string
  course_id: number
  captured_at: string
  evidence_version: string
  window_days: number
  personalization_enabled: boolean
  summary: {
    active: number
    pending: number
    resolved: number
    strengths: number
    unknowns: number
    high_severity: number
  }
  weaknesses: WeaknessItem[]
  strengths: WeaknessStrength[]
  unknowns: WeaknessUnknown[]
  teaching_notes: WeaknessTeachingNote[]
  note: string
}

export interface LearningMemoryPlanNode {
  turn_id: string
  revision: number | null
  capability: string
  status: string
  goal: string
  strategy: string
}

export interface LearningMemoryExecutionNode {
  turn_id: string
  revision: number | null
  type: string
  status: string
  source_refs: string[]
  summary: string
}

export interface LearningMemory {
  course_id: number
  conversation_count: number
  session: {
    turn_count: number
    capabilities: Record<string, number>
    recent_goals: string[]
    failed_turns: number
    plan_nodes: LearningMemoryPlanNode[]
    execution_nodes: LearningMemoryExecutionNode[]
    note: string
  }
  profile: {
    weak_concepts: string[]
    teaching_notes: string[]
    source: string
    read_only: boolean
  }
  boundary: string
}

export interface MemoryAnchor {
  detail_key: string
  label: string
  method: string
  section_code: string
  micro_topic_id: string
  description: string
}

export interface MemoryAnchorRegistry {
  version: string
  note: string
  items: MemoryAnchor[]
}

export type MemoryNodeType = 'evidence' | 'fact' | 'abstract'
export type MemoryNodeStatus = 'active' | 'superseded' | 'deleted'
export type MemoryConfidence = 'low' | 'medium' | 'high'

export interface LearningMemoryNode {
  id: string
  node_type: MemoryNodeType
  claim: string
  source_ref: string
  confidence: MemoryConfidence
  anchor_level: string
  section_uid: string | null
  method: string | null
  detail_key: string | null
  node_uid: string | null
  evidence_refs: string[]
  valid_from: string | null
  valid_to: string | null
  status: MemoryNodeStatus
  supersedes_id: string | null
  created_at: string
  updated_at: string
}

export interface LearningMemoryNodeList {
  course_id: number
  items: LearningMemoryNode[]
  total: number
}

export interface MemoryCoverageItem {
  detail_key: string
  label: string
  method: string
  section_code: string
  covered: boolean
  active_count: number
  last_updated: string | null
}

export interface MemoryCoverageMethod {
  method: string
  label: string
  registered: number
  covered: number
  active: number
}

export interface LearningMemoryCoverage {
  course_id: number
  registry_version: string
  registered: number
  covered: number
  ratio: number
  active_nodes: number
  by_method: MemoryCoverageMethod[]
  items: MemoryCoverageItem[]
  boundary: string
}

export interface GoalContract {
  schema_version: string
  goal_id: string
  version: number
  status: string
  outcome: string
  include: { kind: string; ref: string; label: string }[]
  exclude: { kind: string; ref: string; label: string }[]
  constraints: string[]
  success_evidence: string[]
  time_budget_minutes: number | null
  raw_quotes: string[]
  notes: string
}

export interface GoalAnchor {
  schema_version: string
  anchor_id: string
  level: 'section' | 'method' | 'micro_topic' | 'misconception'
  label: string
  section_uid: string | null
  section_name: string | null
  method: string | null
  micro_topic_id: string | null
  can_teach: boolean
  can_verify: boolean
  resource_refs: string[]
  verification_rule: string | null
  question_tags: string[]
  confidence: string
  source: string
  action_option_id: string | null
}

export interface GoalRouteStep {
  schema_version: string
  step_id: string
  position: number
  anchor_id: string
  capability: string
  action: string
  resource_refs: string[]
  verification_rule: string | null
  can_verify: boolean
  estimated_minutes: number
  depends_on: string[]
  status: 'planned' | 'blocked' | 'reading_only'
  note: string
}

export interface GoalRoute {
  schema_version: string
  goal_id: string
  steps: GoalRouteStep[]
  blocked: string[]
  notes: string
}

export interface GoalContractView {
  id: string
  goal_id: string
  version: number
  status: string
  outcome: string
  contract: GoalContract
  anchors: GoalAnchor[]
  route: GoalRoute
  created_at: string | null
}

export const studyPlanApi = {
  courseStatus: (courseId: number, windowDays = 30) => request.post<CourseStatus>(
    '/learning/courses/status', { course_id: courseId, window_days: windowDays }, { timeout: 30000 }),
  explainStatus: (courseId: number, windowDays = 30) => request.post<StudyStatusExplanation>(
    '/learning/courses/status/explain', { course_id: courseId, window_days: windowDays },
    { timeout: 60000 }),
  navigation: (body: { course_id: number; chapter_uid?: string | null; section_uid?: string | null; capability_id?: string | null; method?: string | null }) =>
    request.post<NavigationResponse>('/learning/navigation/resolve', body, { timeout: 30000 }),
  draft: (body: StudyPlanDraftRequest) => request.post<StudyPlanRead>(
    '/learning/study-plans/draft', body, { timeout: 30000 }),
  confirm: (planId: number) => request.post<StudyPlanRead>(
    `/learning/study-plans/${planId}/confirm`, {}, { timeout: 30000 }),
  current: (courseId: number) => request.get<StudyPlanListResponse>(
    '/learning/study-plans/current', { params: { course_id: courseId }, timeout: 30000 }),
  diagnosticTopics: () => request.get<{ topics: DiagnosticTopic[] }>('/learning/evidence/diagnostic-topics'),
  evidenceSnapshot: (courseId: number) => request.get<EvidenceSnapshot>(
    '/learning/evidence/snapshot', { params: { course_id: courseId }, timeout: 30000 }),
  weaknessProfile: (courseId: number) => request.get<WeaknessProfile>(
    '/learning/weakness-profile', { params: { course_id: courseId }, timeout: 30000 }),
  revisionProposal: (courseId: number) => request.get<PlanRevisionProposal>(
    '/learning/study-plans/revision-proposal', { params: { course_id: courseId }, timeout: 30000 }),
  read: (planId: number) => request.get<StudyPlanRead>(
    `/learning/study-plans/${planId}`, { timeout: 30000 }),
  history: (courseId: number, limit = 20) => request.get<StudyPlanHistoryResponse>(
    '/learning/study-plans/history', { params: { course_id: courseId, limit }, timeout: 30000 }),
  archive: (planId: number) => request.post<StudyPlanRead>(
    `/learning/study-plans/${planId}/archive`, {}, { timeout: 30000 }),
  end: (planId: number) => request.post<StudyPlanRead>(
    `/learning/study-plans/${planId}/end`, {}, { timeout: 30000 }),
  learningMemory: (courseId: number, limit = 20) => request.get<LearningMemory>(
    '/learning/learning-memory', { params: { course_id: courseId, limit }, timeout: 30000 }),
  memoryAnchors: () => request.get<MemoryAnchorRegistry>('/learning/memory-anchors', { timeout: 30000 }),
  memoryNodes: (courseId: number, params: {
    status?: MemoryNodeStatus
    section_uid?: string
    method?: string
    detail_key?: string
    node_uid?: string
    anchor_level?: string
    node_type?: MemoryNodeType
    limit?: number
  } = {}) => request.get<LearningMemoryNodeList>('/learning/memory-nodes', {
    params: { course_id: courseId, ...params }, timeout: 30000,
  }),
  memoryCoverage: (courseId: number) => request.get<LearningMemoryCoverage>(
    '/learning/memory-coverage', { params: { course_id: courseId }, timeout: 30000 }),
  supersedeMemoryNode: (nodeId: string, body: {
    claim: string
    confidence: MemoryConfidence
    source_ref?: string
    evidence_refs?: string[]
  }) => request.post<LearningMemoryNode>(
    `/learning/memory-nodes/${encodeURIComponent(nodeId)}/supersede`, body, { timeout: 30000 }),
  deleteMemoryNode: (nodeId: string) => request.delete<LearningMemoryNode>(
    `/learning/memory-nodes/${encodeURIComponent(nodeId)}`, { timeout: 30000 }),
  currentContract: (courseId: number) => request.get<GoalContractView>(
    '/learning/goals/contracts/current', { params: { course_id: courseId }, timeout: 30000 }),
  routeProposal: (goalId: string, version: number) => request.post<GoalRoute>(
    `/learning/goals/contracts/${encodeURIComponent(goalId)}/route-proposal`,
    {}, { params: { version }, timeout: 30000 }),
}
