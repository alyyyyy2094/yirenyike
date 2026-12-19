/* eslint-disable */
// Generated from backend OpenAPI by backend/tools/export_openapi.py.
// Do not edit by hand; run `python tools/export_openapi.py --write`.

export interface AbilityCheckRequest {
  course_id: number;
  kg_id?: number | null;
  kg_node_uid: string;
  kg_node_name?: string | null;
  dimension: "remember" | "understand" | "operate" | "transfer" | "explain";
  recalled_text?: string | null;
  small_question_correct?: boolean;
  saw_answer?: boolean;
  explained_text?: string | null;
  explained_without_reference?: boolean;
  follow_up_available?: boolean;
  follow_up_answered?: boolean;
  used_reference?: boolean;
}

export interface AbilityCheckResponse {
  dimension: "remember" | "understand" | "operate" | "transfer" | "explain";
  recorded: "independent" | "helped" | "practiced" | "ignored";
  independent?: boolean;
  status?: "unseen" | "helped" | "just_learned" | "steady" | null;
  reason?: string;
  matched_key_points?: string[];
  missing_key_points?: string[];
}

export interface AbilityDimensionOut {
  id: "remember" | "understand" | "operate" | "transfer" | "explain";
  label: string;
  description?: string;
}

export interface AbilityMasteryItem {
  id?: number | null;
  course_id: number;
  kg_id?: number | null;
  kg_node_uid: string;
  kg_node_name?: string | null;
  dimension: "remember" | "understand" | "operate" | "transfer" | "explain";
  dimension_label: string;
  status: "unseen" | "helped" | "just_learned" | "steady";
  status_label: string;
  evidence_count?: number;
  independent_count?: number;
  helped_count?: number;
  last_evidence_at?: string | null;
  last_independent_at?: string | null;
  basis?: string;
}

export interface AbilityProfileResponse {
  items?: AbilityMasteryItem[];
  summary?: AbilityProfileSummary;
  dimensions?: AbilityDimensionOut[];
}

export interface AbilityProfileSummary {
  total_items?: number;
  by_status?: Record<string, number>;
  by_dimension?: Record<string, number>;
}

export interface AcceptRuntimeTurn {
  request_id: string;
  course_id?: number | null;
  conversation_id?: string | null;
  message?: string;
  material?: RuntimeMaterial | null;
  visual_spec?: Record<string, unknown> | null;
  example_id?: string | null;
  capability?: string | null;
  command?: RuntimeCommand | null;
  run_id?: string | null;
  section_uid?: string | null;
  reading_focus?: RuntimeReadingFocus | null;
  visual_focus?: RuntimeVisualFocus | null;
  expected_revision?: number | null;
  expected_teaching_version?: number | null;
}

export interface Action {
  action: "review";
  version: number;
  request_id: string;
  confirmed: boolean;
}

export interface ActionReceipt {
  result: Record<string, unknown>;
  receipt: WriteReceiptOut;
}

export interface ActivityReviewRead {
  kind: "reading" | "answer";
  content?: Record<string, unknown> | null;
  receipt?: LearningRunReceipt | null;
  student_answer?: string | null;
  correct_answer?: string | null;
  explanation?: string | null;
  notice?: string | null;
}

export interface AdjustmentCommand {
  request_id: string;
  expected_version: number;
  proposal_id: string;
}

export interface AdoptAssistantAction {
  action_id: string;
}

export interface AnswerAssistantProbe {
  request_id: string;
  action_id: string;
  prediction: string;
}

export interface AnswerPreviewItem {
  id: number;
  question_no: string;
  question_type: string;
  answer?: string | null;
  blind_answer?: string | null;
  issues?: VerifyIssueOut[];
}

export interface AnswerPreviewResponse {
  paper_id: number;
  generated: number;
  verified: number;
  llm_ok: boolean;
  flagged: number;
  items?: AnswerPreviewItem[];
}

export interface ArchiveNoteRequest {
  target_graph_id?: number | null;
}

export type ArtifactStatus = "draft" | "validated" | "submitted" | "stale";

export interface AskLearningAssistant {
  request_id: string;
  course_id: number;
  section_uid: string;
  question: string;
  previous_probe?: string | null;
}

export interface AskSectionRequest {
  request_id: string;
  course_id: number;
  section_uid: string;
  question: string;
}

export interface AttemptExplanationRead {
  attempt_id: string;
  activity_id: string;
  explanation: string;
  hint: string;
  method: string;
  source?: Record<string, unknown>;
}

export interface Body_create_ocr_task_api_ocr_tasks_post {
  files: string[];
  lang?: string;
  formula_enable?: boolean;
  table_enable?: boolean;
  start_page_id?: number;
  end_page_id?: number;
}

export interface Body_start_kg_build_api_kg_build_post {
  file: string;
  course_id?: number | null;
  scope?: string;
}

export interface Body_start_kg_merge_api_kg_merge_upload_post {
  file: string;
  target_graph_id?: number | null;
}

export interface Body_submit_video_note_api_video_notes_post {
  url: string;
  style?: string;
  screenshot?: boolean;
  video_understanding?: boolean;
}

export interface Body_upload_local_video_api_video_notes_upload_post {
  file: string;
  style?: string;
  screenshot?: boolean;
  video_understanding?: boolean;
}

export interface Body_upload_paper_api_exam_papers_post {
  file: string;
  kg_graph_id?: number | null;
}

export interface CalendarDay {
  date: string;
  answered: number;
  correct: number;
  minutes: number;
}

export interface CancelRuntimeExecution {
  request_id: string;
  expected_generation?: number | null;
}

export interface CardSkipItem {
  kg_node_name: string;
  reason: "not_in_graph" | "exists" | "identity_conflict" | "ambiguous_or_missing_node";
}

export interface ChapterProgress {
  total?: number;
  completed?: number;
  in_progress?: number;
  not_started?: number;
  verified?: number;
}

export interface ChapterSectionProgress {
  status?: "not_started" | "in_progress" | "completed";
  verification_status?: "not_available" | "not_started" | "learned" | "verified";
  run_id?: string | null;
  run_status?: string | null;
  completion_mode?: string | null;
  independent_passed?: number;
  required_checks?: number;
}

export interface ChapterStatus {
  chapter_uid: string;
  chapter_name: string;
  progress?: ChapterProgress;
  counts?: StudyCategoryCounts;
  sections?: SectionStatus[];
  recommended_section_uid?: string | null;
  evidence_sections?: number;
  recent_answered?: number;
  recent_correct?: number;
  recent_accuracy?: number | null;
  previous_answered?: number;
  previous_correct?: number;
  previous_accuracy?: number | null;
  accuracy_delta?: number | null;
  average_mastery?: number | null;
  mastery_sections?: number;
  evidence_strength?: "strong" | "medium" | "weak" | "insufficient";
  focus_items?: string[];
  conclusion?: string;
}

export interface ChapterSummaryRequest {
  course_id: number;
  chapter: string;
  minutes_per_session?: number;
}

export interface CheckpointFeedback {
  method: string;
  label: string;
  attempt_id: string;
  hint: string;
  submitted_at: string;
}

export interface CoachingEvidence {
  resource_id: string;
  version: string;
  question: string;
  selected?: string[];
  position?: number | null;
  method: string;
  checkpoint?: string | null;
  observation?: string | null;
}

export interface CoachingMessage {
  request_id: string;
  message: string;
}

export interface CoachingPreview {
  question: string;
  options?: CoachingPreviewOption[];
}

export interface CoachingPreviewOption {
  value: string;
  text: string;
}

export interface CoachingRepair {
  label: string;
  correct?: boolean | null;
}

export interface CoachingTurnList {
  turns?: CoachingTurnRead[];
}

export interface CoachingTurnRead {
  id: string;
  attempt_id: string;
  message: string;
  created_at: string;
  reply: string;
  focus: "receipt" | "preview";
  evidence: CoachingEvidence;
  repair?: CoachingRepair | null;
  preview?: CoachingPreview | null;
  proposal?: "retry_practice" | null;
}

export interface ConfirmAttachmentBody {
  base_node_uid?: string | null;
  base_node_name?: string | null;
}

export interface ConfirmGoal {
  expected_turn: number;
  option_uid?: string | null;
  action_option_id?: string | null;
  action_option_ids?: string[] | null;
  method?: "bfs" | "dfs" | "floyd" | "floyd_each" | "dijkstra" | "preorder" | "inorder" | "postorder" | "levelorder" | "bracket_match" | "binary_number" | "quick_partition" | "prim" | "shell_sort" | "binary_insert" | "heap_sort" | "huffman_code" | "expression_eval" | "number_base_out" | "number_base_in" | "hash_chain" | "hash_quadratic" | "hash_double" | "hash_rehash" | "inorder_iterative" | "preorder_iterative" | "huffman_decode" | "merge_sort_full" | "radix_sort_full" | "traversal_space" | "sparse_triple" | "sparse_cross" | "threaded_inorder" | "postorder_iterative" | "huffman_optimality" | "critical_path" | "avl_rotate" | "btree_order" | "bplus_order" | "multiway_merge" | "replacement_selection" | "loser_tree" | "doubly_insert" | "doubly_delete" | "doubly_links" | null;
  minutes?: number;
  accept_reading_only?: boolean;
}

export interface ConfirmedGoal {
  version: number;
  plan: GoalPlan;
  selections?: ConfirmedGoalSelection[];
  minutes: number;
  reading_only?: boolean;
  capability_steps?: GoalCapabilityStep[];
}

export interface ConfirmedGoalRef {
  session_id: string;
  version: number;
  action_option_id?: string | null;
  method?: string | null;
}

export interface ConfirmedGoalRoute {
  version: number;
  steps?: GoalRouteStep[];
  next_step?: GoalRouteStep | null;
  gaps?: string[];
}

export interface ConfirmedGoalSelection {
  action_option_id: string;
  name: string;
  action: string;
  method?: "bfs" | "dfs" | "floyd" | "floyd_each" | "dijkstra" | "preorder" | "inorder" | "postorder" | "levelorder" | "bracket_match" | "binary_number" | "quick_partition" | "prim" | "shell_sort" | "binary_insert" | "heap_sort" | "huffman_code" | "expression_eval" | "number_base_out" | "number_base_in" | "hash_chain" | "hash_quadratic" | "hash_double" | "hash_rehash" | "inorder_iterative" | "preorder_iterative" | "huffman_decode" | "merge_sort_full" | "radix_sort_full" | "traversal_space" | "sparse_triple" | "sparse_cross" | "threaded_inorder" | "postorder_iterative" | "huffman_optimality" | "critical_path" | "avl_rotate" | "btree_order" | "bplus_order" | "multiway_merge" | "replacement_selection" | "loser_tree" | "doubly_insert" | "doubly_delete" | "doubly_links" | "";
  node_uid?: string | null;
  node_name?: string;
  section_uid?: string | null;
  section_name?: string | null;
  evidence?: string;
}

export interface ControlRun {
  request_id: string;
  expected_version: number;
  action: "confirm" | "pause" | "suspend_for_chat" | "resume" | "end" | "replan";
  decision_id?: string | null;
}

export interface CourseAttentionItem {
  kind: "continue_task" | "review_due" | "weak" | "verify" | "start";
  priority?: number;
  title: string;
  section_uid?: string | null;
  chapter_uid?: string | null;
  capability_id?: string | null;
  method?: string | null;
  reason?: string;
  action_label?: string;
  target?: "workbench" | "review" | "practice" | "stuck" | "mistakes" | "route";
  run_id?: string | null;
  minutes?: number | null;
  evidence_refs?: string[];
  sample_size?: number;
}

export interface CourseResponse {
  course_id: number;
  course_name: string;
  course_description?: string | null;
  kg_id?: number | null;
  created_at: string;
  updated_at: string;
}

export interface CourseRouteRequest {
  course_id: number;
  minutes_per_session?: number;
  chapter_uids?: string[];
}

export interface CourseStatus {
  status: "resolved" | "rejected";
  message: string;
  course_id: number;
  course_name: string;
  captured_at: string;
  evidence_version: string;
  window_days?: number;
  learner?: CourseStatusLearner;
  sources?: EvidenceSource[];
  chapters?: ChapterStatus[];
  conclusions?: string[];
  suggestions?: SectionStatus[];
  next_step?: SectionStatus | null;
  headline?: string;
  attention?: CourseAttentionItem[];
  source_counts?: Record<string, number>;
  truncated?: boolean;
  truncated_sources?: string[];
  study_time_days?: Record<string, number>;
  route_version?: string;
}

