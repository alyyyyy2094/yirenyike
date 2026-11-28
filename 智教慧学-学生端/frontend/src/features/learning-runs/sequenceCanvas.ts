export const sequenceKinds = {
  array: '数组',
  linked_list: '单链表',
  stack: '栈',
  queue: '普通队列',
  circular_queue: '循环队列',
  weights: '哈夫曼',
  string: 'KMP',
} as const

export type SequenceKind = keyof typeof sequenceKinds
