import baseRequest from '@/utils/request'
import { STUDENT_AGENTARTS_CHAT } from '@/router/paths'
import type { AxiosRequestConfig } from 'axios'
import type {
  AttemptExplanationRead,
  GoalResolutionRead,
  LearningCatalogRead,
  LearningCatalogReadiness,
  LearningRunReceipt,
} from '@/types/api-generated'
import type { ExampleGraph } from './learningTools'
import type { CheckpointMethod } from './learningCoaching'

// 竞赛页的任务区沿用原请求体和请求号，模型操作也交给云端。纯读取仍走业务接口。
export function workspaceActionPath(url: string, page: string) {
  return page.replace(/\/$/, '') === STUDENT_AGENTARTS_CHAT && url.startsWith('/learning/')
    ? '/agentarts/workspace/runtime/actions/' + url.slice('/learning/'.length)
    : url
}

const request = {
  ...baseRequest,
  post<T>(url: string, data?: unknown, config?: AxiosRequestConfig) {
    const path = workspaceActionPath(url, typeof window === 'undefined' ? '' : window.location.pathname)
    return baseRequest.post<T>(path, data, path === url ? config : { ...config, timeout: 125000 })
  },
}

export interface StuckSourceRef { kind: 'stuck_point'; id: number; version: string }
export interface SkillSourceRef { kind: 'skill_tree'; graph_id: number; target_uid: string; node_uid: string; version: string }
export interface ReviewSourceRef { kind: 'review_item'; id: number; version: string }
export interface OperationSourceRef { kind: 'operation_record'; id: number; version: string }
export type LearningSourceRef = StuckSourceRef | SkillSourceRef | ReviewSourceRef | OperationSourceRef
export interface StuckLearningSource { source: StuckSourceRef; course_id: number; scope: string; node_name: string; goal: string }
export interface SkillLearningSource { source: SkillSourceRef; course_id: number; scope: string; node_name: string; target_name: string; target_id: string; goal: string }
export interface ReviewLearningSource { source: ReviewSourceRef; course_id: number; scope: string; node_name: string; goal: string }
export interface OperationLearningSource { source: OperationSourceRef; course_id: number; scope: string; node_name: string; goal: string }
export type LearningSourceDraft = StuckLearningSource | SkillLearningSource | ReviewLearningSource | OperationLearningSource
export type LearningRunSource = LearningSourceRef & {
  course_id: number; kg_id: number; node_uid: string; node_name: string; scope: string
  state: 'available' | 'changed' | 'resolved' | 'unavailable'; message: string; can_resolve: boolean
} & ({ kind: 'stuck_point' } | { kind: 'skill_tree'; target_name: string; target_id: string; node_id: string; path_version: string }
  | { kind: 'review_item'; target_type: string } | { kind: 'operation_record' })

export interface LearningTutoring {
  id: string
  activity_id: string
  attempt_id: string | null
  target_kind: 'current_activity' | 'submitted_attempt'
  request_kind: 'hint' | 'explanation'
  student_question: string
  reply_to_id?: string | null
  model_reserved?: boolean
  error_code?: string | null
  status: 'pending' | 'completed' | 'deferred' | 'failed' | 'stale'
  result: null | { text: string; model?: string; citations?: { resource_id: string; title: string; resource_version: string }[];
    supplementary_text?: string;
    supplementary_verified?: boolean;
    bfs_example?: 'queue' | 'discovery';
    supplementary_citations?: { resource_id: string; title: string; resource_version: string; source_kind: 'document' | 'public'; url: string | null }[];
    retrieval?: { status: string; public_status: string; retrieved_at: string } }
  created_at: string
  finished_at: string | null
}

