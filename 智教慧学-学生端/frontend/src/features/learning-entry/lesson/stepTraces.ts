export type StepRow = Record<string, unknown>

function intList(text: string): number[] {
  const items = text.split(/[\s,，、]+/).filter(Boolean).map(Number)
  if (items.length < 2 || items.length > 12 || items.some(value => !Number.isInteger(value) || value < -99 || value > 99)) {
    throw new Error('数组需要 2～12 个 -99 到 99 的整数。')
  }
  return items
}

function strList(text: string): string[] {
  const items = text.split(/[\s,，、]+/).filter(Boolean)
  if (!items.length || items.length > 12 || items.some(item => item.length > 120)) {
    throw new Error('列表需要 1～12 个非空元素。')
  }
  return items
}

export function parseIntList(text: string): number[] {
  return intList(text)
}

export function parseStringList(text: string): string[] {
  return strList(text)
}

export function parseOperations(text: string): (number | null)[] {
  const items = text.split(/[\s,，、]+/).filter(Boolean)
  if (!items.length || items.length > 12) throw new Error('操作序列需要 1～12 项。')
  return items.map(raw => {
    const token = raw.trim().toLowerCase()
    if (['dequeue', 'deque', 'out', 'null', 'none', '出队', '空'].includes(token)) return null
    const value = Number(token.replace(/^enqueue[:=]/, '').replace(/^in[:=]/, ''))
    if (!Number.isInteger(value)) throw new Error('队列操作只接受整数入队或「出队」/null。')
    return value
  })
}

export function parseStackOperations(text: string): string[] {
  const items = text.split(/[\s,，、]+/).filter(Boolean)
  if (!items.length || items.length > 12) throw new Error('栈操作需要 1～12 项。')
  return items.map(raw => {
    const token = raw.trim().replace(/：/g, ':').toLowerCase()
    if (['pop', '出栈', '退栈'].includes(token)) return 'pop'
    if (token.startsWith('push') || token.startsWith('入栈')) {
      const label = token.replace(/^push/, '').replace(/^入栈/, '').replace(/^[:=]/, '').trim().toUpperCase()
      if (!label) throw new Error('push 需要标签。')
      return `push:${label}`
    }
    throw new Error('栈操作只接受 push:<标签> 或 pop。')
  })
}

export function parseSequentialOperations(text: string): string[] {
  const items = text.split(/[\s,，、]+/).filter(Boolean)
  if (items.length > 12) throw new Error('操作项最多 12 个。')
  return items
}

export function binarySearchSteps(values: number[], target: number): StepRow[] {
  if (values.length < 2 || values.length > 12 || values.some(value => !Number.isInteger(value) || value < -99 || value > 99)) {
    throw new Error('折半查找需要 2～12 个整数。')
  }
  if (!Number.isInteger(target) || target < -99 || target > 99) throw new Error('目标值需要 -99 到 99 的整数。')
  if (values.some((value, index) => index > 0 && values[index - 1]! > value)) {
    throw new Error('折半查找需要非降序数组。')
  }
  let low = 0
  let high = values.length - 1
  const steps: StepRow[] = []
  while (low <= high) {
    const mid = Math.floor((low + high) / 2)
    const value = values[mid]!
    const relation = value === target ? '等于目标，查找成功' : value < target ? '小于目标，丢弃左半区' : '大于目标，丢弃右半区'
    steps.push({
      number: steps.length + 1, low, high, mid, value, found: value === target,
      text: `当前区间 [${low},${high}]，mid=${mid}，比较 ${value}：${relation}。`,
    })
    if (value === target) return steps
    if (value < target) low = mid + 1
    else high = mid - 1
  }
  steps.push({
    number: steps.length + 1, low, high, mid: null, value: null, found: false,
    text: '区间为空，目标不在数组中。',
  })
  return steps
}

export function stackSteps(operations: string[]): StepRow[] {
  const stack: string[] = []
  const steps: StepRow[] = []
  for (const [index, raw] of operations.entries()) {
    const original = String(raw).trim().replace(/：/g, ':')
    const op = original.toLowerCase()
    let text = ''
    let popped: string | null = null
    if (op.startsWith('push:')) {
      const label = original.split(':').slice(1).join(':').trim()
      stack.push(label)
      text = `入栈 ${label}，当前栈顶是 ${label}，栈=${JSON.stringify(stack)}`
    } else if (op === 'pop') {
      if (!stack.length) text = '栈空，跳过出栈'
      else {
        popped = stack.pop()!
        text = `出栈 ${popped}，栈=${JSON.stringify(stack)}`
      }
    } else throw new Error('栈操作只接受 push:<标签> 或 pop')
    steps.push({
      number: index + 1, text, stack: [...stack], popped,
      top: stack.length ? stack[stack.length - 1] : null,
    })
  }
  return steps
}