export interface CourseStatusLearner {
  total?: number;
  verified?: number;
  verified_methods?: number;
  in_progress?: number;
  observed_difficulty?: number;
  pending_verification?: number;
  unevaluated?: number;
  answered?: number;
  correct?: number;
  wrong_total?: number;
  wrong_recent?: number;
  recent_answered?: number;
  recent_correct?: number;
  recent_accuracy?: number | null;
  previous_answered?: number;
  previous_correct?: number;
  previous_accuracy?: number | null;
  accuracy_delta?: number | null;
  open_stuck?: number;
  active_mistakes?: number;
  review_total?: number;
  review_due?: number;
  review_stability?: number | null;
  evidence_coverage?: number;
  average_mastery?: number | null;
  mastery_sections?: number;
  evidence_strength?: "strong" | "medium" | "weak" | "insufficient";
  has_records?: boolean;
  operation_total?: number;
  operation_correct?: number;
  operation_wrong?: number;
  operation_independent_correct?: number;
  operation_helped_correct?: number;
  operation_first_wrong_total?: number;
  exam_question_total?: number;
  study_time_seconds?: number;
  study_time_capped_total?: number;
  review_grade_total?: number;
  reflection_total?: number;
  strategy_attempt_total?: number;
  process_event_total?: number;
  personal_evidence_total?: number;
}

export interface CourseStatusRequest {
  course_id: number;
  window_days?: number;
}

export interface CoverageGenerateRequest {
  course_id: number;
  kg_node_name: string;
  count?: number;
}

export interface CreateRun {
  request_id: string;
  course_id: number;
  goal: string;
  scope: string;
  scope_confirmed: true;
  minutes?: number;
  planning_mode?: "agent" | "rules";
  source?: StuckRunSource | SkillRunSource | ReviewRunSource | OperationRunSource | null;
  confirmed_goal?: ConfirmedGoalRef | null;
}

export interface CreateRuntimeConversation {
  course_id: number;
  title?: string;
}

export interface CurrentUser {
  id: number;
  user_type: string;
  name: string;
  email?: string | null;
  gender?: string | null;
  stu_level?: string | null;
}

export interface DailyToday {
  date: string;
  profile?: Record<string, unknown> | null;
  question?: Record<string, unknown> | null;
}

export interface DiagnoseSectionRequest {
  course_id: number;
  section_uid: string;
  limit?: number;
}

export interface DiagnosticEvidence {
  skill_id: string;
  topic: string;
  form: string;
  label: string;
  section: string;
  section_uid?: string | null;
  convention: string;
  observable: string;
  status: "independent" | "pending" | "observed";
  next_probe: string;
  count: number;
  independent_shapes: number;
  wrong_shapes: number;
  wrong_refs: string[];
  latest: DiagnosticObservation;
  hypothesis?: DiagnosticHypothesis | null;
}

export interface DiagnosticHypothesis {
  id: string;
  claim: string;
  status: "mixed" | "tentative";
  support: string[];
  counter: string[];
  support_rule: string;
  refutation_rule: string;
}

export interface DiagnosticObservation {
  skill_id: string;
  rule_version: string;
  catalog_version: string;
  shape: string;
  correct: boolean;
  assisted: boolean;
  difference?: string;
  matches?: string[];
  ref: string;
  at: string;
  turn_id?: string | null;
  conversation_id?: string | null;
  run_id?: string | null;
  section_uid?: string | null;
}

export interface DiagnosticTopic {
  id: string;
  label: string;
  section: string;
}

export interface DiagnosticTopicList {
  topics?: DiagnosticTopic[];
}

export interface DistillConfirmRequest {
  items: DistillItem[];
}

export interface DistillItem {
  kg_node_name: string;
  merged_description: string;
  merged_evidence?: string;
  source_ids: number[];
}

export interface DrawingTargetResult {
  vertex: string;
  event: "enqueue" | "dequeue";
  occurrence: number;
}

export type DynamicJSON = Record<string, unknown>;

export interface EvaluationCatalog {
  methods?: EvaluationMethod[];
  rubrics?: EvaluationRubric[];
}

export interface EvaluationCheck {
  response?: string;
  rubric_id?: string | null;
  correct_answer?: string | null;
}

export interface EvaluationMethod {
  mode: string;
  label: string;
  executor: string;
  executor_version: string;
  auto_judgement: string;
  requires_manual_review: boolean;
  accepted_response: string;
  boundaries?: string[];
}

export interface EvaluationRubric {
  rubric_id: string;
  section_code: string;
  method: string;
  mode: string;
  min_matched: number;
  note: string;
}

export interface EvidenceCounts {
  verified_sections?: number;
  verified_methods?: number;
  learned_methods?: number;
  observed_difficulty?: number;
  pending_verification?: number;
  unknown_sections?: number;
}

export interface EvidenceFact {
  kind: "verified_section" | "verified_method" | "learned_section" | "learned_method" | "completed_run" | "in_progress_run" | "attempt_record" | "review_due";
  ref: string;
  label: string;
  detail?: string;
  method?: string | null;
  count?: number;
}

export interface EvidenceFlags {
  verified?: boolean;
  in_progress?: boolean;
  observed_difficulty?: boolean;
  pending_verification?: boolean;
  missing_records?: boolean;
}

export interface EvidenceHypothesis {
  id: string;
  claim: string;
  basis: string;
  status?: "observed" | "insufficient" | "contradicted";
  confidence?: "low" | "medium" | "high";
  evidence_refs?: string[];
  scope?: string;
}

export interface EvidenceItem {
  id: string;
  title: string;
  detail?: string;
  count?: number;
}

export interface EvidenceSnapshot {
  course_id: number;
  captured_at: string;
  evidence_version: string;
  personalization_enabled?: boolean;
  facts?: EvidenceFact[];
  hypotheses?: EvidenceHypothesis[];
  unknowns?: EvidenceUnknown[];
  counts?: EvidenceCounts;
  diagnostics?: DiagnosticEvidence[];
  note?: string;
}

export interface EvidenceSource {
  id: string;
  label: string;
  count?: number;
  last_at?: string | null;
  truncated?: boolean;
}

export interface EvidenceUnknown {
  section_uid: string;
  section_name: string;
  method?: string | null;
  reason?: string;
}

export interface ExamQuestionItem {
  id: number;
  question_no: string;
  question_type: string;
  content: string;
  options?: string[];
  score?: number | null;
  answer?: string | null;
  kg_node_name?: string | null;
  kg_node_uid?: string | null;
  match_type?: string | null;
  confidence?: number | null;
  confirmed?: boolean;
  source_reviewed?: boolean;
  requires_source_review?: boolean;
  source_fingerprint?: string;
  lint_warnings?: string[];
}

export interface ExampleDetail {
  example_id: string;
  title: string;
  algorithm: string;
  section_codes?: string[];
  methods?: string[];
  arguments?: Record<string, unknown>;
  difficulty: string;
  input_kind: string;
  tags?: string[];
  supports_practice: boolean;
  supports_demo: boolean;
  graph?: Record<string, unknown> | null;
  diagram?: Record<string, unknown> | null;
  nodes?: unknown[] | null;
  edges?: unknown[] | null;
}

export interface ExampleList {
  examples?: ExampleSummary[];
  count: number;
}

export interface ExampleSummary {
  example_id: string;
  title: string;
  algorithm: string;
  section_codes?: string[];
  methods?: string[];
  arguments?: Record<string, unknown>;
  difficulty: string;
  input_kind: string;
  tags?: string[];
  supports_practice: boolean;
  supports_demo: boolean;
}

export interface ExecutionTrace {
  turn_id: string;
  accepted_site: string | null;
  status: string;
  steps: ExecutionTraceStep[];
}

export interface ExecutionTraceStep {
  at: string;
  operation: string;
  site: string;
  status: string;
  execution_id?: string | null;
  duration_ms?: number | null;
  detail?: string | null;
}

export interface ExerciseRecordCreate {
  question_id: number;
  course_id: number;
  kg_node_name?: string | null;
  question_type: string;
  question_difficulty: number;
  do_stu_answer: string;
  hint_level?: number | null;
  used_lecture?: boolean | null;
}

export interface ExerciseRecordListResponse {
  do_id: number;
  question_id: number;
  question_description: string;
  course_name?: string | null;
  question_type?: string | null;
  question_difficulty?: number | null;
  do_stu_answer: string;
  do_score?: number | null;
  do_isTrue?: boolean | null;
  kg_node_name?: string | null;
  kg_node_uid?: string | null;
  assisted?: boolean | null;
  created_at: string;
}

export interface ExerciseSubmissionResponse {
  do_id: number;
  question_id: number;
  stu_id: number;
  kg_id?: number | null;
  course_id?: number | null;
  kg_node_name?: string | null;
  kg_node_uid?: string | null;
  question_type?: string | null;
  question_difficulty?: number | null;
  do_stu_answer: string;
  do_score?: number | null;
  do_isTrue?: boolean | null;
  iserror_firstly?: boolean | null;
  assisted?: boolean | null;
  misconception?: string | null;
  misconception_id?: string | null;
  created_at: string;
  receipt?: WriteReceiptOut | null;
}

export interface Favorite {
  version: number;
  favorite: boolean;
}

export interface GenerateFromNoteRequest {
  count?: number;
}

export interface GenerateRuntimeVisualRequest {
  mode?: "auto" | "explicit" | "manual";
  request_id?: string | null;
  selected_text?: string | null;
  anchor_quote?: string | null;
}

export interface GoalActionOption {
  option_id: string;
  name: string;
  action: string;
  method?: "bfs" | "dfs" | "floyd" | "floyd_each" | "dijkstra" | "preorder" | "inorder" | "postorder" | "levelorder" | "bracket_match" | "binary_number" | "quick_partition" | "prim" | "shell_sort" | "binary_insert" | "heap_sort" | "huffman_code" | "expression_eval" | "number_base_out" | "number_base_in" | "hash_chain" | "hash_quadratic" | "hash_double" | "hash_rehash" | "inorder_iterative" | "preorder_iterative" | "huffman_decode" | "merge_sort_full" | "radix_sort_full" | "traversal_space" | "sparse_triple" | "sparse_cross" | "threaded_inorder" | "postorder_iterative" | "huffman_optimality" | "critical_path" | "avl_rotate" | "btree_order" | "bplus_order" | "multiway_merge" | "replacement_selection" | "loser_tree" | "doubly_insert" | "doubly_delete" | "doubly_links" | "";
  node_uid?: string | null;
  node_name?: string;
  section_uid?: string | null;
  section_name?: string | null;
  can_verify?: boolean;
  recommended?: boolean;
  reason?: string;
  evidence?: string;
}

export interface GoalAudit {
  request_id: string;
  guard: "passed" | "rejected";
  fallback?: "none" | "course_topic";
  model?: string | null;
  prompt_sha256?: string | null;
  inventory_ok?: boolean;
  inventory?: GoalSpan[];
  original_summary?: GoalSummary | null;
  original_uncovered?: string[];
  added?: GoalSpan[];
  search_terms?: string[];
  recall?: GoalRecall;
}

export interface GoalCapabilityStep {
  capability_id: string;
  version: string;
  label: string;
  section_uid: string;
  method?: "bfs" | "dfs" | "floyd" | "floyd_each" | "dijkstra" | "preorder" | "inorder" | "postorder" | "levelorder" | "bracket_match" | "binary_number" | "quick_partition" | "prim" | "shell_sort" | "binary_insert" | "heap_sort" | "huffman_code" | "expression_eval" | "number_base_out" | "number_base_in" | "hash_chain" | "hash_quadratic" | "hash_double" | "hash_rehash" | "inorder_iterative" | "preorder_iterative" | "huffman_decode" | "merge_sort_full" | "radix_sort_full" | "traversal_space" | "sparse_triple" | "sparse_cross" | "threaded_inorder" | "postorder_iterative" | "huffman_optimality" | "critical_path" | "avl_rotate" | "btree_order" | "bplus_order" | "multiway_merge" | "replacement_selection" | "loser_tree" | "doubly_insert" | "doubly_delete" | "doubly_links" | "";
  rule_id?: string | null;
  action_option_id?: string | null;
  node_uid?: string | null;
  reading_only?: boolean;
  materials: GoalMaterialAnchor[];
}

export interface GoalClause {
  quote: string;
  action?: string;
  method?: "bfs" | "dfs" | "floyd" | "floyd_each" | "dijkstra" | "preorder" | "inorder" | "postorder" | "levelorder" | "bracket_match" | "binary_number" | "quick_partition" | "prim" | "shell_sort" | "binary_insert" | "heap_sort" | "huffman_code" | "expression_eval" | "number_base_out" | "number_base_in" | "hash_chain" | "hash_quadratic" | "hash_double" | "hash_rehash" | "inorder_iterative" | "preorder_iterative" | "huffman_decode" | "merge_sort_full" | "radix_sort_full" | "traversal_space" | "sparse_triple" | "sparse_cross" | "threaded_inorder" | "postorder_iterative" | "huffman_optimality" | "critical_path" | "avl_rotate" | "btree_order" | "bplus_order" | "multiway_merge" | "replacement_selection" | "loser_tree" | "doubly_insert" | "doubly_delete" | "doubly_links" | "";
  scope: GoalScope;
  verification_gap?: string;
  focus_capability?: string | null;
  blockers?: string[];
}

