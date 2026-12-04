import { computed, ref, type Ref } from 'vue'
import { ElMessage } from 'element-plus'
import { fetchNodeNeighbors, type GraphNode, type NeighborsGraph } from '@/api/knowledge'
import type { useKnowledgeStore } from '@/stores/knowledge'

type KnowledgeStore = ReturnType<typeof useKnowledgeStore>
const SUBGRAPH_MAX_NEIGHBORS = 40

/**
 * 知识点 1-hop 关联子图：双击知识点时打开，最多取 40 个邻居。
 *
 * 只读图数据并注入当前学生掌握度；不写回主图。
 */
export function useKnowledgeSubgraph(store: KnowledgeStore, masteryMap: Ref<Record<string, number | null>>) {
  const subgraphCenter = ref<GraphNode | null>(null)
  const subgraphData = ref<NeighborsGraph | null>(null)
  const subgraphLoading = ref(false)
  const subgraphTruncated = computed(() => (
    subgraphData.value != null
    && subgraphData.value.nodes.length - 1 < (subgraphCenter.value ? subgraphData.value.total_neighbors : 0)
  ))

  async function openSubgraph(node: GraphNode) {
    subgraphCenter.value = node
    subgraphLoading.value = true
    subgraphData.value = null
    try {
      const graph = await fetchNodeNeighbors(store.currentGraphName || undefined, node.id, SUBGRAPH_MAX_NEIGHBORS)
      graph.nodes = graph.nodes.map(n => ({ ...n, mastery: masteryMap.value[n.name] ?? null }))
      subgraphData.value = graph
    } catch (e) {
      console.error('加载关联子图失败:', e)
      ElMessage.error('关联子图加载失败，请重试')
      subgraphCenter.value = null
    } finally {
      subgraphLoading.value = false
    }
  }

  function closeSubgraph() {
    subgraphCenter.value = null
    subgraphData.value = null
  }

  return {
    SUBGRAPH_MAX_NEIGHBORS,
    subgraphCenter,
    subgraphData,
    subgraphLoading,
    subgraphTruncated,
    openSubgraph,
    closeSubgraph,
  }
}
