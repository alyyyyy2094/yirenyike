import { describe, expect, it } from 'vitest'
import { describeCourseGraphError, describeGraphError } from '../graphRoute'

describe('图谱不可用文案', () => {
  it('列表里找不到的图不冒充"未构建完成"，也不回显图名', () => {
    expect(describeGraphError(undefined)).toContain('不存在、不可访问或尚未构建完成')
    expect(describeGraphError(null)).toContain('不存在、不可访问或尚未构建完成')
  })
  it('已加载的图按构建状态给准确文案', () => {
    expect(describeGraphError({ status: 'completed' })).toBe('')
    expect(describeGraphError({ status: 'failed' })).toContain('构建失败')
    expect(describeGraphError({ status: 'pending' })).toBe('该图谱还没有构建完成')
    expect(describeGraphError({ status: 'processing' })).toBe('该图谱还没有构建完成')
  })
  it('按学科进入时先区分学科不可见与未绑定图谱', () => {
    expect(describeCourseGraphError(undefined, undefined)).toBe('该学科不存在或当前账号不可访问')
    expect(describeCourseGraphError({ kg_id: null }, undefined)).toBe('该学科还没有绑定知识图谱，请先上传文档构建')
    expect(describeCourseGraphError({ kg_id: 6 }, undefined)).toContain('不存在、不可访问或尚未构建完成')
    expect(describeCourseGraphError({ kg_id: 6 }, { status: 'completed' })).toBe('')
  })
})
