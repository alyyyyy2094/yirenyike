export type ConversationIntent = 'reference' | 'example' | 'next' | 'practice' | 'read' | 'help' | 'question'

/** 只有明确的个人补学请求才走证据工具链；题面核对继续使用现有副驾。 */
export function learningSupportRequest(text: string): boolean {
  const value = text.normalize('NFKC')
  return /BFS|广度优先|中序|先序|后序|哈夫曼|循环队列/i.test(value)
    && /总(?:是)?(?:错|忘|漏)|老(?:是)?(?:错|忘|漏)|补(?:一)?下|补练|根据(?:我的)?学情|哪里薄弱|哪里不会/.test(value)
    && !/核对|第\s*\d+\s*步|边表|[A-Za-z]\s*[-—]\s*[A-Za-z]/.test(value)
}

function requestsExample(command: string) {
  const request = command.replace(/^(?:你)?(?:能不能|可不可以|能否|可以|能)?(?:你)?(?:给我|帮我|为我)?\s*/, '')
    .replace(/(?:可以吗|行吗|好吗|吗|吧)$/, '').trim()
  if (/^(?:再)?(?:画|绘制)(?:一下)?$/.test(request)) return true
  const subject = request.replace(/^(?:再)?(?:看看|看|画|绘制|展示|演示|来)\s*/, '')
    .replace(/^(?:一下\s*)?(?:一个|一张|一棵|个|张|棵)?\s*/, '')
    .replace(/(?:演示|一下)$/, '').trim()
  if (!subject) return false
  if (/^(?:分步演示|演算|图解|图示|图例|示意图|队列变化|图|(?:这|那)(?:张|个)图)$/.test(subject)) return true
  return /^(?:BFS|广度优先(?:遍历|搜索)?|哈夫曼(?:树|编码)?|循环队列)\s*(?:的?\s*(?:图解|图示|图例|示意图|图|分步演算|演算|队列变化))?$/i.test(subject)
    && (request !== subject || /图|演算|队列变化$/.test(subject))
}

export function exampleSubject(text: string): 'bfs' | 'huffman' | 'circular_queue' | undefined {
  const value = text.normalize('NFKC')
  if (/\bBFS\b|广度优先/i.test(value)) return 'bfs'
  if (/哈夫曼/.test(value)) return 'huffman'
  if (/循环队列/.test(value)) return 'circular_queue'
}

/** 学生在消息里直接给出边表并要求画图时，交给 Agent 提取参数。 */
export function explicitDrawing(text: string): boolean {
  const value = text.normalize('NFKC')
  const edges = value.match(/[A-Za-z]\s*[-–—~至到]\s*[A-Za-z]/g) ?? []
  if (!edges.length) return false
  return /画|绘制|演示|演算|画到|看图|看看图/.test(value)
}

export function conversationIntent(text: string): ConversationIntent {
  const phrase = text.normalize('NFKC').trim().replace(/[。！!？?]+$/, '')
  const command = phrase.replace(/^(?:请|麻烦)(?:你)?|^我想要?/, '').trim()
  if (/^(?:(?:帮我|给我)?(?:查找|查一下|查一查|查|搜|找|看看|看一下)(?:一下)?|参考).{0,8}(?:教材|参考资料|公开资料)/.test(command)) return 'reference'
  if (requestsExample(command)) return 'example'
  if (/^(?:再练(?:一)?(?:道)?题|再来一道练习题|来一道补练|做个补练)$/.test(command)) return 'practice'
  if (/^(?:继续(?:学习|做题|下一步|下一题|验证|独立验证)?|下一(?:题|道|步)|(?:给我|来|换|再来|再做|换成)(?:一)?(?:道|个|题|张)?(?:新题|题|图)(?:吧)?|开始(?:学习|做题|验证|练习)|进入(?:活动|练习|验证|独立验证)|确认(?:并开始)?|接着学|恢复学习|我准备好了)$/.test(command)) return 'next'
  if (/^(?:(?:教材|内容|这一段)?我?(?:已?读完|已?看完|读过)(?:了)?|(?:已|完成)阅读)(?:[，, ]*(?:继续|进入)(?:下一步|练习|验证|独立验证|学习)?)?$/.test(command)) return 'read'
  if (/^(?:提示(?:一下)?|(?:我)?(?:需要|想要|给我|能给我|来)一?(?:个|点)?提示(?:吗)?|帮我提示一下)$/.test(command)) return 'help'
  return 'question'
}

export function conversationAnswer(text: string, options: string[], fieldCount: number, numericFields = false): string | undefined {
  const value = text.normalize('NFKC').trim().replace(/[。！!]+$/, '')
  if (fieldCount) {
    const fields = value.replace(/^(?:我填|我写|(?:我的)?(?:答案|编码)(?:是|为|[:：])?)\s*/, '').split(/[\s,，、]+/)
    const pattern = numericFields ? /^[0-9]{1,2}$/ : /^[01]{1,16}$/
    if (fields.length === fieldCount && fields.every(field => pattern.test(field))) return fields.join(',')
    return
  }
  const option = value.match(/^(?:(?:我(?:觉得|选|选择|猜)|选(?:择)?|(?:我(?:的)?|正确)?答案)\s*(?:是|为|:)?\s*(?:选|选择)?)?\s*([A-D])(?:\s*(?:选项|项|吧|。))?$/i)?.[1]?.toUpperCase()
  return option && options.includes(option) ? option : undefined
}
