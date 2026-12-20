import { describe, expect, it } from 'vitest'
import {
  answerLabel,
  diagnosisEvidence,
  diagnosisSignature,
  hasEvidence,
  latestEvidenceDiagnosis,
  materialPreviewIssue,
  recordVerdict,
  selectionHint,
  selectionBelongsTo,
  wrongRecordIssue,
} from '../entrySources'

describe('错题来源', () => {
  it('判定顺序与后端一致：跳过、布尔、分数', () => {
    expect(recordVerdict({ do_stu_answer: '__skipped__', do_isTrue: null, do_score: null })).toBe('skipped')
    expect(recordVerdict({ do_stu_answer: 'A', do_isTrue: null, do_score: 0 })).toBe('wrong')
    expect(recordVerdict({ do_stu_answer: 'A', do_isTrue: true, do_score: 0 })).toBe('right')
    expect(recordVerdict({ do_stu_answer: 'A', do_isTrue: false, do_score: 10 })).toBe('wrong')
    expect(recordVerdict({ do_stu_answer: 'A' })).toBeNull()
  })

  it('空白、跳过和非错题都不能生成', () => {
    expect(wrongRecordIssue({ do_stu_answer: 'B', do_isTrue: false })).toBeNull()
    expect(wrongRecordIssue({})).toBeNull()
    expect(wrongRecordIssue({ do_stu_answer: 'B' })).toContain('不是可用的错题')
    expect(wrongRecordIssue({ do_stu_answer: '   ', do_isTrue: false })).toContain('没有实际作答')
    expect(wrongRecordIssue({ do_stu_answer: '__skipped__', do_isTrue: false, do_score: 0 })).toContain('没有实际作答')
    expect(wrongRecordIssue({ do_stu_answer: 'A', do_isTrue: true })).toContain('不是可用的错题')
    expect(answerLabel({ do_stu_answer: '__skipped__' })).toBe('未作答')
    expect(answerLabel({ do_stu_answer: ' B ' })).toBe('B')
    expect(answerLabel({ do_stu_answer: 'x'.repeat(60) }).endsWith('…')).toBe(true)
  })
})

describe('诊断证据', () => {
  it('数字 0 是证据，空容器和纯空白不是', () => {
    expect(hasEvidence(0)).toBe(true)
    expect(hasEvidence(false)).toBe(true)
    expect(hasEvidence('  ')).toBe(false)
    expect(hasEvidence([])).toBe(false)
    expect(hasEvidence({ a: { b: [] } })).toBe(false)
    expect(hasEvidence([{ answer: '' }, { score: 0 }])).toBe(true)
  })

  it('只看后端投影字段，嵌套空对象不得触发', () => {
    expect(diagnosisEvidence({ summary: '  ', observations: [], hypotheses: {}, teaching: {} })).toBe(false)
    expect(diagnosisEvidence({ observations: [{}] })).toBe(false)
    expect(diagnosisEvidence({ private: '不应被当成证据' })).toBe(false)
    expect(diagnosisEvidence('文本')).toBe(false)
    expect(diagnosisEvidence({ observations: [{ score: 0 }] })).toBe(true)
    expect(diagnosisEvidence({ teaching: { observation: '事实' } })).toBe(true)
  })

  it('最新有证据的已完成诊断优先于更晚的空结果', () => {
    const rows = [
      { id: 'old', status: 'completed', result: { summary: '旧证据' } },
      { id: 'empty', status: 'completed', result: { observations: [] } },
      { id: 'failed', status: 'failed', result: null },
    ]
    expect(latestEvidenceDiagnosis(rows)?.id).toBe('old')
    expect(latestEvidenceDiagnosis(rows.slice(1))).toBeUndefined()
  })

  it('同一条诊断内容变化后签名改变，宿主实验才会重挂', () => {
    const base = { id: 'd1', status: 'completed', result: { summary: '入栈边界', observations: [{ answer: 'B' }] } }
    expect(diagnosisSignature(base)).toBe(diagnosisSignature({ ...base, result: { ...base.result } }))
    expect(diagnosisSignature(base)).not.toBe(diagnosisSignature({ ...base, result: { summary: '出栈边界' } }))
    expect(diagnosisSignature(base)).not.toBe(diagnosisSignature({ ...base, status: 'stale' }))
    expect(diagnosisSignature({ id: 'd1', status: 'completed', result: null }))
      .toBe(diagnosisSignature({ id: 'd1', status: 'completed' }))
  })
})

describe('资料来源', () => {
  it('未解析和无原文都要阻断', () => {
    expect(materialPreviewIssue({ has_content: false })).toContain('二进制')
    expect(materialPreviewIssue({ has_content: true })).toBeNull()
    expect(materialPreviewIssue({ has_content: true }, null)).toContain('尚未解析')
    expect(materialPreviewIssue({ has_content: true }, '   ')).toContain('尚未解析')
    expect(materialPreviewIssue({ has_content: true }, '栈')).toBeNull()
  })

  it('选区必须属于当前原文', () => {
    expect(selectionBelongsTo('先进后出', '先进后出')).toBe(true)
    expect(selectionBelongsTo('先进后出', '先进先出')).toBe(false)
    expect(selectionBelongsTo('先进后出', '  ')).toBe(false)
    expect(selectionHint('先进后出', '先进后出')).toContain('已选中')
    expect(selectionHint('先进后出', '先进先出')).toContain('不一致')
    expect(selectionHint('先进后出', '')).toContain('请在本资料原文中')
  })
})
