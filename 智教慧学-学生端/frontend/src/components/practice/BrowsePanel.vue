<script setup lang="ts">
/**
 * 分类题库面板 —— 按章节树 + 来源（卷子）+ 题型/难度浏览选题（aly 风格）。
 * 数据流：课程 → 绑定基准图 → 图数据 parseHierarchy 解析章节树（含"未分类"兜底组）；
 * 题目全量拉取后本地过滤（单人题库量级，无需后端分页）。
 * 勾选题目 → 复用练习面板的 idList 通道开始练习，判分/掌握度走现有闭环。
 */
import { computed, onMounted, ref } from 'vue'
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
import { parseHierarchy, type HierarchyResult } from '@/utils/kgHierarchy'

const router = useRouter()

const loading = ref(true)
const errorText = ref('')

const course = ref<Course | null>(null)
const graph = ref<KgGraphInfo | null>(null)
const questions = ref<Question[]>([])
const papers = ref<PaperListItem[]>([])
const hierarchy = ref<HierarchyResult | null>(null)

// ---- 筛选状态 ----
interface BrowseNode {
  id: string
  name: string
  isChapter: boolean
  children: BrowseNode[]
}
const tree = ref<BrowseNode[]>([])
const checkedNodeIds = ref<Set<string>>(new Set()) // 章节树勾选 = 过滤条件
const expanded = ref<Set<string>>(new Set()) // 树展开状态
const origin = ref<'all' | 'bank' | 'paper'>('all')
const paperId = ref<number | null>(null)
const typeFilter = ref<string>('')
const difficultyFilter = ref<number | null>(null)
const keyword = ref('')

// ---- 选中要练的题 ----
const picked = ref<Set<number>>(new Set())

// 做题三态徽标：right/wrong；无键=未做
const questionStatus = ref<Record<string, 'right' | 'wrong'>>({})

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

    // 基准图 → 章节树
    if (course.value.kg_id) {
      const graphs = await fetchGraphList().catch(() => [] as KgGraphInfo[])
      graph.value = graphs.find(g => g.id === course.value!.kg_id) || null
      if (graph.value) {
        const data = await fetchGraphData(graph.value.graph_name)
        hierarchy.value = parseHierarchy(data)
        tree.value = buildTree(hierarchy.value)
      }
    }

    // 题目全量 + 已入库卷子（来源下拉）+ 做题三态
    const [qs, ps, st] = await Promise.all([
      fetchQuestions(course.value.course_id),
      fetchPaperList().catch(() => [] as PaperListItem[]),
      fetchQuestionStatus(course.value.course_id).catch(() => ({})),
    ])
    questions.value = qs || []
    papers.value = ps.filter(p => p.status === 'completed')
    questionStatus.value = st
  } catch (e: any) {
    errorText.value = extractError(e, '题库加载失败')
  } finally {
    loading.value = false
  }
}

function extractError(e: any, fallback: string): string {
  const detail = e?.response?.data?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) return detail.map((d: any) => d.msg).join('；')
  return e?.message || fallback
}

// ---- 章节树构建（含"未分类"兜底组）----
function buildTree(h: HierarchyResult): BrowseNode[] {
  const build = (node: { id: string; name: string; type?: string }, depth: number): BrowseNode => {
    const isChapter = node.type === 'Chapter' && depth < 3
    const children = isChapter
      ? (h.chapterChildren.get(node.id) || []).map(c => build(c, depth + 1))
      : []
    return { id: node.id, name: node.name, isChapter, children }
  }
  const top = (h.topLevelChapters || []).map(n => build(n, 0))
  // 已入树的知识点之外（无挂接章节的节点/题）归入"未分类"组
  const inTree = new Set<string>()
  const walkNames = (nodes: BrowseNode[]) => {
    for (const n of nodes) {
      if (!n.isChapter) inTree.add(n.id)
      walkNames(n.children)
    }
  }
  walkNames(top)
  const orphans = [...h.nodeMap.values()]
    .filter(n => n.type !== 'Chapter' && !inTree.has(n.id))
    .map(n => ({ id: n.id, name: n.name, isChapter: false, children: [] as BrowseNode[] }))
  if (orphans.length) {
    top.push({ id: '__uncategorized__', name: '未挂接章节', isChapter: true, children: orphans })
  }
  // 树节点索引（含兜底组节点，nodeMap 查不到的用这里兜底）
  idToNode.value = new Map()
  const index = (nodes: BrowseNode[]) => nodes.forEach(n => { idToNode.value.set(n.id, n); index(n.children) })
  index(top)
  return top
}

