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

        <!-- 学习状态（图谱节点角标同源）：只列本人挂在该知识点上的待处理项 -->
        <div v-if="stateBadges.length" class="state-section">
          <h4>学习状态</h4>
          <div class="state-list">
            <button
              v-for="badge in stateBadges"
              :key="badge.key"
              class="state-chip"
              :style="{ '--chip-color': badge.color }"
              :title="`前往${badge.label}`"
              @click="goState(badge.key)"
            >
              <svg viewBox="0 0 24 24" class="state-ico" aria-hidden="true">
                <path :d="badge.icon" fill="none" stroke="currentColor" stroke-width="2"
                      stroke-linecap="round" stroke-linejoin="round" />
              </svg>
              <span class="state-label">{{ badge.label }}</span>
              <b class="state-count">{{ badge.count }}</b>
            </button>
          </div>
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

        <!-- 学习路径立项（2026-10-12）：知识点详情入口——沿依赖边反推补齐路径；
             查看路径不依赖课程；目标练习必须核对课程的 kg_id 绑定，不猜默认课程 -->
        <div v-if="canPlanPath" class="practice-section">
          <el-button
            class="practice-button"
            plain
            @click="$emit('plan-path')"
          >
            生成补齐路径
          </el-button>
        </div>

        <div v-if="canMakeCard" class="practice-section">
          <el-button
            class="card-button"
            plain
            :loading="cardGenerating"
            @click="addToReview"
          >
            加入复习（概念闪卡）
          </el-button>
          <p class="split-hint">用图谱描述生成正反面概念卡，次日进入复习队列（SM-2 调度）</p>
        </div>

        <div v-if="!readOnly" class="practice-section">
          <el-button
            class="split-button"
            plain
            :loading="splitAnalyzing"
            @click="openSplitDialog"
          >
            同名异义拆分
          </el-button>
          <p class="split-hint">同一名字承载多个概念时（如链表与线索二叉树的头结点），按章语境拆成独立节点</p>
        </div>
      </div>

      <!-- 同名异义拆分弹层：分析 → 裁决拆走哪个语境簇 + 新名 → 二次确认落库 -->
      <el-dialog
        v-model="splitDialogVisible"
        :title="`同名异义拆分 · ${node.name}`"
        width="520px"
        append-to-body
      >
        <div v-if="splitAnalyzing" class="split-state">正在分析关联边…</div>
        <template v-else-if="splitResult">
          <el-alert v-if="!splitResult.splittable" type="info" :closable="false"
                    :title="`共 ${splitResult.edge_total} 条关联边`" :description="splitResult.reason" />
          <template v-else>
            <p class="split-tip">按关联边的所属章聚类出 {{ splitResult.senses.length }} 个语境。选择要拆走的语境（其余留在原名节点）：</p>
            <el-radio-group v-model="splitSenseIndex" class="split-senses">
              <div v-for="(sense, i) in splitResult.senses" :key="sense.chapter_id || i" class="split-sense"
                   :class="{ active: splitSenseIndex === i }" @click="splitSenseIndex = i">
                <el-radio :value="i" class="sense-radio">{{ sense.chapter_name }}（{{ sense.edges.length }} 条边）</el-radio>
                <div class="sense-edges">
                  <div v-for="(e, j) in sense.edges" :key="j" class="sense-edge">
                    {{ e.dir === 'in' ? '←' : '→' }} {{ e.peer_name }} · {{ e.rel }}
                  </div>
                </div>
              </div>
            </el-radio-group>
            <div class="split-newname">
              <span class="newname-label">新节点名</span>
              <el-input v-model="splitNewName" maxlength="40" placeholder="拆出节点的名字" />
            </div>
            <p class="split-note">
              拆走后：所选语境的 {{ selectedSenseEdgeCount }} 条边改挂到新节点；
              {{ splitResult.questions.length }} 道题与 {{ splitResult.mastery_count }} 条掌握度记录保留在「{{ splitResult.node.name }}」。
            </p>
          </template>
        </template>
        <template #footer>
          <el-button @click="splitDialogVisible = false">关闭</el-button>
          <el-button v-if="splitResult?.splittable" type="primary" :loading="splitConfirming"
                     @click="doConfirmSplit">确认拆分</el-button>
        </template>
      </el-dialog>
    </div>
  </transition>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { Close } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { GraphNode, GraphEdge } from '@/api/knowledge'
