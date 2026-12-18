import type {
  RuntimeCommand,
  RuntimeTraceEntry,
  RuntimeTurnSnapshot,
  RuntimeUsage,
  RuntimeWaitOption,
} from '@/api/teachingRuntime'
import type { ShortestGraph, ShortestStep } from '@/api/learningDrawing'
import type { RuntimeActivity } from './runtimeActivity'

export type RuntimeChatKind = 'auto' | 'note'

/** 历史回合可能已把内部隔离标记写入正文；渲染前统一剥离，避免元数据露给学生。 */
export function stripInternalLabels(text: string): string {
  return text
    .replace(/\[UNTRUSTED_DATA\][^\n]*\n?/g, '')
    .replace(/\[\/UNTRUSTED_DATA\]/g, '')
}

export type RuntimeFormalAction = 'submit' | 'help' | 'replace' | 'retry_practice' | 'pause' | 'resume' | 'end'

export interface RuntimeAnswerOption {
  key: string
  text: string
}

export interface RuntimeTaskContext {
  runId: string
  goal: string
  status: string
  activityId: string | null
  activityTitle: string | null
  activityMode: string | null
  attemptId: string | null
  lastAttemptId?: string | null
  sectionUid: string | null
  runVersion: number
  attemptVersion: number | null
  questionDescription?: string | null
  answerFormat?: 'fields' | 'tree_order' | null
  answerFields?: string[]
  answerOptions?: RuntimeAnswerOption[]
  fieldInput?: 'integer' | null
  method?: string | null
  methods?: string[]
}

export interface RuntimePrerequisiteCard {
  kind: 'gap' | 'probe_result'
  status?: string
  currentName?: string
  prerequisiteName?: string
  masteryDegree?: number
  masteryStatus?: string
  answered?: number
  relation?: string
  evidence?: string
  why?: string
  where?: string
  whatIf?: string
  recommended?: string
  probeAvailable?: boolean
  probeIssued?: boolean
  correct?: boolean
  branch?: string
  recordedGrade?: boolean
}

export interface RuntimeToolResult {
  id: string
  type: string
  label: string
  sectionName?: string
  title?: string
  algorithm?: string
  initial?: { values:number[]; pivot:number }
  stepCount?: number
  sourceCount?: number
  links?: Array<{ url: string; title: string; publisher: string; guide: string; reviewStatus?: string; license?: string; licenseUrl?: string; alternateUrl?: string }>
  quotes?: Array<{ quote: string; found: boolean; lineStart: number | null; lineEnd: number | null }>
  review?: Array<{ id: string; label: string; quote: string | null; suggestion: string; expectation?: string }>
  exerciseCount?: number
  runCount?: number
  status?: string
  graph?: ShortestGraph
  trace?: ShortestStep[]
  raw?: Record<string, unknown>
  process?: AlgorithmProcess
  prerequisite?: RuntimePrerequisiteCard
}

export interface AlgorithmProcess {
  title: string
  example: string
  steps: { title: string; detail: string; state: { label: string; items: string[]; highlight: number[] }[] }[]
}

export type RuntimeAnswerBasisMode =
  | 'graph_verified'
  | 'unregistered_relation_general_knowledge'
  | 'no_basis'

export interface RuntimeAnswerBasis {
  mode: RuntimeAnswerBasisMode
  note?: string
}

const ANSWER_BASIS_LABELS: Record<RuntimeAnswerBasisMode, string> = {
  graph_verified: '图谱有据',
  unregistered_relation_general_knowledge: '图谱未登记 · 通用知识说明',
  no_basis: '暂无依据',
}

export function answerBasisLabel(mode?: string | null): string {
  if (!mode || !(mode in ANSWER_BASIS_LABELS)) return ''
  return ANSWER_BASIS_LABELS[mode as RuntimeAnswerBasisMode]
}

export function parseAnswerBasis(value: unknown): RuntimeAnswerBasis | undefined {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return undefined
  const record = value as Record<string, unknown>
  const mode = typeof record.mode === 'string' ? record.mode : ''
  if (!(mode in ANSWER_BASIS_LABELS)) return undefined
  return {
    mode: mode as RuntimeAnswerBasisMode,
    ...(typeof record.note === 'string' && record.note ? { note: record.note } : {}),
  }
}

