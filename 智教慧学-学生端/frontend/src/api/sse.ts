export type SSEReadResult = 'done' | 'eof' | 'stopped'

export interface SSEReadOptions {
  /** Agent 事件以空行分隔；普通对话按 data 行。 */
  blockMode?: boolean
  /** 账号切换/取消时返回 false，读取循环会取消 reader。 */
  shouldContinue?: () => boolean
}

function extractData(block: string, blockMode: boolean): string | null {
  const lines = block.split(/\r?\n/)
  const values = lines
    .filter(line => line.trimStart().startsWith('data:'))
    .map(line => line.slice(line.indexOf('data:') + 5).trimStart())
  if (!values.length) return null
  return blockMode ? values.join('\n') : values[0]
}

/**
 * 统一 SSE reader：分块解码、跨 chunk 缓冲、[DONE] 与错误停止。
 * 返回 done=收到 [DONE]，eof=流自然结束，stopped=shouldContinue/回调主动停止。
 */
export async function readSSE(
  response: Response,
  options: SSEReadOptions,
  onData: (data: string) => 'stop' | void,
): Promise<SSEReadResult> {
  const reader = response.body?.getReader()
  if (!reader) return 'eof'
  const decoder = new TextDecoder()
  const blockMode = options.blockMode === true
  const splitter = blockMode ? /\r?\n\r?\n/ : '\n'
  let buffer = ''

  const handle = (block: string): SSEReadResult | null => {
    const data = extractData(block, blockMode)
    if (data === null) return null
    if (data.trim() === '[DONE]') return 'done'
    if (onData(data) === 'stop') return 'stopped'
    return null
  }

  try {
    while (true) {
      const { done, value } = await reader.read()
      if (options.shouldContinue && !options.shouldContinue()) {
        await reader.cancel()
        return 'stopped'
      }
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      const blocks = buffer.split(splitter)
      buffer = blocks.pop() || ''
      for (const block of blocks) {
        const result = handle(block)
        if (result) return result
      }
    }
    buffer += decoder.decode()
    if (buffer.trim()) {
      const result = handle(buffer)
      if (result) return result
    }
    return 'eof'
  } finally {
    reader.releaseLock()
  }
}
