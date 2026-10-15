<script setup lang="ts">
/**
 * 分类题库面板 —— 模块入口式（2026-10-08 交互重构）：
 * 第一层：章节一张模块卡、每张已入库试卷一张模块卡（三态计数概览，点卡片进入模块）；
 * 第二层：模块题目列表（点任意一题进入练习，复用 idList 通道在模块内顺序切换）。
 * 章节粒度：基准图顶层是"数据结构"根章，章级（第1章…第8章/笔记章）挂在其下一层——
 * 顶层章若有子章节则展开为子章模块（题目按子章整棵知识点子树递归归属），
 * 无子章节的顶层章自身成卡；根章直挂知识点与未挂接题统一落"未挂接知识点"兜底卡。
 * 归属为并集语义：共享知识点（多章"包含"同一知识点）的题会在多个章节模块出现——
 * 图谱本就是多引用结构，并集保证任何章模块都不藏题。
 * 数据流：课程 → 绑定基准图 → parseHierarchy 解析章节；题目全量拉取后本地归组（单人题库量级）。
 */
import { computed, onActivated, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  fetchCourses,
  fetchQuestions,
  fetchQuestionStatus,
  type Course,
  type Question,
} from '@/api/practice'
import { fetchGraphList, fetchGraphData, type KgGraphInfo } from '@/api/knowledge'
import { fetchPaperList, type PaperListItem } from '@/api/exam'
import { fetchMasteryBatch, type MasteryNodeState } from '@/api/learning'
import { parseHierarchy, collectChapterKpIds, type HierarchyResult } from '@/utils/kgHierarchy'

const router = useRouter()

const loading = ref(true)
const loaded = ref(false)
const errorText = ref('')

const course = ref<Course | null>(null)
const graph = ref<KgGraphInfo | null>(null)
const questions = ref<Question[]>([])
const papers = ref<PaperListItem[]>([])
const hierarchy = ref<HierarchyResult | null>(null)

// 做题三态徽标：right/wrong；无键=未做
const questionStatus = ref<Record<string, 'right' | 'wrong'>>({})

// 题目所属知识点的账本证据（掌握度增强 P1）：名字 → {answered_count, correct_count, confidence}
const nodeStates = ref<Record<string, MasteryNodeState>>({})

const TYPE_LABEL: Record<string, string> = {
  single_choice: '单选',
  multiple_choice: '多选',
  true_false: '判断',
  fill_blank: '填空',
  Fill_blanks: '填空',
  Q_A: '简答',
}
const DIFFICULTY_LABEL: Record<number, string> = {
  1: '入门', 2: '基础', 3: '中等', 4: '较难', 5: '困难',
}

onMounted(load)

async function load() {
  loading.value = true
  errorText.value = ''
  try {
    const courses = await fetchCourses()
    course.value = courses.find(c => c.kg_id) || courses[0] || null
    if (!course.value) {
      throw new Error('没有可用课程')
    }

    // 基准图 → 章节层级
    if (course.value.kg_id) {
      const graphs = await fetchGraphList().catch(() => [] as KgGraphInfo[])
      graph.value = graphs.find(g => g.id === course.value!.kg_id) || null
      if (graph.value) {
        const data = await fetchGraphData(graph.value.graph_name)
        hierarchy.value = parseHierarchy(data)
      }
    }

    await refreshData()
    loaded.value = true
  } catch (e: any) {
    errorText.value = extractError(e, '题库加载失败')
  } finally {
    loading.value = false
  }
}

/** 静默刷新题目/卷子/三态（KeepAlive 回到标签页时不重置视图状态） */
async function refreshData() {
  if (!course.value) return
  try {
    const [qs, ps, st] = await Promise.all([
      fetchQuestions(course.value.course_id),
      fetchPaperList().catch(() => [] as PaperListItem[]),
      fetchQuestionStatus(course.value.course_id).catch(() => ({})),
    ])
    questions.value = qs || []
    papers.value = ps.filter(p => p.status === 'completed')
    questionStatus.value = st
    // 逐题透出该知识点的"依据 N 次作答（对 M）"——命名与后端账本出口一致，不新增账本
    const names = [...new Set((qs || []).map(q => q.kg_node_name).filter((n): n is string => !!n))]
    nodeStates.value = names.length
      ? (await fetchMasteryBatch(course.value.course_id, names).catch(() => null))?.node_states || {}
      : {}
  } catch {
    // 静默失败，保留旧数据
  }
}

