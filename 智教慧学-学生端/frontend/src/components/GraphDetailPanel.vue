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

        <div v-if="personalLoading || personalStates || nodePersonalBadge" class="personal-section" data-testid="personal-section">
          <div class="mastery-heading">
            <span>我的资料与错题</span>
            <span v-if="personalLoading" class="state-loading">读取中…</span>
            <span v-else-if="personalStates?.status === 'unavailable' || node.personal_status === 'unavailable'" class="personal-empty">暂不可用</span>
          </div>
          <template v-if="personalStates?.status === 'ok'">
            <div class="personal-badges">
              <span class="personal-badge">已挂接资料 {{ personalStates.attachments.length }}</span>
              <span class="personal-badge">错题 {{ personalStates.wrong_count }}</span>
              <span v-if="personalStates.mistake_active" class="personal-badge">活跃错因 {{ personalStates.mistake_active }}</span>
              <span v-if="personalStates.stuck_open" class="personal-badge">未解决卡点 {{ personalStates.stuck_open }}</span>
            </div>
            <div v-if="personalStates.attachments.length" class="personal-attachments">
              <div v-for="att in personalStates.attachments" :key="`${att.material_id}-${att.chunk_id}`" class="personal-attachment">
                <div class="pa-head">
                  <span class="pa-file">你的资料（{{ att.filename }}）</span>
                  <span class="pa-node">{{ att.base_node_name }}</span>
                </div>
                <blockquote class="pa-quote">{{ att.quote }}</blockquote>
              </div>
            </div>
            <p v-else class="personal-empty">未挂接本人资料片段；错题统计只来自你的真实记录。</p>
          </template>
          <p v-else-if="personalStates?.status === 'unavailable'" class="personal-empty">个人资料与错题暂不可用（不影响图谱教材查看）。</p>
        </div>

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

        <!-- 学习状态（图谱节点角标同源）：点角标打开本面板，这里展开具体条目 -->
        <div v-if="stateSections.length" class="state-section">
          <div class="state-section-head">
            <h4>学习状态</h4>
            <span v-if="stateLoading" class="state-loading">读取明细中…</span>
          </div>
          <div v-for="sec in stateSections" :key="sec.key" class="state-block"
               :style="{ '--badge-color': sec.color }">
            <div class="state-block-head">
              <span class="state-badge">
                <svg viewBox="0 0 24 24" aria-hidden="true">
                  <path :d="sec.icon" fill="none" stroke="currentColor" stroke-width="2"
                        stroke-linecap="round" stroke-linejoin="round" />
                </svg>
              </span>
              <span class="state-block-title">{{ sec.label }}</span>
              <b class="state-block-count">{{ sec.count }}</b>
              <button class="state-jump" @click="goState(sec.key)">去查看 →</button>
            </div>
            <ul class="state-items">
              <li v-for="line in sec.lines" :key="line.id" class="state-item">
                <p class="si-main" :title="line.main">{{ line.main }}</p>
                <p v-if="line.sub" class="si-sub" :title="line.sub">{{ line.sub }}</p>
                <div class="si-foot">
                  <span v-if="line.tag" class="si-tag">{{ line.tag }}</span>
                  <button class="si-go" @click="practiceLine(line)">
                    {{ line.questionId ? '去练这道题 →' : '去练一组 →' }}
                  </button>
                </div>
              </li>
              <li v-if="!sec.lines.length" class="state-item-empty">
                {{ stateLoading ? '读取中…' : '暂无明细' }}
              </li>
            </ul>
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
          <el-button v-if="allowTask && node.type !== 'Chapter'" plain class="practice-button" @click="$emit('learning-task')">带入持续学习任务</el-button>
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
import { STUDENT_MISTAKES, STUDENT_REVIEW, STUDENT_STUCK } from '@/router/paths'
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { Close } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { GraphNode, GraphEdge } from '@/api/knowledge'
import { analyzeNodeSplit, confirmNodeSplit, fetchNodeStateDetails, fetchPersonalStates, type SplitAnalyzeResponse, type NodeStateDetails, type PersonalNodeStates } from '@/api/knowledge'
import { generateReviewCards } from '@/api/consolidation'
import { buildNodeBadges } from '@/utils/nodeBadges'
import { overdueText, reviewItemTitle, stateSourceLabel, stateTypeLabel } from '@/utils/stateDetails'
import { useKnowledgeStore } from '@/stores/knowledge'

const props = defineProps<{
  node: GraphNode
  relationNodeIds?: Set<string>
  courseId?: number | null
  readOnly?: boolean
  allowTask?: boolean
}>()

const emit = defineEmits<{
  close: []
  practice: []
  'split-done': []
  'plan-path': []
  'learning-task': []
  /** 单题练习：到期复习里的具体题目，直接进练习面板做这一道 */
  'practice-question': [questionId: number]
}>()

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

