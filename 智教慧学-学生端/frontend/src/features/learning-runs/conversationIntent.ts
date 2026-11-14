export type ConversationIntent = 'reference' | 'example' | 'next' | 'practice' | 'read' | 'help' | 'question'

export function conversationIntent(text: string): ConversationIntent {
  const phrase = text.normalize('NFKC').trim().replace(/[。！!？?]+$/, '')
  const command = phrase.replace(/^(?:请|麻烦)(?:你)?|^(?:我想|我想要)/, '').trim()
  if (/^(?:(?:帮我|给我)?(?:查找|查一下|查一查|查|搜|找|看看|看一下)(?:一下)?|参考).{0,8}(?:教材|参考资料|公开资料)/.test(command)) return 'reference'
  if (/^(?:给我|帮我|给我看|我想看)?(?:看看|看一下|看|来个|画个|演示一下|演示)?(?:一个|一张|个)?(?:BFS\s*)?(?:演算|图示|图例|图|分步演示|队列变化)(?:演示|一下)?$/i.test(command)) return 'example'
  if (/^(?:再练(?:一)?(?:道)?题|再来一道练习题|来一道补练|做个补练)$/.test(command)) return 'practice'
  if (/^(?:继续(?:学习|做题|下一步|下一题|验证|独立验证)?|下一(?:题|道|步)|(?:给我|来|换|再来|再做|换成)(?:一)?(?:道|个|题|张)?(?:新题|题|图)(?:吧)?|开始(?:学习|做题|验证|练习)|进入(?:活动|练习|验证|独立验证)|确认(?:并开始)?|接着学|恢复学习|我准备好了)$/.test(command)) return 'next'
  if (/^(?:(?:教材|内容|这一段)?我?(?:已?读完|已?看完|读过)(?:了)?|(?:已|完成)阅读)(?:[，, ]*(?:继续|进入)(?:下一步|练习|验证|独立验证|学习)?)?$/.test(command)) return 'read'
  if (/^(?:提示(?:一下)?|(?:我)?(?:需要|想要|给我|能给我|来)一?(?:个|点)?提示(?:吗)?|帮我提示一下)$/.test(command)) return 'help'
  return 'question'
}

export function conversationAnswer(text: string, options: string[], fieldCount: number): string | undefined {
  const value = text.normalize('NFKC').trim().replace(/[。！!]+$/, '')
  if (fieldCount) {
    const fields = value.replace(/^(?:我填|我写|(?:我的)?(?:答案|编码)(?:是|为|[:：])?)\s*/, '').split(/[\s,，、]+/)
    if (fields.length === fieldCount && fields.every(field => /^[01]{1,16}$/.test(field))) return fields.join(',')
    return
  }
  const option = value.match(/^(?:(?:我(?:觉得|选|选择|猜)|选(?:择)?|(?:我(?:的)?|正确)?答案)\s*(?:是|为|:)?\s*(?:选|选择)?)?\s*([A-D])(?:\s*(?:选项|项|吧|。))?$/i)?.[1]?.toUpperCase()
  return option && options.includes(option) ? option : undefined
}
