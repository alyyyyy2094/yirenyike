/**
 * 技能树状态机纯函数测试（node 环境，无 jsdom）。
 * 口径锁定：解锁线 0.7 与染色绿档同线；依赖/前提边 source=前置→target=依赖方；
 * 锁定只作用于未学节点；前置环宁解锁勿假锁；自环跳过；章节节点不参与。
 */
import { describe, expect, it } from 'vitest'
import {
  computeSkillStates,
  skillStateSummary,
  unlockedUnlearned,
  computeSkillTreeLayout,
  computeChapterRootNames,
  chapterOrderOf,
  compareSectionRank,
  type SkillNodeState,
} from '../skillTree'
import type { GraphData, GraphEdge, GraphNode } from '@/api/knowledge'

function node(id: string, name: string, mastery: number | null, type = 'Concept',
              confidence: GraphNode['mastery_confidence'] = mastery == null ? null : 'high'): GraphNode {
  return { id, name, type, description: '', degree: 1, mastery, mastery_confidence: confidence }
}

function edge(source: string, target: string, rel = '依赖'): GraphEdge {
  return { source, target, relationship_name: rel }
}

function graph(nodes: GraphNode[], edges: GraphEdge[]): GraphData {
  return {
    nodes,
    edges,
    stats: {
      total_nodes: nodes.length,
      total_edges: edges.length,
      node_types: {},
    },
  }
}

const layerOf = (layout: ReturnType<typeof computeSkillTreeLayout>, id: string) => {
  // 同层节点 y 相同：以 y 反推层（布局输出只有坐标）
  const y = layout.positions.get(id)!.y
  return [...new Set([...layout.positions.values()].map(p => p.y))].sort((a, b) => a - b).indexOf(y)
}

const stateOf = (states: Map<string, { state: SkillNodeState; missing: string[] }>, id: string) =>
  states.get(id)!.state