export interface GoalConstraint {
  text: string;
  quote: string;
}

export interface GoalMaterialAnchor {
  section_uid: string;
  section_name: string;
  role?: "primary" | "related";
  excerpt?: string;
}

export interface GoalMethodOption {
  method: "bfs" | "dfs" | "floyd" | "floyd_each" | "dijkstra" | "preorder" | "inorder" | "postorder" | "levelorder" | "bracket_match" | "binary_number" | "quick_partition" | "prim" | "shell_sort" | "binary_insert" | "heap_sort" | "huffman_code" | "expression_eval" | "number_base_out" | "number_base_in" | "hash_chain" | "hash_quadratic" | "hash_double" | "hash_rehash" | "inorder_iterative" | "preorder_iterative" | "huffman_decode" | "merge_sort_full" | "radix_sort_full" | "traversal_space" | "sparse_triple" | "sparse_cross" | "threaded_inorder" | "postorder_iterative" | "huffman_optimality" | "critical_path" | "avl_rotate" | "btree_order" | "bplus_order" | "multiway_merge" | "replacement_selection" | "loser_tree" | "doubly_insert" | "doubly_delete" | "doubly_links";
  name: string;
  section_uid?: string | null;
  section_name?: string | null;
}

export interface GoalPlan {
  scope: GoalScope;
  excluded?: GoalScopeOption[];
  ordered?: boolean;
  clauses?: GoalClause[];
  capability_mode?: "off" | "pilot" | "course";
  focus_capability?: string | null;
  reading_offer?: boolean;
  object?: string;
  action?: string;
  method?: "bfs" | "dfs" | "floyd" | "floyd_each" | "dijkstra" | "preorder" | "inorder" | "postorder" | "levelorder" | "bracket_match" | "binary_number" | "quick_partition" | "prim" | "shell_sort" | "binary_insert" | "heap_sort" | "huffman_code" | "expression_eval" | "number_base_out" | "number_base_in" | "hash_chain" | "hash_quadratic" | "hash_double" | "hash_rehash" | "inorder_iterative" | "preorder_iterative" | "huffman_decode" | "merge_sort_full" | "radix_sort_full" | "traversal_space" | "sparse_triple" | "sparse_cross" | "threaded_inorder" | "postorder_iterative" | "huffman_optimality" | "critical_path" | "avl_rotate" | "btree_order" | "bplus_order" | "multiway_merge" | "replacement_selection" | "loser_tree" | "doubly_insert" | "doubly_delete" | "doubly_links" | "";
  action_options?: GoalActionOption[];
  action_question?: string;
  method_options?: GoalMethodOption[];
  method_question?: string;
  excluded_methods?: string[];
  node_uid?: string | null;
  conditions?: string[];
  preferences?: string[];
  quotes?: string[];
  minutes?: number | null;
  suggested_minutes?: number | null;
  blockers?: string[];
  verification_gap?: string | null;
  evidence?: string;
  recall?: GoalRecall;
}

export interface GoalRecall {
  source?: "original" | "expanded" | "none";
  terms?: string[];
  used_terms?: string[];
  rejected_terms?: string[];
  before?: string[];
  after?: string[];
}

export interface GoalResolutionRead {
  status: "resolved" | "needs_clarification" | "needs_resources";
  choices: LearningCatalogRead[];
  message: string;
}

export interface GoalRoute {
  schema_version?: "agent-contracts/1.0.0";
  goal_id: string;
  steps: RouteStep[];
  blocked?: string[];
  notes?: string;
}

export interface GoalRouteStep {
  section_uid: string;
  title: string;
  scope: string;
  reason: string;
  minutes: number;
  state: "start" | "continue" | "done" | "later" | "blocked";
  run_id?: string | null;
  action_option_id?: string | null;
  method?: "bfs" | "dfs" | "floyd" | "floyd_each" | "dijkstra" | "preorder" | "inorder" | "postorder" | "levelorder" | "bracket_match" | "binary_number" | "quick_partition" | "prim" | "shell_sort" | "binary_insert" | "heap_sort" | "huffman_code" | "expression_eval" | "number_base_out" | "number_base_in" | "hash_chain" | "hash_quadratic" | "hash_double" | "hash_rehash" | "inorder_iterative" | "preorder_iterative" | "huffman_decode" | "merge_sort_full" | "radix_sort_full" | "traversal_space" | "sparse_triple" | "sparse_cross" | "threaded_inorder" | "postorder_iterative" | "huffman_optimality" | "critical_path" | "avl_rotate" | "btree_order" | "bplus_order" | "multiway_merge" | "replacement_selection" | "loser_tree" | "doubly_insert" | "doubly_delete" | "doubly_links" | "";
  capability_id?: string | null;
  capability?: GoalCapabilityStep | null;
}

export interface GoalScope {
  status: "resolved" | "needs_clarification" | "unsupported";
  kind: "section" | "chapter" | "chapters" | "sections" | "course" | "unknown";
  section_uid?: string | null;
  section_name?: string | null;
  chapter_uid?: string | null;
  chapter_name?: string | null;
  options?: GoalScopeOption[];
  reason?: string;
  message?: string;
}

export interface GoalScopeOption {
  kind: "section" | "chapter";
  uid: string;
  name: string;
}

export interface GoalSession {
  id: string;
  status: "intent" | "clarify" | "reject" | "failed";
  original_goal: string;
  object?: string;
  action?: string;
  constraints?: GoalConstraint[];
  uncovered?: string[];
  question?: string;
  search_terms?: string[];
  scope?: GoalScope | null;
  current_turn?: number;
  pending?: boolean;
  plan?: GoalPlan | null;
  confirmed?: ConfirmedGoal | null;
  turns?: GoalSessionTurn[];
  remaining_turns?: number | null;
  remaining_daily?: number | null;
  daily_limit?: number | null;
  audit: GoalAudit;
  model?: string | null;
  message?: string;
}

export interface GoalSessionTurn {
  id: string;
  index: number;
  question?: string;
  answer?: string;
  status: "pending" | "completed" | "failed";
  created_at?: string | null;
}

export interface GoalSpan {
  role: "current" | "condition" | "excluded";
  text: string;
  quote: string;
}

export interface GoalSummary {
  status: "intent" | "clarify" | "reject";
  object?: string;
  action?: string;
  constraints?: GoalConstraint[];
  uncovered?: string[];
  question?: string;
  search_terms?: string[];
}

export interface GoalUnderstanding {
  request_id: string;
  status: "intent" | "clarify" | "reject";
  object?: string;
  action?: string;
  constraints?: GoalConstraint[];
  uncovered?: string[];
  question?: string;
  search_terms?: string[];
  scope?: GoalScope | null;
  plan?: GoalPlan | null;
  audit: GoalAudit;
}

export interface GraphNodeMistakePattern {
  id: number;
  description: string;
  suggestion?: string;
  question_type?: string | null;
  source: string;
}

export interface GraphNodeReviewItem {
  id: number;
  target_type: string;
  question_id?: number | null;
  question_stem?: string | null;
  card_meta?: Record<string, unknown> | null;
  due_date: string;
  overdue_days: number;
}

export interface GraphNodeStates {
  node_name: string;
  stuck_points: GraphNodeStuckPoint[];
  mistake_patterns: GraphNodeMistakePattern[];
  review_items: GraphNodeReviewItem[];
}

export interface GraphNodeStuckPoint {
  id: number;
  description: string;
  evidence?: string;
  source: string;
  created_at?: string | null;
}

export interface GraphStats {
  graph_id: number;
  graph_name: string;
  original_filename?: string | null;
  node_count: number;
  edge_count: number;
  chunk_count: number;
  status: string;
}

export interface HTTPValidationError {
  detail?: ValidationError[];
}

export interface KgBuildQuality {
  graph_id: number;
  graph_name: string;
  status: string;
  quality_report: Record<string, unknown>;
}

export interface KgGraphResponse {
  id: number;
  graph_name: string;
  original_filename: string;
  course_id?: number | null;
  node_count: number;
  edge_count: number;
  chunk_count: number;
  status: string;
  scope?: string;
  is_public?: boolean;
  quality_report?: Record<string, unknown> | null;
  created_at: string;
}

export interface KgGraphScopeUpdate {
  scope: string;
}

export interface LearnerEngagement {
  recent_answered?: number;
  recent_accuracy?: number | null;
  active_runs?: number;
  paused_runs?: number;
  completed_runs_7d?: number;
}

export interface LearnerHintDependence {
  window_days?: number;
  total_attempts?: number;
  assisted_attempts?: number;
  assisted_rate?: number | null;
  note?: string;
}

export interface LearnerMasteryItem {
  node_name: string;
  section_uid: string;
  section_name: string;
  belief: number;
  uncertainty: number;
  mastery_degree: number;
  mastery_band?: "untracked" | "weak" | "developing" | "solid" | "proficient";
  mastery_label?: string;
  answered?: number;
  correct?: number;
  accuracy?: number | null;
  last_answered_at?: string | null;
  evidence_refs?: string[];
  calibration?: "heuristic_projection";
}