// ── 学习状态（与图谱节点角标同源）：数量来自 graph/data?with_states 的节点字段，
//    打开面板时再按需拉明细（卡点描述 / 共性内容 / 到期复习的具体题目），可跳对应页面 ──
const router = useRouter()
const stateBadges = computed(() => buildNodeBadges(props.node))
const STATE_ROUTES: Record<string, string> = {
  stuck: STUDENT_STUCK,
  mistake: STUDENT_MISTAKES,
  due: STUDENT_REVIEW,
}
function goState(key: string) {
  const path = STATE_ROUTES[key]
  if (path) router.push(path)
}

/** 条目「去练」：到期复习里的具体题直达该题；卡点/共性等走该知识点的刷题
 *  （复用父级 practice 处理器——带课程回退与技能树回程身份） */
function practiceLine(line: StateLine) {
  if (line.questionId) emit('practice-question', line.questionId)
  else emit('practice')
}

interface StateLine {
  id: string
  main: string
  sub: string
  tag: string
  /** 到期复习且目标是题目时带题目 id——可「去练这道题」直达练习面板 */
  questionId?: number
}
interface StateSection {
  key: string
  label: string
  color: string
  icon: string
  count: number
  lines: StateLine[]
}

const stateDetails = ref<NodeStateDetails | null>(null)
const stateLoading = ref(false)
let stateSeq = 0
const personalStates = ref<PersonalNodeStates | null>(null)
const personalLoading = ref(false)
let personalSeq = 0
const nodePersonalBadge = computed(() => Boolean(
  (props.node as any).personal_attachment_count || (props.node as any).wrong_count,
))

async function loadPersonalStates(node: GraphNode) {
  const seq = ++personalSeq
  personalLoading.value = true
  personalStates.value = null
  try {
    const result = await fetchPersonalStates({
      nodeUid: node.uid,
      nodeName: node.name,
      courseId: props.courseId,
      graphName: store.currentGraphName,
    })
    if (seq === personalSeq) personalStates.value = result
  } catch {
    if (seq === personalSeq) personalStates.value = { status: 'unavailable', attachments: [], wrong_count: 0, mistake_active: 0, stuck_open: 0 }
  } finally {
    if (seq === personalSeq) personalLoading.value = false
  }
}

watch(() => [props.node?.uid, props.node?.name, props.courseId, store.currentGraphName], () => {
  personalSeq += 1
  personalStates.value = null
  personalLoading.value = false
  if (props.node && props.node.type !== 'Chapter' && props.courseId != null) {
    loadPersonalStates(props.node)
  }
}, { immediate: true })

/** 明细 → 各状态块的展示行（字段与后端 _personal_state_details 对齐） */
const stateSections = computed<StateSection[]>(() => {
  const data = stateDetails.value
  return stateBadges.value.map((badge) => {
    let lines: StateLine[] = []
    if (badge.key === 'stuck') {
      lines = (data?.stuck_points ?? []).map((s) => ({
        id: `stuck-${s.id}`, main: s.description,
        sub: s.evidence ? `证据：${s.evidence}` : '', tag: stateSourceLabel(s.source),
      }))
    } else if (badge.key === 'mistake') {
      lines = (data?.mistake_patterns ?? []).map((m) => ({
        id: `mistake-${m.id}`, main: m.description,
        sub: m.suggestion ? `补救：${m.suggestion}` : '', tag: stateTypeLabel(m.question_type),
      }))
    } else {
      lines = (data?.review_items ?? []).map((r) => ({
        id: `review-${r.id}`, main: reviewItemTitle(r, props.node.name),
        sub: '', tag: overdueText(r.overdue_days),
        questionId: r.target_type === 'question' && r.question_id ? r.question_id : undefined,
      }))
    }
    return { key: badge.key, label: badge.label, color: badge.color, icon: badge.icon,
             count: badge.count, lines }
  })
})

async function loadStateDetails(nodeName: string) {
  const seq = ++stateSeq
  stateLoading.value = true
  stateDetails.value = null
  try {
    const result = await fetchNodeStateDetails(store.currentGraphName || undefined, nodeName, props.node?.uid)
    if (seq === stateSeq) stateDetails.value = result
  } catch {
    if (seq === stateSeq) stateDetails.value = null
  } finally {
    if (seq === stateSeq) stateLoading.value = false
  }
}