/** 个人资料 + 教材双来源回复的固定来源标签（仅回复确实引用“你的资料/笔记”时显示）。 */
export function replySourceLabels(text: string): string[] {
  if (!/你的(?:资料|笔记)/.test(text)) return []
  const labels = ['你的资料（本人确认）']
  if (text.includes('教材')) labels.unshift('教材原文')
  return labels
}

export interface RuntimeChatMessage {
  id: string
  role: 'user' | 'assistant'
  text: string
  at: string
  meta?: string
  renderHints?: unknown
  tools?: RuntimeToolResult[]
  activity?: RuntimeActivity[]
  tokens?: number
  offerBfsVerification?: boolean
  scenarioTurn?: string
  visualMode?: string
  answerBasis?: RuntimeAnswerBasis
  suspendedWait?: RuntimeTurnSnapshot
}

export interface RuntimeChatReply {
  text: string
  waiting: boolean
  waitId: string | null
  waitPrompt: string
  waitOptions: RuntimeWaitOption[]
  allowFreeText: boolean
  freeTextLabel: string
  error: string
  turnId: string
  tools: RuntimeToolResult[]
  capability: string
  usage: RuntimeUsage | null
  trace: RuntimeTraceEntry[]
  answerBasis?: RuntimeAnswerBasis
}

/**
 * P5 正式命令参数：attempt 动作沿用旧服务的 expected_version 口径（任务版本），
 * run 动作只带 run_id。调用前必须确认学生已点二次确认。
 */
export function formalCommandForAction(
  action: RuntimeFormalAction,
  context: RuntimeTaskContext,
  answer: string | null = null,
): RuntimeCommand | null {
  if (action === 'submit') {
    if (!context.attemptId) return null
    const value = (answer ?? '').trim()
    if (!value) return null
    return {
      kind: 'formal',
      arguments: {
        action,
        attempt_id: context.attemptId,
        expected_version: context.runVersion,
        answer: value,
      },
    }
  }
  if (['help', 'replace', 'retry_practice'].includes(action)) {
    // 错后补练跟在已提交的练习结果后面，此时当前活动可能已切到下一道验证题。
    const attemptId = action === 'retry_practice'
      ? (context.lastAttemptId || context.attemptId)
      : context.attemptId
    if (!attemptId) return null
    return {
      kind: 'formal',
      arguments: {
        action,
        attempt_id: attemptId,
        expected_version: context.runVersion,
      },
    }
  }
  return {
    kind: 'formal',
    arguments: {
      action,
      run_id: context.runId,
      expected_version: context.runVersion,
    },
  }
}

/**
 * 按旧作答组件的口径拼提交答案：填空/循环队列/树按逗号分隔，选择题用选项键，
 * 其余自由输入原样提交。只负责格式，判分仍由原服务完成。
 */
export function runtimeSubmitAnswer(
  context: RuntimeTaskContext,
  input: { choice?: string; fields?: Record<string, string>; treeOrder?: string; text?: string },
): string {
  const labels = context.answerFields ?? []
  if (context.answerFormat === 'fields' && labels.length) {
    return labels.map(label => (input.fields?.[label] ?? '').trim()).join(',')
  }
  if (context.answerFormat === 'tree_order') return (input.treeOrder ?? '').trim()
  if ((context.answerOptions ?? []).length) return (input.choice ?? '').trim()
  return (input.text ?? '').trim()
}

export function runtimeChatCommand(kind: RuntimeChatKind, text: string) {
  return kind === 'note'
    ? { kind: 'note' as const, arguments: { text } }
    : { kind: 'auto' as const, arguments: {} }
}

function artifactText(snapshot: RuntimeTurnSnapshot): string {
  for (const artifact of snapshot.artifacts) {
    const data = artifact.data || {}
    for (const key of ['text', 'reply', 'message']) {
      const value = data[key]
      if (typeof value === 'string' && value.trim()) return value.trim()
    }
  }
  return ''
}

