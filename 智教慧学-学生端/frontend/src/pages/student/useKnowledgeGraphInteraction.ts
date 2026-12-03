import type { Ref } from 'vue'
import type { GraphNode } from '@/api/knowledge'
import type { useKnowledgeStore } from '@/stores/knowledge'
import { tryDrillInto } from '@/utils/kgHierarchy'
import type { parseHierarchy } from '@/utils/kgHierarchy'

type KnowledgeStore = ReturnType<typeof useKnowledgeStore>
type Hierarchy = ReturnType<typeof parseHierarchy>

interface KnowledgeGraphInteractionOptions {
  store: KnowledgeStore
  hierarchy: Ref<Hierarchy | null>
  overviewMode: Ref<boolean>
  drillPath: Ref<GraphNode[]>
  openSubgraph: (node: GraphNode) => Promise<void>
  graphRef2D: Ref<{ zoomIn: () => void; zoomOut: () => void; resetView: () => void } | undefined>
  graphRef3D: Ref<{ zoomIn: () => void; zoomOut: () => void; resetView: () => void } | undefined>
}

/**
 * 知识图谱的画布交互：单击选中、双击钻取/打开子图、缩放与复位。
 *
 * 不改变筛选状态或图数据，只把点击转成既有的 store/canvas 调用。
 */
export function useKnowledgeGraphInteraction(options: KnowledgeGraphInteractionOptions) {
  function handleNodeClick(node: GraphNode) {
    options.store.selectNode(node)
  }

  function handleNodeDoubleClick(node: GraphNode) {
    if (!options.hierarchy.value) return
    if (node.type === 'Chapter') {
      if (options.overviewMode.value) {
        options.overviewMode.value = false
        options.drillPath.value = tryDrillInto(node, [], options.hierarchy.value) ?? []
        options.store.selectNode(null)
        return
      }
      const newPath = tryDrillInto(node, options.drillPath.value, options.hierarchy.value)
      if (newPath !== null) options.drillPath.value = newPath
      options.store.selectNode(null)
      return
    }
    void options.openSubgraph(node)
  }

  function zoomIn() {
    if (options.overviewMode.value) { options.graphRef3D.value?.zoomIn(); return }
    options.graphRef2D.value?.zoomIn()
  }

  function zoomOut() {
    if (options.overviewMode.value) { options.graphRef3D.value?.zoomOut(); return }
    options.graphRef2D.value?.zoomOut()
  }

  function resetView() {
    if (options.overviewMode.value) { options.graphRef3D.value?.resetView(); return }
    options.graphRef2D.value?.resetView()
  }

  return { handleNodeClick, handleNodeDoubleClick, zoomIn, zoomOut, resetView }
}
