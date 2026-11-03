/**
 * api/planned 单测 — 接口契约注册表健全性：
 * 全量清单无重复 method+path、路径形态合法、status 取值受限、desc 非空。
 * （注册表是多页面的契约事实源，重复/漏 desc 会直接穿帮到页面）
 */
import { describe, expect, it } from 'vitest'
import {
  BASELIB_ENDPOINTS,
  CORE_LIVE_ENDPOINTS,
  EXAM_ENDPOINTS,
  HOME_ENDPOINTS,
  INSIGHTS_ENDPOINTS,
  LEARNING_RUN_ENDPOINTS,
  MATERIALS_ENDPOINTS,
  MISTAKE_ENDPOINTS,
  PREFERENCE_ENDPOINTS,
  REVIEW_ENDPOINTS,
  STUCK_ENDPOINTS,
  type EndpointSpec,
} from '../planned'

const ALL: EndpointSpec[] = [
  ...HOME_ENDPOINTS,
  ...INSIGHTS_ENDPOINTS,
  ...LEARNING_RUN_ENDPOINTS,
  ...REVIEW_ENDPOINTS,
  ...STUCK_ENDPOINTS,
  ...BASELIB_ENDPOINTS,
  ...MATERIALS_ENDPOINTS,
  ...MISTAKE_ENDPOINTS,
  ...PREFERENCE_ENDPOINTS,
  ...EXAM_ENDPOINTS,
  ...CORE_LIVE_ENDPOINTS,
]

describe('planned 接口契约注册表', () => {
  it('method+path 全量无重复', () => {
    const keys = ALL.map((e) => `${e.method} ${e.path}`)
    expect(new Set(keys).size).toBe(keys.length)
  })

  it('路径形态合法（以 / 开头；花括号参数成对）', () => {
    for (const e of ALL) {
      expect(e.path.startsWith('/'), `${e.method} ${e.path} 应以 / 开头`).toBe(true)
      const braces = e.path.match(/\{/g)?.length ?? 0
      expect(braces, `${e.method} ${e.path} 花括号应成对`).toBe((e.path.match(/\}/g)?.length ?? 0))
    }
  })

  it('status 只允许 live/planned', () => {
    for (const e of ALL) {
      expect(['live', 'planned'], `${e.method} ${e.path}`).toContain(e.status)
    }
  })

  it('每条必须有中文描述', () => {
    for (const e of ALL) {
      expect(e.desc.trim().length, `${e.method} ${e.path} 缺少描述`).toBeGreaterThan(0)
    }
  })
})