export interface LearningDiagnosis {
  id: string
  attempt_id: string
  status: 'pending' | 'completed' | 'deferred' | 'failed' | 'stale'
  error_code: string | null
  created_at: string
  finished_at: string | null
  result: null | { status: string; summary: string; engine?: string; model?: string;
    teaching?: { observation: string; background: string[]; skills: { skill_id: string; title: string; prerequisite: string }[] };
    skill_gaps?: { skill_id: string; statement: string; supporting_evidence_ids: string[]; uncertainty: string; confidence: string }[];
    analysis_after_checks?: boolean;
    skill_checks?: { id: string; skill_id: string; question: string; options: { value: string; text: string }[] }[];
    assessment?: { summary: string; suggestion: string; followup_practice?: 'queue' | 'discovery'; skills: { skill_id: string; correct: boolean; answer: string; feedback: string }[] };
    hypotheses?: { statement: string; supporting_evidence_ids: string[]; uncertainty: string; confidence: string }[];
    verification_needs?: string[]; suggestion?: string; next_action?: string;
    observations?: { evidence_id: string; correct: boolean; assisted: boolean; answer: string; reference_answer: string }[] }
}

// 由 backend OpenAPI 生成；见 backend/tools/export_openapi.py。
export type LearningReceipt = LearningRunReceipt

export interface LearningStudyPoint {
  id: string
  title: string
  key_point: string
  common_error: string
  example: string
  check: string
  source_title: string
  url: string
  recommended: boolean
}
export interface GeneralDiagnosis {
  kind: 'rule_variant'
  focus: 'correct' | 'wrong' | 'assisted'
  study_point?: LearningStudyPoint
  student_answer: string | null
  correct_answer: string | null
  student_answer_text?: string | null
  correct_answer_text?: string | null
  question?: string
  diagram?: LearningTreeDiagram | null
  path_feedback?: { label: string; chosen: string; expected: string }[]
  checkpoint_deviation?: { label: string; chosen: string; expected: string } | null
  verification_review?: { missing: string; chosen?: string; expected?: string; practice?: LearningPrediction | null }
  quick_verification_review?: { missing: string; chosen?: string; expected?: string; practice?: LearningPrediction | null }
  reading_review?: { activity_id: string; focus_id: string }
  assisted: boolean
  method: string
  explanation: string
  source: Record<string, unknown>
  next_action: 'continue' | 'review_rule'
}
export interface LearningActivity {
  id: string
  position: number
  mode: 'learn' | 'practice' | 'independent_check'
  status: 'pending' | 'in_progress' | 'completed' | 'replaced'
  title: string
  resource_version: string
  answer_format?: 'fields' | 'tree_order' | null
  diagnostic_check?: 'bfs' | 'tree' | null
  checkpoint_method?: CheckpointMethod | null
  verification_form?: string | null
  verification_slot?: number | null
  quick_verification_form?: 'partition' | 'bounds' | null
  attempt: LearningReceipt | null
}
export interface LearningDecision {
  id: string
  status: string
  evidence_ids: string[]
  diagnosis_id: string | null
  return_activity_id: string | null
  error_code: string | null
  proposal: null | { proposal_id: string; reason: string; status: string; activities: { mode: string; title: string }[] }
}
export interface LearningRun {
  planning_mode?: 'agent' | 'rules'
  section_uid?: string | null
  next_activity_mode?: LearningActivity['mode'] | null
  confirmed_goal?: (ConfirmedGoal & { session_id: string }) | null
  source?: LearningRunSource | null
  id: string
  course_id: number
  goal: string
  scope: string
  minutes: number
  version: number
  status: 'planning' | 'awaiting_confirmation' | 'active' | 'paused' | 'completed' | 'ended' | 'blocked'
  phase: string
  gaps: string[]
  can_resume_verification?: boolean
  created_at: string
  updated_at: string
  planning_requests: number
  completion_policy: {
    required_distinct_new_trees?: number
    required_distinct_new_variants?: number
    completion_description?: string
    require_unassisted: true
    revision?: string
    prefix_modes?: string[]
    completion_mode?: 'learned' | 'verified'
    verification_available?: boolean
    capability_id?: string
  }
  current_activity_id: string | null
  independent_passed: number
  verification_checks?: {
    checks: { form: string; label: string; slot: number; passed: boolean; first_pass: boolean | null }[]
    retest: { status: 'scheduled' | 'due'; due_at: string } | { status: 'passed' | 'needs_practice'; checked_at: string } | null
    fallback_reason?: string
  }
  quick_partition_checks?: {
    checks: { form: 'partition' | 'bounds'; label: string; passed: boolean; first_pass: boolean | null }[]
    retest: { status: 'scheduled' | 'due'; due_at: string } | { status: 'passed' | 'needs_practice'; checked_at: string } | null
  }
  learning_outcome?: {
    method: CheckpointMethod
    last_difficulty: { attempt_id: string; label: string; observation: string } | null
    verified_action: string | null
    unverified: string
    next_action: string
    passed: number
    required: number
  } | null
  proposal: { decision_id: string; goal_summary: string; activities: { mode: string; title: string }[] } | null
  explanation?: { analysis: string[]; arrangement: string; completion: string; basis_status: string; cited_evidence: string[] } | null
  activities: LearningActivity[]
  diagnoses?: LearningDiagnosis[]
  tutorings?: LearningTutoring[]
  decisions?: LearningDecision[]
  agent_budget?: { unlimited?: boolean; limit: number | null; reserved: number; remaining: number | null; roles: Record<string, number | null>; role_limits?: Record<string, number | null> }
  tutoring_budget?: { unlimited?: boolean; remaining: number | null; remaining_by_activity: Record<string, number | null>; limit?: number | null; activity_limit?: number | null;
    reserved?: number; completed?: number; failed?: number; pending?: number; known_model_requests?: number; unknown_reservations?: number }
}
// 由 backend OpenAPI 生成；见 backend/tools/export_openapi.py。
export type LearningCatalog = LearningCatalogRead