import { analyzeNodeSplit, confirmNodeSplit, type SplitAnalyzeResponse } from '@/api/knowledge'
import { generateReviewCards } from '@/api/consolidation'
import { buildNodeBadges } from '@/utils/nodeBadges'
import { useKnowledgeStore } from '@/stores/knowledge'

const props = defineProps<{
  node: GraphNode
  relationNodeIds?: Set<string>
  courseId?: number | null
  readOnly?: boolean
}>()

const emit = defineEmits<{ close: []; practice: []; 'split-done': []; 'plan-path': [] }>()

// 学习路径入口：知识点（非章聚合）且未掌握（≥0.7 无需补齐）——与解锁线/染色绿档同线
const canPlanPath = computed(() => props.node.type !== 'Chapter' && (props.node.mastery ?? 0) < 0.7)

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

// ── 学习状态角标（与图谱节点角标同源）：把挂在知识点上的卡点/共性/到期复习
//    在本面板列出并可一键跳对应页面；数据随节点对象来自 graph/data?with_states ──
const router = useRouter()
const stateBadges = computed(() => buildNodeBadges(props.node))
const STATE_ROUTES: Record<string, string> = {
  stuck: '/student/stuck',
  mistake: '/student/mistakes',
  due: '/student/review',
}
function goState(key: string) {
  const path = STATE_ROUTES[key]
  if (path) router.push(path)
}

// ── 概念闪卡（知识点闪卡立项）：章/节聚合节点不参与，只有知识点可生成 ──
const canMakeCard = computed(() => props.node.type !== 'Chapter')
const cardGenerating = ref(false)

const addToReview = async () => {
  const graphName = store.currentGraphName
  cardGenerating.value = true
  try {
    const result = await generateReviewCards([props.node.name], graphName || undefined)
    if (result.created.length) {
      ElMessage.success(`「${props.node.name}」概念卡已生成——次日进入复习队列`)
    } else if (result.skipped[0]?.reason === 'exists') {
      ElMessage.info('该知识点已在复习队列中')
    } else {
      ElMessage.warning('该节点暂无图谱描述，无法生成概念卡')
    }
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || '生成失败')
  } finally {
    cardGenerating.value = false
  }
}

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

// ── 同名异义拆分（改善项 6 延伸）：分析 → 裁决语境簇 + 新名 → 确认制落库 ──
const splitDialogVisible = ref(false)
const splitAnalyzing = ref(false)
const splitConfirming = ref(false)
const splitResult = ref<SplitAnalyzeResponse | null>(null)
const splitSenseIndex = ref(0)
const splitNewName = ref('')

const selectedSenseEdgeCount = computed(() =>
  splitResult.value?.senses[splitSenseIndex.value]?.edges.length ?? 0,
)

// 换节点重置拆分弹层状态
watch(() => props.node.id, () => {
  splitDialogVisible.value = false
  splitResult.value = null
  splitAnalyzing.value = false
})

const openSplitDialog = async () => {
  const graphName = store.currentGraphName
  if (!graphName) {
    ElMessage.warning('未找到当前图谱名')
    return
  }
  splitDialogVisible.value = true
  splitAnalyzing.value = true
  splitResult.value = null
  try {
    const result = await analyzeNodeSplit(graphName, props.node.name)
    splitResult.value = result
    // 默认拆走"少数派语境"（边数最少的簇）——保留主流语境原名
    splitSenseIndex.value = result.senses.length > 1 ? result.senses.length - 1 : 0
    splitNewName.value = result.senses[splitSenseIndex.value]?.suggested_new_name || ''
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || '拆分分析失败')
    splitDialogVisible.value = false
  } finally {
    splitAnalyzing.value = false
  }
}

