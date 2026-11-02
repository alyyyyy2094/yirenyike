/** 只供交互预览的固定内容与状态，不请求业务接口，也不产生学习账本记录。 */
export type PreviewSource = 'free' | 'skill' | 'review' | 'stuck'
export type PreviewKind = 'traversal' | 'understand' | 'review' | 'custom'
export type PreviewStatus = 'active' | 'paused' | 'completed' | 'ended'
export type ReviewGrade = 'forgot' | 'hard' | 'good'

export interface TreeNode {
  label: string
  x: number
  y: number
  parent?: string
}

export interface PreviewQuestion {
  id: string
  nodes: TreeNode[]
  choices: string[]
  correct: number
  explanation: string
}

export interface PreviewOutcome {
  questionId: string
  choice: number
  correct: boolean
  assisted: boolean
  stage: 'practice' | 'verify'
}

export interface PreviewRun {
  id: string
  goal: string
  source: PreviewSource
  kind: PreviewKind
  status: PreviewStatus
  minutes: number
  createdAt: number
  planConfirmed: boolean
  conceptDone: boolean
  practiceDone: boolean
  questionIndex: number
  independentIds: string[]
  helpedIds: string[]
  attempts: PreviewOutcome[]
  pending: PreviewOutcome | null
  reviewGrades: Record<string, ReviewGrade>
}

export const SOURCE_LABELS: Record<PreviewSource, string> = {
  free: '自由目标', skill: '技能树', review: '今日复习', stuck: '卡点补救',
}

export const QUESTIONS: PreviewQuestion[] = [
  {
    id: 'tree-practice',
    nodes: [
      { label: 'A', x: 180, y: 28 },
      { label: 'B', x: 100, y: 100, parent: 'A' },
      { label: 'C', x: 260, y: 100, parent: 'A' },
      { label: 'D', x: 55, y: 176, parent: 'B' },
      { label: 'E', x: 145, y: 176, parent: 'B' },
      { label: 'F', x: 305, y: 176, parent: 'C' },
    ],
    choices: ['D B E A C F', 'A B D E C F', 'D E B F C A', 'D B E A F C'],
    correct: 0,
    explanation: '先递归走完 A 的左子树，得到 D → B → E；然后访问 A；最后走右子树 C → F。合起来是 D → B → E → A → C → F。',
  },
  {
    id: 'tree-verify-1',
    nodes: [
      { label: 'M', x: 180, y: 28 },
      { label: 'G', x: 100, y: 100, parent: 'M' },
      { label: 'T', x: 260, y: 100, parent: 'M' },
      { label: 'J', x: 145, y: 176, parent: 'G' },
      { label: 'P', x: 215, y: 176, parent: 'T' },
    ],
    choices: ['M G J T P', 'G J M P T', 'J G P T M', 'G J M T P'],
    correct: 1,
    explanation: 'G 没有左孩子，先访问 G，再访问它的右孩子 J；随后访问 M。右子树先访问 P，再访问 T，得到 G → J → M → P → T。',
  },
  {
    id: 'tree-verify-2',
    nodes: [
      { label: 'K', x: 180, y: 28 },
      { label: 'F', x: 100, y: 100, parent: 'K' },
      { label: 'R', x: 260, y: 100, parent: 'K' },
      { label: 'C', x: 55, y: 176, parent: 'F' },
      { label: 'N', x: 215, y: 176, parent: 'R' },
      { label: 'W', x: 305, y: 176, parent: 'R' },
    ],
    choices: ['K F C R N W', 'C F N W R K', 'C F K N R W', 'F C K R N W'],
    correct: 2,
    explanation: '左子树先 C 后 F，随后访问根 K；右子树依次是 N、R、W。所以中序序列是 C → F → K → N → R → W。',
  },
  {
    id: 'tree-verify-3',
    nodes: [
      { label: 'H', x: 180, y: 28 },
      { label: 'D', x: 100, y: 100, parent: 'H' },
      { label: 'L', x: 260, y: 100, parent: 'H' },
      { label: 'B', x: 55, y: 176, parent: 'D' },
      { label: 'E', x: 145, y: 176, parent: 'D' },
    ],
    choices: ['H D B E L', 'B E D L H', 'D B E H L', 'B D E H L'],
    correct: 3,
    explanation: '先访问左子树 B → D → E，再访问 H，最后访问右孩子 L。缺少孩子的位置直接跳过。',
  },
  {
    id: 'tree-verify-4',
    nodes: [
      { label: 'Q', x: 180, y: 28 },
      { label: 'J', x: 100, y: 100, parent: 'Q' },
      { label: 'V', x: 260, y: 100, parent: 'Q' },
      { label: 'M', x: 145, y: 176, parent: 'J' },
      { label: 'X', x: 305, y: 176, parent: 'V' },
    ],
    choices: ['J M Q V X', 'Q J M V X', 'M J X V Q', 'J M Q X V'],
    correct: 0,
    explanation: '左边 J 没有左孩子，因此是 J → M；中间访问 Q；右边是 V → X，合起来为 J → M → Q → V → X。',
  },
]