export interface LearningTreeDiagram {
  kind: 'binary_tree' | 'rotation'
  root: string
  nodes: { id: string; label: string }[]
  edges: { from: string; to: string; label: string }[]
}
export interface LearningPrediction {
  question: string
  options: string[]
  correct: string
  explanation: string
  example?: { algorithm: string; data: Record<string, unknown> }
}

export interface ActivityContent {
  field_input?: 'integer'
  body?: string
  study_points?: LearningStudyPoint[]
  question_description?: string
  question_options?: string[] | Record<string, string>
  answer_fields?: string[]
  quick_partition_practice?: { values: number[]; instructions: string }
  verification_evidence?: { form: string; label: string; slot: number }
  quick_partition_verification?: {
    form: 'partition' | 'bounds'; values: number[]; label: string; instructions: string; reasons?: Record<string, string>
  }
  practice_warmup?: LearningPrediction
  checkpoint_review?: { label: string; hint: string; attempt_id: string }
  reading_check?: LearningPrediction
  reading_guide?: {
    reference_query?: { topic: string; section: string }
    references?: { url: string; title: string; publisher: string; guide: string; alternate_url?: string | null }[]
    title: string
    intro: string
    steps: { id: string; body: string }[]
    paragraphs: { id: string; body: string }[]
    example?: { algorithm: string; data: Record<string, unknown> }
    method_visual?: import('./learningMethods').MethodDetail
    method_focus_ids?: string[]
    prediction?: LearningPrediction
  }
  diagram?: LearningTreeDiagram | null
  external_exercise?: (
    { form: 'next_vertex' | 'queue_state' | 'visit_order'; graph: ExampleGraph; visited: string[] }
    | { form: 'circular_trace'; capacity: number; operations: (number | null)[]; checkpoints: number[] }
    | { form: 'tree_order' }
  ) & { source: { title: string; publisher: string; url: string; license: string } }
  worked_example?: { diagram: LearningTreeDiagram; paths: Record<string, string> }
  public_guide?: { title: string; body: string; source_title: string; url: string }
}
export interface WarmupResult {
  correct: boolean
  retry_created: boolean
  message: string
}
export interface LearningMutationResult {
  run: LearningRun
  content?: ActivityContent | null
  notice?: string
  hint?: string
  receipt?: LearningReceipt
  explanation?: string
  diagnosis?: GeneralDiagnosis
  can_retry_practice?: boolean
  warmup?: WarmupResult
}

