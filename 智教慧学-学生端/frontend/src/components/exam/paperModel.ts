/** 试卷面板的纯展示规则：状态/题型文案、单卷统计、挂接置信度与原卷题面清洗。 */
import type { ExamQuestionItem, VerifyIssue } from '@/api/exam'
import { collectChapterKpIds, type HierarchyResult } from '@/utils/kgHierarchy'

export const STATUS_LABEL: Record<string, string> = {
  pending: '排队中',
  processing: '解析中',
  pending_confirm: '待确认',
  completed: '已落定',
  failed: '失败',
}

export const TYPE_LABEL: Record<string, string> = {
  single_choice: '单选',
  multiple_choice: '多选',
  true_false: '判断',
  fill_blank: '填空',
  Q_A: '简答',
  unknown: '未知',
}

const MATCH_TYPE_LABEL: Record<string, string> = {
  exact: '精确',
  substring: '子串',
  semantic: '语义',
  context: '语境',
  manual: '人工',
}

/** 原卷页码与扫描说明是系统定位信息，学生只编辑题干。 */
export const SOURCE_META_LINE = /^(?:【原卷页：[\d,， ]+】|【扫描原卷自动转录：数字、公式和图关系请对照原卷核验；转录不等于标准答案。】)$/

export interface PaperStatRow {
  name: string
  questions: number
  score: number
  pct: number
}

export interface PaperStatSection {
  name: string
  rows: PaperStatRow[]
  totalScore: number
}

/** 单卷统计：无章节树时平铺；有树时按章分组并保留未挂接兜底组。 */
export function buildPaperStats(
  questions: ExamQuestionItem[],
  hierarchy: HierarchyResult | null,
): PaperStatSection[] {
  const byNode = new Map<string, { questions: number; score: number }>()
  for (const question of questions) {
    if (!question.kg_node_name) continue
    let row = byNode.get(question.kg_node_name)
    if (!row) {
      row = { questions: 0, score: 0 }
      byNode.set(question.kg_node_name, row)
    }
    row.questions += 1
    if (question.score != null) row.score += question.score
  }

  const maxScore = Math.max(...[...byNode.values()].map(row => row.score), 1)
  const toRow = ([name, row]: [string, { questions: number; score: number }]): PaperStatRow => ({
    name,
    questions: row.questions,
    score: row.score,
    pct: Math.round((row.score / maxScore) * 100),
  })

  if (!hierarchy) {
    const rows = [...byNode.entries()].map(toRow).sort((a, b) => b.score - a.score)
    return rows.length
      ? [{ name: '全部考点', rows, totalScore: rows.reduce((sum, row) => sum + row.score, 0) }]
      : []
  }

  const collectChapterKpNames = (chapterId: string, into: Set<string>) => {
    const ids = collectChapterKpIds(hierarchy, chapterId)
    for (const points of hierarchy.chapterKnowledgePoints.values()) {
      points.forEach(point => { if (ids.has(point.id)) into.add(point.name) })
    }
  }

  const sections: PaperStatSection[] = []
  const buildSection = (node: { id: string; name: string }) => {
    const names = new Set<string>()
    collectChapterKpNames(node.id, names)
    const rows = [...byNode.entries()]
      .filter(([name]) => names.has(name))
      .map(toRow)
      .sort((a, b) => b.score - a.score)
    if (!rows.length) return
    sections.push({ name: node.name, rows, totalScore: rows.reduce((sum, row) => sum + row.score, 0) })
  }
  for (const top of hierarchy.topLevelChapters) {
    const children = hierarchy.chapterChildren.get(top.id) || []
    if (children.length) children.forEach(buildSection)
    else buildSection(top)
  }

  const assigned = new Set<string>()
  sections.forEach(section => section.rows.forEach(row => assigned.add(row.name)))
  const orphanRows = [...byNode.entries()]
    .filter(([name]) => !assigned.has(name))
    .map(toRow)
    .sort((a, b) => b.score - a.score)
  if (orphanRows.length) {
    sections.push({
      name: '未挂接知识点',
      rows: orphanRows,
      totalScore: orphanRows.reduce((sum, row) => sum + row.score, 0),
    })
  }
  return sections.sort((a, b) => b.totalScore - a.totalScore)
}

export function confidenceLabel(question: ExamQuestionItem): string {
  if (!question.kg_node_name) return '未挂接'
  const pct = question.confidence != null ? ` ${(question.confidence * 100).toFixed(0)}%` : ''
  return `${MATCH_TYPE_LABEL[question.match_type ?? ''] ?? '挂接'}${pct}`
}

export function isLowConfidence(question: ExamQuestionItem): boolean {
  return !question.kg_node_name || (question.confidence != null && question.confidence < 0.7)
}

export function verifyClass(severity: string): string {
  if (severity === 'error') return 'aly-badge-red'
  if (severity === 'suspect') return 'aly-badge-orange'
  return 'aly-badge'
}

export function verifyLabel(issue: VerifyIssue): string {
  const kind = issue.severity === 'error' ? '错误' : issue.severity === 'suspect' ? '存疑' : '提示'
  return `${issue.level} ${kind}`
}

export function sourcePage(content: string): number | undefined {
  const page = /【原卷页：(\d+)/.exec(content)
  return page ? Number(page[1]) : undefined
}

/** 编辑框只保留题干/选项，保存时再把原卷定位行拼回去。 */
export function editorBody(content: string): string {
  return content.split('\n').filter(line => !SOURCE_META_LINE.test(line.trim())).join('\n').trim()
}

export function extractError(error: any, fallback: string): string {
  const detail = error?.response?.data?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) return detail.map((item: any) => item.msg).join('；')
  return error?.message || fallback
}