/** 题目所属知识点的证据文案；无作答记录返回空串（不显示） */
function evidenceText(q: Question): string {
  const st = q.kg_node_name ? nodeStates.value[q.kg_node_name] : null
  if (!st || !st.answered_count) return ''
  return `依据 ${st.answered_count} 次作答（对 ${st.correct_count}）`
}

/** 证据量分档，供样式弱化"样本少"的提示 */
function evidenceConfidence(q: Question): string {
  const st = q.kg_node_name ? nodeStates.value[q.kg_node_name] : null
  return st?.confidence || 'none'
}

// KeepAlive：切走再切回（做完题回来）时计数与徽标要跟手
onActivated(() => {
  if (loaded.value) refreshData()
})

function extractError(e: any, fallback: string): string {
  const detail = e?.response?.data?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) return detail.map((d: any) => d.msg).join('；')
  return e?.message || fallback
}

// ---- 模块归组 ----
interface ModuleCard {
  key: string
  type: 'chapter' | 'paper'
  name: string
  questionIds: number[]
  linkable: boolean
  /** chapter：模块覆盖的知识点名集合（随机刷抽题范围） */
  names: string[]
  /** paper：随机刷抽题范围 */
  paperId?: number
  /** 不可进入时的提示（如试卷未入库） */
  hint?: string
}

/** 章节归属的全部知识点名（含子章节递归；防环版共享函数，环上章只展开一次） */
function collectChapterKpNames(chapterId: string, into: Set<string>) {
  const h = hierarchy.value
  if (!h) return
  for (const kpId of collectChapterKpIds(h, chapterId)) {
    const kp = h.nodeMap.get(kpId)
    if (kp) into.add(kp.name)
  }
}

const chapterCards = computed<ModuleCard[]>(() => {
  const h = hierarchy.value
  if (!h) return []
  const cards: ModuleCard[] = []

  const buildCard = (node: { id: string; name: string }) => {
    const names = new Set<string>()
    collectChapterKpNames(node.id, names)
    const nameSet = names
    const ids = questions.value
      .filter(q => q.kg_node_name && nameSet.has(q.kg_node_name))
      .map(q => q.question_id)
    cards.push({
      key: `chapter:${node.id}`,
      type: 'chapter',
      name: node.name,
      questionIds: ids,
      linkable: ids.length > 0,
      names: [...names],
    })
  }

  // 顶层章（如"数据结构"根章）有子章节 → 展开为章级模块；无子章节 → 自身成卡。
  // 归属为并集语义：共享知识点（如"广度优先搜索"同挂第3章综合应用与第6章图遍历）的题
  // 会在多个章节模块出现——图里本就是多引用，单归属必然把题藏错地方；
  // 根章直挂/孤儿知识点不在任何卡内，由"未挂接知识点"兜底卡收口。
  for (const top of h.topLevelChapters) {
    const children = h.chapterChildren.get(top.id) || []
    if (children.length) children.forEach(buildCard)
    else buildCard(top)
  }
  return cards
})

// 未挂接到任何章节知识点的题（含无挂接题）兜底归组
const uncategorizedCard = computed<ModuleCard | null>(() => {
  const assigned = new Set<string>()
  chapterCards.value.forEach(c => c.names.forEach(n => assigned.add(n)))
  const ids = questions.value
    .filter(q => !q.kg_node_name || !assigned.has(q.kg_node_name))
    .map(q => q.question_id)
  if (!ids.length) return null
  return {
    key: 'uncategorized',
    type: 'chapter',
    name: '未挂接知识点',
    questionIds: ids,
    linkable: true,
    names: [],
  }
})