const toolLabels: Record<string, string> = {
  read_learning_evidence: '本人小节证据',
  read_visible_source: '可见教材',
  read_fact_card: '教材事实卡',
  find_reference: '公开资料',
  find_exercise: '练习题型',
  demonstrate_method: '方法演示',
  demonstrate_process: '算法过程',
  analyze_quantitative: '数据复算',
  verify_material_quotes: '引文核对',
  review_open_answer: '开放题反馈',
  simulate_example: '确定性演算',
  compare_trace: '步骤核对',
  example_comparison: '算例版本对照',
  licensed_example: '教材题型改编',
  list_resumable_runs: '可续接任务',
  generated_visual: '互动图示',
}

function textValue(value: unknown): string | undefined {
  return typeof value === 'string' && value.trim() ? value.trim() : undefined
}

function numberValue(value: unknown): number | undefined {
  return typeof value === 'number' && Number.isFinite(value) ? value : undefined
}

function recordValue(value: unknown): Record<string, unknown> | undefined {
  return value && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown> : undefined
}

function masteryFields(mastery: unknown) {
  const record = recordValue(mastery)
  return {
    masteryDegree: numberValue(record?.degree),
    masteryStatus: textValue(record?.status),
    answered: numberValue(record?.answered),
  }
}

function availableText(value: unknown): string | undefined {
  const record = recordValue(value)
  return record?.available === true ? textValue(record.text) : undefined
}

function prerequisiteCard(artifact: RuntimeTurnSnapshot['artifacts'][number]): RuntimePrerequisiteCard | undefined {
  const data = recordValue(artifact.data) || {}
  if (artifact.type === 'practice_feedback' && data.prerequisite_probe === true) {
    return {
      kind: 'probe_result',
      currentName: textValue(data.current_node),
      prerequisiteName: textValue(data.prerequisite),
      ...masteryFields(data.mastery),
      evidence: textValue(recordValue(data.evidence)?.text),
      why: availableText(data.why),
      where: availableText(data.where),
      whatIf: availableText(data.what_if_missing),
      correct: typeof data.correct === 'boolean' ? data.correct : undefined,
      branch: textValue(data.branch),
      recommended: textValue(data.recommended),
      recordedGrade: typeof data.recorded_grade === 'boolean' ? data.recorded_grade : undefined,
    }
  }
  const gap = recordValue(data.prerequisite_gap)
  if (artifact.type === 'diagnosis_report' && gap) {
    const gaps = Array.isArray(gap.gaps)
      ? gap.gaps.map(recordValue).filter((item): item is Record<string, unknown> => !!item)
      : []
    const current = recordValue(gap.current)
    const decision = recordValue(gap.decision)
    const decisionUid = textValue(decision?.node_uid)
    const top = (decisionUid ? gaps.find(row => textValue(row.node_uid) === decisionUid) : undefined)
      || gaps[0]
    if (!top) {
      return {
        kind: 'gap',
        status: textValue(gap.status),
        currentName: textValue(current?.node_name),
        recommended: textValue(decision?.recommended),
        probeIssued: data.probe_issued === true,
      }
    }
    const probe = recordValue(top.probe)
    return {
      kind: 'gap',
      status: textValue(gap.status),
      currentName: textValue(current?.node_name),
      prerequisiteName: textValue(top.node_name),
      ...masteryFields(top.mastery),
      relation: textValue(top.relation),
      evidence: textValue(recordValue(top.evidence)?.text),
      why: availableText(top.why),
      where: availableText(top.where),
      whatIf: availableText(top.what_if_missing),
      recommended: textValue(decision?.recommended),
      probeAvailable: probe?.available === true,
      probeIssued: data.probe_issued === true,
    }
  }
  return undefined
}

function artifactTools(snapshot: RuntimeTurnSnapshot): RuntimeToolResult[] {
  const seen = new Set<string>()
  const seenUrls = new Set<string>()
  const tools: RuntimeToolResult[] = []
  for (const artifact of snapshot.artifacts || []) {
    const prerequisite = prerequisiteCard(artifact)
    if (!prerequisite && !Object.prototype.hasOwnProperty.call(toolLabels, artifact.type)) continue
    if (seen.has(artifact.artifact_id)) continue
    seen.add(artifact.artifact_id)
    const tool = artifactTool(artifact, seenUrls)
    if (prerequisite) {
      tool.label = '先修检查'
      tool.prerequisite = prerequisite
    }
    tools.push(tool)
  }
  return tools
}