export const REVIEW_CARDS = [
  { id: 'review-order', title: '中序遍历的访问顺序', prompt: '先不翻卡，试着说出中序遍历的三个步骤。', answer: '递归遍历左子树 → 访问根节点 → 递归遍历右子树。每个子树都重复同样的顺序。' },
  { id: 'review-leaf', title: '遇到空子树怎么办', prompt: '遍历过程中遇到空子树，需要输出什么吗？', answer: '不输出，直接返回上一层，继续执行后续的访问步骤。空子树是递归的终止条件。' },
  { id: 'review-compare', title: '先序与中序的区别', prompt: '这两种遍历中，根节点分别在什么时候被访问？', answer: '先序在左右子树之前访问根；中序在左子树之后、右子树之前访问根。区别在于“访问根”的时机。' },
] as const

export function createPreviewRun(goal: string, source: PreviewSource, minutes: number, id: string): PreviewRun {
  let kind: PreviewKind = 'custom'
  // 只识别这版固定示例，不把任意大目标暗中缩成一组遍历题。
  const sample = goal.replace(/[\s，。！？、]/g, '')
  if (/^(处理今天选定的3项复习|处理今天的复习|处理今日复习)$/.test(sample)) kind = 'review'
  else if (/^(我想)?(了解|认识)二叉树(的基本概念)?$/.test(sample)) kind = 'understand'
  else if (/^(我想)?(独立完成二叉树的中序遍历|弄清左右子树的中序遍历顺序)$/.test(sample)) kind = 'traversal'
  return {
    id, goal: goal.trim(), source, kind, status: 'active', minutes, createdAt: Date.now(),
    planConfirmed: false, conceptDone: false, practiceDone: false, questionIndex: 0,
    independentIds: [], helpedIds: [], attempts: [], pending: null, reviewGrades: {},
  }
}

export function seedPreviewRuns(): PreviewRun[] {
  const traversal = createPreviewRun('独立完成二叉树的中序遍历', 'free', 20, 'demo-inorder')
  traversal.planConfirmed = true
  traversal.conceptDone = true
  const review = createPreviewRun('处理今天选定的 3 项复习', 'review', 10, 'demo-review')
  review.planConfirmed = true
  review.status = 'paused'
  return [traversal, review]
}

export function stageOf(run: PreviewRun): 'plan' | 'concept' | 'practice' | 'verify' | 'review' | 'missing' {
  if (run.kind === 'custom') return 'missing'
  if (!run.planConfirmed) return 'plan'
  if (run.kind === 'review') return 'review'
  if (!run.conceptDone) return 'concept'
  if (!run.practiceDone) return 'practice'
  return 'verify'
}

export function questionOf(run: PreviewRun): PreviewQuestion | undefined {
  return QUESTIONS[run.questionIndex]
}

export function completionRule(run: PreviewRun): string {
  if (run.kind === 'understand') return '读过约定的核心内容，并由你确认已初步了解。'
  if (run.kind === 'review') return '完成本次选定 3 项的回忆自评，保留仍需巩固的内容。'
  if (run.kind === 'custom') return '先明确目标范围与可用内容，再约定合适的完成证据。'
  return '在两棵不同的新树上，不使用本题提示或讲解，独立完成中序遍历。'
}

export function activityTitle(run: PreviewRun): string {
  if (run.status === 'completed') return resultTitle(run)
  const stage = stageOf(run)
  return {
    plan: '确认本次范围与学习安排',
    concept: run.kind === 'understand' ? '了解二叉树的核心概念' : '回顾“左 → 根 → 右”',
    practice: '尝试一道遍历练习',
    verify: `独立验证 · ${run.independentIds.length}/2 已通过`,
    review: `回忆自评 · ${Object.keys(run.reviewGrades).length}/3 已处理`,
    missing: '等待匹配学习内容',
  }[stage]
}

export function progressOf(run: PreviewRun): { done: number; total: number } {
  if (run.kind === 'review') return { done: Object.keys(run.reviewGrades).length, total: 3 }
  if (run.kind === 'understand') return { done: Number(run.conceptDone), total: 1 }
  if (run.kind === 'custom') return { done: 0, total: 1 }
  return { done: Number(run.conceptDone) + Number(run.practiceDone) + run.independentIds.length, total: 4 }
}

export function resultTitle(run: PreviewRun): string {
  if (run.status === 'ended') return '本次学习已结束'
  if (run.kind === 'understand') return '初步了解 · 本人确认'
  if (run.kind === 'review') return '本次复习已处理'
  return '本次范围独立验证通过'
}

export function acknowledgeConcept(run: PreviewRun): void {
  if (run.status !== 'active' || stageOf(run) !== 'concept') return
  run.conceptDone = true
  if (run.kind === 'understand') run.status = 'completed'
}