const doConfirmSplit = async () => {
  if (!splitResult.value) return
  const newName = splitNewName.value.trim()
  if (!newName) {
    ElMessage.warning('请填写新节点名')
    return
  }
  const sense = splitResult.value.senses[splitSenseIndex.value]
  try {
    await ElMessageBox.confirm(
      `把「${sense.chapter_name}」语境的 ${sense.edges.length} 条边拆到新节点「${newName}」？` +
      `原名「${splitResult.value.node.name}」保留其余语境，题目与掌握度不受影响。`,
      '确认拆分',
      { confirmButtonText: '拆分', cancelButtonText: '再想想', type: 'warning' },
    )
  } catch {
    return
  }
  splitConfirming.value = true
  try {
    const result = await confirmNodeSplit(splitResult.value.task_id, splitSenseIndex.value, newName)
    ElMessage.success(`已拆分：${result.moved_edges} 条边挂到「${result.new_name}」`)
    splitDialogVisible.value = false
    emit('split-done')
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || '拆分失败')
  } finally {
    splitConfirming.value = false
  }
}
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
/* 学习状态（与图谱角标同源，可点跳转） */
.state-section { margin: 0 0 18px; }
.state-section h4 { font-size: 12px; color: var(--text-tertiary); margin: 0 0 8px; letter-spacing: 0.05em; }
.state-list { display: flex; flex-wrap: wrap; gap: 8px; }
.state-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 10px;
  border-radius: 8px;
  border: 1px solid var(--chip-color, #64748b);
  color: var(--chip-color, #e2e8f0);
  background: transparent;
  background: color-mix(in srgb, var(--chip-color, #64748b) 14%, transparent);
  font-size: 12px;
  font-family: inherit;
  cursor: pointer;
  transition: transform 0.12s ease, background 0.12s ease;
}
.state-chip:hover {
  transform: translateY(-1px);
  background: color-mix(in srgb, var(--chip-color, #64748b) 24%, transparent);
}
.state-ico { width: 14px; height: 14px; flex: none; }
.state-label { color: var(--text-primary); }
.state-count { font-weight: 800; font-variant-numeric: tabular-nums; }
.relation-item { display: flex; align-items: center; gap: 6px; padding: 6px 0; font-size: 13px; }
.rel-direction { color: var(--blue, #3B82F6); font-weight: bold; }
.rel-node { color: var(--text-primary); }
.rel-name { color: var(--text-tertiary); font-size: 11px; margin-left: auto; }
.practice-section { margin-top: 20px; padding-top: 16px; border-top: 1px solid var(--bg-divider); }
.practice-button { width: 100%; }
.split-button { width: 100%; }
.card-button { width: 100%; }
.split-hint { margin: 8px 0 0; font-size: 11px; color: var(--text-tertiary); line-height: 1.5; }
.split-state { text-align: center; color: var(--text-secondary); padding: 24px 0; }
.split-tip { font-size: 13px; color: var(--text-secondary); margin: 0 0 12px; }
.split-senses { display: flex; flex-direction: column; gap: 8px; width: 100%; }
.split-sense {
  border: 1px solid var(--bg-divider);
  border-radius: 8px;
  padding: 8px 12px;
  cursor: pointer;
  transition: border-color 0.2s ease;
}
.split-sense.active { border-color: var(--el-color-primary); }
.sense-radio { width: 100%; }
.sense-edges { padding: 2px 0 4px 24px; }
.sense-edge { font-size: 12px; color: var(--text-secondary); line-height: 1.7; }
.split-newname { display: flex; align-items: center; gap: 10px; margin-top: 12px; }
.newname-label { font-size: 13px; color: var(--text-secondary); flex-shrink: 0; }
.split-note { margin: 12px 0 0; font-size: 12px; color: var(--text-tertiary); line-height: 1.6; }
.slide-enter-active, .slide-leave-active { transition: all 0.3s ease; }
.slide-enter-from, .slide-leave-to { transform: translateX(100%); opacity: 0; }
</style>
