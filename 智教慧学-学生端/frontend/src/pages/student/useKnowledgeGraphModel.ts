import { computed, type Ref } from 'vue'
import type { RouteLocationNormalizedLoaded } from 'vue-router'
import { ElMessage } from 'element-plus'
import type { Course } from '@/api/practice'
import type { GraphData, GraphNode } from '@/api/knowledge'
import type { useKnowledgeStore } from '@/stores/knowledge'
import {
  chapterOrderOf,
  compareSectionRank,
  computeChapterRootNames,
  computeMainChapters,
  computeSkillStates,
  PREREQ_RELATIONS,
  skillStateSummary,
  unlockedUnlearned,
} from '@/utils/skillTree'
import { parseHierarchy, getVisibleData } from '@/utils/kgHierarchy'
import { chapterColorOf } from '@/constants/knowledgeColors'

type KnowledgeStore = ReturnType<typeof useKnowledgeStore>

interface KnowledgeGraphModelOptions {
  store: KnowledgeStore
  route: RouteLocationNormalizedLoaded
  courses: Ref<Course[]>
  selectedGraphId: Ref<number | null>
  drillPath: Ref<GraphNode[]>
  weakOnly: Ref<boolean>
  overviewMode: Ref<boolean>
  focusEssentials: Ref<boolean>
  focusNodeId: Ref<string | null>
  weakUnlearnedOnly: Ref<boolean>
  skillTreeMode: Ref<boolean>
  universeStats: Ref<{ shownRelations: number; scope: string }>
}

/**
 * 知识图谱页的派生模型：层级、技能树状态、当前视图数据和统计。
 *
 * 只读 store.graphData / 课程与路由；不改写业务数据，也不负责上传或删除。
 */