// 换节点重新拉明细；无角标的节点不请求（区块也不渲染）
watch(() => props.node?.name, (name) => {
  stateSeq += 1
  stateDetails.value = null
  stateLoading.value = false
  if (name && stateBadges.value.length) loadStateDetails(name)
}, { immediate: true })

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
  /* 容器口径（外层 .kg-chart-wrapper overflow:hidden）：用 100vh 会超出容器被裁掉、
     又不产生内部滚动，导致底部按钮（加入复习等）够不到——改为相对高并允许自身滚动 */
  max-height: calc(100% - 32px);
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  border-radius: 12px;
  overflow-y: auto;
  overscroll-behavior: contain;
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
.personal-section {
  display: flex; flex-direction: column; gap: 8px; padding: 12px; margin: 0 0 16px;
  border: 1px solid var(--bg-divider); border-radius: 10px;
  background: var(--bg-secondary);
}
.personal-badges { display: flex; flex-wrap: wrap; gap: 6px; }
.personal-badge, .personal-empty { font-size: 12px; color: var(--text-secondary); }
.personal-badge {
  padding: 2px 8px; border-radius: 999px;
  border: 1px solid var(--bg-divider); background: var(--bg-container, transparent);
}
.personal-attachments { display: flex; flex-direction: column; gap: 8px; }
.personal-attachment { padding: 8px; border-radius: 8px; background: var(--bg-container, var(--bg-secondary)); }
.pa-head { display: flex; flex-wrap: wrap; gap: 6px; font-size: 12px; }
.pa-file { font-weight: 600; color: var(--color-primary, #f5c2e7); }
.pa-node { color: var(--text-tertiary); }
.pa-quote { margin: 6px 0 0; padding-left: 8px; border-left: 2px solid var(--accent-border, var(--bg-divider)); font-size: 12px; line-height: 1.6; white-space: pre-wrap; }
.mastery-section { margin: 0 0 18px; }
.mastery-heading { display: flex; justify-content: space-between; margin-bottom: 7px; color: var(--text-secondary); font-size: 12px; }
.mastery-heading strong { font-size: 16px; }
.mastery-hint { margin: 6px 0 0; font-size: 11px; color: var(--text-tertiary); }
.section { margin-bottom: 16px; }
.section h4 { font-size: 12px; color: var(--text-tertiary); margin: 0 0 8px; letter-spacing: 0.05em; }
/* 学习状态（与图谱角标同源）：分块 + 条目列表，头行可跳对应页面 */
.state-section { margin: 0 0 18px; }
.state-section-head { display: flex; align-items: baseline; justify-content: space-between; }
.state-section-head h4 { font-size: 12px; color: var(--text-tertiary); margin: 0 0 8px; letter-spacing: 0.05em; }
.state-loading { font-size: 11px; color: var(--text-tertiary); }
.state-block { margin: 0 0 10px; border: 1px solid var(--bg-divider); border-radius: 8px; overflow: hidden; }
.state-block-head { display: flex; align-items: center; gap: 6px; padding: 7px 10px; background: var(--bg-content); }
.state-badge {
  display: inline-flex; align-items: center; justify-content: center;
  width: 16px; height: 16px; flex: none; border-radius: 50%;
  color: var(--badge-color, #e2e8f0);
  background: color-mix(in srgb, var(--badge-color, #64748b) 20%, transparent);
  border: 1px solid color-mix(in srgb, var(--badge-color, #64748b) 72%, transparent);
}
.state-badge svg { width: 10px; height: 10px; }
.state-block-title { font-size: 12px; color: var(--text-primary); font-weight: 600; }
.state-block-count { font-size: 12px; font-weight: 800; color: var(--badge-color, #e2e8f0); font-variant-numeric: tabular-nums; }
.state-jump {
  margin-left: auto; background: none; border: none; padding: 0; cursor: pointer;
  font: inherit; font-size: 11px; color: #f472b6;
}
.state-jump:hover { text-decoration: underline; }
.state-items { list-style: none; margin: 0; padding: 2px 10px 8px; }
.state-item { padding: 6px 0; border-top: 1px dashed var(--bg-divider); }
.state-item:first-child { border-top: none; }
.si-main {
  margin: 0; font-size: 12.5px; color: var(--text-primary); line-height: 1.5;
  display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;
}
.si-sub {
  margin: 2px 0 0; font-size: 11px; color: var(--text-secondary); line-height: 1.45;
  display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;
}
.si-foot { display: flex; align-items: center; gap: 8px; margin-top: 5px; }
.si-tag {
  display: inline-block; padding: 1px 7px; font-size: 10px;
  color: var(--text-tertiary); border: 1px solid var(--bg-divider); border-radius: 999px;
}
.si-go {
  margin-left: auto; background: none; border: none; padding: 0; cursor: pointer;
  font: inherit; font-size: 11px; color: #f472b6;
}
.si-go:hover { text-decoration: underline; }
.state-item-empty { padding: 6px 0; font-size: 11px; color: var(--text-tertiary); }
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
.slide-enter-active, .slide-leave-active { transition: transform 280ms var(--out), opacity 180ms; }
.slide-enter-from, .slide-leave-to { transform: translateX(100%); opacity: 0; }
</style>