export function queueSteps(operations: (number | null)[]): StepRow[] {
  const queue: number[] = []
  const steps: StepRow[] = []
  for (const [index, value] of operations.entries()) {
    let removed: number | null = null
    let text = ''
    if (value !== null) {
      queue.push(value)
      text = `把 ${value} 加入队尾。`
    } else if (queue.length) {
      removed = queue.shift()!
      text = `从队首移出 ${removed}。`
    } else text = '队空，跳过出队。'
    steps.push({ number: index + 1, text, queue: [...queue], removed })
  }
  return steps
}

export function circularQueueSteps(capacity: number, operations: (number | null)[]): StepRow[] {
  if (!Number.isInteger(capacity) || capacity < 2 || capacity > 9) throw new Error('循环队列容量需要 2～9 的整数。')
  const slots: (number | null)[] = Array(capacity).fill(null)
  let front = 0
  let rear = 0
  let count = 0
  const steps: StepRow[] = []
  for (const [index, value] of operations.entries()) {
    let text = ''
    if (value === null) {
      if (!count) text = '队空，跳过出队。'
      else {
        text = `从下标 ${front} 移出 ${slots[front]}，队头下标向前移动。`
        slots[front] = null
        front = (front + 1) % capacity
        count -= 1
      }
    } else if (count === capacity) text = `队满，跳过入队 ${value}。`
    else {
      text = `在下标 ${rear} 写入 ${value}，下一写入位置向前移动。`
      slots[rear] = value
      rear = (rear + 1) % capacity
      count += 1
    }
    steps.push({ number: index + 1, text, front, rear, count, slots: [...slots] })
  }
  return steps
}

export function linkedListSteps(values: string[]): StepRow[] {
  return values.map(value => ({
    text: `访问 ${value}，沿 next 继续。`, list_values: [...values], active_index: values.indexOf(value),
  }))
}

export function doublyLinkedSteps(values: string[], operation: 'insert_after' | 'delete',
  target: string, newValue = ''): StepRow[] {
  const nodes = [...values]
  if (!nodes.length) throw new Error('双链表至少需要一个节点。')
  if (!nodes.includes(target)) throw new Error('目标节点不在链表中。')
  const index = nodes.indexOf(target)
  let updates: string[] = []
  let after: string[] = []
  let action = ''
  if (operation === 'insert_after') {
    if (!newValue) throw new Error('插入操作需要新节点值。')
    if (nodes.includes(newValue)) throw new Error('插入值已经在链表中。')
    const following = index + 1 < nodes.length ? nodes[index + 1] : null
    updates = [`${target}.next=${newValue}`, `${newValue}.prev=${target}`]
    if (following !== null) updates.push(`${newValue}.next=${following}`, `${following}.prev=${newValue}`)
    else updates.push(`${newValue}.next=NULL`)
    after = [...nodes.slice(0, index + 1), newValue, ...nodes.slice(index + 1)]
    action = `在 ${target} 后插入 ${newValue}`
  } else {
    if (nodes.length < 2) throw new Error('删除节点后链表不能为空。')
    const previous = index > 0 ? nodes[index - 1] : null
    const following = index + 1 < nodes.length ? nodes[index + 1] : null
    if (previous !== null && following !== null) {
      updates = [`${previous}.next=${following}`, `${following}.prev=${previous}`]
    } else if (previous !== null) updates = [`${previous}.next=NULL`]
    else updates = [`${following}.prev=NULL`]
    after = nodes.filter(item => item !== target)
    action = `删除 ${target}`
  }
  const steps: StepRow[] = updates.map((pointer, offset) => ({
    pointer, order: [...nodes], text: `第 ${offset + 1} 步更新：${pointer}`,
  }))
  steps.push({ pointer: '完成', order: after, text: `${action} 完成，当前链表：${after.join('↔')}。` })
  return steps
}

