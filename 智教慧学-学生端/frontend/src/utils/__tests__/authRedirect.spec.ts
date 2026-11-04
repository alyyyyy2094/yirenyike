import { expect, it } from 'vitest'
import { loginUrl, safeReturnPath } from '../authRedirect'

it('保留任务、原计划参数及页内位置，登录URL正确编码', () => {
  const task = '/student/plan?task=123&view=plans#progress'
  expect(safeReturnPath(task)).toBe(task)
  expect(new URL(loginUrl(task), 'https://local.invalid').searchParams.get('redirect')).toBe(task)
})

it('缺少或不明确的回程回到首页', () => {
  for (const value of [undefined, null, '', ['/student/plan'], '/login', '/register', '/preview/learning']) {
    expect(safeReturnPath(value)).toBe('/student/home')
  }
})

it('外部地址、路径跳出与分隔符变体不能成为登录回程', () => {
  for (const value of ['https://other.invalid', '//other.invalid', '/student/../../login', '/student/%2e%2e/login', '/student\\other', '/student/%2f%2fother', '/student/%5cother', '/student/%0aother', '/student/\nother']) {
    expect(safeReturnPath(value), value).toBe('/student/home')
  }
})