export interface LearnerMisconception {
  id: string;
  description: string;
  suggestion?: string;
  node_name?: string | null;
  question_type?: string | null;
  evidence?: string;
  status?: "active" | "resolved";
  first_seen?: string | null;
  last_seen?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface LearnerPreferences {
  explanation_style?: string;
  strictness?: string;
  answer_policy?: "full" | "hints_only";
  examples_first?: boolean;
  pace?: "slow" | "normal" | "fast";
  personalization?: boolean;
  goal?: string | null;
  exam_date?: string | null;
}

export interface LearnerReviewItem {
  id: number;
  target_type: "question" | "node" | "card";
  node_name?: string | null;
  question_stem?: string | null;
  due_date: string;
  overdue_days?: number;
  reps?: number;
  interval_days?: number;
  ease_factor?: number;
  course_scoped?: boolean;
}

export interface LearnerStateSnapshot {
  status?: "resolved" | "rejected";
  message?: string;
  course_id: number;
  course_name?: string;
  captured_at: string;
  evidence_version?: string;
  window_days?: number;
  personalization_enabled?: boolean;
  weak_nodes?: LearnerMasteryItem[];
  strong_nodes?: LearnerMasteryItem[];
  weaknesses?: LearnerWeakness[];
  misconceptions?: LearnerMisconception[];
  stuck_points?: LearnerStuckPoint[];
  review_due_total?: number;
  review_due_items?: LearnerReviewItem[];
  next_section_uid?: string | null;
  next_section_name?: string | null;
  next_chapter_uid?: string | null;
  next_action?: "start" | "continue" | "review" | "verify" | null;
  next_reason?: string;
  next_minutes?: number | null;
  next_run_id?: string | null;
  hint_dependence?: LearnerHintDependence;
  engagement?: LearnerEngagement;
  preferences?: LearnerPreferences;
  strategy_history?: LearnerStrategyAttempt[];
  strategy_history_available?: boolean;
  reflections?: ReflectionOut[];
  reflection_available?: boolean;
  note?: string;
}

export interface LearnerStrategyAttempt {
  strategy: string;
  scaffold_level?: number;
  hint_rung?: number;
  outcome?: string;
  evidence_ref?: string;
  created_at?: string | null;
}

export interface LearnerStuckPoint {
  id: string;
  node_name?: string | null;
  description: string;
  section_uid: string;
  section_name: string;
  source?: string;
  created_at?: string | null;
}

export interface LearnerWeakness {
  weakness_id: string;
  scope?: "section" | "method" | "node";
  status: "active" | "pending" | "resolved";
  severity?: "low" | "medium" | "high";
  confidence?: "low" | "medium" | "high";
  claim: string;
  basis?: string;
  section_uid: string;
  section_name: string;
  method?: string | null;
  method_label?: string | null;
  node_name?: string | null;
  evidence_refs?: string[];
  first_seen?: string | null;
  last_seen?: string | null;
  next_probe?: string;
  resolved_by?: string | null;
}

export interface LearningAttemptDiagnosis {
  kind: string;
  focus: "correct" | "wrong" | "assisted";
  study_point?: Record<string, unknown> | null;
  student_answer?: string | null;
  correct_answer?: string | null;
  student_answer_text?: string | null;
  correct_answer_text?: string | null;
  question?: string | null;
  diagram?: Record<string, unknown> | null;
  path_feedback?: Record<string, unknown>[];
  checkpoint_deviation?: Record<string, unknown> | null;
  verification_review?: Record<string, unknown> | null;
  quick_verification_review?: Record<string, unknown> | null;
  reading_review?: Record<string, unknown> | null;
  assisted: boolean;
  method: string;
  explanation: string;
  source?: Record<string, unknown>;
  next_action: "continue" | "review_rule";
}

export interface LearningAttemptResult {
  run: LearningRunRead;
  receipt: LearningRunReceipt;
  explanation?: string | null;
  diagnosis?: LearningAttemptDiagnosis | null;
  can_retry_practice?: boolean | null;
}

export interface LearningCalendarResponse {
  start_date: string;
  today: string;
  days: CalendarDay[];
  streak: number;
}

export interface LearningCatalogRead {
  course_id: number;
  course_name: string;
  catalog_version: number;
  scope: string;
  scope_label: string;
  completion_policy: LearningRunCompletionPolicy;
}

export interface LearningCatalogReadiness {
  course_id: number;
  kg_id: number;
  node_uid: string;
  scope: string;
  catalog_version: number;
  ready: boolean;
  gaps?: string[];
  counts?: LearningCatalogReadinessCounts | null;
}

export interface LearningCatalogReadinessCounts {
  learn: number;
  practice: number;
  independent_check: number;
  unseen_distinct_checks: number;
}

export interface LearningGoalContractRead {
  id: string;
  goal_id: string;
  version: number;
  status: string;
  outcome: string;
  contract: Record<string, unknown>;
  anchors?: Record<string, unknown>[];
  route: Record<string, unknown>;
  created_at?: string | null;
}

export interface LearningMemoryProfile {
  weak_concepts?: string[];
  teaching_notes?: string[];
  source: string;
  read_only: boolean;
}

export interface LearningMemoryRead {
  course_id: number;
  conversation_count: number;
  lifecycle_nodes?: MemoryNodeRead[];
  lifecycle_available: boolean;
  session: LearningMemorySession;
  profile: LearningMemoryProfile;
  boundary: string;
}

export interface LearningMemorySession {
  turn_count: number;
  capabilities?: Record<string, number>;
  recent_goals?: string[];
  failed_turns: number;
  plan_nodes?: MemoryPlanNode[];
  execution_nodes?: MemoryExecutionNode[];
  note: string;
}

export interface LearningProgress {
  course_mastery?: StudentCourseMasteryResponse[];
  knowledge_mastery?: StudentKnowledgeMasteryResponse[];
}

export interface LearningReceiptRead {
  result: Record<string, unknown>;
  receipt: LearningWriteReceipt;
}

export interface LearningRunActivity {
  id: string;
  position: number;
  mode: "learn" | "practice" | "independent_check";
  status: "pending" | "in_progress" | "completed" | "replaced";
  title: string;
  resource_version: string;
  answer_format?: "fields" | "tree_order" | null;
  verification_form?: string | null;
  verification_slot?: number | null;
  quick_verification_form?: "partition" | "bounds" | null;
  diagnostic_check?: "bfs" | "tree" | null;
  checkpoint_method?: string | null;
  attempt?: LearningRunReceipt | null;
}

export interface LearningRunBudget {
  unlimited: boolean;
  limit?: number | null;
  reserved: number;
  remaining?: number | null;
  roles?: Record<string, number | null>;
  role_limits?: Record<string, number | null>;
}

export interface LearningRunCheck {
  form: string;
  label: string;
  slot?: number | null;
  passed: boolean;
  first_pass?: boolean | null;
}

export interface LearningRunCompletionPolicy {
  revision?: string | null;
  prefix_modes?: string[] | null;
  required_distinct_new_variants?: number | null;
  required_distinct_new_trees?: number | null;
  variant_label?: string | null;
  require_unassisted?: boolean | null;
  completion_mode?: "learned" | "verified" | null;
  verification_available?: boolean | null;
  completion_description?: string | null;
  capability_id?: string | null;
}

export interface LearningRunDecision {
  id: string;
  status: string;
  evidence_ids?: string[];
  diagnosis_id?: string | null;
  proposal?: Record<string, unknown> | null;
  return_activity_id?: string | null;
  error_code?: string | null;
}

export interface LearningRunDiagnosis {
  id: string;
  attempt_id: string;
  status: string;
  result?: Record<string, unknown> | null;
  error_code?: string | null;
  created_at: string;
  finished_at?: string | null;
}

export interface LearningRunExplanation {
  analysis?: string[];
  cited_evidence?: string[];
  arrangement: string;
  completion: string;
  basis_status: string;
}

export interface LearningRunOutcome {
  method: string;
  last_difficulty?: Record<string, unknown> | null;
  verified_action?: string | null;
  unverified: string;
  next_action: string;
  passed: number;
  required: number;
}

export interface LearningRunProposal {
  decision_id: string;
  goal_summary: string;
  activities?: LearningRunProposalActivity[];
}

export interface LearningRunProposalActivity {
  mode: string;
  title: string;
}

export interface LearningRunRead {
  id: string;
  course_id: number;
  goal: string;
  scope: string;
  minutes: number;
  version: number;
  status: "planning" | "awaiting_confirmation" | "active" | "paused" | "completed" | "ended" | "blocked";
  phase: string;
  gaps?: string[];
  created_at: string;
  updated_at: string;
  planning_requests: number;
  completion_policy?: LearningRunCompletionPolicy;
  current_activity_id?: string | null;
  independent_passed?: number;
  source?: LearningRunSource | null;
  confirmed_goal?: Record<string, unknown> | null;
  section_uid?: string | null;
  planning_mode?: "agent" | "rules" | null;
  agent_budget?: LearningRunBudget | null;
  can_resume_verification?: boolean | null;
  proposal?: LearningRunProposal | null;
  learning_outcome?: LearningRunOutcome | null;
  verification_checks?: LearningRunVerification | null;
  quick_partition_checks?: LearningRunVerification | null;
  explanation?: LearningRunExplanation | null;
  activities?: LearningRunActivity[];
  diagnoses?: LearningRunDiagnosis[];
  tutorings?: LearningRunTutoring[];
  decisions?: LearningRunDecision[];
  tutoring_budget?: LearningRunTutoringBudget | null;
  next_activity_mode?: "learn" | "practice" | "independent_check" | null;
}

export interface LearningRunReceipt {
  id: string;
  activity_id: string;
  status: "open" | "graded" | "synced" | "replaced";
  answer_saved: boolean;
  correct: boolean | null;
  assisted: boolean;
  effects: Record<string, "success" | "pending">;
}

export interface LearningRunRetest {
  status: "scheduled" | "due" | "passed" | "needs_practice";
  due_at?: string | null;
  checked_at?: string | null;
  focus?: string | null;
  preferred_label?: string | null;
}

export interface LearningRunSource {
  kind: "stuck_point" | "skill_tree" | "review_item" | "operation_record";
  version: string;
  course_id: number;
  kg_id: number;
  node_uid: string;
  node_name: string;
  scope: string;
  state: "available" | "changed" | "resolved" | "unavailable";
  message: string;
  can_resolve: boolean;
  id?: number | null;
  graph_id?: number | null;
  target_uid?: string | null;
  target_name?: string | null;
  target_id?: string | null;
  node_id?: string | null;
  path_version?: string | null;
  target_type?: string | null;
  question_id?: number | null;
}

export interface LearningRunTutoring {
  id: string;
  activity_id: string;
  attempt_id?: string | null;
  target_kind: string;
  request_kind: string;
  student_question: string;
  reply_to_id?: string | null;
  model_reserved: boolean;
  error_code?: string | null;
  status: string;
  result?: Record<string, unknown> | null;
  created_at: string;
  finished_at?: string | null;
}

export interface LearningRunTutoringBudget {
  unlimited: boolean;
  limit?: number | null;
  activity_limit?: number | null;
  reserved: number;
  completed: number;
  failed: number;
  pending: number;
  known_model_requests: number;
  unknown_reservations: number;
  remaining?: number | null;
  remaining_by_activity?: Record<string, number | null>;
}

export interface LearningRunVerification {
  checks?: LearningRunCheck[];
  retest?: LearningRunRetest | null;
  fallback_reason?: string | null;
}

export interface LearningSourceDraft {
  source: LearningSourceRef;
  course_id: number;
  scope: string;
  node_name: string;
  goal: string;
  target_name?: string | null;
  target_id?: string | null;
}

export interface LearningSourceRef {
  kind: "stuck_point" | "skill_tree" | "review_item" | "operation_record";
  version: string;
  id?: number | null;
  graph_id?: number | null;
  target_uid?: string | null;
  node_uid?: string | null;
}

export interface LearningSpine {
  status?: "resolved" | "rejected";
  message?: string;
  course_id: number;
  course_name?: string;
  captured_at: string;
  evidence_version?: string;
  goal?: SpineGoal;
  plan?: SpinePlan;
  task?: SpineTask;
  primary_action?: SpineAction | null;
  review_due?: number;
  next?: SpineNext | null;
  why?: string[];
  metacognition?: SpineMetacognition;
  note?: string;
}

export interface LearningWriteReceipt {
  request_id: string;
  kind: string;
  status: "synced" | "pending" | "blocked";
  effects: Record<string, string>;
  reason?: string | null;
}

export interface LoginRequest {
  email: string;
  password: string;
  user_type?: string;
}

export interface MaintenanceApplyRequest {
  plan: Record<string, unknown>;
  approval_token: string;
}

export interface MaintenancePlanRequest {
  student_id?: number | null;
  course_id?: number | null;
  evidence_retention_days?: number;
  max_evidence_per_anchor?: number;
  deleted_retention_days?: number;
}

export interface MasteryBatchRequest {
  course_id: number;
  node_names?: string[] | null;
}

export interface MasteryBatchResponse {
  course_id: number;
  masteries: Record<string, number>;
  answered_counts: Record<string, number>;
  node_states?: Record<string, MasteryNodeState>;
}

export interface MasteryEvidence {
  course_id: number;
  kg_id: number;
  node_uid: string;
  node_name: string;
  mastery?: MasteryNodeState | null;
  answered_question_coverage: number;
  independent_passes: number;
  review_count: number;
  last_evidence_at?: string | null;
  verification_scopes?: string[];
  pending_receipts?: MasteryPendingReceipt[];
  limit_per_source: number;
  exercises?: MasteryExerciseEvidence[];
  task_attempts?: MasteryTaskAttempt[];
  operation_attempts?: MasteryOperationAttempt[];
}

export interface MasteryExerciseEvidence {
  record_id: number;
  question_id: number;
  correct?: boolean | null;
  score?: number | null;
  difficulty?: number | null;
  assisted?: boolean | null;
  first_recorded_at?: string | null;
}

export interface MasteryNodeState {
  kg_id?: number | null;
  kg_node_uid?: string | null;
  mastery: number;
  mastery_status: "weak" | "learning" | "mastered";
  answered_count: number;
  correct_count: number;
  confidence?: "none" | "low" | "medium" | "high";
  updated_at?: string | null;
}

export interface MasteryOperationAttempt {
  record_id: number;
  question_id: number;
  correct: boolean;
  retried: boolean;
  created_at?: string | null;
}

export interface MasteryPendingReceipt {
  request_id: string;
  effects?: Record<string, string>;
}

export interface MasteryTaskAttempt {
  attempt_id: string;
  run_id: string;
  mode: string;
  status: string;
  correct?: boolean | null;
  score?: number | null;
  assisted: boolean;
  submitted_at?: string | null;
  effects?: Record<string, string>;
}

export interface MaterialDetail {
  id: number;
  kg_graph_id?: number | null;
  filename: string;
  has_content: boolean;
  created_at?: string | null;
  attached_count?: number;
  pending_attachment_count?: number;
  content?: string | null;
}

export interface MaterialList {
  total: number;
  items?: MaterialSummary[];
}

export interface MaterialSummary {
  id: number;
  kg_graph_id?: number | null;
  filename: string;
  has_content: boolean;
  created_at?: string | null;
  attached_count?: number;
  pending_attachment_count?: number;
}

export interface MemoryAnchor {
  detail_key: string;
  label: string;
  method: string;
  section_code: string;
  micro_topic_id: string;
  description: string;
}

export interface MemoryAnchorRegistry {
  version: string;
  note: string;
  items?: MemoryAnchor[];
}

export interface MemoryCoverage {
  course_id: number;
  registry_version: string;
  registered: number;
  covered: number;
  ratio: number;
  active_nodes: number;
  by_method?: MemoryCoverageBucket[];
  items?: MemoryCoverageItem[];
  boundary: string;
}

export interface MemoryCoverageBucket {
  method: string;
  label: string;
  registered: number;
  covered: number;
  active: number;
}

export interface MemoryCoverageItem {
  detail_key: string;
  label: string;
  method: string;
  section_code: string;
  covered: boolean;
  active_count: number;
  last_updated?: string | null;
}

export interface MemoryExecutionNode {
  turn_id: string;
  revision?: number | null;
  type: string;
  status: string;
  source_refs?: string[];
  summary: string;
}

export interface MemoryNodeCreate {
  course_id: number;
  node_type: string;
  claim: string;
  source_ref?: string;
  confidence?: string;
  anchor_level?: string | null;
  section_uid?: string | null;
  method?: string | null;
  detail_key?: string | null;
  node_uid?: string | null;
  evidence_refs?: string[];
}

export interface MemoryNodeList {
  course_id: number;
  items?: MemoryNodeRead[];
  total: number;
}

export interface MemoryNodeRead {
  id: string;
  node_type: "evidence" | "fact" | "abstract";
  claim: string;
  source_ref: string;
  confidence: "low" | "medium" | "high";
  anchor_level?: "course" | "section" | "method" | "checkpoint" | "micro_topic" | "node" | null;
  section_uid?: string | null;
  method?: string | null;
  detail_key?: string | null;
  node_uid?: string | null;
  evidence_refs?: string[];
  valid_from?: string | null;
  valid_to?: string | null;
  status: "active" | "superseded" | "deleted";
  supersedes_id?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface MemoryNodeSupersede {
  claim: string;
  confidence?: string;
  source_ref?: string;
  evidence_refs?: string[] | null;
}

export interface MemoryPlanNode {
  turn_id: string;
  revision?: number | null;
  capability: string;
  status: string;
  goal: string;
  strategy: string;
}

export interface MergeNoteRequest {
  target_graph_id?: number | null;
}

export interface MergeTextBody {
  filename?: string;
  content: string;
  target_graph_id?: number | null;
}

export interface MessageGoalSession {
  request_id: string;
  message: string;
}

export interface MethodDetail {
  method: string;
  section_code: string;
  label: string;
  capability_id: string;
  rule_id?: string | null;
  diagram_type: string;
  limitations: string;
  boundary_cases?: string[];
  description: string;
  summary: string;
  steps?: unknown[];
  diagram?: Record<string, unknown>;
}

export interface MethodList {
  methods?: MethodSummary[];
}

export interface MethodProgress {
  method: string;
  label: string;
  capability_id: string;
  can_verify?: boolean;
  progress: ChapterSectionProgress;
}

export interface MethodSummary {
  method: string;
  section_code: string;
  label: string;
  diagram: string;
  limitations: string;
}

export interface MicroTopic {
  id: string;
  label: string;
  section_code: string;
  section_name: string;
  capability_id: string;
  method?: string | null;
  description: string;
  misconceptions?: MicroTopicMisconception[];
  can_teach: boolean;
  can_verify: boolean;
  verification_rule?: string | null;
  graph_links?: Record<string, unknown>[];
}

export interface MicroTopicCatalog {
  topics?: MicroTopic[];
  drills?: MicroTopicDrill[];
  graph_link_status: string;
  note: string;
}

export interface MicroTopicDrill {
  id: string;
  label: string;
  section_code: string;
  verification_rule?: string | null;
  question_ids?: string[];
  misconception_ids?: string[];
  can_verify: boolean;
  basis: string;
}

export interface MicroTopicMisconception {
  id: string;
  claim: string;
}

export interface MigrationConfirmItem {
  old_name: string;
  new_name: string;
}

export interface MigrationConfirmRequest {
  confirmed: MigrationConfirmItem[];
}

export interface MigrationPlanRequest {
  old_graph_id: number;
  new_graph_id: number;
}

export interface MisconceptionCandidate {
  rule_id: string;
  method: string;
  kg_node_uid?: string | null;
  kg_node_name?: string | null;
  title: string;
  kind: "simulate" | "misconception";
  guess: string;
  wrong_behavior: string;
  observable: string;
  support: string;
  refutation: string;
  probe: string;
  source: string;
  simulation?: Record<string, unknown> | null;
  basis?: Record<string, unknown>;
}

export interface MisconceptionFeedbackRequest {
  course_id?: number | null;
  kg_id?: number | null;
  kg_node_uid?: string | null;
  kg_node_name?: string | null;
  method?: string | null;
  rule_ids?: string[];
  choice: "confirmed" | "rejected" | "other";
  own_words?: string | null;
  client_event_id?: string | null;
}

export interface MisconceptionFeedbackResponse {
  recorded: boolean;
  choice: "confirmed" | "rejected" | "other";
  rule_ids?: string[];
  own_words_saved?: boolean;
  message?: string;
}

export interface MisconceptionMatchRequest {
  method?: string | null;
  kg_node_uid?: string | null;
  kg_node_name?: string | null;
  observation?: unknown;
}

export interface MisconceptionMatchResponse {
  status: "candidates" | "none";
  message: string;
  candidates?: MisconceptionCandidate[];
}

export interface MistakeInsightResponse {
  insights?: Record<string, unknown>[];
  detail_count?: number;
  truncated?: boolean;
}

export interface MistakePattern {
  course_id: number | null;
  kg_id: number | null;
  node_name: string | null;
  wrong_question_count: number;
  question_type_counts: Record<string, number>;
  last_recorded_at: string | null;
  summary: string;
}

export interface MistakePatternCreate {
  confirmed: true;
  description: string;
  suggestion?: string;
  evidence?: string;
  question_type?: string | null;
  source?: "insight" | "manual";
  kg_id?: number | null;
  node_name?: string | null;
  course_id?: number | null;
}

export interface MistakePatternList {
  total: number;
  items: MistakePatternResponse[];
}

export interface MistakePatternPatch {
  description?: string | null;
  suggestion?: string | null;
  evidence?: string | null;
  status?: "active" | "resolved" | null;
}

export interface MistakePatternResponse {
  id: number;
  course_id: number | null;
  kg_id: number | null;
  node_name: string | null;
  kg_node_name: string | null;
  kg_node_uid: string | null;
  question_type: string | null;
  description: string;
  suggestion: string;
  evidence: string;
  source: "insight" | "manual";
  status: "active" | "resolved";
  created_at: string;
  updated_at: string;
  resolved_at: string | null;
}

export interface MistakePatternsResponse {
  total_wrong_questions: number;
  total_patterns: number;
  items: MistakePattern[];
  basis?: string;
}

export interface NavigationExistingRun {
  id: string;
  status: string;
  updated_at?: string | null;
}

export interface NavigationRequest {
  course_id: number;
  chapter_uid?: string | null;
  section_uid?: string | null;
  capability_id?: string | null;
  method?: string | null;
}

export interface NavigationResponse {
  status: "resolved" | "needs_selection" | "rejected";
  message: string;
  course_id: number;
  course_name: string;
  chapter_uid?: string | null;
  chapter_name?: string | null;
  section?: NavigationSection | null;
  chapter_sections?: NavigationSection[];
  target?: NavigationTarget | null;
  existing_run?: NavigationExistingRun | null;
}

export interface NavigationSection {
  section_uid: string;
  section_name: string;
  status: "verified" | "in_progress" | "observed_difficulty" | "pending_verification" | "unevaluated";
  capability_id?: string | null;
  progress?: ChapterSectionProgress;
  has_run?: boolean;
  run_id?: string | null;
}

export interface NavigationTarget {
  section_uid: string;
  section_name: string;
  chapter_uid: string;
  chapter_name: string;
  capability_id?: string | null;
  method?: string | null;
  method_label?: string | null;
  reading_only?: boolean;
  action?: "start" | "continue" | "review" | "verify";
  goal_text: string;
}

export interface NodeMastery {
  node_name: string;
  node_uid?: string | null;
  mastery_degree?: number;
  mastery_band?: "untracked" | "weak" | "developing" | "solid" | "proficient";
  mastery_label?: string;
  answered?: number;
  correct?: number;
  accuracy?: number | null;
  last_answered_at?: string | null;
}

export interface OcrLimits {
  max_file_mb: number;
  max_files: number;
  max_total_mb: number;
  pdf_batch_pages: number;
}

export interface OperationDraftOut {
  title: string;
  description?: string | null;
  structure_type: string;
  initial_state: Record<string, unknown>;
  expected_ops: Record<string, unknown>[];
  values_pool?: string[] | null;
  hint?: string | null;
  difficulty?: number;
  kg_node_name?: string | null;
}

export interface OperationGenerateRequest {
  structure_type: "linked_list" | "tree_traversal";
  count?: number;
}

export interface OperationGenerateResponse {
  drafts: OperationDraftOut[];
  skipped?: number;
  invalid_reasons?: string[];
}

export interface OperationIngestRequest {
  drafts: Record<string, unknown>[];
}

export interface OperationIngestResponse {
  inserted: number;
  ids?: number[];
  skipped?: number;
}

export interface OperationListResponse {
  questions: OperationQuestionOut[];
}

export interface OperationQuestionOut {
  id: number;
  course_id?: number | null;
  structure_type: string;
  title: string;
  description?: string | null;
  initial_state: Record<string, unknown>;
  expected_ops: Record<string, unknown>[];
  values_pool: string[];
  hint?: string | null;
  difficulty: number;
  kg_node_name?: string | null;
}

export interface OperationRunSource {
  kind: "operation_record";
  id: number;
  version: string;
}

export interface OperationStatusResponse {
  total: number;
  right: number;
  wrong: number;
  untouched: number;
  per_question: Record<string, string>;
}

export interface OperationStepResult {
  step_idx: number;
  expected: Record<string, unknown>;
  ok: boolean;
  attempts: number;
  error?: string | null;
}

export interface OperationSubmitRequest {
  actions: Record<string, unknown>[];
}

export interface OperationSubmitResponse {
  record_id: number;
  is_correct: boolean;
  perfect: boolean;
  first_wrong_idx?: number | null;
  steps: OperationStepResult[];
  overflow_actions?: string[];
  final_state: Record<string, unknown>;
  mastery_recorded?: boolean;
  stuck_candidates?: StuckCandidateOut[];
  receipt?: WriteReceiptOut | null;
}

export interface PaperDetail {
  id: number;
  original_filename: string;
  kg_graph_id: number;
  status: string;
  error?: string | null;
  question_count?: number;
  total_score?: number | null;
  ingested_count?: number;
  created_at?: string | null;
  questions?: ExamQuestionItem[];
}

export interface PaperListItem {
  id: number;
  original_filename: string;
  kg_graph_id: number;
  status: string;
  error?: string | null;
  question_count?: number;
  total_score?: number | null;
  ingested_count?: number;
  created_at?: string | null;
}

export interface PaperSubmitResponse {
  paper_id: number;
  task_id: string;
  status: string;
  status_url: string;
}

export interface PracticeCalibration {
  course_id: number;
  min_attempts: number;
  total: number;
  mismatch: number;
  items?: PracticeCalibrationItem[];
  note: string;
}

export interface PracticeCalibrationItem {
  question_id: number;
  question_difficulty?: number | null;
  label_band: string;
  attempts: number;
  correct: number;
  p_value?: number | null;
  observed_band: string;
  calibration: string;
}

export interface PracticeCoverage {
  course_id: number;
  graph_available: boolean;
  summary?: Record<string, number>;
  chapters?: Record<string, unknown>[];
  priority_gaps?: Record<string, unknown>[];
}

export interface PracticeDashboardQuestion {
  question?: QuestionResponse | null;
  random_index: number;
  id_list?: number[];
}

export interface PracticeNextQuestion {
  question?: QuestionResponse | null;
  stats: PracticeQuestionStats;
  reason_code?: string | null;
}

export interface PracticeQuestionCalibration {
  question_id: number;
  question_difficulty?: number | null;
  label_band: string;
  attempts: number;
  correct: number;
  p_value?: number | null;
  observed_band: string;
  calibration: string;
}

export interface PracticeQuestionStats {
  total: number;
  untouched: number;
  wrong: number;
  skipped: number;
  done_right: number;
  served_tier: string;
}

export interface PracticeQuestionStatus {
  status?: Record<string, string>;
}

export interface PracticeWrongGroup {
  course_name: string;
  records?: ExerciseRecordListResponse[];
}

export interface PreferenceOut {
  exam_date: string | null;
  goal: string | null;
  explanation_style: string;
  strictness: string;
  answer_policy?: "full" | "hints_only";
  examples_first?: boolean;
  pace?: "slow" | "normal" | "fast";
  personalization: boolean;
  process_recording_enabled?: boolean;
}

export interface PreferenceUpdate {
  exam_date?: string | null;
  goal?: string | null;
  explanation_style?: "neutral" | "example" | "exam" | null;
  strictness?: "direct" | "socratic" | null;
  answer_policy?: "full" | "hints_only" | null;
  examples_first?: boolean | null;
  pace?: "slow" | "normal" | "fast" | null;
  personalization?: boolean | null;
  process_recording_enabled?: boolean | null;
}

export interface Preferences {
  trigger?: "smart" | "active" | "explicit";
  complexity?: "simple" | "standard" | "detailed";
  motion?: "normal" | "reduced" | "manual";
  layout?: "auto" | "inline" | "split";
  code?: "auto" | "first" | "hidden";
}

export interface ProcessEventBatchRequest {
  events: ProcessEventIn[];
}

export interface ProcessEventBatchResponse {
  accepted: number;
  ignored: number;
  rejected: number;
}

export interface ProcessEventIn {
  event_type: string;
  client_event_id: string;
  occurred_at: string;
  source_type: string;
  source_id?: string | null;
  course_id?: number | null;
  kg_id?: number | null;
  kg_node_uid?: string | null;
  kg_node_name?: string | null;
  payload?: Record<string, unknown> | null;
}

export interface ProcessSummaryResponse {
  course_id?: number | null;
  total?: number;
  by_event_type?: Record<string, number>;
  by_source_type?: Record<string, number>;
  last_event_at?: string | null;
}

export interface QuestionAnswerRequest {
  answer: string;
}

export interface QuestionIngestItem {
  question_description: string;
  question_answer: string;
  question_type: string;
  question_options?: string[] | Record<string, unknown> | null;
  option_misconceptions?: Record<string, unknown> | null;
  question_explanation?: string | null;
  kg_node_name?: string | null;
  kg_id?: number | null;
  kg_node_uid?: string | null;
  question_difficulty?: number;
}

export interface QuestionIngestRequest {
  course_id?: number | null;
  items: QuestionIngestItem[];
}

export interface QuestionRelinkRequest {
  kg_node_name: string;
}

export interface QuestionResponse {
  question_id: number;
  kg_id?: number | null;
  question_description: string;
  question_answer: string;
  question_options?: unknown | null;
  option_misconceptions?: unknown | null;
  question_type: string;
  question_difficulty: number;
  question_explanation?: string | null;
  course_id: number;
  kg_node_name?: string | null;
  kg_node_uid?: string | null;
  source_paper_id?: number | null;
  created_at: string;
  updated_at: string;
}

export interface QuestionSourceReviewRequest {
  content: string;
  options: string[];
  question_type: "single_choice" | "multiple_choice" | "true_false" | "fill_blank" | "Q_A";
  expected_fingerprint: string;
  reviewed?: boolean;
}

export interface RecommendationEvidence {
  mastery?: number | null;
  answered_count?: number;
  current_wrong_question_count?: number;
}

export interface RecommendationRequest {
  course_id: number;
  exclude_question_ids?: number[];
}

export interface RecommendationResponse {
  course_id: number;
  status: "ready" | "empty" | "exhausted";
  mode: "new" | "retry" | "none";
  reason_code: "weak_new" | "mistake_new" | "new_question" | "wrong_retry" | "skipped_retry" | "no_questions" | "all_excluded" | "completed";
  reason: string;
  question?: RecommendedQuestion | null;
  evidence?: RecommendationEvidence;
}

export interface RecommendedQuestion {
  question_id: number;
  question_description: string;
  question_options?: unknown;
  question_type: string;
  question_difficulty: number;
  course_id: number;
  kg_id?: number | null;
  kg_node_name?: string | null;
  kg_node_uid?: string | null;
}

export interface ReflectionCheck {
  item: string;
  met?: boolean;
}

export interface ReflectionCreate {
  course_id: number;
  phase: "before" | "during" | "after";
  response: string;
  run_id?: string | null;
  section_uid?: string | null;
  self_rating?: number | null;
}

export interface ReflectionFeedback {
  score?: number;
  checklist?: ReflectionCheck[];
  suggestion?: string;
  next_prompt?: string;
}

export interface ReflectionList {
  course_id: number;
  items?: ReflectionOut[];
  total?: number;
}

export interface ReflectionOut {
  id: number;
  course_id: number;
  phase: "before" | "during" | "after";
  run_id?: string | null;
  section_uid?: string | null;
  prompt?: string;
  response?: string;
  feedback?: ReflectionFeedback;
  self_rating?: number | null;
  created_at: string;
}

export interface Request {
  request_id: string;
  source: Source;
  instruction: string;
  selection?: string | null;
  mode: "auto" | "manual" | "explicit" | "edit" | "retry";
  app_id?: string | null;
  base_version?: number | null;
  state_revision?: number | null;
  force_new?: boolean;
}

export interface RequestTutoring {
  request_id: string;
  expected_version: number;
  request_kind: "hint" | "explanation";
  student_question: string;
  knowledge_scope?: "current_material" | "related_sources";
  reply_to_id?: string | null;
}

export interface RescueOverviewResponse {
  paper_count: number;
  linked_question_count: number;
  unlinked_question_count: number;
  node_count: number;
  sample_warning: boolean;
  items: RescuePathItem[];
}

export interface RescuePathItem {
  rank: number;
  kg_node_name: string;
  kg_id: number;
  kg_node_uid?: string | null;
  identity_conflict?: boolean;
  paper_count: number;
  question_count: number;
  total_score: number;
  avg_score_per_paper: number;
  freq_ratio: number;
  score_ratio: number;
  mastery: number;
  mastery_known: boolean;
  roi: number;
  advice?: string | null;
}

export interface ResolveDrawing {
  message: string;
  run_id?: string | null;
  activity_id?: string | null;
}

export interface ResolveDrawingResult {
  status: "ok" | "clarify" | "rejected";
  reply?: string;
  clarification?: string;
  target?: DrawingTargetResult | null;
  description?: string;
  graph?: Record<string, unknown> | null;
  steps?: Record<string, unknown>[];
  target_index?: number | null;
}

export interface ResolveGoal {
  course_id: number;
  goal: string;
}

export interface ResolveRunSource {
  request_id: string;
  expected_version: number;
  confirmed: true;
}

export interface ResolveTarget {
  course_id: number;
  goal?: string;
  object?: string;
  action?: string;
  constraints?: string[];
  node_uid?: string | null;
}

export interface Restore {
  target_version: number;
  expected_head: number;
  request_id: string;
}

export interface ResumeRuntimeWait {
  request_id: string;
  answer?: string;
  answer_kind?: "text" | "prediction" | "condition_correction" | "choice";
  structured_answer?: Record<string, unknown> | null;
  selected_option?: string | null;
  expected_revision?: number | null;
  approval?: boolean | null;
}

export interface ReviewCardGenerateRequest {
  kg_node_names: string[];
  graph_name?: string | null;
}

export interface ReviewCardGenerateResponse {
  created: string[];
  skipped: CardSkipItem[];
  omitted?: number;
}

export interface ReviewDueResponse {
  items: ReviewItemOut[];
  total: number;
}

export interface ReviewForecastDay {
  date: string;
  count: number;
}

export interface ReviewGradeOut {
  id: number;
  target_type: string;
  question_id: number | null;
  kg_node_name: string | null;
  question_stem?: string | null;
  card_meta?: Record<string, unknown> | null;
  interval_days: number;
  reps: number;
  ease_factor: number;
  due_date: string;
  last_result: string | null;
  overdue_days?: number;
  receipt?: WriteReceiptOut | null;
}

export interface ReviewGradeRequest {
  rating: "forget" | "hard" | "good";
  expected_due_date?: string | null;
}

export interface ReviewItemOut {
  id: number;
  target_type: string;
  question_id: number | null;
  kg_node_name: string | null;
  question_stem?: string | null;
  card_meta?: Record<string, unknown> | null;
  interval_days: number;
  reps: number;
  ease_factor: number;
  due_date: string;
  last_result: string | null;
  overdue_days?: number;
}

export interface ReviewRecallAnswer {
  attempt_id: string;
  answer: string;
}

export interface ReviewRecallFocus {
  requested?: string | null;
  actual: string;
  matched: boolean;
}

export interface ReviewRecallQuestion {
  attempt_id: string;
  question: string;
  options: Record<string, string>;
  answer_fields?: string[] | null;
  field_input?: string | null;
  focus?: ReviewRecallFocus | null;
}

export interface ReviewRecallReceipt {
  attempt_id: string;
  answer: string;
  correct: boolean;
  expected: string;
  explanation: string;
  due_date: string;
  focus?: ReviewRecallFocus | null;
  diagnostic_skill?: string | null;
  course_id?: number | null;
}

export interface ReviewRunSource {
  kind: "review_item";
  id: number;
  version: string;
}

export interface ReviewStudyRead {
  item_id: number;
  target_type: string;
  prompt: string;
  due_date: string;
  stage: "recall" | "check" | "reference_unavailable";
  reference?: Record<string, unknown> | null;
}

export interface RouteStep {
  schema_version?: "agent-contracts/1.0.0";
  step_id: string;
  position: number;
  anchor_id: string;
  capability: "tutor" | "practice" | "demo" | "diagnose" | "plan" | "review" | "task";
  action: string;
  resource_refs?: string[];
  verification_rule?: string | null;
  can_verify?: boolean;
  estimated_minutes?: number;
  prerequisite_refs?: string[];
  review_due_refs?: string[];
  estimated_success?: number | null;
  target_success?: number;
  why?: string;
  depends_on?: string[];
  status?: "planned" | "blocked" | "reading_only";
  note?: string;
}

export interface RouteVerificationHint {
  verification_id: string;
  hint: string;
  hinted?: boolean;
}

export interface RouteVerificationHintRequest {
  request_id: string;
}

export interface RouteVerificationIssueRequest {
  request_id: string;
  step_id: number;
}

export interface RouteVerificationQuestion {
  verification_id: string;
  plan_id: number;
  plan_version: number;
  step_id: number;
  section_uid: string;
  section_name: string;
  method?: string | null;
  method_label: string;
  basis: string;
  scope: string;
  prompt: string;
  options?: RouteVerificationQuestionOption[];
  allow_free_text?: boolean;
  hint_available?: boolean;
  expires_at?: string | null;
  completion_standard: string;
  note?: string;
}

export interface RouteVerificationQuestionOption {
  id: string;
  label: string;
}

export interface RouteVerificationResult {
  verification_id: string;
  status: "open" | "passed" | "failed" | "assisted" | "exited" | "stale";
  correct?: boolean | null;
  independent?: boolean;
  message: string;
  basis: string;
  completion_standard: string;
  meets_original_standard?: boolean;
  verified_forms?: string[];
  remaining_forms?: number;
  evidence_ref: string;
  explanation?: string;
  adjustment?: StudyPlanRead | null;
}

export interface RouteVerificationSubmitRequest {
  request_id: string;
  answer?: string;
  used_hint?: boolean;
  exited?: boolean;
}

export type RunBody = Record<string, unknown>;

export interface RunCommand {
  request_id: string;
  expected_version: number;
}

export interface RuntimeActivityConstraints {
  run_id: string;
  version: number;
  scope: string;
  status: string;
  policy: Record<string, unknown>;
  policy_source: string;
  required_checks: number;
  expected_modes: string[];
  started_prefix: string[];
  frozen: boolean;
}

export interface RuntimeArtifact {
  artifact_id: string;
  type: string;
  version: string;
  status: ArtifactStatus;
  source_refs?: string[];
  dependency_refs?: string[];
  data?: Record<string, unknown>;
}

export interface RuntimeAuthority {
  authoritative_version: string;
  authority_owner: string;
  default_target_version: string;
  formal_write_entry: string;
  versions: RuntimeVersionPolicy[];
}

export interface RuntimeCancelResult {
  turn_id: string;
  execution_id?: string | null;
  status: TurnStatus;
  generation?: number;
  cancel_requested?: boolean;
}

export interface RuntimeCapability {
  id: string;
  label: string;
  description: string;
  answer_policy: string;
  write_policy: string;
  artifact_types: string[];
}

export interface RuntimeCapabilityList {
  default: string;
  caps: RuntimeCapability[];
}

export interface RuntimeCommand {
  kind?: "auto" | "note" | "formal" | "read_learning_evidence" | "read_visible_source" | "find_reference" | "find_exercise" | "simulate_example" | "compare_trace" | "list_resumable_runs" | "skill_practice" | "edit_example" | "practice_example";
  arguments?: Record<string, unknown>;
}

export interface RuntimeConversation {
  id: string;
  course_id: number;
  title: string;
  revision: number;
  archived_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface RuntimeEffect {
  effect_id: string;
  action: string;
  status: string;
  target_ref: string;
  result?: Record<string, unknown>;
  error_code?: string | null;
  error_message?: string | null;
  created_at?: string | null;
  finished_at?: string | null;
}

export interface RuntimeExposure {
  source_kind: string;
  source_id?: string | null;
  section_uid?: string | null;
  variant_signature: string;
  created_at?: string | null;
}

export interface RuntimeMaterial {
  name: string;
  text: string;
  kind: "text" | "csv" | "image_ocr" | "pdf_ocr";
}

export interface RuntimeReadingFocus {
  activity_id: string;
  focus_id: string;
}

export interface RuntimeRollout {
  target_version: string;
  control_version: string;
  canary_percent: number;
  salt: string;
  drain_enabled: boolean;
  formal_command_version?: string | null;
  conversation_id?: string | null;
  bucket?: number | null;
  assigned_version?: string | null;
  authority: RuntimeAuthority;
}

export interface RuntimeTeachingState {
  schema_version: string;
  version: number;
  capability?: string | null;
  capability_state?: Record<string, unknown>;
  run_id?: string | null;
  section_uid?: string | null;
  goal?: Record<string, unknown>;
  constraints?: Record<string, unknown>[];
  evidence?: Record<string, unknown>[];
  hypotheses?: Record<string, unknown>[];
  strategy?: Record<string, unknown>;
  artifacts?: Record<string, unknown>[];
  budget?: Record<string, number | null>;
}

export interface RuntimeTurnAccepted {
  conversation_id: string;
  turn_id: string;
  status: TurnStatus;
  capability?: string;
  revision?: number;
  last_event_seq?: number;
  idempotent?: boolean;
}

export interface RuntimeTurnSnapshot {
  conversation_id: string;
  turn_id: string;
  course_id: number;
  status: TurnStatus;
  revision?: number;
  generation?: number;
  execution_id?: string | null;
  wait?: RuntimeWait | null;
  artifacts?: RuntimeArtifact[];
  last_event_seq?: number;
  event_floor?: number;
  error?: Record<string, unknown> | null;
  result?: Record<string, unknown> | null;
  capability?: string;
  capability_state?: Record<string, unknown>;
  cancel_requested?: boolean;
  created_at?: string | null;
  updated_at?: string | null;
  teaching_state_version?: number;
  strategy?: string | null;
  hypotheses?: Record<string, unknown>[];
  task_context?: Record<string, unknown>;
  budget?: Record<string, unknown>;
  turn_budget?: Record<string, unknown>;
  expert_calls?: Record<string, unknown>[];
}

export interface RuntimeTurnSummary {
  snapshot?: RuntimeTurnSnapshot | null;
  conversation_id: string;
  turn_id: string;
  status: TurnStatus;
  kind: string;
  message?: string;
  capability?: string;
  revision?: number;
  created_at?: string | null;
  updated_at?: string | null;
  last_event_seq?: number;
  wait_id?: string | null;
}

export interface RuntimeVersionPolicy {
  version: string;
  status: "authoritative" | "experimental" | "disabled";
  enabled: boolean;
  owner: string;
  review_by?: string | null;
  retirement_condition: string;
}

export interface RuntimeVisualFallback {
  title: string;
  steps?: Record<string, unknown>[];
  message?: string;
}

export interface RuntimeVisualFocus {
  base_turn_id?: string | null;
  artifact_id?: string | null;
  frame_id?: string | null;
  entity_ids?: string[];
  graph_name?: string | null;
  node_id?: string | null;
  node_name?: string | null;
}

export interface RuntimeVisualGenerationResult {
  status: "generated" | "skipped" | "failed";
  reason?: string | null;
  snapshot?: RuntimeTurnSnapshot | null;
  fallback?: RuntimeVisualFallback | null;
}

export interface RuntimeWait {
  wait_id: string;
  kind: WaitKind;
  status?: WaitStatus;
  prompt?: string;
  binding?: Record<string, unknown>;
  expires_at?: string | null;
  consumed_by_turn?: string | null;
  options?: WaitOption[];
  allow_free_text?: boolean;
  free_text_label?: string;
}

export interface RuntimeWaitResumed {
  conversation_id: string;
  turn_id: string;
  previous_turn_id: string;
  wait_id: string;
  status: TurnStatus;
  capability?: string;
  revision?: number;
  idempotent?: boolean;
}

export interface SectionAskCitation {
  source_id: string;
  title: string;
  kind: "textbook" | "personal" | "rule";
  excerpt: string;
}

export interface SectionDirectoryItem {
  code: string;
  title: string;
  name: string;
  uid: string;
}

export interface SectionDirectoryRead {
  course_id: number;
  sections: SectionDirectoryItem[];
}

export interface SectionEvidence {
  answered?: number;
  correct?: number;
  wrong_total?: number;
  wrong_recent?: number;
  recent_answered?: number;
  recent_correct?: number;
  recent_accuracy?: number | null;
  previous_answered?: number;
  previous_correct?: number;
  previous_accuracy?: number | null;
  accuracy_delta?: number | null;
  open_stuck?: number;
  active_mistakes?: number;
  review_total?: number;
  review_due?: number;
  mastery_degree?: number;
  mastery_band?: "untracked" | "weak" | "developing" | "solid" | "proficient";
  mastery_label?: string;
  evidence_strength?: "strong" | "medium" | "weak" | "insufficient";
  nodes?: NodeMastery[];
  weak_nodes?: NodeMastery[];
  strong_nodes?: NodeMastery[];
  wrong_items?: EvidenceItem[];
  stuck_items?: EvidenceItem[];
  mistake_items?: EvidenceItem[];
  first_evidence_at?: string | null;
  last_evidence_at?: string | null;
  run_ids?: string[];
  refs?: string[];
  sources?: string[];
  checkpoint_feedback?: CheckpointFeedback | null;
  operation_total?: number;
  operation_correct?: number;
  operation_wrong?: number;
  operation_independent_correct?: number;
  operation_helped_correct?: number;
  operation_first_wrong_total?: number;
  operation_last_at?: string | null;
  exam_question_total?: number;
  study_time_seconds?: number;
  study_time_capped_total?: number;
  review_grade_total?: number;
  reflection_total?: number;
  strategy_attempt_total?: number;
  process_event_total?: number;
  process_event_counts?: Record<string, number>;
  personal_evidence_total?: number;
  personal_items?: EvidenceItem[];
  source_counts?: Record<string, number>;
}

export interface SectionOption {
  section_uid: string;
  section_name: string;
}

export interface SectionRecommendation {
  action: "start" | "continue" | "review" | "verify";
  stage: "continue" | "weak" | "new" | "verify";
  reason_code: string;
  reason_text: string;
  priority?: number;
  estimated_minutes?: number;
  can_verify?: boolean;
}

export interface SectionStatus {
  section_uid: string;
  section_name: string;
  chapter_uid: string;
  chapter_name: string;
  capability_id?: string | null;
  readiness: TargetReadiness;
  status: "verified" | "in_progress" | "observed_difficulty" | "pending_verification" | "unevaluated";
  flags: EvidenceFlags;
  evidence: SectionEvidence;
  progress?: ChapterSectionProgress;
  methods?: MethodProgress[];
  conclusion?: string;
  recommendation?: SectionRecommendation | null;
}

export interface SectionTutoringErrorRef {
  index: number;
  attempt_id: string;
  question: string;
  student_answer: string;
  correct_answer: string;
}

export interface SectionTutoringHistory {
  section_uid: string;
  section_name: string;
  turns?: SectionTutoringTurn[];
  remaining?: number | null;
}

export interface SectionTutoringTurn {
  id: string;
  question: string;
  intent: "question" | "errors";
  answer: string;
  focus?: string;
  check_question?: string;
  error_analysis?: string;
  error_refs?: SectionTutoringErrorRef[];
  uncertainty?: string;
  followup?: string;
  citations?: SectionAskCitation[];
  created_at?: string | null;
}

export interface SkillRunSource {
  kind: "skill_tree";
  graph_id: number;
  target_uid: string;
  node_uid: string;
  version: string;
}

export interface Slot {
  slot_id: string;
  status: string;
  app_id: string;
  version: number;
}

export interface Snapshot {
  job_id: string;
  slots: Slot[];
  status: string;
  cursor: number;
  sequence: number;
  code: string | null;
  clarification?: string | null;
}

export interface Source {
  kind: "workspace" | "wrong" | "material" | "diagnosis";
  id: string;
  revision?: string | null;
}

export interface SpineAction {
  kind?: "continue_task" | "start_task" | "review" | "verify" | "plan" | "none";
  title?: string;
  description?: string;
  minutes?: number;
  section_uid?: string | null;
  chapter_uid?: string | null;
  capability_id?: string | null;
  method?: string | null;
  run_id?: string | null;
  why?: string;
  evidence_refs?: string[];
}

export interface SpineGoal {
  goal_id?: string | null;
  outcome?: string;
  source?: "contract" | "plan" | "course";
  success_evidence?: string[];
  constraints?: string[];
}

export interface SpineMetacognition {
  before?: string;
  during?: string;
  after?: string;
  question_quality?: string;
}

export interface SpineNext {
  kind?: "task" | "review" | "verify" | "plan" | "none";
  title?: string;
  due_at?: string | null;
  success_criteria?: string;
}

export interface SpinePlan {
  plan_id?: number | null;
  status?: "active" | "draft" | "none";
  position?: number | null;
  total?: number | null;
  step_id?: number | null;
  section_uid?: string | null;
  section_name?: string | null;
  chapter_uid?: string | null;
  capability_id?: string | null;
  method?: string | null;
  method_label?: string | null;
  message?: string;
}

export interface SpineTask {
  run_id?: string | null;
  goal?: string | null;
  status?: string | null;
  current_activity_id?: string | null;
  next_activity_mode?: string | null;
  independent_passed?: number;
  minutes?: number | null;
}

export interface StartGoalSession {
  request_id: string;
  course_id: number;
  goal: string;
}

export interface State {
  schema: string;
  revision: number;
  last_seq: number;
  snapshot: Record<string, unknown>;
}

export interface StateAnswer {
  answer: string;
  revision: number;
}

export interface StateQuestion {
  question: string;
  revision: number;
}

export interface StrategyAttemptList {
  course_id: number;
  items?: LearnerStrategyAttempt[];
  total: number;
}

export interface StrategyAttribution {
  course_id: number;
  sample_size: number;
  by_strategy?: StrategyBucket[];
  note: string;
}

export interface StrategyBucket {
  strategy: string;
  attempts: number;
  independent_correct: number;
  assisted_correct: number;
  incorrect: number;
  hint_requested: number;
  avg_hint_rung: number;
  independent_rate?: number | null;
}

export interface StrategyLongTermAttribution {
  course_id: number;
  window_days: number;
  sample_size: number;
  by_strategy?: StrategyLongTermBucket[];
  note: string;
}

export interface StrategyLongTermBucket {
  strategy: string;
  attempts: number;
  followup_attempts: number;
  followup_correct: number;
  independent_followup_correct: number;
  retention_reviews: number;
  retention_good: number;
  followup_accuracy?: number | null;
  independent_followup_rate?: number | null;
  retention_rate?: number | null;
}

export interface StrengthItem {
  strength_id: string;
  scope?: "section" | "method" | "node";
  claim: string;
  section_uid: string;
  section_name: string;
  method?: string | null;
  method_label?: string | null;
  node_name?: string | null;
  evidence_refs?: string[];
  evidence?: WeaknessEvidenceSummary;
}

export interface StuckCandidateOut {
  kg_id?: number | null;
  kg_node_uid?: string | null;
  kg_node_name?: string | null;
  description: string;
  evidence?: string | null;
  source?: "operation";
}

export interface StuckPointCreate {
  confirmed: true;
  description: string;
  evidence?: string;
  source?: "manual" | "chat" | "feedback" | "review" | "operation";
  kg_id?: number | null;
  node_name?: string | null;
}

export interface StuckPointList {
  total: number;
  items: StuckPointResponse[];
}

export interface StuckPointPatch {
  description?: string | null;
  evidence?: string | null;
  status?: "open" | "resolved" | null;
}

export interface StuckPointRedo {
  kg_node_name: string | null;
  question_ids: number[];
  total: number;
}

export interface StuckPointResponse {
  id: number;
  kg_id: number | null;
  node_name: string | null;
  kg_node_name: string | null;
  kg_node_uid: string | null;
  description: string;
  evidence: string;
  source: "manual" | "chat" | "feedback" | "review" | "operation";
  status: "open" | "resolved";
  created_at: string;
  updated_at: string;
  resolved_at: string | null;
}

export interface StuckRunSource {
  kind: "stuck_point";
  id: number;
  version: string;
}

export interface StudentCourseMasteryResponse {
  stu_id: number;
  course_id: number;
  course_degree: number;
  course_process?: number | null;
  updated_at: string;
}

export interface StudentKnowledgeMasteryResponse {
  stu_id: number;
  course_id: number;
  kg_node_name: string;
  kg_degree: number;
  answered_count: number;
  correct_count: number;
  updated_at: string;
}

export interface StudentRegisterRequest {
  stu_name: string;
  stu_email?: string | null;
  stu_pwd?: string | null;
  stu_gender?: string | null;
}

export interface StudentResponse {
  stu_id: number;
  stu_name: string;
  stu_gender?: string | null;
  stu_email?: string | null;
  stu_level?: string | null;
  created_at: string;
}

export interface StudentUpdateRequest {
  stu_name?: string | null;
  stu_email?: string | null;
  stu_pwd?: string | null;
  stu_gender?: string | null;
}

export interface StudyCategoryCounts {
  total?: number;
  verified?: number;
  verified_methods?: number;
  in_progress?: number;
  observed_difficulty?: number;
  pending_verification?: number;
  unevaluated?: number;
}

export interface StudyPlanDiff {
  against_plan_id?: number | null;
  against_version?: number | null;
  added?: string[];
  removed?: string[];
  kept?: number;
  summary?: string;
}

export interface StudyPlanDraftRequest {
  course_id: number;
  goal?: string;
  deadline?: string | null;
  weekly_minutes?: number;
  request_id?: string | null;
}

export interface StudyPlanHistoryItem {
  plan_id: number;
  status: "draft" | "active" | "superseded" | "archived" | "ended";
  plan_version?: number | null;
  goal_text?: string;
  deadline?: string | null;
  weekly_minutes?: number;
  created_at?: string | null;
  confirmed_at?: string | null;
  ended_at?: string | null;
  step_count?: number;
  completed_count?: number;
  diff?: StudyPlanDiff;
}

export interface StudyPlanHistoryResponse {
  status: "resolved" | "none";
  message?: string;
  items?: StudyPlanHistoryItem[];
}

export interface StudyPlanListResponse {
  status: "resolved" | "none";
  message?: string;
  current?: StudyPlanRead | null;
  draft?: StudyPlanRead | null;
}

export interface StudyPlanProgress {
  total?: number;
  completed?: number;
  in_progress?: number;
  pending?: number;
}

export interface StudyPlanRead {
  plan_id: number;
  status: "draft" | "active" | "superseded" | "archived" | "ended";
  plan_version?: number | null;
  course_id: number;
  course_name: string;
  goal_text?: string;
  deadline?: string | null;
  weekly_minutes?: number;
  summary?: string;
  rationale?: string;
  evidence_version?: string;
  evidence_captured_at?: string | null;
  confirmed_at?: string | null;
  ended_at?: string | null;
  evidence_changed?: boolean;
  steps?: StudyPlanStep[];
  progress?: StudyPlanProgress;
  schedule?: StudySchedule;
  this_week?: StudyPlanStep[];
  later?: StudyPlanStep[];
  next_step?: StudyPlanStep | null;
  message?: string;
  plan_version_label?: string;
}

export interface StudyPlanRevisionChange {
  diagnostic_skill?: string | null;
  kind: "remove_verified" | "keep_weak" | "keep" | "add_weak" | "stale";
  section_uid: string;
  section_name: string;
  method?: string | null;
  reason: string;
  evidence_refs?: string[];
}

export interface StudyPlanRevisionProposal {
  status: "resolved" | "none";
  message?: string;
  course_id: number;
  plan_id?: number | null;
  plan_version?: number | null;
  evidence_version?: string;
  requires_confirmation?: boolean;
  changes?: StudyPlanRevisionChange[];
  summary?: string;
  note?: string;
}

export interface StudyPlanStep {
  id: number;
  position: number;
  chapter_uid: string;
  chapter_name: string;
  section_uid: string;
  section_name: string;
  capability_id?: string | null;
  method?: string | null;
  method_label?: string | null;
  reading_only?: boolean;
  action: "start" | "continue" | "review" | "verify";
  stage: "continue" | "weak" | "new" | "verify";
  reason_code: string;
  reason_text: string;
  estimated_minutes: number;
  status: "verified" | "in_progress" | "observed_difficulty" | "pending_verification" | "unevaluated";
  flags: EvidenceFlags;
  progress?: ChapterSectionProgress;
  run_id?: string | null;
  completed?: boolean;
  available?: boolean;
  evidence_snapshot?: StudyPlanStepEvidence | null;
}

export interface StudyPlanStepEvidence {
  captured_at: string;
  status: "verified" | "in_progress" | "observed_difficulty" | "pending_verification" | "unevaluated";
  flags: EvidenceFlags;
  evidence: SectionEvidence;
}

export interface StudySchedule {
  remaining_steps?: number;
  remaining_minutes?: number;
  weeks_needed?: number;
  estimated_finish_date?: string | null;
  deadline?: string | null;
  on_time?: boolean | null;
  margin_days?: number | null;
  weeks?: StudyScheduleWeek[];
  note?: string;
}

export interface StudyScheduleWeek {
  week: number;
  start_date: string;
  minutes?: number;
  step_positions?: number[];
  focus?: string[];
}

export interface StudyStatusExplainRequest {
  course_id: number;
  window_days?: number;
}

export interface StudyStatusExplanation {
  explanation: string;
  model?: string;
  read_only?: boolean;
}

export interface SubmitAttempt {
  request_id: string;
  expected_version: number;
  answer: string;
}

export interface SubmitSkillChecks {
  request_id: string;
  expected_version: number;
  answers: Record<string, "A" | "B" | "C" | "D">;
}

export interface TargetCandidate {
  capability_id?: string | null;
  capability_version?: string | null;
  node_uid: string;
  node_name: string;
  node_type?: string | null;
  section_uid?: string | null;
  section_name?: string | null;
  action?: string;
  method?: string;
  readiness: TargetReadiness;
  learner?: TargetLearner | null;
}

export interface TargetLearner {
  mastery_degree?: number;
  answered?: number;
  correct?: number;
  wrong_count?: number;
  open_stuck?: number;
  active_mistakes?: number;
  review_total?: number;
  review_due?: number;
  plan_pending?: number;
  runs_completed?: number;
  runs_active?: number;
  progress_status?: "not_started" | "in_progress" | "completed";
  verification_status?: "not_available" | "not_started" | "learned" | "verified";
  reason?: string;
  priority?: number;
}

export interface TargetReadiness {
  can_study: boolean;
  can_practice: boolean;
  can_verify: boolean;
  textbook_chunks: number;
  textbook_total?: number;
  bank_questions: number;
  bank_total?: number;
  practice_questions: number;
  practice_total?: number;
  verification_rule?: string | null;
  planned_verification_rule?: string | null;
  gaps?: string[];
}

export interface TargetResolution {
  status: "resolved" | "needs_clarification" | "unsupported_capability" | "needs_resources" | "rejected";
  message: string;
  candidates?: TargetCandidate[];
  section_options?: SectionOption[];
  reasons?: string[];
  near_miss?: string[];
}

export interface TeachingNote {
  note_id: string;
  section_uid: string;
  section_name: string;
  method?: string | null;
  note: string;
  source?: "checkpoint_feedback" | "mistake_pattern" | "stuck_point" | "review_due";
  evidence_ref?: string;
}

export interface TimeLogBatchRequest {
  logs: TimeLogItem[];
}

export interface TimeLogItem {
  scene: string;
  duration_seconds: number;
  started_at: string;
  ended_at: string;
  meta?: Record<string, unknown> | null;
  question_id?: number | null;
  effective_seconds?: number | null;
  effective_capped?: boolean;
}

export interface TokenResponse {
  access_token: string;
  token_type?: string;
  user_type: string;
  user_id: number;
  user_name: string;
  user_email?: string | null;
}

export type TurnStatus = "accepted" | "running" | "waiting" | "finished" | "failed" | "cancelled";

export interface TutorSectionRequest {
  request_id: string;
  course_id: number;
  section_uid: string;
  question: string;
  intent?: "question" | "errors";
  reply_to_id?: string | null;
}

export interface UnderstandGoal {
  request_id: string;
  course_id: number;
  goal: string;
}

export interface UnknownArea {
  section_uid: string;
  section_name: string;
  method?: string | null;
  method_label?: string | null;
  reason?: string;
}

export interface UpdateRuntimeConversation {
  title?: string | null;
  archived?: boolean | null;
}

export interface ValidationError {
  loc: (string | number)[];
  msg: string;
  type: string;
}

export interface VerifyIssueOut {
  level: string;
  severity: string;
  message: string;
}

export interface VideoNoteList {
  notes?: VideoNoteSummary[];
}

export interface VideoNoteSummary {
  id: number;
  task_id: string;
  status: string;
  error?: string | null;
  bvid?: string | null;
  p?: number | null;
  title?: string | null;
  uploader?: string | null;
  duration?: number | null;
  url?: string | null;
  subtitle_track?: string | null;
  llm_calls?: number | null;
  markdown?: string | null;
  created_at?: string | null;
}

export interface VisualDetail {
  app_id: string;
  version: number;
  head_version: number;
  parent: number | null;
  source: Source;
  title: string;
  instruction: string;
  favorite: boolean;
  verification: Record<string, unknown>;
  created: number;
  artifact: Record<string, unknown>;
  state: State | null;
  topic?: string | null;
}

export interface VisualPage {
  items: VisualSummary[];
  cursor: number | null;
}

export interface VisualSummary {
  app_id: string;
  version: number;
  head_version: number;
  parent: number | null;
  source: Source;
  title: string;
  instruction: string;
  favorite: boolean;
  verification: Record<string, unknown>;
  created: number;
}

export interface VisualValidationRequest {
  spec: Record<string, unknown>;
}

export type WaitKind = "learner_answer" | "clarification" | "approval";

export interface WaitOption {
  id: string;
  label: string;
  description?: string;
  recommended?: boolean;
}

export type WaitStatus = "open" | "consumed" | "expired";

export interface WarmupCheck {
  request_id: string;
  expected_version: number;
  answer: string;
}

export interface WeaknessContestCreate {
  course_id: number;
  weakness_id: string;
  reason?: string;
}

export interface WeaknessContestList {
  course_id: number;
  items?: WeaknessContestOut[];
  total?: number;
}

export interface WeaknessContestOut {
  id: number;
  course_id: number;
  weakness_id: string;
  section_uid?: string | null;
  claim?: string;
  reason?: string;
  status?: "open" | "verified" | "upheld" | "rejected";
  resolution?: string;
  next_probe?: string;
  created_at: string;
  updated_at?: string | null;
}

export interface WeaknessEvidenceSummary {
  answered?: number;
  wrong_total?: number;
  recent_answered?: number;
  recent_accuracy?: number | null;
  open_stuck?: number;
  active_mistakes?: number;
  review_due?: number;
  mastery_degree?: number;
  mastery_band?: "untracked" | "weak" | "developing" | "solid" | "proficient";
  evidence_strength?: "strong" | "medium" | "weak" | "insufficient";
}

export interface WeaknessItem {
  weakness_id: string;
  scope?: "section" | "method" | "node";
  status: "active" | "pending" | "resolved" | "insufficient";
  severity?: "low" | "medium" | "high";
  confidence?: "low" | "medium" | "high";
  claim: string;
  basis?: string;
  section_uid: string;
  section_name: string;
  method?: string | null;
  method_label?: string | null;
  node_name?: string | null;
  evidence_refs?: string[];
  evidence?: WeaknessEvidenceSummary;
  first_seen?: string | null;
  last_seen?: string | null;
  next_probe?: string;
  resolved_by?: string | null;
}

export interface WeaknessProfile {
  schema_version?: "weakness-profile/1.0.0";
  status?: "resolved" | "rejected";
  message?: string;
  course_id: number;
  captured_at: string;
  evidence_version: string;
  window_days?: number;
  personalization_enabled?: boolean;
  summary?: WeaknessSummary;
  weaknesses?: WeaknessItem[];
  strengths?: StrengthItem[];
  unknowns?: UnknownArea[];
  teaching_notes?: TeachingNote[];
  note?: string;
}

export interface WeaknessSummary {
  active?: number;
  pending?: number;
  resolved?: number;
  strengths?: number;
  unknowns?: number;
  high_severity?: number;
}

export interface WeekStats {
  answered: number;
  correct: number;
  mastered_nodes: number;
  stuck_resolved: number;
  review_done: number;
  minutes: number;
}

export interface WeeklyReportResponse {
  week_start: string;
  this_week: WeekStats;
  last_week: WeekStats;
}

export interface WriteReceiptOut {
  request_id: string;
  kind: "practice" | "operation" | "review_grade" | "visual_review" | "assistant" | "assistant_probe";
  status: "synced" | "pending" | "blocked";
  effects: Record<string, "success" | "pending" | "blocked" | "not_applicable">;
  reason?: string | null;
}