export function bubbleSortSteps(values: number[]): StepRow[] {
  const result = [...values]
  const steps: StepRow[] = [{
    pass: 0, values: [...result], moved: [],
    text: `初始数组：${result.join('、')}。`,
  }]
  for (let end = result.length - 1; end > 0; end -= 1) {
    let swapped = false
    for (let index = 0; index < end; index += 1) {
      if (result[index]! > result[index + 1]!) {
        ;[result[index], result[index + 1]] = [result[index + 1]!, result[index]!]
        swapped = true
      }
    }
    const number = result.length - end
    steps.push({
      pass: number, values: [...result], moved: [end],
      text: `第 ${number} 趟冒泡后：${result.join('、')}（第 ${end + 1} 位已定）。`,
    })
    if (!swapped) break
  }
  return steps
}

export function insertionSortSteps(values: number[]): StepRow[] {
  const result = [...values]
  const steps: StepRow[] = [{
    pass: 0, values: [...result], moved: [],
    text: `初始数组：${result.join('、')}。`,
  }]
  for (let index = 1; index < result.length; index += 1) {
    const key = result[index]!
    let position = index - 1
    while (position >= 0 && result[position]! > key) {
      result[position + 1] = result[position]!
      position -= 1
    }
    result[position + 1] = key
    const moved = Array.from({ length: index - position }, (_, offset) => position + 1 + offset)
    steps.push({
      pass: index, values: [...result], moved,
      text: `把 ${key} 插入到下标 ${position + 1}：${result.join('、')}。`,
    })
  }
  return steps
}

export function selectionSortSteps(values: number[]): StepRow[] {
  const result = [...values]
  const steps: StepRow[] = [{
    pass: 0, values: [...result], selected: null, swapped: false, pass_label: '第0趟',
    text: `初始数组：${result.join('、')}`,
  }]
  for (let start = 0; start < result.length - 1; start += 1) {
    let minimum = start
    for (let index = start + 1; index < result.length; index += 1) {
      if (result[index]! < result[minimum]!) minimum = index
    }
    const swapped = minimum !== start
    if (swapped) [result[start], result[minimum]] = [result[minimum]!, result[start]!]
    const pass = start + 1
    const text = swapped
      ? `第 ${pass} 趟选最小元素后交换：${result.join('、')}`
      : `第 ${pass} 趟最小值已在首位，无需交换：${result.join('、')}`
    steps.push({ pass, values: [...result], selected: minimum, swapped, pass_label: `第${pass}趟`, text })
  }
  return steps
}

export function shellSortSteps(values: number[]): StepRow[] {
  const result = [...values]
  let gap = Math.floor(result.length / 2)
  const steps: StepRow[] = [{ gap: result.length, values: [...result], text: `初始数组：${result.join('、')}。` }]
  while (gap > 0) {
    for (let index = gap; index < result.length; index += 1) {
      const current = result[index]!
      let position = index
      while (position >= gap && result[position - gap]! > current) {
        result[position] = result[position - gap]!
        position -= gap
      }
      result[position] = current
    }
    steps.push({ gap, values: [...result], text: `增量 ${gap} 的组内插入排序后：${result.join('、')}。` })
    gap = Math.floor(gap / 2)
  }
  return steps
}

export function binaryInsertSteps(values: number[]): StepRow[] {
  const result = [...values]
  const steps: StepRow[] = []
  for (let index = 1; index < result.length; index += 1) {
    const key = result[index]!
    let low = 0
    let high = index
    while (low < high) {
      const mid = Math.floor((low + high) / 2)
      if (key < result[mid]!) high = mid
      else low = mid + 1
    }
    result.splice(index, 1)
    result.splice(low, 0, key)
    steps.push({
      key, position: low, low: 0, high: index, values: [...result],
      text: `插入 ${key}：折半找到位置 ${low}，数组变为 ${result.join('、')}。`,
    })
  }
  return steps
}

export function heapSortSteps(values: number[]): StepRow[] {
  const result = [...values]
  const sift = (root: number, end: number) => {
    let current = root
    while (true) {
      const left = current * 2 + 1
      const right = left + 1
      let largest = current
      if (left <= end && result[left]! > result[largest]!) largest = left
      if (right <= end && result[right]! > result[largest]!) largest = right
      if (largest === current) break
      ;[result[current], result[largest]] = [result[largest]!, result[current]!]
      current = largest
    }
  }
  for (let root = Math.floor(result.length / 2) - 1; root >= 0; root -= 1) sift(root, result.length - 1)
  const steps: StepRow[] = [{
    phase: 'build', values: [...result], phase_label: '建堆', text: `建大根堆：${result.join('、')}`,
  }]
  let pass = 0
  for (let end = result.length - 1; end > 0; end -= 1) {
    pass += 1
    ;[result[0], result[end]] = [result[end]!, result[0]!]
    sift(0, end - 1)
    steps.push({
      phase: 'pass', values: [...result], phase_label: '排序',
      text: `第 ${pass} 趟取堆顶并调整：${result.join('、')}`,
    })
  }
  return steps
}

