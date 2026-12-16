export interface SequentialFrame {
  id: string
  text: string
  array: number[]
  moved: number[]
  addresses: number[]
}

function frame(array: number[], text: string, moved: number[], index: number): SequentialFrame {
  return {
    id: `s${index}`,
    text,
    array: [...array],
    moved: [...moved],
    addresses: array.map((_, position) => 1000 + 4 * position),
  }
}

/** 与后端 sequential_list_trace 同口径：位置从 1 起，地址是示意偏移。 */
export function sequentialListTrace(values: number[], operations: string[]): SequentialFrame[] {
  const array = values.map(value => Number(value))
  const frames = [frame(array, '初始顺序表：元素连续存放，按 0 开始的下标访问。', [], 0)]
  for (const raw of operations) {
    const op = String(raw).trim().replace(/：/g, ':').toLowerCase()
    const [name, ...rest] = op.split(':')
    let text = ''
    let moved: number[] = []
    if (name === 'insert' || name === '插入') {
      const index = Number.parseInt(rest[0], 10) - 1
      if (!Number.isInteger(index) || index < 0 || index > array.length) throw new Error('插入位置越界')
      array.splice(index, 0, Number.parseInt(rest[1], 10))
      moved = Array.from({ length: array.length - index }, (_, offset) => index + offset)
      text = `在第 ${index + 1} 位插入 ${rest[1]}：下标 ${index} 及之后后移一格。`
    } else if (name === 'delete' || name === '删除') {
      const index = Number.parseInt(rest[0], 10) - 1
      if (!Number.isInteger(index) || index < 0 || index >= array.length) throw new Error('删除位置越界')
      const removed = array.splice(index, 1)[0]
      moved = Array.from({ length: array.length - index }, (_, offset) => index + offset)
      text = `删除第 ${index + 1} 位元素 ${removed}：其后元素前移一格。`
    } else if (name === 'append' || name === '追加') {
      array.push(Number.parseInt(rest[0], 10))
      moved = [array.length - 1]
      text = `在表尾追加 ${rest[0]}。`
    } else if (name === 'get' || name === '访问') {
      const index = Number.parseInt(rest[0], 10) - 1
      if (!Number.isInteger(index) || index < 0 || index >= array.length) throw new Error('访问位置越界')
      moved = [index]
      text = `访问下标 ${index}：地址 ${1000 + 4 * index}，值 ${array[index]}。`
    } else {
      throw new Error('顺序表操作格式为 insert:位置:值、delete:位置、append:值 或 get:位置')
    }
    frames.push(frame(array, text, moved, frames.length))
  }
  return frames
}
