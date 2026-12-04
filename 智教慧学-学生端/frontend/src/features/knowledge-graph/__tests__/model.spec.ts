import { describe, expect, it } from 'vitest'
import type { GraphEdge, GraphNode } from '@/api/knowledge'
import type { SkillTreeLayout } from '@/utils/skillTree'
import {
  buildChartNode, buildSkillLayerNodes, computeDependencyChain, computeLabelTier,
  computeSkillView, cullNameCandidates, edgeVisualStyle, getRelationColor,
  graphCoordinateSignature, masteryBandColor, MASTERY_BAND, waveSignature,
} from '../model'

function node(overrides: Partial<GraphNode> = {}): GraphNode {
  return {
    id: 'n1',
    name: '栈',
    type: 'Concept',
    description: '',
    degree: 2,
    mastery: null,
    ...overrides,
  }
}

function edge(source: string, target: string, relationship_name = '依赖'): GraphEdge {
  return { source, target, relationship_name }
}

describe('knowledge graph colors', () => {
  it('maps mastery to four documented bands', () => {
    expect(masteryBandColor(null)).toBe(MASTERY_BAND.none)
    expect(masteryBandColor(0.1)).toBe(MASTERY_BAND.weak)
    expect(masteryBandColor(0.3)).toBe(MASTERY_BAND.mid)
    expect(masteryBandColor(0.69)).toBe(MASTERY_BAND.mid)
    expect(masteryBandColor(0.7)).toBe(MASTERY_BAND.good)
  })

  it('keeps dependency color distinct from semantic relations', () => {
    expect(getRelationColor({ relationship_name: '依赖' })).toBe('#38BDF8')
    expect(getRelationColor({ relationship_name: '属于' })).toBe('#F59E0B')
    expect(getRelationColor({ relationship_name: '未知' })).toBe('#94A3B8')
  })
})

describe('knowledge graph labels and chain', () => {
  it('walks dependency and prerequisite edges upstream', () => {
    const chain = computeDependencyChain(
      [node({ id: 'A' }), node({ id: 'B' }), node({ id: 'C' })],
      [edge('B', 'A'), edge('C', 'B', '前提')],
      'A',
    )
    expect([...chain.nodeIds]).toEqual(['B', 'C'])
    expect([...chain.edgeKeys]).toEqual(['B->A:依赖', 'C->B:前提'])
  })

  it('returns no chain without a focus node', () => {
    const chain = computeDependencyChain([node()], [], null)
    expect(chain.nodeIds.size).toBe(0)
  })

  it('shows all labels on small graphs and hubs/weak/focus on large ones', () => {
    const small = computeLabelTier([node({ id: 'A' }), node({ id: 'B' })], 'A')
    expect([...small].sort()).toEqual(['A', 'B'])

    const nodes = Array.from({ length: 40 }, (_, index) =>
      node({ id: `N${index}`, degree: index, mastery: index === 35 ? 0.1 : 0.8 }))
    const tier = computeLabelTier(nodes, 'FOCUS')
    expect(tier.has('FOCUS')).toBe(true)
    expect(tier.has('N39')).toBe(true)
    expect(tier.has('N0')).toBe(false)
    expect(tier.has('N35')).toBe(true)
  })

  it('keeps the overlay cache signature sensitive to state counts', () => {
    expect(waveSignature(node())).toBe('na:2:0::0:0:0')
    expect(waveSignature(node({ mastery: 0.5, stuck_open: 2, review_due: 1 }))).toBe('0.5:2:0::2:0:1')
  })
})

describe('knowledge graph chart payload', () => {
  it('builds a normal two-line label with percent and name', () => {
    const payload = buildChartNode(node({ degree: 4 }), new Set(['n1']), {
      showLabels: true, showMasteryWave: false, textColor: '#fff',
    })
    expect(payload.symbolSize).toBe(32)
    expect(payload.itemStyle.color).not.toBe('rgba(15, 23, 42, 0.01)')
    expect(payload.label.show).toBe(true)
    expect(String(payload.label.formatter)).toContain('{pct|0%}')
    expect(String(payload.label.formatter)).toContain('{name|栈}')
  })

  it('uses transparent circles and theme text in wave mode', () => {
    const payload = buildChartNode(node({ mastery: 0.5, locked: true }), new Set(), {
      showLabels: true, showMasteryWave: true, textColor: '#cbd5e1',
    })
    expect(payload.symbol).toBe('circle')
    expect(payload.itemStyle.opacity).toBe(0.01)
    expect(String(payload.label.formatter)).toContain('🔒 栈')
    expect((payload.label.rich as any).pct.color).toBe('#cbd5e1')
  })

  it('builds skill layer labels with a left offset and progress stats', () => {
    const layout: SkillTreeLayout = {
      positions: new Map([['A', { x: 100, y: 20 }], ['B', { x: 200, y: 20 }]]),
      layerCount: 1,
      layerLabels: [{ y: 20, count: 2, mastered: 1, title: '第1章 · 2 点' }],
    }
    const nodes = buildSkillLayerNodes(layout, '#fff')
    expect(nodes).toHaveLength(1)
    expect(nodes[0].id).toBe('__skill_layer_0')
    expect(nodes[0].x).toBe(60)
    expect(nodes[0].rawNode).toBeUndefined()
  })

  it('computes a readable skill view instead of fitting the whole graph', () => {
    const view = computeSkillView(new Map([['A', { x: 0, y: 0 }], ['B', { x: 100, y: 100 }]]), 800, 600)
    expect(view).not.toBeNull()
    expect(view!.zoom).toBe(1)
    expect(view!.center[0]).toBeCloseTo(2.6667, 3)
    expect(view!.center[1]).toBeCloseTo(50, 3)
  })
})

describe('knowledge graph overlay helpers', () => {
  it('culls overlapping names while keeping the higher-priority candidate', () => {
    const culled = cullNameCandidates([
      { id: 'low', x: 100, y: 34, width: 80, priority: 2 },
      { id: 'high', x: 100, y: 34, width: 80, priority: 1 },
    ])
    expect([...culled]).toEqual(['low'])
  })

  it('changes the coordinate signature on position or zoom movement', () => {
    const positions = new Map<string, [number, number]>([['A', [10, 20]]])
    expect(graphCoordinateSignature(positions, 1)).toBe('A:20,40;@1')
    expect(graphCoordinateSignature(positions, 1.2)).not.toBe(graphCoordinateSignature(positions, 1))
  })

  it('grades structural, dependency and locked skill-tree edges', () => {
    const structural = edgeVisualStyle({ relationship_name: '包含' }, { skill: false, lockedTarget: false, allEdges: false })
    expect(structural.isStructural).toBe(true)
    expect(structural.baseWidth).toBe(1.2)

    const dependency = edgeVisualStyle({ relationship_name: '依赖' }, { skill: false, lockedTarget: false, allEdges: false })
    expect(dependency.isDependency).toBe(true)
    expect(dependency.baseWidth).toBe(2)

    const locked = edgeVisualStyle({ relationship_name: '依赖' }, { skill: true, lockedTarget: true, allEdges: false })
    expect(locked.color).toBe('#94A3B8')
    expect(locked.dashed).toBe('6 5')
  })
})
