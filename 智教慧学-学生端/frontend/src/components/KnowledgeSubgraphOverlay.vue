<template>
  <div class="kso-mask">
    <div class="kso-panel">
      <!-- 头部：中心节点 + 规模 + 关闭 -->
      <div class="kso-header">
        <div class="kso-title">
          <span class="kso-center-name">{{ center.name }}</span>
          <span class="kso-sub">关联子图（1-hop 邻域）</span>
        </div>
        <div class="kso-meta">
          <span v-if="data">{{ data.nodes.length }} 节点 · {{ data.edges.length }} 边</span>
          <span v-if="data && truncated" class="kso-truncated">邻居较多，已按关联度保留前 {{ maxNeighbors }} 个</span>
          <button class="kso-close" title="关闭（Esc）" @click="$emit('close')">✕</button>
        </div>
      </div>

      <!-- 主体：复用 2D 图组件（掌握度水球档位染色） -->
      <div class="kso-body">
        <div v-if="loading" class="kso-state">正在加载关联子图...</div>
        <div v-else-if="!data || data.nodes.length <= 1" class="kso-state">
          该知识点暂无直接关联节点
        </div>
        <KnowledgeGraph2D
          v-else
          :data="data"
          :show-labels="true"
          :show-mastery-wave="true"
          @node-dbl-click="(node) => emit('drill', node)"
        />
      </div>

      <div class="kso-footer">双击中心以外的知识点可再次查看其详情；水球颜色 = 我的掌握度档位（同主视图图例）</div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, onUnmounted } from 'vue'
import KnowledgeGraph2D from '@/components/KnowledgeGraph2D.vue'
import type { GraphData, GraphNode } from '@/api/knowledge'

const props = defineProps<{
  center: GraphNode
  data: GraphData | null
  loading: boolean
  maxNeighbors: number
  truncated?: boolean
}>()

const emit = defineEmits<{ close: []; drill: [node: GraphNode] }>()

function onEsc(e: KeyboardEvent) {
  if (e.key === 'Escape') emit('close')
}
onMounted(() => window.addEventListener('keydown', onEsc))
onUnmounted(() => window.removeEventListener('keydown', onEsc))
</script>

<style scoped lang="scss">
.kso-mask {
  position: absolute;
  inset: 0;
  z-index: 30;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(2, 6, 23, 0.55);
  backdrop-filter: blur(2px);
}

.kso-panel {
  display: flex;
  flex-direction: column;
  width: 86%;
  height: 88%;
  background: var(--bg-container);
  border: 1px solid var(--bg-divider);
  border-radius: 12px;
  overflow: hidden;
  box-shadow: 0 18px 48px rgba(2, 6, 23, 0.45);
}

.kso-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 16px;
  border-bottom: 1px solid var(--bg-divider);
}

.kso-title {
  display: flex;
  align-items: baseline;
  gap: 8px;
  min-width: 0;
}

.kso-center-name {
  font-size: 16px;
  font-weight: 700;
  color: var(--text-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.kso-sub {
  flex-shrink: 0;
  font-size: 12px;
  color: var(--text-tertiary);
}

.kso-meta {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-shrink: 0;
  font-size: 12px;
  color: var(--text-tertiary);
}

.kso-truncated {
  color: #f59e0b;
}

.kso-close {
  width: 26px;
  height: 26px;
  border: 1px solid var(--bg-divider);
  border-radius: 6px;
  background: transparent;
  color: var(--text-secondary);
  cursor: pointer;
  font-size: 13px;
  line-height: 1;

  &:hover {
    background: var(--bg-content);
    color: var(--text-primary);
  }
}

.kso-body {
  position: relative;
  flex: 1;
  min-height: 0;
}

.kso-state {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 100%;
  color: var(--text-tertiary);
  font-size: 13px;
}

.kso-footer {
  padding: 8px 16px;
  border-top: 1px solid var(--bg-divider);
  font-size: 11px;
  color: var(--text-tertiary);
}
</style>