const paperCards = computed<ModuleCard[]>(() =>
  papers.value.map(p => {
    const ids = questions.value
      .filter(q => q.source_paper_id === p.id)
      .map(q => q.question_id)
    const ingested = (p.ingested_count ?? 0) > 0
    return {
      key: `paper:${p.id}`,
      type: 'paper' as const,
      name: p.original_filename,
      questionIds: ids,
      linkable: ingested && ids.length > 0,
      names: [],
      paperId: p.id,
      hint: !ingested ? '未入库——先到急救页入库可练' : '题库中暂无该卷题目',
    }
  })
)

// ---- 第二层：模块题目列表 ----
const activeKey = ref<string | null>(null)

const activeCard = computed<ModuleCard | null>(() => {
  if (!activeKey.value) return null
  if (activeKey.value === 'uncategorized') return uncategorizedCard.value
  return chapterCards.value.find(c => c.key === activeKey.value)
    || paperCards.value.find(c => c.key === activeKey.value)
    || null
})

const activeQuestions = computed<Question[]>(() => {
  const card = activeCard.value
  if (!card) return []
  const byId = new Map(questions.value.map(q => [q.question_id, q]))
  return card.questionIds.map(id => byId.get(id)).filter((q): q is Question => !!q)
})

function openModule(card: ModuleCard) {
  if (!card.linkable) {
    ElMessage.info(card.hint || '该模块暂无题目')
    return
  }
  activeKey.value = card.key
}

function backToModules() {
  activeKey.value = null
}

/** 模块是否支持随机刷（章节需有知识点范围；试卷按来源过滤；兜底组不提供） */
function flowable(card: ModuleCard): boolean {
  if (!card.linkable) return false
  return card.type === 'paper' || card.names.length > 0
}

function startFlow(card: ModuleCard) {
  if (!course.value) return
  const query: Record<string, string> = { mode: 'flow', module: String(course.value.course_id) }
  if (card.type === 'paper' && card.paperId != null) query.paper = String(card.paperId)
  else if (card.names.length) query.names = card.names.join(',')
  router.push({ path: '/student/practice/panel', query })
}

/** 点题进入练习：带整个模块的 idList，练习面板内可顺序前后切换 */
function practiceAt(index: number) {
  if (!course.value || !activeCard.value) return
  router.push({
    path: '/student/practice/panel',
    query: {
      module: String(course.value.course_id),
      idList: activeCard.value.questionIds.join(','),
      randomIndex: String(index),
    },
  })
}

function statusLabel(q: Question): { text: string; cls: string } {
  const s = questionStatus.value[String(q.question_id)]
  if (s === 'right') return { text: '✓ 已做对', cls: 'aly-badge-green' }
  if (s === 'wrong') return { text: '✗ 做错过', cls: 'aly-badge-red' }
  return { text: '未做', cls: 'aly-badge-orange' }
}
</script>

