/** 错题、诊断、资料三入口的本地可用性判断，与后端来源校验保持同口径。 */

export const SKIPPED_ANSWER_SENTINEL = '__skipped__'
export const PASS_SCORE = 6

export type RecordVerdict = 'right' | 'wrong' | 'skipped' | null

export interface WrongRecordLike {
  do_stu_answer?: string | null
  do_isTrue?: boolean | null
  do_score?: number | null
}

export function recordVerdict(record: WrongRecordLike): RecordVerdict {
  const answer = record.do_stu_answer ?? ''
  if (answer === SKIPPED_ANSWER_SENTINEL && record.do_isTrue == null && record.do_score == null) return 'skipped'
  if (typeof record.do_isTrue === 'boolean') return record.do_isTrue ? 'right' : 'wrong'
  if (typeof record.do_score === 'number' && Number.isFinite(record.do_score)) {
    return record.do_score >= PASS_SCORE ? 'right' : 'wrong'
  }
  return null
}

/** 返回阻断原因；为空表示可以把真实记录交给模型。 */
export function wrongRecordIssue(record: WrongRecordLike): string | null {
  const hasAnswer = typeof record.do_stu_answer === 'string'
  const hasVerdict = typeof record.do_isTrue === 'boolean' || typeof record.do_score === 'number'
  // 旧版列表夹具可能只带 do_id；缺少判分字段时保留入口，后端仍会复核。
  if (!hasAnswer && !hasVerdict) return null
  if (recordVerdict(record) !== 'wrong') return '这条记录不是可用的错题'
  const answer = (record.do_stu_answer ?? '').trim()
  if (!answer || answer === SKIPPED_ANSWER_SENTINEL) return '这条记录没有实际作答，无法生成对照纠错实验'
  return null
}

export function answerLabel(record: WrongRecordLike): string {
  const answer = (record.do_stu_answer ?? '').trim()
  if (!answer || answer === SKIPPED_ANSWER_SENTINEL) return '未作答'
  return answer.length > 48 ? `${answer.slice(0, 48)}…` : answer
}

/** 数字 0 是有效证据；空数组、嵌套空对象和纯空白不是。 */
export function hasEvidence(value: unknown): boolean {
  if (value == null) return false
  if (typeof value === 'string') return value.trim().length > 0
  if (typeof value === 'boolean') return true
  if (typeof value === 'number') return Number.isFinite(value)
  if (typeof value === 'bigint') return true
  if (Array.isArray(value)) return value.some(hasEvidence)
  if (typeof value === 'object') return Object.values(value as Record<string, unknown>).some(hasEvidence)
  return Boolean(value)
}

export const DIAGNOSIS_EVIDENCE_KEYS = ['summary', 'observations', 'hypotheses', 'teaching'] as const

export function diagnosisEvidence(result: unknown): boolean {
  if (!result || typeof result !== 'object' || Array.isArray(result)) return false
  const row = result as Record<string, unknown>
  return DIAGNOSIS_EVIDENCE_KEYS.some(key => hasEvidence(row[key]))
}

/** 最新一条已完成且有证据的诊断；较新的空结果不能顶替它。 */
export function latestEvidenceDiagnosis<T extends { status?: string | null; result?: unknown }>(
  rows: readonly T[],
): T | undefined {
  for (let index = rows.length - 1; index >= 0; index -= 1) {
    const row = rows[index]
    if (row.status === 'completed' && diagnosisEvidence(row.result)) return row
  }
  return undefined
}

/**
 * 诊断投影的稳定签名。同一条诊断被重新分析后内容变化，宿主实验必须重挂，
 * 不能沿用旧诊断的选区、版本或画面对话。
 */
export function diagnosisSignature(
  diagnosis: { id: string; status?: string | null; result?: unknown },
): string {
  const result = diagnosis.result
  const projected = result && typeof result === 'object' && !Array.isArray(result)
    ? DIAGNOSIS_EVIDENCE_KEYS.map(key => (result as Record<string, unknown>)[key] ?? null)
    : result ?? null
  return `${diagnosis.id}:${diagnosis.status ?? ''}:${JSON.stringify(projected)}`
}

export function materialPreviewIssue(
  item: { has_content?: boolean },
  content?: string | null,
): string | null {
  if (!item.has_content) return '该资料为二进制文件（PDF/图片），暂不支持在线预览原版'
  if (content === undefined) return null
  if (!(content ?? '').trim()) return '该资料原文为空或尚未解析完成，暂不能生成实验'
  return null
}

export function selectionBelongsTo(text: string | null | undefined, selection: string): boolean {
  const value = (selection ?? '').trim()
  return !!value && typeof text === 'string' && text.includes(value)
}

export function selectionHint(text: string | null | undefined, selection: string): string {
  const value = (selection ?? '').trim()
  if (!value) return '请在本资料原文中选择要引用的文字。'
  return selectionBelongsTo(text, value)
    ? `已选中 ${value.length} 字。`
    : '选区与当前原文不一致，请重新选择。'
}
