import { describe, expect, it } from 'vitest'
import {
  acknowledgeConcept, confirmPreviewPlan, continuePreview, createPreviewRun, gradePreviewCard, markHelp,
  progressOf, questionOf, restorePreviewRuns, REVIEW_CARDS, seedPreviewRuns,
  stageOf, submitPreviewAnswer,
} from '../model'

function verificationRun() {
  const run = seedPreviewRuns()[0]!
  submitPreviewAnswer(run, questionOf(run)!.correct)
  continuePreview(run)
  return run
}

describe('持续学习演示的证据与恢复边界', () => {
  it('练习与独立验证分开，重复点击提交不会重复计数', () => {
    const run = verificationRun()
    expect(run.independentIds).toEqual([])
    expect(stageOf(run)).toBe('verify')
    submitPreviewAnswer(run, questionOf(run)!.correct)
    submitPreviewAnswer(run, questionOf(run)!.correct)
    expect(run.attempts).toHaveLength(2)
    expect(run.independentIds).toHaveLength(1)
    expect(run.status).toBe('active')
    continuePreview(run)
    submitPreviewAnswer(run, questionOf(run)!.correct)
    expect(run.status).toBe('completed')
    expect(new Set(run.independentIds).size).toBe(2)
    expect(progressOf(run)).toEqual({ done: 4, total: 4 })
  })

  it('使用提示后，即使答对也要换新题独立验证；刷新不清除帮助记录', () => {
    let run = verificationRun()
    markHelp(run)
    run = restorePreviewRuns(JSON.stringify({ version: 1, runs: [run] }))![0]!
    submitPreviewAnswer(run, questionOf(run)!.correct)
    expect(run.pending?.assisted).toBe(true)
    expect(run.independentIds).toHaveLength(0)
    const previousId = questionOf(run)!.id
    continuePreview(run)
    expect(questionOf(run)!.id).not.toBe(previousId)
    submitPreviewAnswer(run, questionOf(run)!.correct)
    expect(run.independentIds).toHaveLength(1)
    expect(run.status).toBe('active')
  })

  it('验证答错不产生通过证据，下一活动换新题，练习答错允许原题重试', () => {
    const run = seedPreviewRuns()[0]!
    submitPreviewAnswer(run, 1)
    continuePreview(run)
    expect(run.questionIndex).toBe(0)
    submitPreviewAnswer(run, 0)
    continuePreview(run)
    const wrong = (questionOf(run)!.correct + 1) % 4
    submitPreviewAnswer(run, wrong)
    continuePreview(run)
    expect(run.independentIds).toHaveLength(0)
    expect(run.questionIndex).toBe(2)
  })

  it('暂停、结束的任务不能继续作答或被误计完成', () => {
    for (const status of ['paused', 'ended'] as const) {
      const run = verificationRun()
      run.status = status
      const before = JSON.stringify(run)
      markHelp(run)
      submitPreviewAnswer(run, questionOf(run)!.correct)
      continuePreview(run)
      acknowledgeConcept(run)
      expect(JSON.stringify(run)).toBe(before)
    }
  })

  it('初步了解使用本人确认，不伪造独立作答证据', () => {
    const run = createPreviewRun('了解二叉树的基本概念', 'free', 10, 'intro')
    expect(stageOf(run)).toBe('plan')
    acknowledgeConcept(run)
    expect(run.status).toBe('active')
    confirmPreviewPlan(run)
    acknowledgeConcept(run)
    expect(run.status).toBe('completed')
    expect(run.attempts).toEqual([])
    expect(run.independentIds).toEqual([])
  })

  it('复习忘记的项也算已处理，保留困难项且重复自评不覆盖', () => {
    const run = createPreviewRun('处理今天选定的 3 项复习', 'review', 10, 'review')
    confirmPreviewPlan(run)
    gradePreviewCard(run, REVIEW_CARDS[0].id, 'forgot')
    gradePreviewCard(run, REVIEW_CARDS[0].id, 'good')
    gradePreviewCard(run, '其他账号的卡', 'good')
    expect(run.reviewGrades).toEqual({ [REVIEW_CARDS[0].id]: 'forgot' })
    gradePreviewCard(run, REVIEW_CARDS[1].id, 'hard')
    gradePreviewCard(run, REVIEW_CARDS[2].id, 'good')
    expect(run.status).toBe('completed')
    expect(run.independentIds).toEqual([])
    expect(Object.values(run.reviewGrades)).toContain('forgot')
  })

  it('大目标、相似关键词和任意来源不能被偷偷替换为固定示例', () => {
    for (const goal of ['学完树这一章，掌握所有遍历并分析复杂度', '了解二叉树并证明性质', '复习今天的图算法', '比较中序与后序']) {
      const run = createPreviewRun(goal, 'review', 30, 'custom')
      expect(run.goal).toBe(goal)
      expect(stageOf(run)).toBe('missing')
      expect(progressOf(run).done).toBe(0)
    }
  })

  it('刷新恢复已提交回执，不重提；损坏和过期缓存可拒绝', () => {
    const run = verificationRun()
    submitPreviewAnswer(run, questionOf(run)!.correct)
    const restored = restorePreviewRuns(JSON.stringify({ version: 1, runs: [run] }))![0]!
    submitPreviewAnswer(restored, questionOf(restored)!.correct)
    expect(restored.attempts).toHaveLength(run.attempts.length)
    expect(restored.pending).toEqual(run.pending)
    expect(restorePreviewRuns('{')).toBeNull()
    expect(restorePreviewRuns(JSON.stringify({ version: 0, runs: [run] }))).toBeNull()
    expect(restorePreviewRuns(JSON.stringify({ version: 1, runs: [{ ...run, questionIndex: 99 }] }))).toBeNull()
  })
})
