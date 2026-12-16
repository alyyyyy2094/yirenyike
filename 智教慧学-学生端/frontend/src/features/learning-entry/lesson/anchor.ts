import type { Diagram } from './layout'

// 只在本回合唯一可验证的动作上建立回看入口。重复值和多动作句宁可不绑定。
export function matchFrame(scene: Diagram, sentence: string): number | undefined {
  const compact = sentence.replace(/\s+/g, '')
  const hits: number[] = []
  if (scene.kind === 'partition') {
    scene.frames.forEach((f, i) => {
      if (f.label === '枢轴归位' && /枢轴归位|枢轴放回|枢轴下标为/.test(compact)) hits.push(i)
      if (!i || !f.label.startsWith('写回')) return
      const hole = scene.frames[i - 1].slots.indexOf(null)
      const value = scene.values[f.slots[hole]!]
      const direction = f.label.includes('左') ? '左' : '右'
      const move = new RegExp('(?:^|[^0-9-])' + value + '[，,。]?填(?:入|到|回)' + direction + '(?:侧|坑|边)')
      if (move.test(compact) || compact.includes(f.note.replace(/\s+/g, ''))) hits.push(i)
    })
  } else if (scene.kind === 'traversal') {
    for (const [i, id] of scene.dfs.entries()) {
      if (compact.includes('访问' + id + '；当前路径')) hits.push(i)
    }
    for (const [i, id] of scene.bfs.entries()) {
      if (compact.includes(id + '出队并访问')) hits.push(i)
    }
  } else if (scene.kind === 'path') {
    scene.frames.forEach((f, i) => {
      if (f.selected && compact.includes('确定' + f.selected)) hits.push(i)
      if (f.selected && compact.includes('最短路径') && compact.includes(f.selected)) hits.push(i)
    })
  } else if (scene.kind === 'quicksort') {
    scene.frames.forEach((f, i) => {
      if (f.pivot !== undefined && compact.includes('枢轴' + f.pivot) && compact.includes('下标')) hits.push(i)
      if (f.label === '枢轴归位' && f.pivot_position !== undefined
        && compact.includes('枢轴') && compact.includes(String(f.pivot_position))) hits.push(i)
    })
  }
  return hits.length === 1 ? hits[0] : undefined
}