export function useKnowledgeGraphModel(options: KnowledgeGraphModelOptions) {
  const TYPE_COLORS: Record<string, string> = {
    Concept: '#7C3AED', Algorithm: '#F59E0B', DataStructure: '#10B981',
    Protocol: '#3B82F6', Principle: '#EC4899', Term: '#94A3B8',
    Technology: '#06B6D4', Model: '#F97316',
  }

  const skillStates = computed(() =>
    computeSkillStates(options.store.graphData?.nodes ?? [], options.store.graphData?.edges ?? []),
  )
  const skillSummary = computed(() =>
    options.skillTreeMode.value ? skillStateSummary(skillStates.value) : null,
  )
  const skillList = computed(() =>
    options.skillTreeMode.value ? unlockedUnlearned(skillStates.value, options.store.graphData?.nodes ?? []) : [],
  )

  const hierarchy = computed(() => {
    if (!options.store.graphData) return null
    return parseHierarchy(options.store.graphData)
  })

  interface ChapterOption {
    value: string
    label: string
    children?: ChapterOption[]
  }

  const chapterOptions = computed<ChapterOption[]>(() => {
    if (!hierarchy.value) return []
    const buildOption = (node: GraphNode, visited: Set<string>): ChapterOption => {
      if (visited.has(node.id)) return { value: node.id, label: node.name }
      const nextVisited = new Set(visited).add(node.id)
      const children = [...(hierarchy.value?.chapterChildren.get(node.id) || [])]
        .sort((a, b) => compareSectionRank(a.name, b.name))
        .map(child => buildOption(child, nextVisited))
      return {
        value: node.id,
        label: node.name,
        ...(children.length ? { children } : {}),
      }
    }
    return [...hierarchy.value.topLevelChapters]
      .sort((a, b) => chapterOrderOf(a.name) - chapterOrderOf(b.name))
      .map(node => buildOption(node, new Set()))
  })

  const textbookChapters = computed(() => {
    const isNumberedChapter = (option: ChapterOption) => /^第\s*\d+\s*章/.test(option.label)
    return chapterOptions.value.flatMap(option => {
      if (isNumberedChapter(option)) return [option]
      return option.children?.filter(isNumberedChapter) ?? []
    })
  })

  const chapterSelectorProps = {
    checkStrictly: true,
    emitPath: true,
    value: 'value',
    label: 'label',
    children: 'children',
  }

  function chapterLevelRank(name: string): number {
    return /第\d+章/.test(name) ? 0 : 1
  }

  const skillGroups = computed(() => {
    if (!options.skillTreeMode.value) return []
    const h = hierarchy.value
    const groups: { chapter: string; nodes: GraphNode[] }[] = []
    const seen = new Set<string>()
    if (h) {
      const byChapter = [...h.chapterKnowledgePoints.entries()]
        .map(([chapterId, kps]) => ({
          chapter: h.nodeMap.get(chapterId)?.name || '未命名章',
          nodes: kps.filter((n) => skillStates.value.get(n.id)?.state === 'unlocked'),
        }))
        .filter((g) => g.nodes.length > 0)
        .sort((a, b) =>
          chapterOrderOf(a.chapter) - chapterOrderOf(b.chapter)
          || chapterLevelRank(a.chapter) - chapterLevelRank(b.chapter)
          || a.chapter.localeCompare(b.chapter, 'zh-CN'))
      for (const g of byChapter) {
        for (const n of g.nodes) seen.add(n.id)
        groups.push(g)
      }
    }
    const orphans = skillList.value.filter((n) => !seen.has(n.id))
    if (orphans.length) groups.push({ chapter: '未挂接知识点', nodes: orphans })
    return groups
  })

  const weakUnlearnedStats = computed(() => {
    let weak = 0
    let unlearned = 0
    for (const node of options.store.graphData?.nodes ?? []) {
      if (node.type === 'Chapter') continue
      if (node.mastery == null) unlearned += 1
      else if (node.mastery < 0.3) weak += 1
    }
    return { weak, unlearned }
  })

  const currentCourseId = computed(() => (
    options.courses.value.filter(c => c.kg_id === options.selectedGraphId.value).length === 1
      ? options.courses.value.find(c => c.kg_id === options.selectedGraphId.value)!.course_id : null
  ))

  const masteryMap = computed<Record<string, number | null>>(() => {
    const map: Record<string, number | null> = {}
    for (const node of options.store.graphData?.nodes ?? []) {
      map[node.name] = node.mastery ?? null
    }
    return map
  })

  const skillChapterAssignments = computed(() => {
    const map = new Map<string, { name: string; color: string }>()
    if (!options.store.graphData) return map
    const mainChapters = computeMainChapters(options.store.graphData.nodes, options.store.graphData.edges)
    const names = [...new Set([...mainChapters.values()].filter(c => c !== '未挂接'))]
    for (const [nodeId, chapter] of mainChapters) {
      if (chapter === '未挂接') continue
      map.set(nodeId, { name: chapter, color: chapterColorOf(names, chapter) })
    }
    return map
  })

  const skillSectionAssignments = computed(() => {
    const map = new Map<string, string>()
    if (!options.store.graphData) return map
    const rootNames = computeChapterRootNames(options.store.graphData.nodes, options.store.graphData.edges)
    const nodeById = new Map(options.store.graphData.nodes.map(n => [n.id, n]))
    const directParents = new Map<string, string[]>()
    for (const e of options.store.graphData.edges) {
      if ((e.relationship_name || '').trim() !== '包含') continue
      const s = nodeById.get(e.source)
      const t = nodeById.get(e.target)
      if (!s || !t || s.type !== 'Chapter' || s.id === t.id || t.type === 'Chapter') continue
      const arr = directParents.get(t.id) || []
      arr.push(s.id)
      directParents.set(t.id, arr)
    }
    for (const [nodeId, main] of skillChapterAssignments.value) {
      const candidates = (directParents.get(nodeId) || [])
        .map(id => ({ id, info: rootNames.get(id) }))
        .filter(c => c.info && c.info.root === main.name)
      if (!candidates.length) {
        map.set(nodeId, '')
        continue
      }
      candidates.sort((a, b) => (b.info!.depth - a.info!.depth) || a.id.localeCompare(b.id))
      const best = candidates[0]!
      const name = nodeById.get(best.id)?.name || ''
      map.set(nodeId, name === main.name ? '' : name)
    }
    return map
  })

  const skillTotal = computed(() => {
    const s = skillSummary.value
    return s ? s.locked + s.unlocked + s.learning + s.mastered : 0
  })
  const skillProgressPct = computed(() => {
    const s = skillSummary.value
    return s && skillTotal.value ? `${Math.round((s.mastered / skillTotal.value) * 100)}%` : '0%'
  })

  function essentialNodes(all: GraphNode[]): GraphNode[] {
    const sorted = [...all].sort((a, b) => (b.degree || 0) - (a.degree || 0))
    const hubCount = Math.max(10, Math.round(all.length * 0.2))
    const hubIds = new Set(sorted.slice(0, hubCount).map(node => node.id))
    return all.filter(node => (
      node.type === 'Chapter'
      || hubIds.has(node.id)
      || (node.mastery != null && node.mastery < 0.3)
      || node.id === options.focusNodeId.value
    ))
  }

  const currentGraphData = computed<GraphData | null>(() => {
    if (!options.store.graphData || !hierarchy.value) return options.store.graphData

    const injectMastery = (nodes: GraphNode[]) =>
      nodes.map(n => ({ ...n, mastery: masteryMap.value[n.name] ?? null }))

    const markLocked = (nodes: GraphNode[]) =>
      options.skillTreeMode.value
        ? nodes.map(n => ({ ...n, locked: skillStates.value.get(n.id)?.state === 'locked' }))
        : nodes

    if (options.skillTreeMode.value) {
      const nodes = injectMastery(options.store.graphData.nodes)
        .filter(node => node.type !== 'Chapter')
        .map(node => {
          const chapter = skillChapterAssignments.value.get(node.id)
          return {
            ...node,
            locked: skillStates.value.get(node.id)?.state === 'locked',
            chapterColor: chapter?.color,
            chapterName: chapter?.name,
            skillSection: skillSectionAssignments.value.get(node.id) || '',
          }
        })
      const nodeIds = new Set(nodes.map(node => node.id))
      const edges = options.store.graphData.edges.filter(edge => (
        nodeIds.has(edge.source)
        && nodeIds.has(edge.target)
        && PREREQ_RELATIONS.has((edge.relationship_name || '').trim())
      ))
      const nodeTypes: Record<string, number> = {}
      for (const node of nodes) nodeTypes[node.type] = (nodeTypes[node.type] || 0) + 1
      return {
        nodes,
        edges,
        stats: { total_nodes: nodes.length, total_edges: edges.length, node_types: nodeTypes },
      }
    }

    if (options.overviewMode.value) {
      const all = injectMastery(options.store.graphData.nodes)
      let nodes: GraphNode[]
      if (options.weakUnlearnedOnly.value) {
        nodes = all.filter(node => (
          node.type === 'Chapter'
          || node.mastery == null
          || (node.mastery != null && node.mastery < 0.3)
          || node.id === options.focusNodeId.value
        ))
      } else {
        nodes = options.focusEssentials.value && all.length > 40 ? essentialNodes(all) : all
      }
      const nodeIds = new Set(nodes.map(node => node.id))
      const edges = options.store.graphData.edges.filter(edge => (
        nodeIds.has(edge.source) && nodeIds.has(edge.target)
      ))
      const nodeTypes: Record<string, number> = {}
      for (const node of nodes) nodeTypes[node.type] = (nodeTypes[node.type] || 0) + 1
      return {
        nodes,
        edges,
        stats: { total_nodes: nodes.length, total_edges: edges.length, node_types: nodeTypes },
      }
    }

    const base = getVisibleData(options.store.graphData, options.drillPath.value, hierarchy.value)
    const currentChapter = options.drillPath.value[options.drillPath.value.length - 1]
    const isSectionView = options.drillPath.value.length >= 2
      || (options.drillPath.value.length === 1
        && (hierarchy.value.chapterChildren.get(currentChapter?.id || '')?.length || 0) === 0)

    if (isSectionView) {
      const knowledgeNodes = injectMastery(base.nodes).filter(node => node.type !== 'Chapter')
      const nodes = markLocked(options.weakOnly.value
        ? knowledgeNodes.filter(node => node.mastery != null && node.mastery < 0.3)
        : knowledgeNodes)
      const nodeIds = new Set(nodes.map(node => node.id))
      const edges = base.edges.filter(edge => nodeIds.has(edge.source) && nodeIds.has(edge.target))
      const nodeTypes: Record<string, number> = {}
      for (const node of nodes) nodeTypes[node.type] = (nodeTypes[node.type] || 0) + 1
      return {
        nodes,
        edges,
        stats: { total_nodes: nodes.length, total_edges: edges.length, node_types: nodeTypes },
      }
    }

    return { ...base, nodes: markLocked(injectMastery(base.nodes)) }
  })

  const currentScopeSummary = computed(() => {
    const data = currentGraphData.value
    if (!data) return ''
    if (options.skillTreeMode.value) {
      return `技能树视图 · ${data.nodes.length} 知识点 · ${data.edges.length} 依赖边`
    }
    if (options.overviewMode.value) {
      const mode = options.weakUnlearnedOnly.value ? '薄弱/未学视图' : options.focusEssentials.value ? '聚焦重点' : '全量'
      return `三维 · ${mode} · 载入 ${data.nodes.length} 节点 · 显示 ${options.universeStats.value.shownRelations}/${data.edges.length} 条关系 · ${options.universeStats.value.scope}`
    }
    const knowledgeCount = data.nodes.filter(node => node.type !== 'Chapter').length
    if (isKnowledgePointLevel.value) {
      const connectedIds = new Set<string>()
      for (const edge of data.edges) {
        connectedIds.add(edge.source)
        connectedIds.add(edge.target)
      }
      const isolatedCount = data.nodes.filter(node => !connectedIds.has(node.id)).length
      const dependencyCount = data.edges.filter(edge => (
        edge.relationship_name === '依赖' || edge.relationship_name === '前提'
      )).length
      const semanticCount = data.edges.length - dependencyCount
      return `本节 ${knowledgeCount} 个知识点 · 前置/后置 ${dependencyCount} 条 · 其他关系 ${semanticCount} 条${isolatedCount ? ` · ${isolatedCount} 个节点暂无直接关系` : ''}`
    }
    return `${data.nodes.filter(node => node.type === 'Chapter').length} 个下级章节`
  })

  const visibleRelationNodeIds = computed(() => new Set(
    (currentGraphData.value?.nodes ?? []).map(node => node.id),
  ))

  const isKnowledgePointLevel = computed(() => {
    if (options.drillPath.value.length === 0) return false
    const currentChapter = options.drillPath.value[options.drillPath.value.length - 1]
    const subSections = hierarchy.value?.chapterChildren.get(currentChapter.id)
    return options.drillPath.value.length >= 2
      || (options.drillPath.value.length === 1 && (subSections?.length || 0) === 0)
  })

  function onChapterPathChange(value: string[] | string | null) {
    if (!hierarchy.value || !Array.isArray(value) || value.length === 0) {
      options.drillPath.value = []
      return
    }
    options.drillPath.value = value
      .map(id => hierarchy.value?.nodeMap.get(id))
      .filter((node): node is GraphNode => Boolean(node))
  }

  return {
    TYPE_COLORS,
    skillStates,
    skillSummary,
    skillList,
    skillGroups,
    hierarchy,
    chapterOptions,
    textbookChapters,
    chapterSelectorProps,
    weakUnlearnedStats,
    currentCourseId,
    masteryMap,
    skillChapterAssignments,
    skillSectionAssignments,
    skillTotal,
    skillProgressPct,
    essentialNodes,
    currentGraphData,
    currentScopeSummary,
    visibleRelationNodeIds,
    isKnowledgePointLevel,
    onChapterPathChange,
  }
}
