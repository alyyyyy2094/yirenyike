import { afterEach, describe, expect, it, vi } from 'vitest'
import { streamSSE } from '../sse'

afterEach(() => vi.unstubAllGlobals())

function setup(response: Response) {
  vi.stubGlobal('localStorage', { getItem: () => null })
  const fetchMock = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) => response)
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

describe('统一 SSE 读取', () => {
  it('按空行切分事件并在 onData 返回 true 时停止', async () => {
    setup(new Response('data: {"content":"甲"}\n\ndata: {"content":"乙"}\n\ndata: [DONE]\n\n'))
    const seen: string[] = []
    const result = await streamSSE({
      url: '/api/ai/chat/quick',
      body: { message: 'x' },
      onData(data) {
        seen.push(data)
        return data === '[DONE]'
      },
    })
    expect(seen).toEqual(['{"content":"甲"}', '{"content":"乙"}', '[DONE]'])
    expect(result).toBe('stopped')
  })

  it('合并同一事件的多行 data', async () => {
    setup(new Response('data: 第一行\ndata: 第二行\n\n'))
    const seen: string[] = []
    const result = await streamSSE({ url: '/x', body: {}, onData: data => { seen.push(data) } })
    expect(seen).toEqual(['第一行\n第二行'])
    expect(result).toBe('ended')
  })

  it('非 2xx 保留后端 detail', async () => {
    setup(new Response(JSON.stringify({ detail: '参数无效' }), { status: 422 }))
    await expect(streamSSE({ url: '/x', body: {}, onData: () => undefined }))
      .rejects.toThrow('参数无效')
  })

  it('未收到终止事件时返回 ended，由调用方决定是否算完成', async () => {
    setup(new Response('data: {"content":"未完成"}\n\n'))
    const result = await streamSSE({ url: '/x', body: {}, onData: () => undefined })
    expect(result).toBe('ended')
  })
})