export function confirmPreviewPlan(run: PreviewRun): void {
  if (run.status === 'active' && run.kind !== 'custom') run.planConfirmed = true
}

export function markHelp(run: PreviewRun): void {
  const question = questionOf(run)
  if (run.status === 'active' && question && !run.pending && !run.helpedIds.includes(question.id)) {
    run.helpedIds.push(question.id)
  }
}

export function submitPreviewAnswer(run: PreviewRun, choice: number): void {
  const question = questionOf(run)
  const stage = stageOf(run)
  if (run.status !== 'active' || run.pending || !question || !['practice', 'verify'].includes(stage)) return
  if (!Number.isInteger(choice) || choice < 0 || choice >= question.choices.length) return
  const outcome: PreviewOutcome = {
    questionId: question.id, choice, correct: choice === question.correct,
    assisted: run.helpedIds.includes(question.id), stage: stage as 'practice' | 'verify',
  }
  run.attempts.push(outcome)
  run.pending = outcome
  if (stage === 'verify' && outcome.correct && !outcome.assisted && !run.independentIds.includes(question.id)) {
    run.independentIds.push(question.id)
    if (run.independentIds.length >= 2) run.status = 'completed'
  }
}

export function continuePreview(run: PreviewRun): void {
  if (run.status !== 'active' || !run.pending) return
  if (run.pending.stage === 'practice') {
    if (run.pending.correct) {
      run.practiceDone = true
      run.questionIndex = 1
    }
  } else {
    run.questionIndex += 1
  }
  run.pending = null
}

export function gradePreviewCard(run: PreviewRun, id: string, grade: ReviewGrade): void {
  if (run.status !== 'active' || stageOf(run) !== 'review' || !(REVIEW_CARDS.some(card => card.id === id))) return
  if (run.reviewGrades[id]) return
  run.reviewGrades[id] = grade
  if (Object.keys(run.reviewGrades).length === REVIEW_CARDS.length) run.status = 'completed'
}

/** 缓存仅用于本机演示恢复，重新装配以拒绝过期结构、非法题号及未知字段。 */
export function restorePreviewRuns(raw: string | null): PreviewRun[] | null {
  if (!raw) return null
  try {
    const data: unknown = JSON.parse(raw)
    if (!data || typeof data !== 'object' || !('version' in data) || data.version !== 1 || !('runs' in data) || !Array.isArray(data.runs)) return null
    return data.runs.slice(0, 20).map((item: unknown) => {
      if (!item || typeof item !== 'object') throw new Error('无效演示任务')
      const run = item as PreviewRun
      if (typeof run.id !== 'string' || run.id.length > 100 || typeof run.goal !== 'string' || run.goal.length > 400) throw new Error('无效任务身份')
      if (!['free', 'skill', 'review', 'stuck'].includes(run.source) || !['active', 'paused', 'completed', 'ended'].includes(run.status)) throw new Error('无效任务状态')
      const restored = createPreviewRun(run.goal, run.source, [10, 20, 30].includes(run.minutes) ? run.minutes : 20, run.id)
      if (run.kind !== restored.kind || !Number.isInteger(run.questionIndex) || run.questionIndex < 0 || run.questionIndex > QUESTIONS.length) throw new Error('无效活动')
      if (!Array.isArray(run.independentIds) || !Array.isArray(run.helpedIds) || !Array.isArray(run.attempts)) throw new Error('无效证据')
      const validIds = new Set(QUESTIONS.map(question => question.id))
      if (![...run.independentIds, ...run.helpedIds].every(id => validIds.has(id))) throw new Error('无效题目')
      restored.status = run.status
      restored.planConfirmed = run.planConfirmed === true
      restored.createdAt = Number.isFinite(run.createdAt) ? run.createdAt : Date.now()
      restored.conceptDone = run.conceptDone === true
      restored.practiceDone = run.practiceDone === true
      restored.questionIndex = run.questionIndex
      restored.independentIds = [...new Set(run.independentIds)].slice(0, 2)
      restored.helpedIds = [...new Set(run.helpedIds)]
      const validOutcome = (outcome: PreviewOutcome) => outcome && validIds.has(outcome.questionId)
        && Number.isInteger(outcome.choice) && outcome.choice >= 0 && outcome.choice < 4
        && typeof outcome.correct === 'boolean' && typeof outcome.assisted === 'boolean'
        && ['practice', 'verify'].includes(outcome.stage)
      restored.attempts = run.attempts.filter(validOutcome).slice(-100)
      restored.pending = run.pending && validOutcome(run.pending) && run.pending.questionId === questionOf(restored)?.id ? run.pending : null
      for (const card of REVIEW_CARDS) {
        const grade = run.reviewGrades?.[card.id]
        if (grade && ['forgot', 'hard', 'good'].includes(grade)) restored.reviewGrades[card.id] = grade
      }
      return restored
    })
  } catch { return null }
}