function artifactTool(artifact: RuntimeTurnSnapshot['artifacts'][number], seenUrls: Set<string>): RuntimeToolResult {
  const data = artifact.data || {}
  const initial = data.initial as { values?:unknown; pivot?:unknown } | undefined
  const steps = Array.isArray(data.steps) ? data.steps.length : undefined
  const graph = data.graph && typeof data.graph === 'object' ? data.graph as ShortestGraph : undefined
  const trace = data.algorithm === 'shortest_path' && Array.isArray(data.steps)
    ? data.steps as ShortestStep[] : undefined
  const quotes = artifact.type === 'verify_material_quotes' && Array.isArray(data.findings)
    ? data.findings
      .filter(item => item && typeof item.quote === 'string' && typeof item.found === 'boolean')
      .map(item => ({
        quote: item.quote as string, found: item.found as boolean,
        lineStart: typeof item.line_start === 'number' ? item.line_start : null,
        lineEnd: typeof item.line_end === 'number' ? item.line_end : null,
      }))
    : undefined
  const review = artifact.type === 'review_open_answer' && Array.isArray(data.criteria)
    ? data.criteria.filter(item => item && typeof item.id === 'string' && typeof item.label === 'string'
      && typeof item.suggestion === 'string')
      .map(item => ({ id: item.id as string, label: item.label as string,
        suggestion: item.suggestion as string, quote: typeof item.quote === 'string' ? item.quote : null,
        ...(typeof item.expectation === 'string' ? { expectation: item.expectation } : {}) }))
    : undefined
  const links: NonNullable<RuntimeToolResult['links']> = []
  const keys = ['find_reference', 'licensed_example'].includes(artifact.type) ? ['sources']
    : artifact.type === 'find_exercise' ? ['exercises', 'collections'] : []
  for (const key of keys) {
    const rows = data[key]
    if (!Array.isArray(rows)) continue
    for (const row of rows) {
      if (!row || typeof row.url !== 'string' || !/^https:\/\//i.test(row.url)
        || typeof row.title !== 'string' || seenUrls.has(row.url)) continue
      seenUrls.add(row.url)
      links.push({
        url: row.url, title: row.title,
        publisher: typeof row.publisher === 'string' ? row.publisher : '',
        guide: typeof row.guide === 'string' ? row.guide : '',
        ...(row.review_status ? { reviewStatus: String(row.review_status) } : {}),
        ...(row.license_label ? { license: String(row.license_label) } : {}),
        ...(typeof row.license_url === 'string' && /^https:\/\//i.test(row.license_url)
          ? { licenseUrl: row.license_url } : {}),
        ...(typeof row.alternate_url === 'string' && /^https:\/\//i.test(row.alternate_url)
          ? { alternateUrl: row.alternate_url } : {}),
      })
    }
  }
  return {
    id: artifact.artifact_id,
    type: artifact.type,
    label: toolLabels[artifact.type],
    sectionName: typeof data.section_name === 'string' ? data.section_name : undefined,
    title: typeof data.title === 'string' ? data.title
      : typeof data.source_name === 'string' ? data.source_name : undefined,
    algorithm: typeof data.algorithm === 'string' ? data.algorithm
      : typeof (data.after as Record<string, unknown> | undefined)?.algorithm === 'string'
        ? String((data.after as Record<string, unknown>).algorithm)
        : typeof (data.parameters as Record<string, unknown> | undefined)?.algorithm === 'string'
          ? String((data.parameters as Record<string, unknown>).algorithm)
          : undefined,
    initial: data.algorithm === 'quick_partition' && Array.isArray(initial?.values)
      && initial.values.every(Number.isInteger) && typeof initial.pivot === 'number'
      ? {values:initial.values,pivot:initial.pivot} : undefined,
    stepCount: steps,
    sourceCount: Array.isArray(data.sources) ? data.sources.length : undefined,
    ...(links.length ? { links } : {}),
    ...(quotes?.length ? { quotes } : {}),
    ...(review?.length ? { review } : {}),
    exerciseCount: Array.isArray(data.exercises) ? data.exercises.length : undefined,
    runCount: Array.isArray(data.runs) ? data.runs.length : undefined,
    status: typeof data.status === 'string' ? data.status : undefined,
    graph: graph && Array.isArray(graph.nodes) && Array.isArray(graph.edges) ? graph : undefined,
    trace,
    process: artifact.type === 'demonstrate_process' && Array.isArray(data.steps)
      ? { title: String(data.title), example: String(data.example), steps: data.steps as AlgorithmProcess['steps'] } : undefined,
    raw: ['simulate_example', 'demonstrate_method', 'example_comparison', 'licensed_example', 'generated_visual'].includes(artifact.type) ? data : undefined,
  }
}