<template>
  <div class="panel-body">
    <div v-if="loading" class="card-grid">
      <div v-for="i in 6" :key="i" class="aly-skeleton skel-card" />
    </div>
    <div v-else-if="errorText" class="error-box">
      <span>{{ errorText }}</span>
      <button class="aly-btn-ghost" @click="load">重试</button>
    </div>

    <!-- 第二层：模块题目列表 -->
    <div v-else-if="activeCard" class="module-list">
      <div class="list-head">
        <button class="aly-btn-ghost" @click="backToModules">← 返回模块</button>
        <span class="list-title mono" :title="activeCard.name">{{ activeCard.name }}</span>
        <span class="list-stats mono">
          共 <b>{{ activeCard.questionIds.length }}</b>
        </span>
        <button v-if="flowable(activeCard)" class="aly-btn" @click="startFlow(activeCard)">
          随机刷题 →
        </button>
      </div>

      <div v-if="!activeQuestions.length" class="aly-empty"><span>该模块暂无题目</span></div>
      <div v-else class="q-list">
        <div
          v-for="(q, i) in activeQuestions"
          :key="q.question_id"
          class="q-row"
          @click="practiceAt(i)"
        >
          <span class="q-index mono">{{ i + 1 }}</span>
          <span class="q-type">{{ TYPE_LABEL[q.question_type] ?? q.question_type }}</span>
          <span class="q-diff" :title="`难度 ${q.question_difficulty}`">{{ DIFFICULTY_LABEL[q.question_difficulty] ?? q.question_difficulty }}</span>
          <span class="q-content" :title="q.question_description">{{ q.question_description }}</span>
          <span v-if="q.kg_node_name" class="q-node mono">{{ q.kg_node_name }}</span>
          <span
            v-if="evidenceText(q)"
            class="q-evidence"
            :class="`lv-${evidenceConfidence(q)}`"
            :title="evidenceConfidence(q) === 'low' ? '作答样本较少，仅供参考' : ''"
          >{{ evidenceText(q) }}</span>
          <span class="aly-badge" :class="statusLabel(q).cls">{{ statusLabel(q).text }}</span>
          <span class="q-go">去做题 →</span>
        </div>
      </div>
    </div>

    <!-- 第一层：模块入口 -->
    <div v-else class="modules-view">
      <div class="module-section">
        <div class="aly-section-title">章节模块（{{ chapterCards.length }}）</div>
        <div class="card-grid">
          <div
            v-for="card in chapterCards"
            :key="card.key"
            class="bank-card"
            :class="{ disabled: !card.linkable }"
            @click="openModule(card)"
          >
            <div class="card-name mono" :title="card.name">{{ card.name }}</div>
            <div class="card-stats mono">
              <template v-if="card.questionIds.length">
                共 {{ card.questionIds.length }}
              </template>
              <i v-else class="c-none">暂无题目</i>
            </div>
            <div class="card-foot">
              <span class="enter-hint">{{ card.linkable ? '进入模块 →' : '' }}</span>
              <button v-if="flowable(card)" class="aly-btn-ghost" @click.stop="startFlow(card)">随机刷</button>
            </div>
          </div>

          <!-- 未挂接知识点的题兜底组 -->
          <div
            v-if="uncategorizedCard"
            class="bank-card"
            @click="openModule(uncategorizedCard)"
          >
            <div class="card-name mono">{{ uncategorizedCard.name }}</div>
            <div class="card-stats mono">
              共 {{ uncategorizedCard.questionIds.length }}
            </div>
            <div class="card-foot">
              <span class="enter-hint">进入模块 →</span>
            </div>
          </div>
        </div>
      </div>

      <div v-if="paperCards.length" class="module-section">
        <div class="aly-section-title">试卷模块（{{ paperCards.length }}）</div>
        <div class="card-grid">
          <div
            v-for="card in paperCards"
            :key="card.key"
            class="bank-card paper"
            :class="{ disabled: !card.linkable }"
            @click="openModule(card)"
          >
            <div class="card-name mono" :title="card.name">{{ card.name }}</div>
            <div class="card-stats mono">
              <template v-if="card.linkable">
                共 {{ card.questionIds.length }}
              </template>
              <i v-else class="c-none">{{ card.hint }}</i>
            </div>
            <div class="card-foot">
              <span class="enter-hint">{{ card.linkable ? '进入模块 →' : '' }}</span>
              <button v-if="flowable(card)" class="aly-btn-ghost" @click.stop="startFlow(card)">随机刷</button>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped lang="scss">
.panel-body {
  min-height: 420px;
  /* 对错柔和色走全局令牌 --soft-right/--soft-wrong（aly.scss 深浅双主题定义） */
}

.error-box {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  border: 1px solid var(--orange);
  border-radius: var(--radius-md);
  padding: 14px 18px;
  color: var(--text-secondary);
  font-size: 13px;
}

.modules-view {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.module-section {
  .aly-section-title {
    margin-bottom: 10px;
  }
}

.card-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(230px, 1fr));
  gap: 12px;
}