describe('computeSkillStates', () => {
  // 2026-10-12 拍板修订：锁定只由跨章前置决定——同章前置不参与锁定（章内先后由
  // 教材顺序保证），任一端未挂接按跨章处理。跨章场景用 chapterName 构造。
  const ch = (n: GraphNode, chapter: string) => ({ ...n, chapterName: chapter })

  it('跨章前置未达标 → 锁定，且 missing 记录前置名；同章段不锁', () => {
    const nodes = [
      ch(node('a', '数组', 0.9), '第1章 绪论'),
      ch(node('b', '栈', null), '第2章 线性表'),
      ch(node('c', '队列', null), '第2章 线性表'),
      ch(node('d', '循环队列', null), '第4章 串、数组和广义表'),
    ]
    const edges = [edge('a', 'b'), edge('b', 'c'), edge('c', 'd')]
    const states = computeSkillStates(nodes, edges)
    expect(stateOf(states, 'b')).toBe('unlocked') // 前置 a 已 0.9 ≥ 0.7（跨章）
    expect(stateOf(states, 'c')).toBe('unlocked') // 前置 b 未学但同章（2→2）→ 不锁
    expect(stateOf(states, 'd')).toBe('locked') // 前置 c 未学且跨章（2→4）→ 锁
    expect(states.get('d')!.missing).toEqual(['队列'])
  })

  it('同章前置不参与锁定（章内先后由教材顺序保证）；跨章仍锁', () => {
    const nodes = [
      ch(node('a', '栈', null), '第3章 栈和队列'),
      ch(node('b', '队列', null), '第3章 栈和队列'),
      ch(node('p', '线性表', null), '第2章 线性表'),
      ch(node('q', '哈希表', null), '第7章 查找'),
    ]
    const edges = [edge('a', 'b'), edge('p', 'q')]
    const states = computeSkillStates(nodes, edges)
    expect(stateOf(states, 'b')).toBe('unlocked') // a 未学但同章 → 不锁
    expect(stateOf(states, 'q')).toBe('locked') // p 未学且跨章（2→7）→ 锁
    expect(states.get('q')!.missing).toEqual(['线性表'])
  })

  it('任一端无章归属（未挂接）按跨章处理，保守保留锁定', () => {
    const nodes = [node('a', '孤儿前置', null), ch(node('b', '后继', null), '第2章 线性表')]
    const edges = [edge('a', 'b')]
    const states = computeSkillStates(nodes, edges)
    expect(stateOf(states, 'b')).toBe('locked')
  })

  it('解锁线与绿档同线（0.7）：0.69 锁 / 0.70 解', () => {
    const nodes = [
      ch(node('a', '前置', 0.69), '第1章 绪论'), ch(node('b', '后继', null), '第2章 线性表'),
      ch(node('a2', '前置2', 0.7), '第1章 绪论'), ch(node('b2', '后继2', null), '第2章 线性表'),
    ]
    const edges = [edge('a', 'b'), edge('a2', 'b2')]
    const states = computeSkillStates(nodes, edges)
    expect(stateOf(states, 'b')).toBe('locked')
    expect(stateOf(states, 'b2')).toBe('unlocked')
  })

  it('置信不足（low）不进入已掌握，也不解锁后继；medium 才解锁', () => {
    const nodes = [
      ch(node('a', '低置信前置', 0.8, 'Concept', 'low'), '第1章 绪论'),
      ch(node('b', '后继', null), '第2章 线性表'),
      ch(node('c', '中置信前置', 0.8, 'Concept', 'medium'), '第1章 绪论'),
      ch(node('d', '后继2', null), '第2章 线性表'),
    ]
    const edges = [edge('a', 'b'), edge('c', 'd')]
    const states = computeSkillStates(nodes, edges)
    expect(stateOf(states, 'a')).toBe('learning') // 0.8 但只有 low，不算已掌握
    expect(stateOf(states, 'b')).toBe('locked')
    expect(states.get('b')!.missing).toEqual(['低置信前置'])
    expect(stateOf(states, 'c')).toBe('mastered')
    expect(stateOf(states, 'd')).toBe('unlocked')
  })

  it('进行中/已掌握不被锁（锁定只作用于未学节点）', () => {
    const nodes = [
      ch(node('a', '前置', null), '第1章 绪论'),
      ch(node('b', '在学', 0.3), '第2章 线性表'),
      ch(node('c', '已会', 0.8), '第2章 线性表'),
    ]
    const edges = [edge('a', 'b'), edge('a', 'c')]
    const states = computeSkillStates(nodes, edges)
    expect(stateOf(states, 'b')).toBe('learning')
    expect(stateOf(states, 'c')).toBe('mastered')
  })

  it('前置环宁解锁勿假锁（环内未学节点不锁，可先练）', () => {
    const nodes = [
      ch(node('x', 'X', null), '第2章 线性表'),
      ch(node('y', 'Y', null), '第2章 线性表'),
      ch(node('p', 'P', null), '第1章 绪论'),
      ch(node('z', 'Z', null), '第3章 栈和队列'),
    ]
    const edges = [edge('x', 'y'), edge('y', 'x'), edge('p', 'x'), edge('x', 'z')]
    const states = computeSkillStates(nodes, edges)
    expect(stateOf(states, 'x')).toBe('unlocked')
    expect(stateOf(states, 'y')).toBe('unlocked')
    // 环外后继仍由真实掌握度决定（环内未掌握 → z 锁定）
    expect(stateOf(states, 'z')).toBe('locked')
  })

  it('自环边跳过，不把自己锁死', () => {
    const nodes = [node('a', '自引用', null)]
    const edges = [edge('a', 'a')]
    const states = computeSkillStates(nodes, edges)
    expect(stateOf(states, 'a')).toBe('unlocked')
  })

  it('章节节点不参与四态；"前提"边与"依赖"同口径', () => {
    const nodes = [
      node('ch', '第3章', null, 'Chapter'),
      ch(node('a', '前置点', 0.8), '第1章 绪论'),
      ch(node('b', '后继点', null), '第3章 栈和队列'),
    ]
    const edges = [edge('a', 'b', '前提')]
    const states = computeSkillStates(nodes, edges)
    expect(states.has('ch')).toBe(false)
    expect(stateOf(states, 'b')).toBe('unlocked')
  })

  it('关系名两侧空白容忍（与前置链路同款 trim）', () => {
    const nodes = [
      ch(node('a', '前置', null), '第1章 绪论'),
      ch(node('b', '后继', null), '第2章 线性表'),
    ]
    const edges = [edge('a', 'b', ' 依赖 ')]
    const states = computeSkillStates(nodes, edges)
    expect(stateOf(states, 'b')).toBe('locked')
  })
})