export type LearningActivityReview = { kind: 'reading'; content: ActivityContent } | {
  kind: 'answer'; receipt: LearningReceipt; content?: ActivityContent; notice?: string;
  student_answer: string | null; correct_answer?: string | null; explanation?: string;
}

// 由 backend OpenAPI 生成；见 backend/tools/export_openapi.py。
export type GoalResolution = GoalResolutionRead
export interface GoalConstraint { text: string; quote: string }
export interface GoalSpan { role: 'current' | 'condition' | 'excluded'; text: string; quote: string }
export type GoalScopeStatus = 'resolved' | 'needs_clarification' | 'unsupported'
export type GoalScopeKind = 'section' | 'chapter' | 'chapters' | 'sections' | 'course' | 'unknown'
export interface GoalScopeOption { kind: 'section' | 'chapter'; uid: string; name: string }
export interface GoalScope {
  status: GoalScopeStatus
  kind: GoalScopeKind
  section_uid: string | null
  section_name: string | null
  chapter_uid: string | null
  chapter_name: string | null
  options: GoalScopeOption[]
  reason: string
  message: string
}
export interface GoalUnderstandingSummary {
  status: 'intent' | 'clarify' | 'reject'
  object: string
  action: string
  constraints: GoalConstraint[]
  uncovered: string[]
  question: string
  search_terms?: string[]
  scope?: GoalScope | null
}
export interface GoalUnderstanding extends GoalUnderstandingSummary {
  request_id: string
  audit: {
    request_id: string
    guard: 'passed' | 'rejected'
    fallback: 'none' | 'course_topic'
    model: string | null
    inventory_ok: boolean
    inventory: GoalSpan[]
    original_summary: GoalUnderstandingSummary | null
    original_uncovered: string[]
    added: GoalSpan[]
    search_terms?: string[]
    recall?: GoalRecall
  }
}
export interface GoalClarification { question: string; answer: string }
export interface GoalSessionTurn {
  id: string
  index: number
  question: string
  answer: string
  status: 'pending' | 'completed' | 'failed'
  created_at: string | null
}
export interface GoalSession extends Omit<GoalUnderstandingSummary, 'status'> {
  id: string
  status: 'intent' | 'clarify' | 'reject' | 'failed'
  original_goal: string
  turns: GoalSessionTurn[]
  remaining_turns: number | null
  remaining_daily: number | null
  daily_limit: number | null
  audit: GoalUnderstanding['audit']
  model: string | null
  message: string
  current_turn?: number
  pending?: boolean
  plan?: GoalPlan | null
  confirmed?: ConfirmedGoal | null
}
export type GoalMethod = 'bfs' | 'dfs' | 'floyd' | 'floyd_each' | 'dijkstra'
  | 'preorder' | 'inorder' | 'postorder' | 'levelorder'
  | 'bracket_match' | 'binary_number' | 'quick_partition' | 'prim'
  | 'shell_sort' | 'binary_insert' | 'heap_sort' | 'huffman_code'
  | 'expression_eval' | 'number_base_out' | 'number_base_in'
  | 'hash_chain' | 'hash_quadratic' | 'hash_double' | 'hash_rehash'
  | 'inorder_iterative' | 'preorder_iterative' | 'huffman_decode'
  | 'merge_sort_full' | 'radix_sort_full'
  | 'traversal_space' | 'sparse_triple' | 'sparse_cross'
  | 'threaded_inorder' | 'postorder_iterative' | 'huffman_optimality'
  | 'critical_path' | 'avl_rotate' | 'btree_order' | 'bplus_order'
  | 'multiway_merge' | 'replacement_selection' | 'loser_tree'
  | 'doubly_insert' | 'doubly_delete' | 'doubly_links'
