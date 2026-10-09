<template>
  <transition name="slide">
    <div v-if="node" class="detail-panel">
      <div class="panel-header">
        <h3>{{ node.name }}</h3>
        <el-tag :color="typeColor" effect="dark" size="small">{{ node.type }}</el-tag>
        <el-button class="close-btn" :icon="Close" text @click="$emit('close')" />
      </div>
      <div class="panel-body">
        <p class="description">{{ node.description || '暂无描述' }}</p>

        <div class="mastery-section">
          <div class="mastery-heading">
            <span>掌握度</span>
            <strong :style="{ color: masteryColor }">{{ masteryText }}</strong>
          </div>
          <el-progress
            :percentage="masteryPercentage"
            :stroke-width="10"
            :show-text="false"
            :color="masteryColor"
          />
          <p v-if="!masteryKnown" class="mastery-hint">未做过该知识点的题——染色按未学计</p>
        </div>

        <div class="section">
          <h4>关系</h4>
          <div v-if="relations.length" class="relation-list">
            <div v-for="rel in relations" :key="`${rel.source}-${rel.target}-${rel.name}`"
                 class="relation-item">
              <span class="rel-direction">{{ rel.direction }}</span>
              <span class="rel-node">{{ rel.targetName }}</span>
              <span class="rel-name">{{ rel.name }}</span>
            </div>
          </div>
          <el-empty v-else description="暂无关联关系" :image-size="40" />
        </div>

        <div v-if="canPractice" class="practice-section">
          <el-button
            type="primary"
            plain
            class="practice-button"
            @click="$emit('practice')"
          >
            查看关联题目
          </el-button>
        </div>
      </div>
    </div>
  </transition>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { Close } from '@element-plus/icons-vue'
import type { GraphNode, GraphEdge } from '@/api/knowledge'
import { useKnowledgeStore } from '@/stores/knowledge'

const props = defineProps<{
  node: GraphNode
  relationNodeIds?: Set<string>
  courseId?: number | null
}>()

defineEmits<{ close: []; practice: [] }>()

const store = useKnowledgeStore()

const TYPE_COLORS: Record<string, string> = {
  Concept: '#7C3AED', Algorithm: '#F59E0B', DataStructure: '#10B981',
  Protocol: '#3B82F6', Principle: '#EC4899', Term: '#94A3B8',
  Technology: '#06B6D4', Model: '#F97316',
}

const typeColor = computed(() => TYPE_COLORS[props.node.type] || '#94A3B8')

// 掌握度档位口径与主图染色一致：绿≥70% / 黄30~70% / 红<30% / 灰=未学过（null）
const MASTERED_COLOR = '#10B981'
const LEARNING_COLOR = '#F59E0B'
const WEAK_COLOR = '#EF4444'
const UNKNOWN_COLOR = '#94A3B8'

const masteryKnown = computed(() => props.node.mastery != null)
const masteryPercentage = computed(() => Math.round(Math.max(0, Math.min(1, props.node.mastery || 0)) * 100))
const masteryColor = computed(() => {
  if (!masteryKnown.value) return UNKNOWN_COLOR
  const v = masteryPercentage.value
  if (v >= 70) return MASTERED_COLOR
  if (v >= 30) return LEARNING_COLOR
  return WEAK_COLOR
})
const masteryText = computed(() => (masteryKnown.value ? `${masteryPercentage.value}%` : '未学'))
const canPractice = computed(() => props.courseId != null)

const relations = computed(() => {
  const edges = store.graphData?.edges ?? []
  return edges
    .filter(e => (
      (e.source === props.node.id || e.target === props.node.id)
      && (!props.relationNodeIds || (
        props.relationNodeIds.has(e.source) && props.relationNodeIds.has(e.target)
      ))
    ))
    .map(e => {
      const isOutgoing = e.source === props.node.id
      const otherId = isOutgoing ? e.target : e.source
      const otherNode = store.graphData?.nodes.find(n => n.id === otherId)
      return {
        source: e.source,
        target: e.target,
        name: e.relationship_name,
        direction: isOutgoing ? '→' : '←',
        targetName: otherNode?.name || otherId,
      }
    })
    .slice(0, 20)
})
</script>

<style scoped>
/* 面板低于子图弹层遮罩（kso-mask z-index:30），弹层打开时不悬浮在遮罩之上 */
.detail-panel {
  position: absolute;
  right: 16px;
  top: 16px;
  width: 320px;
  max-height: calc(100vh - 200px);
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  border-radius: 12px;
  overflow-y: auto;
  z-index: 20;
}
.panel-header {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 16px;
  border-bottom: 1px solid var(--bg-divider);
}
.panel-header h3 { margin: 0; font-size: 16px; color: var(--text-primary); flex: 1; }
.close-btn { color: var(--text-tertiary); }
.panel-body { padding: 16px; }
.description { font-size: 13px; color: var(--text-secondary); line-height: 1.6; margin: 0 0 16px; }
.mastery-section { margin: 0 0 18px; }
.mastery-heading { display: flex; justify-content: space-between; margin-bottom: 7px; color: var(--text-secondary); font-size: 12px; }
.mastery-heading strong { font-size: 16px; }
.mastery-hint { margin: 6px 0 0; font-size: 11px; color: var(--text-tertiary); }
.section { margin-bottom: 16px; }
.section h4 { font-size: 12px; color: var(--text-tertiary); margin: 0 0 8px; letter-spacing: 0.05em; }
.relation-item { display: flex; align-items: center; gap: 6px; padding: 6px 0; font-size: 13px; }
.rel-direction { color: var(--blue, #3B82F6); font-weight: bold; }
.rel-node { color: var(--text-primary); }
.rel-name { color: var(--text-tertiary); font-size: 11px; margin-left: auto; }
.practice-section { margin-top: 20px; padding-top: 16px; border-top: 1px solid var(--bg-divider); }
.practice-button { width: 100%; }
.slide-enter-active, .slide-leave-active { transition: all 0.3s ease; }
.slide-enter-from, .slide-leave-to { transform: translateX(100%); opacity: 0; }
</style>
