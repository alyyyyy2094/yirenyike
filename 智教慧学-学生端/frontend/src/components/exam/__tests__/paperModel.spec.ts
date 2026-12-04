import { describe, expect, it } from 'vitest'
import type { ExamQuestionItem } from '@/api/exam'
import type { GraphData } from '@/api/knowledge'
import { parseHierarchy } from '@/utils/kgHierarchy'
import {
  buildPaperStats, confidenceLabel, editorBody, extractError, isLowConfidence,
  sourcePage, verifyClass, verifyLabel,
} from '../paperModel'

function question(overrides: Partial<ExamQuestionItem> = {}): ExamQuestionItem {
  return {
    id: 1,
    question_no: '1',
    question_type: 'single_choice',
    content: '栈的特点是什么？',
    options: ['A. 先进先出', 'B. 后进先出'],
    score: 2,
    answer: 'B',
    kg_node_name: '栈',
    kg_node_uid: null,
    match_type: 'exact',
    confidence: 0.98,
    confirmed: true,
    source_reviewed: false,
    requires_source_review: false,
    source_fingerprint: 'fp',
    lint_warnings: [],
    ...overrides,
  }
}

function hierarchy() {
  const data: GraphData = {
    nodes: [
      { id: 'c1', name: '第1章 绪论', type: 'Chapter', description: '', degree: 1 },
      { id: 'c11', name: '1.1 栈与队列', type: 'Chapter', description: '', degree: 2 },
      { id: 'kp-stack', name: '栈', type: 'Concept', description: '', degree: 1 },
      { id: 'kp-queue', name: '队列', type: 'Concept', description: '', degree: 1 },
    ],
    edges: [
      { source: 'c1', target: 'c11', relationship_name: '包含' },
      { source: 'c11', target: 'kp-stack', relationship_name: '包含' },
      { source: 'c11', target: 'kp-queue', relationship_name: '包含' },
    ],
    stats: { total_nodes: 4, total_edges: 3, node_types: {} },
  }
  return parseHierarchy(data)
}

describe('paper stats', () => {
  it('falls back to one flat section when the chapter tree is unavailable', () => {
    const rows = [
      question({ id: 1, kg_node_name: '栈', score: 2 }),
      question({ id: 2, kg_node_name: '栈', score: 3 }),
      question({ id: 3, kg_node_name: '队列', score: 5 }),
      question({ id: 4, kg_node_name: null, score: 9 }),
    ]
    const stats = buildPaperStats(rows, null)
    expect(stats).toHaveLength(1)
    expect(stats[0].name).toBe('全部考点')
    expect(stats[0].rows.map(row => [row.name, row.score, row.questions, row.pct])).toEqual([
      ['栈', 5, 2, 100],
      ['队列', 5, 1, 100],
    ])
    expect(stats[0].totalScore).toBe(10)
  })

  it('groups by chapter and keeps an orphan section', () => {
    const rows = [
      question({ id: 1, kg_node_name: '栈', score: 2 }),
      question({ id: 2, kg_node_name: '栈', score: 3 }),
      question({ id: 3, kg_node_name: '队列', score: 5 }),
      question({ id: 4, kg_node_name: '图', score: 1 }),
    ]
    const stats = buildPaperStats(rows, hierarchy())
    expect(stats.map(section => section.name)).toEqual(['1.1 栈与队列', '未挂接知识点'])
    expect(stats[0].rows.map(row => [row.name, row.score, row.questions])).toEqual([
      ['栈', 5, 2],
      ['队列', 5, 1],
    ])
    expect(stats[1].rows).toEqual([{ name: '图', score: 1, questions: 1, pct: 20 }])
  })
})

describe('paper presentation', () => {
  it('labels confidence and low-confidence links', () => {
    expect(confidenceLabel(question())).toBe('精确 98%')
    expect(confidenceLabel(question({ match_type: 'manual', confidence: null }))).toBe('人工')
    expect(confidenceLabel(question({ kg_node_name: null }))).toBe('未挂接')
    expect(isLowConfidence(question({ confidence: 0.69 }))).toBe(true)
    expect(isLowConfidence(question({ confidence: 0.7 }))).toBe(false)
    expect(isLowConfidence(question({ kg_node_name: null }))).toBe(true)
  })

  it('maps verify severities and labels', () => {
    expect(verifyClass('error')).toBe('aly-badge-red')
    expect(verifyClass('suspect')).toBe('aly-badge-orange')
    expect(verifyClass('info')).toBe('aly-badge')
    expect(verifyLabel({ level: 'L1', severity: 'error', message: '' })).toBe('L1 错误')
    expect(verifyLabel({ level: 'L2', severity: 'suspect', message: '' })).toBe('L2 存疑')
  })

  it('extracts source pages and keeps meta lines out of the editor body', () => {
    const content = '题干第一行\n【原卷页：3】\n第二行\n【扫描原卷自动转录：数字、公式和图关系请对照原卷核验；转录不等于标准答案。】'
    expect(sourcePage(content)).toBe(3)
    expect(sourcePage('无页码')).toBeUndefined()
    expect(editorBody(content)).toBe('题干第一行\n第二行')
  })

  it('extracts backend error details consistently', () => {
    expect(extractError({ response: { data: { detail: '改挂失败' } } }, '默认')).toBe('改挂失败')
    expect(extractError({ response: { data: { detail: [{ msg: '字段 A' }, { msg: '字段 B' }] } } }, '默认')).toBe('字段 A；字段 B')
    expect(extractError({ message: '网络错误' }, '默认')).toBe('网络错误')
    expect(extractError({}, '默认')).toBe('默认')
  })
})