export interface GoalMethodOption {
  method: GoalMethod
  name: string
  section_uid: string | null
  section_name: string | null
}
export interface GoalRecall {
  source: 'original' | 'expanded' | 'none'
  terms: string[]
  used_terms: string[]
  rejected_terms: string[]
  before: string[]
  after: string[]
}
export interface GoalActionOption {
  option_id: string
  name: string
  action: string
  method: '' | GoalMethod
  node_uid: string | null
  node_name: string
  section_uid: string | null
  section_name: string | null
  can_verify: boolean
  recommended: boolean
  reason: string
  evidence: string
}
export interface GoalPlan {
  scope: GoalScope
  excluded: GoalScopeOption[]
  ordered: boolean
  reading_offer?: boolean
  focus_capability?: string | null
  clauses?: {
    quote: string
    action: string
    method: '' | GoalMethod
    scope: GoalScope
    verification_gap: string
    blockers: string[]
  }[]
  object: string
  action: string
  method: '' | GoalMethod
  action_options: GoalActionOption[]
  action_question: string
  method_options: GoalMethodOption[]
  method_question: string
  excluded_methods: string[]
  conditions: string[]
  preferences: string[]
  quotes: string[]
  minutes: number | null
  suggested_minutes?: number | null
  blockers: string[]
  verification_gap?: string | null
  evidence: string
  recall?: GoalRecall
}
export interface ConfirmedGoalRef {
  session_id: string
  version: number
  action_option_id?: string
  method?: GoalMethod | ''
}
export interface GoalConfirmedSelection {
  action_option_id: string
  name: string
  action: string
  method: GoalMethod | ''
  node_uid: string | null
  node_name: string
  section_uid: string | null
  section_name: string | null
  evidence: string
}
export interface ConfirmedGoal {
  version: number
  plan: GoalPlan
  selections?: GoalConfirmedSelection[]
  capability_steps?: GoalCapabilityStep[]
  minutes: number
  reading_only: boolean
}
export interface GoalConfirmation {
  expected_turn: number
  option_uid?: string
  action_option_id?: string
  action_option_ids?: string[]
  method?: GoalMethod
  accept_reading_only: boolean
}
export interface ConfirmedGoalStep {
  section_uid: string
  scope: string
  title: string
  reason: string
  minutes: number
  state: 'start' | 'continue' | 'done' | 'later' | 'blocked'
  run_id: string | null
  action_option_id?: string | null
  method?: GoalMethod | ''
  capability_id?: string | null
  capability?: GoalCapabilityStep | null
}