describe('unlockedUnlearned / skillStateSummary', () => {
  it('可学清单只含 unlocked，中文名序稳定', () => {
    const ch = (n: GraphNode, chapter: string) => ({ ...n, chapterName: chapter })
    const nodes = [
      ch(node('a', '队列', 0.9), '第3章 栈和队列'),
      ch(node('b', '栈', null), '第3章 栈和队列'),
      ch(node('c', '二叉树', null), '第5章 树和二叉树'),
      ch(node('d', '哈希表', 0.2), '第7章 查找'),
      ch(node('e', 'AVL', null), '第7章 查找'),
    ]
    const edges = [edge('b', 'e')] // AVL 前置"栈"未学且跨章（3→7）→ 锁定
    const states = computeSkillStates(nodes, edges)
    const list = unlockedUnlearned(states, nodes)
    expect(list.map((n) => n.name)).toEqual(['二叉树', '栈']) // zh-CN 音序：二<栈
    const summary = skillStateSummary(states)
    expect(summary).toEqual({ locked: 1, unlocked: 2, learning: 1, mastered: 1 })
  })
})

describe('computeSkillTreeLayout（M2 章序锚定布局，2026-10-12 拍板修订）', () => {
  const chNode = (id: string, name: string, chapter: string | null) => ({
    ...node(id, name, null),
    chapterName: chapter ?? undefined,
  })

  it('按「第N章」编号分层：第1章在上，第2章在下，层号随章序递增', () => {
    const data = graph(
      [chNode('a', '数据元素', '第1章 绪论'), chNode('b', '顺序表', '第2章 线性表'), chNode('c', '栈', '第3章 栈和队列')],
      [], // 零依赖边——层深不再由依赖链决定
    )
    const layout = computeSkillTreeLayout(data)
    expect(layout.layerCount).toBe(3)
    expect(layerOf(layout, 'a')).toBe(0)
    expect(layerOf(layout, 'b')).toBe(1)
    expect(layerOf(layout, 'c')).toBe(2)
    expect(layout.layerLabels.map(l => l.count)).toEqual([1, 1, 1])
  })

  it('无编号章（笔记/结语）排在编号章之后，同按名字序稳定', () => {
    const data = graph(
      [
        chNode('n1', '笔记甲', '我的排序笔记'),
        chNode('n2', '笔记乙', '结语：数据结构的知识脉络'),
        chNode('c8', '第八章概念', '第8章 排序'),
      ],
      [],
    )
    const layout = computeSkillTreeLayout(data)
    expect(layout.layerCount).toBe(3)
    expect(layerOf(layout, 'c8')).toBe(0) // 第8章编号章在前
    expect(layerOf(layout, 'n2')).toBe(1) // 无编号章靠后（名字序：结语 jié < 我的 wǒ）
    expect(layerOf(layout, 'n1')).toBe(2)
  })

  it('未挂接章的知识点恒排最后', () => {
    const data = graph(
      [chNode('u', '孤儿点', null), chNode('a', '第一章点', '第1章 绪论')],
      [],
    )
    const layout = computeSkillTreeLayout(data)
    expect(layerOf(layout, 'a')).toBe(0)
    expect(layerOf(layout, 'u')).toBe(1)
    expect(layout.layerLabels[1].title).toContain('未挂接知识点')
  })

  it('层内同章按名字音序网格排布；同章知识点同一层', () => {
    const data = graph(
      [chNode('a', '阿一', '第1章 绪论'), chNode('b', '波二', '第1章 绪论'), chNode('c', '次三', '第1章 绪论')],
      [],
    )
    const layout = computeSkillTreeLayout(data)
    expect(layout.layerCount).toBe(1)
    const xs = new Map([...layout.positions].map(([id, p]) => [id, p.x]))
    expect(xs.get('a')!).toBeLessThan(xs.get('b')!)
    expect(xs.get('b')!).toBeLessThan(xs.get('c')!)
    const ys = new Set([...layout.positions.values()].map(p => p.y))
    expect(ys.size).toBe(1)
    expect(layout.layerLabels[0].title).toBe('第1章 绪论 · 3 点')
  })

  it('超过列上限折行（层带多行）；跨章依赖边不影响层深（解锁判定另算）', () => {
    const nodes = Array.from({ length: 20 }, (_, i) => chNode(`n${i}`, `点${i}`, '第1章 绪论'))
    const data = graph(nodes, [edge(nodes[0].id, nodes[19].id)])
    const layout = computeSkillTreeLayout(data)
    expect(layout.layerCount).toBe(1)
    const ys = new Set([...layout.positions.values()].map(p => p.y))
    expect(ys.size).toBe(2) // 20 / 12 列 → 2 行
  })

  it('层标签 y 位于行带首行；章节点不参与布局；空图零层', () => {
    const data = graph(
      [node('ch', '第1章', null, 'Chapter'), chNode('a', '阿一', '第1章 绪论')],
      [],
    )
    const layout = computeSkillTreeLayout(data)
    expect(layout.positions.has('ch')).toBe(false)
    expect(layout.layerCount).toBe(1)
    expect(computeSkillTreeLayout(graph([], [])).layerCount).toBe(0)
    const labelY = layout.layerLabels[0].y
    expect(layout.positions.get('a')!.y).toBeGreaterThan(labelY - 1) // 首行中心与标签同带
  })

  it('chapterOrderOf：编号提取与无编号兜底', () => {
    expect(chapterOrderOf('第3章 栈和队列')).toBe(3)
    expect(chapterOrderOf('第12章 陶汰')).toBe(12)
    expect(chapterOrderOf('结语：数据结构的知识脉络')).toBe(Number.MAX_SAFE_INTEGER)
    expect(chapterOrderOf('哈希冲突处理笔记')).toBe(Number.MAX_SAFE_INTEGER)
  })

  it('chapterOrderOf：数字开头子章名取首段编号（可学清单组名是子章级）', () => {
    expect(chapterOrderOf('1.1 数据结构的基本概念')).toBe(1)
    expect(chapterOrderOf('5.6 哈夫曼树与哈夫曼编码')).toBe(5)
    // 子章组回到所属章的序位：1.1 排在"第2章"前（修前全部子章组垫底）
    expect(chapterOrderOf('1.1 数据结构的基本概念')).toBeLessThan(chapterOrderOf('第2章 线性表'))
    // 无编号章仍在编号章之后
    expect(chapterOrderOf('我的排序笔记')).toBeGreaterThan(chapterOrderOf('第8章 排序'))
  })

  it('compareSectionRank：小节按教材编号排序，缺省小节排最前', () => {
    const ordered = ['1.4 时间复杂度', '1.1 数据结构的基本概念', '1.3 算法及其特性', '1.5 空间复杂度', '1.2 逻辑结构与存储结构']
      .sort(compareSectionRank)
    expect(ordered).toEqual([
      '1.1 数据结构的基本概念',
      '1.2 逻辑结构与存储结构',
      '1.3 算法及其特性',
      '1.4 时间复杂度',
      '1.5 空间复杂度',
    ])
    expect(compareSectionRank('1.10 扩展', '1.2 基础')).toBeGreaterThan(0)
    expect(compareSectionRank(undefined, '1.1 数据结构')).toBeLessThan(0)
  })
})