export function mergeSortSteps(values: number[]): StepRow[] {
  let result = [...values]
  const passes: StepRow[] = []
  let width = 1
  while (width < result.length) {
    const merged: number[] = []
    for (let start = 0; start < result.length; start += 2 * width) {
      const left = result.slice(start, start + width)
      const right = result.slice(start + width, start + 2 * width)
      let i = 0
      let j = 0
      while (i < left.length || j < right.length) {
        if (j >= right.length || (i < left.length && left[i]! <= right[j]!)) merged.push(left[i++]!)
        else merged.push(right[j++]!)
      }
    }
    result = merged
    passes.push({ pass: passes.length + 1, values: [...result], pass_label: `第${passes.length + 1}趟` })
    width *= 2
  }
  return passes.map(row => ({ ...row, text: `第 ${row.pass} 趟归并：${(row.values as number[]).join('、')}` }))
}

export function radixSortSteps(values: number[]): StepRow[] {
  const result = [...values]
  const digits = Math.max(0, ...result.map(value => String(Math.abs(value)).length))
  const passes: StepRow[] = []
  for (let place = 0; place < digits; place += 1) {
    const buckets: number[][] = Array.from({ length: 10 }, () => [])
    for (const value of result) {
      const bucket = Math.floor(value / 10 ** place) % 10
      buckets[(bucket + 10) % 10]!.push(value)
    }
    result.splice(0, result.length, ...buckets.flat())
    passes.push({ pass: passes.length + 1, values: [...result], pass_label: `第${passes.length + 1}趟` })
  }
  const labels = ['个位', '十位', '百位']
  return passes.map(row => {
    const digit = labels[Number(row.pass) - 1] ?? `第${row.pass}位`
    return {
      ...row, digit_label: digit,
      text: `第 ${row.pass} 趟按${digit}分配收集：${(row.values as number[]).join('、')}`,
    }
  })
}

export function complexityGrowthSteps(sizes: number[]): StepRow[] {
  if (!sizes.length || sizes.some(size => !Number.isInteger(size) || size < 2 || size > 99)) {
    throw new Error('复杂度对照需要 2～99 之间的输入规模，如 8, 16, 32。')
  }
  const round4 = (value: number) => Math.round(value * 10000) / 10000
  const classes: [string, string, (n: number) => number][] = [
    ['log₂ n', 'O(log n)', n => round4(Math.log2(n))],
    ['n', 'O(n)', n => n],
    ['n log₂ n', 'O(n log n)', n => round4(n * Math.log2(n))],
    ['n²', 'O(n²)', n => n * n],
  ]
  return sizes.map(size => {
    const counts = classes.map(([name, order, fn]) => ({ name, order, count: fn(size) }))
    return {
      n: size, counts,
      text: `n=${size}：${counts.map(item => `${item.order}≈${item.count}`).join('，')}。`,
    }
  })
}

export function lineForStep(template: string, step: StepRow): number | null {
  const text = String(step.text ?? '')
  if (template === 'binary_search') {
    if (text.includes('查找成功')) return 3
    if (text.includes('丢弃左半区')) return 4
    if (text.includes('丢弃右半区')) return 5
    if (text.includes('区间为空')) return 6
    return text.includes('mid=') ? 2 : 0
  }
  if (template === 'stack') {
    if (text.includes('入栈')) return 1
    if (text.includes('出栈')) return 3
    return 0
  }
  if (template === 'queue') return text.includes('移出') || text.includes('出队') ? 2 : 1
  if (template === 'circular_queue') {
    if (text.includes('队满')) return 1
    if (text.includes('队空')) return 3
    if (text.includes('移出')) return 4
    return 2
  }
  if (template === 'linked_list') return text.includes('访问') ? 2 : 1
  if (template === 'doubly_linked') return 0
  if (template === 'heap_sort') return text.includes('建大根堆') ? 0 : 2
  if (['bubble_sort', 'insertion_sort', 'selection_sort'].includes(template)) {
    if (text.includes('初始')) return 0
    return 2
  }
  if (template === 'shell_sort') return 2
  if (template === 'binary_insert') return 1
  if (template === 'merge_sort_full') return 2
  if (template === 'radix_sort_full') return 1
  if (template === 'complexity_growth') return 0
  return null
}