function toggleExpand(node: BrowseNode) {
  const next = new Set(expanded.value)
  if (next.has(node.id)) next.delete(node.id)
  else next.add(node.id)
  expanded.value = next
}

function toggleCheck(node: BrowseNode) {
  const next = new Set(checkedNodeIds.value)
  if (next.has(node.id)) {
    next.delete(node.id)
    // 取消父节点 = 取消其全部后代
    const drop = (n: BrowseNode) => {
      next.delete(n.id)
      n.children.forEach(drop)
    }
    node.children.forEach(drop)
  } else {
    next.add(node.id)
    const add = (n: BrowseNode) => {
      next.add(n.id)
      n.children.forEach(add)
    }
    node.children.forEach(add)
  }
  checkedNodeIds.value = next
}

// 勾选的章节/知识点 → 知识点名字集合（题目按 kg_node_name 精确比对；不过滤章节时为 null = 全部）
const idToNode = ref<Map<string, BrowseNode>>(new Map())
const selectedKnowledgeNames = computed<Set<string> | null>(() => {
  if (!hierarchy.value || !checkedNodeIds.value.size) return null
  const h = hierarchy.value
  const names = new Set<string>()
  const collectChapter = (chapterId: string) => {
    ;(h.chapterKnowledgePoints.get(chapterId) || []).forEach(kp => names.add(kp.name))
    ;(h.chapterChildren.get(chapterId) || []).forEach(child => collectChapter(child.id))
  }
  for (const id of checkedNodeIds.value) {
    const graphNode = h.nodeMap.get(id)
    if (graphNode) {
      if (graphNode.type === 'Chapter') {
        collectChapter(id)
      } else {
        names.add(graphNode.name)
      }
    } else {
      // 兜底组（如"未挂接章节"）：收集其子树的知识点名
      const treeNode = idToNode.value.get(id)
      if (treeNode) {
        const walk = (n: BrowseNode) => {
          if (!n.isChapter) names.add(n.name)
          n.children.forEach(walk)
        }
        walk(treeNode)
      }
    }
  }
  return names.size ? names : null
})

const paperNameOf = computed(() => {
  const m = new Map<number, string>()
  papers.value.forEach(p => m.set(p.id, p.original_filename))
  return m
})

// ---- 本地过滤 pipeline ----
const filteredQuestions = computed(() => {
  let list = questions.value
  const names = selectedKnowledgeNames.value
  if (names) {
    list = list.filter(q => q.kg_node_name && names.has(q.kg_node_name))
  }
  if (origin.value === 'bank') {
    list = list.filter(q => !q.source_paper_id)
  } else if (origin.value === 'paper' && paperId.value != null) {
    list = list.filter(q => q.source_paper_id === paperId.value)
  }
  if (typeFilter.value) {
    list = list.filter(q => q.question_type === typeFilter.value)
  }
  if (difficultyFilter.value != null) {
    list = list.filter(q => q.question_difficulty === difficultyFilter.value)
  }
  const kw = keyword.value.trim()
  if (kw) {
    list = list.filter(q => q.question_description.includes(kw))
  }
  return list
})

// ---- 选题与开练 ----
const pickedList = computed(() => questions.value.filter(q => picked.value.has(q.question_id)))

