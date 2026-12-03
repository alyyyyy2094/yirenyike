import { accountSnapshot, isCurrentAccount } from '@/utils/accountSession'

export type SSEResult = 'ended' | 'stopped' | 'inactive'

export interface SSEStreamOptions {
  url: string
  body: unknown
  signal?: AbortSignal
  /** 返回 true 表示已收到终止事件，停止读取。 */
  onData: (data: string) => boolean | void
}

/**
 * 统一 SSE 读取：fetch、鉴权、错误详情、reader、跨块缓冲、多行 data 合并与账号切换取消。
 * `[DONE]` 由调用方在 onData 中处理，便于保留引导流“无可见正文不得完成”的语义。
 */
export async function streamSSE({ url, body, signal, onData }: SSEStreamOptions): Promise<SSEResult> {
  const session = accountSnapshot()
  const response = await fetch(url, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(session.token ? { Authorization: `Bearer ${session.token}` } : {}),
    },
    body: JSON.stringify(body),
    signal,
  })

  if (!isCurrentAccount(session)) {
    await response.body?.cancel()
    return 'inactive'
  }
  if (!response.ok) {
    const error = await response.json().catch(() => null)
    const message = typeof error?.detail === 'string' ? error.detail : `HTTP ${response.status}: ${response.statusText}`
    throw new Error(message)
  }

  const reader = response.body?.getReader()
  if (!reader) throw new Error('SSE 响应缺少正文')

  const decoder = new TextDecoder()
  let buffer = ''
  const processBlock = (block: string): boolean => {
    const data = block
      .split(/\r?\n/)
      .filter(line => line.startsWith('data:'))
      .map(line => line.slice(5).trimStart())
      .join('\n')
    if (!data) return false
    return onData(data) === true
  }

  while (true) {
    const { done, value } = await reader.read()
    if (!isCurrentAccount(session)) {
      await reader.cancel()
      return 'inactive'
    }
    if (done) break

    buffer += decoder.decode(value, { stream: true })
    const blocks = buffer.split(/\r?\n\r?\n/)
    buffer = blocks.pop() || ''
    for (const block of blocks) {
      if (processBlock(block)) return 'stopped'
    }
  }

  buffer += decoder.decode()
  if (buffer.trim() && processBlock(buffer)) return 'stopped'
  return 'ended'
}