export interface GoalCapabilityStep {
  capability_id: string
  version: string
  label: string
  rule_id: string | null
  reading_only: boolean
  materials: { section_uid: string; section_name: string; role: 'primary' | 'related' }[]
}
export interface ConfirmedGoalRoute {
  version: number
  steps: ConfirmedGoalStep[]
  next_step: ConfirmedGoalStep | null
  gaps: string[]
}
export interface TargetReadiness {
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
export interface TargetLearner {
  mastery_degree: number
  answered: number
  correct: number
  wrong_count: number
  open_stuck: number
  active_mistakes: number
  review_total: number
  review_due: number
  plan_pending: number
  runs_completed: number
  runs_active: number
  progress_status: 'not_started' | 'in_progress' | 'completed'
  verification_status: 'not_available' | 'not_started' | 'learned' | 'verified'
  reason: string
  priority: number
}
export interface TargetCandidate {
  capability_id: string | null
  capability_version: string | null
  node_uid: string
  node_name: string
  node_type: string | null
  section_uid: string | null
  section_name: string | null
  action: string
  method: string
  readiness: TargetReadiness
  learner: TargetLearner | null
}
export interface TargetSectionOption { section_uid: string; section_name: string }
export interface TargetResolution {
  status: 'resolved' | 'needs_clarification' | 'unsupported_capability' | 'needs_resources' | 'rejected'
  message: string
  candidates: TargetCandidate[]
  section_options: TargetSectionOption[]
  reasons: string[]
  near_miss: string[]
}
export interface TargetResolveRequest {
  course_id: number
  goal?: string
  object?: string
  action?: string
  constraints?: string[]
  node_uid?: string
}
export interface ChapterEvidence {
  mastery_degree: number
  answered: number
  correct: number
  wrong_count: number
  open_stuck: number
  active_mistakes: number
  review_total: number
  review_due: number
  plan_pending: number
  runs_completed: number
  runs_active: number
}
export type ChapterProgressStatus = 'not_started' | 'in_progress' | 'completed'
export type ChapterVerificationStatus = 'not_available' | 'not_started' | 'learned' | 'verified'
export type ChapterSequenceAction = 'continue' | 'start' | 'review'
export type ChapterSequenceReason = 'continue_active' | 'weak_evidence' | 'review_due' | 'history_without_verification' | 'verified' | 'learned' | 'not_started'
export interface ChapterSectionProgress {
  status: ChapterProgressStatus
  verification_status: ChapterVerificationStatus
  run_id: string | null
  run_status: string | null
  completion_mode: string | null
  independent_passed: number
  required_checks: number
}
export interface ChapterProgress {
  total: number
  completed: number
  in_progress: number
  not_started: number
  verified: number
}
export interface ChapterSequenceStep {
  order: number
  section_uid: string
  section_name: string
  capability_id: string | null
  action: ChapterSequenceAction
  reason: ChapterSequenceReason
  priority: number
  progress: ChapterSectionProgress
}
export type ChapterRouteStage = 'continue' | 'weak' | 'new' | 'verify'
export interface ChapterRouteStep extends ChapterSequenceStep {
  stage: ChapterRouteStage
  estimated_minutes: number
  can_verify: boolean
  gaps: string[]
}
export interface ChapterRoutePhase {
  phase_id: ChapterRouteStage
  title: string
  reason: string
  milestone: string
  total_minutes: number
  steps: ChapterRouteStep[]
}
export interface ChapterRoute {
  phases: ChapterRoutePhase[]
  total_minutes: number
  estimated_sessions: number
  minutes_per_session: number
  next_step: ChapterRouteStep | null
  message: string
}
export interface ChapterSectionSummary {
  section_uid: string
  section_name: string
  capability_id: string | null
  readiness: TargetReadiness
  evidence: ChapterEvidence
  priority: number
  progress: ChapterSectionProgress
}
export interface ChapterSummary {
  status: 'resolved' | 'needs_clarification' | 'rejected'
  message: string
  chapter_uid: string | null
  chapter_name: string | null
  sections: ChapterSectionSummary[]
  options: TargetSectionOption[]
  progress: ChapterProgress
  sequence: ChapterSequenceStep[]
  route: ChapterRoute | null
  next_section_uid: string | null
}
export interface CourseRouteLearner {
  total_sections: number
  in_progress_sections: number
  weak_sections: number
  review_due_sections: number
  verified_sections: number
}
export interface CourseRouteNextStep extends ChapterRouteStep {
  chapter_uid: string
  chapter_name: string
}
export interface CourseRouteChapter {
  chapter_uid: string
  chapter_name: string
  progress: ChapterProgress
  route: ChapterRoute
  message: string
}
export interface CourseRoute {
  status: 'resolved' | 'rejected'
  message: string
  course_id: number
  course_name: string
  chapters: CourseRouteChapter[]
  progress: ChapterProgress
  learner: CourseRouteLearner
  total_minutes: number
  estimated_sessions: number
  minutes_per_session: number
  next_step: CourseRouteNextStep | null
  route_version: string
}
export interface SectionRecentError {
  attempt_id: string
  activity_id: string
  mode: string
  question_description: string
  question_options: string[]
  student_answer: string
  correct_answer: string
  assisted: boolean
  submitted_at: string | null
  explanation: string
  method: string
  source: Record<string, unknown>
}
export interface SectionStuckPoint { id: number; node_name: string | null; description: string; status: 'open' | 'resolved' }
export interface SectionMistakePattern { id: number; node_name: string | null; description: string; suggestion: string; status: 'active' | 'resolved' }
export interface SectionPrerequisite {
  node_uid: string | null
  node_name: string
  mastery_degree: number
  answered: number
  status: 'unseen' | 'weak' | 'developing' | 'mastered'
  relation: string
}
export interface SectionSource { kind: 'textbook_chunk' | 'personal_material' | 'rule'; id: string; title: string; excerpt: string }
export interface SectionTutoring {
  summary: string
  method: string
  rule_explanation: string
  textbook_excerpt: string
  next_action: 'start_task' | 'review_rule' | 'practice_more' | 'verified'
  sources: SectionSource[]
}
export interface SectionDiagnosis {
  status: 'resolved' | 'rejected'
  message: string
  section_uid: string
  section_name: string
  capability_id: string | null
  readiness: TargetReadiness | null
  evidence: ChapterEvidence | null
  progress: ChapterSectionProgress | null
  priority: number
  recent_errors: SectionRecentError[]
  stuck_points: SectionStuckPoint[]
  mistake_patterns: SectionMistakePattern[]
  prerequisites: SectionPrerequisite[]
  tutoring: SectionTutoring | null
}
export interface SectionAskCitation { source_id: string; title: string; kind: 'textbook' | 'personal' | 'rule'; excerpt: string }
export interface SectionAskResult {
  id: string
  status: 'completed' | 'failed' | 'pending' | 'deferred'
  message: string
  question: string
  section_uid: string
  section_name: string
  answer: string
  uncertainty: string
  followup: string
  citations: SectionAskCitation[]
  model: string | null
  remaining: number | null
  error_code: string | null
}
export interface SectionTutoringErrorRef {
  index: number
  attempt_id: string
  question: string
  student_answer: string
  correct_answer: string
}
export interface SectionTutoringTurn {
  id: string
  question: string
  intent: 'question' | 'errors'
  answer: string
  focus: string
  check_question: string
  error_analysis: string
  error_refs: SectionTutoringErrorRef[]
  uncertainty: string
  followup: string
  citations: SectionAskCitation[]
  created_at: string | null
}
export interface SectionTutoringResult extends SectionTutoringTurn {
  status: 'completed' | 'failed' | 'pending' | 'deferred'
  message: string
  section_uid: string
  section_name: string
  model: string | null
  remaining: number | null
  reply_to_id: string | null
  error_code: string | null
}
export interface SectionTutoringHistory {
  section_uid: string
  section_name: string
  turns: SectionTutoringTurn[]
  remaining: number | null
}
export function goalRequestId() {
  return typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
    ? crypto.randomUUID()
    : `goal-${Date.now()}-${Math.random().toString(16).slice(2)}`
}
export const learningRunsApi = {
  stuckSource: (id: number) => request.get<StuckLearningSource>(`/learning/sources/stuck-points/${id}`),
  skillSource: (params: { course_id: number; graph_id: number; target_uid: string; node_uid: string }) => request.get<SkillLearningSource>('/learning/sources/skill-tree', { params }),
  reviewSource: (id: number) => request.get<ReviewLearningSource>(`/learning/sources/review-items/${id}`),
  resolve: (goal: string, courseId: number) => request.post<GoalResolution>('/learning/goals/resolve', { goal, course_id: courseId }),
  understand: (goal: string, courseId: number) => request.post<GoalUnderstanding>('/learning/goals/understand',
    { request_id: goalRequestId(), goal, course_id: courseId }, { timeout: 95000 }),
  startGoalSession: (body: { course_id: number; goal: string; request_id?: string }) =>
    request.post<GoalSession>('/learning/goals/sessions', {
      request_id: body.request_id ?? goalRequestId(), goal: body.goal, course_id: body.course_id,
    }, { timeout: 95000 }),
  messageGoalSession: (sessionId: string, body: { message: string; request_id?: string }) =>
    request.post<GoalSession>(`/learning/goals/sessions/${encodeURIComponent(sessionId)}/messages`, {
      request_id: body.request_id ?? goalRequestId(), message: body.message,
    }, { timeout: 95000 }),
  readGoalSession: (sessionId: string) =>
    request.get<GoalSession>(`/learning/goals/sessions/${encodeURIComponent(sessionId)}`, { timeout: 30000 }),
  confirmGoalSession: (sessionId: string, body: GoalConfirmation) =>
    request.post<GoalSession>(`/learning/goals/sessions/${encodeURIComponent(sessionId)}/confirmation`, body),
  confirmedGoalRoute: (sessionId: string, version: number) =>
    request.get<ConfirmedGoalRoute>(`/learning/goals/sessions/${encodeURIComponent(sessionId)}/route`, { params: { version } }),
  resolveTarget: (body: TargetResolveRequest) => request.post<TargetResolution>('/learning/targets/resolve', body, { timeout: 30000 }),
  chapterSummary: (courseId: number, chapter: string) => request.post<ChapterSummary>(
    '/learning/chapters/summary', { course_id: courseId, chapter }, { timeout: 30000 }),
  courseRoute: (courseId: number, chapterUids: string[] = []) => request.post<CourseRoute>(
    '/learning/courses/route', {
      course_id: courseId, chapter_uids: chapterUids,
    }, { timeout: 30000 }),
  diagnoseSection: (courseId: number, sectionUid: string, limit = 5) => request.post<SectionDiagnosis>(
    '/learning/sections/diagnose', { course_id: courseId, section_uid: sectionUid, limit }, { timeout: 30000 }),
  askSection: (body: { request_id: string; course_id: number; section_uid: string; question: string }) =>
    request.post<SectionAskResult>('/learning/sections/ask', body, { timeout: 90000 }),
  tutorSection: (body: {
    request_id: string
    course_id: number
    section_uid: string
    question: string
    intent?: 'question' | 'errors'
    reply_to_id?: string | null
  }) => request.post<SectionTutoringResult>('/learning/sections/tutor', body, { timeout: 90000 }),
  sectionTutoringHistory: (courseId: number, sectionUid: string) =>
    request.get<SectionTutoringHistory>('/learning/sections/tutor', {
      params: { course_id: courseId, section_uid: sectionUid },
    }),
  operationSource: (id: number) => request.get<OperationLearningSource>(`/learning/sources/operation-records/${id}`),
  readiness: (courseId: number, scope: string) =>
    request.get<LearningCatalogReadiness>(`/learning/catalogs/${courseId}/readiness`, { params: { scope } }),
  catalogs: () => request.get<LearningCatalog[]>('/learning/catalogs'),
  list: (params: { limit?: number; offset?: number; resumable?: boolean } = {}) =>
    request.get<LearningRun[]>('/learning/runs', { params: { summary: true, ...params } }),
  read: (id: string) => request.get<LearningRun>(`/learning/runs/${encodeURIComponent(id)}`),
  review: (id: string) => request.get<LearningActivityReview>(`/learning/activities/${encodeURIComponent(id)}/review`),
  result: (id: string) => request.get<LearningMutationResult>(`/learning/attempts/${encodeURIComponent(id)}/result`),
  explainGeneral: (id: string) => request.post<AttemptExplanationRead>(
    `/learning/attempts/${encodeURIComponent(id)}/explain`, {}),
  // 同一次操作的 request_id 与请求体由调用方保留；网络重试不能生成新标识。
  mutate: (path: string, body: Record<string, unknown>) => request.post<LearningRun | LearningMutationResult>(path, body, { timeout: 65000 }),
  deleteRun: (id: string) => request.delete<{ deleted: boolean; run_id: string }>(
    `/learning/runs/${encodeURIComponent(id)}`, { timeout: 30000 }),
}