.bank-card {
  /* 模块卡走"粉描边"方案（用户反馈）：卡底保持常规面板色，粉色集中在描边与标题，
     悬停铺极淡粉晕。描边浓度高于 --accent-border（0.45 vs 0.32）是设计决定，保留局部值 */
  --card-bg: var(--bg-secondary);
  --card-bg-hover: var(--accent-soft);
  --card-border: rgba(244, 114, 182, 0.45);
  --card-title: var(--color-primary);
  --card-text: #d8c3d2;

  html[data-theme='light'] & {
    --card-border: rgba(219, 39, 119, 0.35);
    --card-text: #6d5560;
  }

  background: var(--card-bg);
  border: 1px solid var(--card-border);
  border-radius: var(--radius-md);
  padding: 14px 16px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  cursor: pointer;
  transition: all 0.2s ease;

  &:hover {
    background: var(--card-bg-hover);
    transform: translateY(-2px);

    .enter-hint {
      opacity: 1;
    }
  }

  &.disabled {
    cursor: default;
    opacity: 0.65;

    &:hover {
      background: var(--card-bg);
      transform: none;
    }
  }

  &.paper .card-name::before {
    content: '卷 ';
    color: var(--color-primary);
    font-weight: 700;
  }

  .card-name {
    font-size: 13px;
    font-weight: 700;
    color: var(--card-title);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .card-stats {
    font-size: 11px;
    color: var(--card-text);

    i {
      font-style: normal;
    }

    .c-right { color: var(--soft-right); }
    .c-wrong { color: var(--soft-wrong); }
    .c-none { color: var(--orange); }
  }

  .card-foot {
    display: flex;
    align-items: center;
    justify-content: space-between;
    min-height: 26px;

    .enter-hint {
      font-size: 11px;
      color: var(--color-primary);
      opacity: 0.7;
      transition: opacity 0.2s ease;
    }

    .aly-btn-ghost {
      font-size: 11px;
      padding: 3px 10px;
    }
  }
}

.module-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.list-head {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;

  .list-title {
    font-size: 14px;
    font-weight: 700;
    color: var(--color-primary);
    max-width: 320px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .list-stats {
    font-size: 12px;
    color: var(--text-tertiary);
    flex: 1;

    b { color: var(--text-primary); }

    i {
      font-style: normal;
      &.c-right { color: var(--soft-right); }
      &.c-wrong { color: var(--soft-wrong); }
    }
  }

  .aly-btn {
    font-size: 12px;
    padding: 5px 14px;
  }
}

.q-list {
  display: flex;
  flex-direction: column;
  background: var(--bg-secondary);
  border: 1px solid var(--accent-border);
  border-radius: var(--radius-md);
  overflow: hidden;
  max-height: 520px;
  overflow-y: auto;
}

.q-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px 14px;
  border-bottom: 1px solid var(--bg-divider);
  font-size: 12px;
  cursor: pointer;

  &:hover {
    background: var(--accent-soft);

    .q-go {
      color: var(--color-primary);
    }
  }

  .q-index {
    color: var(--text-tertiary);
    width: 26px;
    flex-shrink: 0;
    text-align: right;
  }

  .q-type {
    color: var(--color-primary);
    font-weight: 700;
    flex-shrink: 0;
    width: 34px;
  }

  .q-diff {
    color: var(--text-tertiary);
    flex-shrink: 0;
    width: 32px;
  }

  .q-content {
    flex: 1;
    color: var(--text-secondary);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    min-width: 0;
  }

  .q-node {
    color: var(--text-tertiary);
    font-size: 11px;
    max-width: 110px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    flex-shrink: 0;
  }

  .q-evidence {
    flex-shrink: 0;
    font-size: 11px;
    color: var(--text-tertiary);

    /* 样本少（低置信）弱化显示，避免"答 1 次=已掌握"的观感 */
    &.lv-low { opacity: 0.6; }
  }

  .q-go {
    font-size: 11px;
    color: var(--text-tertiary);
    flex-shrink: 0;
    transition: color 0.15s ease;
  }

  /* 对错徽标柔和化（仅本题库列表，不动全局 aly-badge）；"未做"转中性灰，焦点留给错题/已做对 */
  .aly-badge-green {
    color: var(--soft-right);
    border-color: var(--soft-right);
    background: var(--soft-right-bg);
  }

  .aly-badge-red {
    color: var(--soft-wrong);
    border-color: var(--soft-wrong);
    background: var(--soft-right-bg);
  }

  .aly-badge-orange {
    color: var(--text-tertiary);
    border-color: var(--bg-divider);
  }
}


/* 加载骨架卡（题库模块卡形状） */
.skel-card {
  height: 96px;
}
</style>