describe('computeSkillTreeLayout 层内小节分组（2026-10-14 降噪）', () => {
  const secNode = (id: string, name: string, chapter: string, section: string | undefined, mastery: number | null = null) => ({
    ...node(id, name, mastery),
    chapterName: chapter,
    ...(section !== undefined ? { skillSection: section } : {}),
  })

  it('章头直挂组（空节名）最前，编号小节按编号升序，组内保持音序', () => {
    const data = graph(
      [
        secNode('s2a', '丙', '第5章 树', '5.2 哈夫曼树'),
        secNode('head', '甲', '第5章 树', ''),
        secNode('s1b', '乙', '第5章 树', '5.1 树的定义'),
        secNode('s1a', '丁', '第5章 树', '5.1 树的定义'),
      ],
      [],
    )
    const layout = computeSkillTreeLayout(data)
    const order = [...layout.positions.entries()]
      .sort((p1, p2) => p1[1].y - p2[1].y || p1[1].x - p2[1].x)
      .map(([id]) => id)
    expect(order).toEqual(['head', 's1a', 's1b', 's2a'])
  })

  it('同小节相关概念聚拢成段（同组相邻，不再被音序打散）', () => {
    const data = graph(
      [
        secNode('bst', '二叉排序树', '第5章 树', '5.4 二叉排序树'),
        secNode('x', '线索二叉树', '第5章 树', '5.5 线索二叉树'),
        secNode('bt', '二叉树', '第5章 树', '5.1 二叉树的定义'),
        secNode('bst2', 'BST删除', '第5章 树', '5.4 二叉排序树'),
      ],
      [],
    )
    const layout = computeSkillTreeLayout(data)
    const order = [...layout.positions.entries()]
      .sort((p1, p2) => p1[1].y - p2[1].y || p1[1].x - p2[1].x)
      .map(([id]) => id)
    // 5.1 二叉树 → 5.4 两点相邻 → 5.5（音序只在组内生效）
    expect(order).toEqual(['bt', 'bst', 'bst2', 'x'])
  })

  it('层标签带已掌握数（≥0.7 与解锁线同线），未学与进行中不计入', () => {
    const data = graph(
      [
        secNode('a', '阿一', '第1章 绪论', undefined, 0.8),
        secNode('b', '波二', '第1章 绪论', undefined, 0.7),
        secNode('c', '次三', '第1章 绪论', undefined, 0.5),
        secNode('d', '第四', '第1章 绪论', undefined, null),
      ],
      [],
    )
    const layout = computeSkillTreeLayout(data)
    expect(layout.layerLabels[0].count).toBe(4)
    expect(layout.layerLabels[0].mastered).toBe(2)
  })
})

