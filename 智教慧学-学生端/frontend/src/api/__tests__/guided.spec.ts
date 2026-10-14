import { afterEach, describe, expect, it, vi } from 'vitest'
import { sendGuidedHint } from '../ai'

afterEach(() => vi.unstubAllGlobals())

function setup(response?: Response) {
  vi.stubGlobal('localStorage', { getItem: () => null })
  const fetchMock = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) => response ?? new Response(
    'data: {"meta":{"strategy":"S2","strategy_name":"对照走查","level":null,"lecture":true}}\n\n' +
    'data: {"content":"讲解正文"}\n\ndata: [DONE]\n\n',
    { headers: { 'Content-Type': 'text/event-stream' } },
  ))
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

describe('引导请求与后端级别契约', () => {
  it('看讲解的页面内部0不作为提示级别发送，并正常消费讲解流', async () => {
    const fetchMock = setup()
    const meta = vi.fn(), chunk = vi.fn(), done = vi.fn(), error = vi.fn()
    await sendGuidedHint(130, { level: 0, unveil: true }, meta, chunk, done, error)
    const body = JSON.parse(fetchMock.mock.calls[0]![1]!.body as string)
    expect(body).toMatchObject({ question_id: 130, level: 1, unveil: true })
    expect(meta).toHaveBeenCalledWith(expect.objectContaining({ lecture: true, level: null }))
    expect(chunk).toHaveBeenCalledWith(expect.objectContaining({ content: '讲解正文' }))
    expect(done).toHaveBeenCalledOnce()
    expect(error).not.toHaveBeenCalled()
  })

  it('提示1至3与同级重述保持原值，非法提示0仍交给后端拒绝', async () => {
    const fetchMock = setup()
    for (const level of [1, 2, 3, 0]) {
      await sendGuidedHint(130, { level, repeat: true }, vi.fn(), vi.fn(), vi.fn(), vi.fn())
      const body = JSON.parse(fetchMock.mock.calls[fetchMock.mock.calls.length - 1]![1]!.body as string)
      expect(body).toMatchObject({ level, repeat: true, unveil: false })
    }
  })

  it('显示服务端参数说明，便于区分参数错误与模型故障', async () => {
    setup(new Response(JSON.stringify({ detail: '引导参数无效，请检查级别' }), { status: 422 }))
    const error = vi.fn()
    await sendGuidedHint(130, { level: 1 }, vi.fn(), vi.fn(), vi.fn(), error)
    expect(error.mock.calls[0]![0].message).toBe('引导参数无效，请检查级别')
  })

  it('只有元数据或思考过程而没有可见正文时不冒充回复完成', async () => {
    for (const stream of [
      'data: {"meta":{"lecture":false,"level":1}}\n\ndata: [DONE]\n\n',
      'data: {"reasoning":"隐藏思考"}\n\ndata: {"content":"  "}\n\ndata: [DONE]\n\n',
    ]) {
      setup(new Response(stream))
      const done = vi.fn(), error = vi.fn()
      await sendGuidedHint(130, { level: 1 }, vi.fn(), vi.fn(), done, error)
      expect(done).not.toHaveBeenCalled()
      expect(error.mock.calls[0]![0].message).toBe('AI 未返回提示内容，请重试')
    }
  })

  it('没有DONE的断流显式失败，保留已收到正文供用户查看', async () => {
    setup(new Response('data: {"content":"收到一段提示"}\n\n'))
    const chunk = vi.fn(), done = vi.fn(), error = vi.fn()
    await sendGuidedHint(130, { level: 1 }, vi.fn(), chunk, done, error)
    expect(chunk).toHaveBeenCalledWith(expect.objectContaining({ content: '收到一段提示' }))
    expect(done).not.toHaveBeenCalled()
    expect(error.mock.calls[0]![0].message).toBe('引导回复未完整返回，请重试')
  })
})