function togglePick(id: number) {
  const next = new Set(picked.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  picked.value = next
}

const allPicked = computed(
  () => filteredQuestions.value.length > 0 && filteredQuestions.value.every(q => picked.value.has(q.question_id))
)

function togglePickAll() {
  if (allPicked.value) {
    picked.value = new Set()
  } else {
    picked.value = new Set(filteredQuestions.value.map(q => q.question_id))
  }
}

function startPractice() {
  if (!picked.value.size) return
  if (!course.value) return
  router.push({
    path: '/student/practice/panel',
    query: {
      idList: pickedList.value.map(q => q.question_id).join(','),
      module: String(course.value.course_id),
    },
  })
}

function statusLabel(q: Question): { text: string; cls: string } {
  const s = questionStatus.value[String(q.question_id)]
  if (s === 'right') return { text: '✓ 已做对', cls: 'aly-badge-green' }
  if (s === 'wrong') return { text: '✗ 做错过', cls: 'aly-badge-red' }
  return { text: '未做', cls: 'aly-badge-orange' }
}

function sourceLabel(q: Question): string {
  if (!q.source_paper_id) return '题库'
  return paperNameOf.value.get(q.source_paper_id) || `卷#${q.source_paper_id}`
}
</script>

<template>
  <div class="panel-body">
    <div v-if="loading" class="aly-empty"><span>正在加载题库…</span></div>
    <div v-else-if="errorText" class="error-box">
      <span>{{ errorText }}</span>
      <button class="aly-btn-ghost" @click="load">重试</button>
    </div>

    <div v-else class="browse-layout">
      <!-- 左列：章节树 + 筛选器 -->
      <aside class="side">
        <div class="aly-section-title">章节浏览（{{ graph?.original_filename || '未绑定基准图' }}）</div>
        <div v-if="!tree.length" class="side-empty">课程未绑定图谱，无法按章节浏览</div>
        <div v-else class="tree">
          <template v-for="root in tree" :key="root.id">
            <div class="tree-row" :class="{ chapter: root.isChapter }">
              <span
                v-if="root.isChapter && root.children.length"
                class="arrow" :class="{ open: expanded.has(root.id) }"
                @click="toggleExpand(root)"
              >▸</span>
              <label class="tree-label" @click.stop>
                <input
                  type="checkbox"
                  :checked="checkedNodeIds.has(root.id)"
                  @change="toggleCheck(root)"
                />
                <span class="tree-name mono" :title="root.name">{{ root.name }}</span>
              </label>
            </div>
            <template v-if="root.isChapter && expanded.has(root.id)">
              <template v-for="child in root.children" :key="child.id">
                <div class="tree-row depth-1">
                  <span
                    v-if="child.isChapter && child.children.length"
                    class="arrow" :class="{ open: expanded.has(child.id) }"
                    @click="toggleExpand(child)"
                  >▸</span>
                  <label class="tree-label" @click.stop>
                    <input
                      type="checkbox"
                      :checked="checkedNodeIds.has(child.id)"
                      @change="toggleCheck(child)"
                    />
                    <span class="tree-name mono" :title="child.name">{{ child.name }}</span>
                  </label>
                </div>
                <div v-if="child.isChapter && expanded.has(child.id)">
                  <div v-for="leaf in child.children" :key="leaf.id" class="tree-row depth-2">
                    <label class="tree-label" @click.stop>
                      <input
                        type="checkbox"
                        :checked="checkedNodeIds.has(leaf.id)"
                        @change="toggleCheck(leaf)"
                      />
                      <span class="tree-name mono" :title="leaf.name">{{ leaf.name }}</span>
                    </label>
                  </div>
                </div>
              </template>
            </template>
          </template>
        </div>

        <div class="aly-section-title">筛选</div>
        <div class="filters">
          <select v-model="origin" class="f-select">
            <option value="all">全部来源</option>
            <option value="bank">仅题库种子</option>
            <option value="paper" :disabled="!papers.length">按卷子</option>
          </select>
          <select v-if="origin === 'paper'" v-model.number="paperId" class="f-select">
            <option :value="null" disabled>选择卷子</option>
            <option
              v-for="p in papers"
              :key="p.id"
              :value="p.id"
              :disabled="!p.ingested_count"
            >
              {{ p.original_filename.slice(0, 24) }}
              {{ p.ingested_count ? `（已入库 ${p.ingested_count} 题）` : '（未入库——先到急救页入库可练）' }}
            </option>
          </select>
          <select v-model="typeFilter" class="f-select">
            <option value="">全部题型</option>
            <option v-for="(label, code) in TYPE_LABEL" :key="code" :value="code">{{ label }}</option>
          </select>
          <select v-model.number="difficultyFilter" class="f-select">
            <option :value="null">全部难度</option>
            <option v-for="(label, d) in DIFFICULTY_LABEL" :key="d" :value="Number(d)">{{ label }}</option>
          </select>
          <input v-model="keyword" class="f-input" placeholder="搜索题干关键字…" />
        </div>
      </aside>

      <!-- 右列：题目列表 -->
      <section class="main">
        <div class="list-head">
          <span class="count">筛选出 <b>{{ filteredQuestions.length }}</b> 题 · 已选 <b>{{ picked.size }}</b> 题</span>
          <button class="aly-btn-ghost" :disabled="!filteredQuestions.length" @click="togglePickAll">
            {{ allPicked ? '取消全选' : '全选筛选结果' }}
          </button>
        </div>

        <div v-if="!filteredQuestions.length" class="aly-empty">
          <span>没有符合筛选条件的题目——换个章节/来源/题型试试</span>
        </div>
        <div v-else class="q-list">
          <label
            v-for="q in filteredQuestions"
            :key="q.question_id"
            class="q-row"
            :class="{ picked: picked.has(q.question_id) }"
          >
            <input
              type="checkbox"
              :checked="picked.has(q.question_id)"
              @change="togglePick(q.question_id)"
            />
            <span class="q-type">{{ TYPE_LABEL[q.question_type] ?? q.question_type }}</span>
            <span class="q-diff" :title="`难度 ${q.question_difficulty}`">{{ DIFFICULTY_LABEL[q.question_difficulty] ?? q.question_difficulty }}</span>
            <span class="q-content" :title="q.question_description">{{ q.question_description }}</span>
            <span v-if="q.kg_node_name" class="q-node mono">{{ q.kg_node_name }}</span>
            <span class="aly-badge" :class="statusLabel(q).cls">{{ statusLabel(q).text }}</span>
            <span class="aly-badge" :class="q.source_paper_id ? 'aly-badge-accent' : 'aly-badge-green'">
              {{ sourceLabel(q) }}
            </span>
          </label>
        </div>

        <div class="action-bar">
          <button class="aly-btn" :disabled="!picked.size" @click="startPractice">
            开始练习（{{ picked.size }} 题）→
          </button>
          <span class="action-note">判分与掌握度计入做题闭环；选择题可只挑不会的</span>
        </div>
      </section>
    </div>
  </div>
</template>

<style scoped lang="scss">
.panel-body {
  min-height: 420px;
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

.browse-layout {
  display: grid;
  grid-template-columns: 280px 1fr;
  gap: 16px;
  align-items: start;
}

.side {
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-md);
  padding: 14px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 640px;
  overflow-y: auto;

  .side-empty {
    font-size: 12px;
    color: var(--text-tertiary);
    padding: 8px 0;
  }
}

.tree {
  display: flex;
  flex-direction: column;
}

.tree-row {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 3px 4px;
  border-radius: var(--radius-sm);
  font-size: 12px;

  &:hover {
    background: var(--accent-soft);
  }

  &.chapter > .tree-label .tree-name {
    font-weight: 700;
    color: var(--text-primary);
  }

  &.depth-1 {
    margin-left: 18px;
  }

  &.depth-2 {
    margin-left: 36px;
  }

  .arrow {
    width: 14px;
    color: var(--text-tertiary);
    cursor: pointer;
    transition: transform 0.15s ease;
    flex-shrink: 0;

    &.open {
      transform: rotate(90deg);
    }
  }

  .tree-label {
    display: flex;
    align-items: center;
    gap: 6px;
    cursor: pointer;
    min-width: 0;

    input[type='checkbox'] {
      accent-color: var(--color-primary);
      flex-shrink: 0;
    }

    .tree-name {
      color: var(--text-secondary);
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
  }
}

.filters {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.f-select,
.f-input {
  width: 100%;
  padding: 7px 10px;
  border-radius: var(--radius-md);
  border: 1px solid var(--bg-divider);
  background: var(--bg-primary);
  color: var(--text-primary);
  font-size: 12px;
}

.main {
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
}

.list-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 12px;
  color: var(--text-tertiary);

  b {
    color: var(--color-primary);
  }
}

.q-list {
  display: flex;
  flex-direction: column;
  border: 1px solid var(--bg-divider);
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
  }

  &.picked {
    background: var(--accent-soft);
  }

  input[type='checkbox'] {
    accent-color: var(--color-primary);
    flex-shrink: 0;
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
}

.action-bar {
  display: flex;
  align-items: center;
  gap: 14px;

  .action-note {
    font-size: 11px;
    color: var(--text-tertiary);
  }
}
</style>
