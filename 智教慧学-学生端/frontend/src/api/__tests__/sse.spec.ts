import { expect, it } from 'vitest'
import { readSSE } from '../sse'

function responseFrom(chunks: string[]): Response {
  const encoder = new TextEncoder()
  return new Response(new ReadableStream({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk))
      controller.close()
    },
  }))
}

it('跨 chunk 缓冲并按 data 行读取，收到 [DONE] 返回 done', async () => {
  const seen: string[] = []
  const result = await readSSE(
    responseFrom(['data: {"content":"你', '好"}\n\ndata: [DO', 'NE]\n\n']),
    {},
    (data) => { seen.push(data) },
  )
  expect(result).toBe('done')
  expect(seen).toEqual(['{"content":"你好"}'])
})

it('Agent block 模式合并同一事件的多行 data', async () => {
  const seen: string[] = []
  const result = await readSSE(
    responseFrom(['data: {"type":"content",\r\n', 'data: "content":"x"}\r\n\r\n']),
    { blockMode: true },
    (data) => { seen.push(data) },
  )
  expect(result).toBe('eof')
  expect(seen[0]).toContain('"type":"content"')
  expect(seen[0]).toContain('"content":"x"')
})

it('shouldContinue=false 时取消读取并返回 stopped', async () => {
  const seen: string[] = []
  const result = await readSSE(
    responseFrom(['data: {"content":"x"}\n\n', 'data: [DONE]\n\n']),
    { shouldContinue: () => false },
    (data) => { seen.push(data) },
  )
  expect(result).toBe('stopped')
  expect(seen).toEqual([])
})

it('回调返回 stop 时停止且不等待 [DONE]', async () => {
  const result = await readSSE(
    responseFrom(['data: {"error":"boom"}\n\ndata: [DONE]\n\n']),
    {},
    () => 'stop',
  )
  expect(result).toBe('stopped')
})