/**
 * 运行时回合 -> 学生可读回复。等待和错误分开返回，调用方不能把
 * “等待补充”当成答案，也不能把失败吞成空回复。
 */
export function extractRuntimeReply(snapshot: RuntimeTurnSnapshot): RuntimeChatReply {
  const result = snapshot.result || {}
  const resultText = typeof result.response_text === 'string'
    ? result.response_text.trim()
    : typeof result.text === 'string' ? result.text.trim() : ''
  const effect = result.formal_effect as Record<string, unknown> | undefined
  const error = snapshot.error
  const waiting = snapshot.status === 'waiting' && !!snapshot.wait
  const answerBasis = parseAnswerBasis(result.answer_basis)
  const meta = {
    capability: snapshot.capability || String(result.capability || 'tutor'),
    usage: (result.usage as RuntimeUsage | undefined) || null,
    trace: Array.isArray(result.trace) ? result.trace as RuntimeTraceEntry[] : [],
    ...(answerBasis ? { answerBasis } : {}),
  }
  if (effect) {
    const status = String(effect.status || 'unknown')
    const action = String(effect.action || 'formal')
    const message = effect.error_message
      || (status === 'unknown' ? '效果未知，请刷新原任务核对' : effect.error_code)
    return {
      text: `正式命令 ${action}：${status}`,
      waiting: false,
      waitId: null,
      waitPrompt: '',
      waitOptions: [],
      allowFreeText: true,
      freeTextLabel: '以上都不合适，自己说',
      error: status === 'failed' || status === 'unknown'
        ? String(message || (status === 'unknown' ? '效果未知，请刷新原任务核对' : '正式命令失败'))
        : '',
      turnId: snapshot.turn_id,
      tools: [],
      ...meta,
      capability: 'task',
    }
  }
  return {
    text: resultText || artifactText(snapshot),
    waiting,
    waitId: snapshot.wait?.wait_id ?? null,
    waitPrompt: snapshot.wait?.prompt ?? '',
    waitOptions: snapshot.wait?.options ?? [],
    allowFreeText: snapshot.wait?.allow_free_text ?? true,
    freeTextLabel: snapshot.wait?.free_text_label ?? '以上都不合适，自己说',
    error: error ? String(error.message || error.code || '运行时执行失败') : '',
    turnId: snapshot.turn_id,
    tools: artifactTools(snapshot),
    ...meta,
  }
}

/** 恢复回合若只回显学生答案，不应把答案再显示成一条 AI 回复。 */
export function isEchoedAnswer(replyText: string, answer: string): boolean {
  const text = (replyText || '').trim()
  return !!text && text === (answer || '').trim()
}

export function runtimeStatusLabel(status: RuntimeTurnSnapshot['status']): string {
  return {
    accepted: '已接收',
    running: '执行中',
    waiting: '等待补充',
    finished: '已完成',
    failed: '失败',
    cancelled: '已取消',
  }[status] || status
}

export function capabilityLabel(capability: string): string {
  return {
    tutor: '讲解',
    practice: '出题带练',
    demo: '演示',
    diagnose: '诊断',
    plan: '规划',
    review: '复习',
    task: '任务',
    auto: '自动',
  }[capability] || capability
}
