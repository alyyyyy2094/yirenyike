import { beforeEach, describe, expect, it, vi } from 'vitest'
import request from '@/utils/request'
import { fetchNextQuestion } from '@/api/practice'

vi.mock('@/utils/request', () => ({ default: { get: vi.fn().mockResolvedValue({}) } }))

describe('目标练习抽题契约', () => {
  beforeEach(() => vi.clearAllMocks())

  it('自由练习不启用难度偏好', async () => {
    await fetchNextQuestion(1, ['树'])
    expect(request.get).toHaveBeenCalledWith('/practice/next-question', {
      params: expect.objectContaining({ course_id: 1, kg_node_names: '树', prefer_easy: undefined }),
    })
  })

  it('目标学习保留节点、试卷和本轮排除，同时请求同档先易后难', async () => {
    await fetchNextQuestion(1, ['树'], 12, 8, [11, 12], true)
    expect(request.get).toHaveBeenCalledWith('/practice/next-question', {
      params: {
        course_id: 1, kg_node_names: '树', exclude_question_id: 12,
        source_paper_id: 8, exclude_question_ids: '11,12', prefer_easy: true,
      },
    })
  })
})