describe('computeChapterRootNames（小节组注入的章树上溯）', () => {
  it('小节归到根章直接子章；主章深度 0、小节随层级加深；根章自身 root=自身', () => {
    const nodes = [
      node('root', '数据结构', null, 'Chapter'),
      node('c5', '第5章 树', null, 'Chapter'),
      node('s51', '5.1 树的定义', null, 'Chapter'),
      node('s56', '5.6 哈夫曼树', null, 'Chapter'),
    ]
    const edges = [
      edge('root', 'c5', '包含'),
      edge('c5', 's51', '包含'),
      edge('c5', 's56', '包含'),
    ]
    const roots = computeChapterRootNames(nodes, edges)
    expect(roots.get('root')).toEqual({ root: '数据结构', depth: 0 })
    expect(roots.get('c5')).toEqual({ root: '第5章 树', depth: 0 })
    expect(roots.get('s51')).toEqual({ root: '第5章 树', depth: 1 })
    expect(roots.get('s56')).toEqual({ root: '第5章 树', depth: 1 })
  })

  it('章树防环：环上章归入环内碰到的首个根，不无限上溯', () => {
    const nodes = [
      node('a', '章甲', null, 'Chapter'),
      node('b', '章乙', null, 'Chapter'),
    ]
    const edges = [edge('a', 'b', '包含'), edge('b', 'a', '包含')]
    const roots = computeChapterRootNames(nodes, edges)
    expect(roots.get('a')).toBeDefined()
    expect(roots.get('b')).toBeDefined()
  })
})

// ── 学习路径生成（computePrereqPath）────
import { computePrereqPath, PREREQ_PATH_CAP } from '../skillTree'

