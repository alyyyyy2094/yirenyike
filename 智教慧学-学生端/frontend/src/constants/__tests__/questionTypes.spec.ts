import { describe, expect, it } from 'vitest'
import { QUESTION_TYPE_OPTIONS, questionTypeLabel } from '../questionTypes'

describe('question type labels', () => {
  it('covers canonical and legacy type codes', () => {
    expect(questionTypeLabel('single_choice')).toBe('单选')
    expect(questionTypeLabel('choice')).toBe('单选')
    expect(questionTypeLabel('multiple_choice')).toBe('多选')
    expect(questionTypeLabel('T_or_F')).toBe('判断')
    expect(questionTypeLabel('Fill_blanks')).toBe('填空')
    expect(questionTypeLabel('Q_A')).toBe('简答')
    expect(questionTypeLabel('operation')).toBe('操作')
    expect(questionTypeLabel('unknown')).toBe('未知')
  })

  it('keeps unknown codes and empty values explicit', () => {
    expect(questionTypeLabel('custom_type')).toBe('custom_type')
    expect(questionTypeLabel(null)).toBe('')
    expect(QUESTION_TYPE_OPTIONS).not.toContain('unknown')
  })
})