describe('computePrereqPath 补齐路径', () => {
  it('前置排在后继前，不能用章节序或名字覆盖实际依赖方向', () => {
    const nodes = [
      { ...node('a', '阿目标', null), chapterName: '第1章' },
      { ...node('z', '最后置的前置', null), chapterName: '第8章' },
      { ...node('m', '已掌握中间点', 0.9), chapterName: '第3章' },
    ]
    const path = computePrereqPath('a', nodes, [edge('z', 'm'), edge('m', 'a')])
    expect(path.stops.map(s => s.node.id)).toEqual(['z', 'a'])
    expect(path.total).toBe(3)
    expect(path.totalInClosure).toBe(2)
  })

  it('单向连接的两个环分两站，先修环先练，不把所有环节点合并', () => {
    const nodes = ['a', 'b', 'c', 'd', 't'].map(id => node(id, id, null))
    const path = computePrereqPath('t', nodes, [edge('a', 'b'), edge('b', 'a'), edge('b', 'c'), edge('c', 'd'), edge('d', 'c'), edge('d', 't')])
    expect(path.stops.map(s => (s.cycleMembers ?? [s.node]).map(n => n.id))).toEqual([['a', 'b'], ['c', 'd'], ['t']])
    nodes[0].mastery = 0.7
    const after = computePrereqPath('t', nodes, [edge('a', 'b'), edge('b', 'a'), edge('b', 'c'), edge('c', 'd'), edge('d', 'c'), edge('d', 't')])
    expect(after.stops[0].node.id).toBe('b')
    expect(after.totalInClosure).toBe(4)
  })

  it('菱形的全部分支必须完成，0.69不跳站，0.7才进入目标', () => {
    const nodes = [node('a', '基础', 0.7), node('b', '分支一', 0.7), node('c', '分支二', 0.69), node('t', '目标', null)]
    const edges = [edge('a', 'b'), edge('a', 'c'), edge('b', 't'), edge('c', 't'), edge('c', 't')]
    expect(computePrereqPath('t', nodes, edges).stops.map(s => s.node.id)).toEqual(['c', 't'])
    nodes[2].mastery = 0.7
    expect(computePrereqPath('t', nodes, edges).stops.map(s => s.node.id)).toEqual(['t'])
    nodes[3].mastery = 0.7
    expect(computePrereqPath('t', nodes, edges).stops).toEqual([])
  })
  // 章树：root→第1章→根概念；root→第2章→链表；root→第3章→树/红黑树
  // 依赖边：链表→栈→红黑树？——用教材化场景：
  //   递归(ch1) → 树(ch3)；树 → 红黑树经由 二叉排序树(ch3)
  //   顺序表(ch2) → 二叉排序树（跨章先修）
  function pathGraph() {
    const nodes = [
      node('root', '数据结构', null, 'Chapter'),
      node('c1', '第1章 绪论', null, 'Chapter'),
      node('c2', '第2章 线性表', null, 'Chapter'),
      node('c3', '第3章 树', null, 'Chapter'),
      node('rec', '递归', 0.8),            // 已掌握 → 应被剔除
      node('seq', '顺序表', 0.4),          // 进行中 → 保留
      node('bst', '二叉排序树', null),     // 未学
      node('rbt', '红黑树', null),         // 目标
    ]
    const edges = [
      edge('root', 'c1', '包含'), edge('root', 'c2', '包含'), edge('root', 'c3', '包含'),
      edge('c1', 'rec', '包含'), edge('c2', 'seq', '包含'), edge('c3', 'bst', '包含'), edge('c3', 'rbt', '包含'),
      edge('rec', 'bst', '依赖'),        // 递归 → 二叉排序树（已掌握前置）
      edge('seq', 'bst', '依赖'),        // 顺序表 → 二叉排序树（跨章进行中）
      edge('bst', 'rbt', '依赖'),        // 二叉排序树 → 红黑树（同章）
    ]
    return { nodes, edges }
  }

  it('闭包收集 + 已掌握剔除 + 章序排序，目标在路径中', () => {
    const { nodes, edges } = pathGraph()
    const path = computePrereqPath('rbt', nodes, edges)
    const names = path.stops.map((s) => s.node.name)
    // 递归(0.8 ≥0.7) 被剔除；顺序表(0.4 进行中)保留；目标在列
    expect(names).toContain('红黑树')
    expect(names).toContain('顺序表')
    expect(names).toContain('二叉排序树')
    expect(names).not.toContain('递归')
    // 站序：第2章顺序表 → 第3章二叉排序树 → 红黑树
    expect(names).toEqual(['顺序表', '二叉排序树', '红黑树'])
    expect(path.totalInClosure).toBe(3) // 闭包4个（含递归）- 已掌握1
    expect(path.truncated).toBe(0)
  })

  it('环成员归并同站', () => {
    const nodes = [
      node('t', '目标', null), node('x', '环甲', null), node('y', '环乙', null),
    ]
    const edges = [edge('x', 't'), edge('y', 'x'), edge('x', 'y')]
    const path = computePrereqPath('t', nodes, edges)
    // x、y 互指成环 → 归并为一站（y 为站节点，x 是环成员）
    expect(path.stops.length).toBe(2)
    const cyc = path.stops.find((s) => s.cycleMembers)
    expect(cyc?.cycleMembers?.map((n) => n.name).sort()).toEqual(['环乙', '环甲'])
  })

  it('无前置的目标 → 路径只有目标自己', () => {
    const nodes = [node('solo', '独点', null)]
    const path = computePrereqPath('solo', nodes, [])
    expect(path.stops.map((s) => s.node.name)).toEqual(['独点'])
  })

  it('章节节点目标与未知 id 返回空路径', () => {
    const nodes = [node('c', '第1章', null, 'Chapter')]
    expect(computePrereqPath('c', nodes, []).stops).toEqual([])
    expect(computePrereqPath('ghost', nodes, []).stops).toEqual([])
  })

  it('超上限截断如实上报', () => {
    // 链式 50 个前置（i ← i+1）
    const nodes = Array.from({ length: 51 }, (_, i) => node(`n${i}`, `点${i}`, null))
    const edges = Array.from({ length: 50 }, (_, i) => edge(`n${i}`, `n${i + 1}`))
    const path = computePrereqPath('n50', nodes, edges)
    expect(path.stops.length).toBe(PREREQ_PATH_CAP)
    expect(path.truncated).toBe(51 - PREREQ_PATH_CAP)
  })
})
