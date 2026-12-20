<script setup lang="ts">
import VisualLab from '@/features/visual-apps/VisualLab.vue'
import { STUDENT_PRACTICE_PANEL } from '@/router/paths'
/**
 * 做题记录面板 —— 章节级分组错题列表（2026-10-08 按用户反馈改版）。
 * 原按学科分组粒度过大（单科平台即一坨平铺），改为：
 *   左栏章节过滤（章名 + 当前错题数，单科平台不保留学科层）；
 *   右侧按章分组 + 章内「重练本章」直接进刷题流（names 范围，未做优先/错题重现）；
 *   章节归属复用分类题库 BrowsePanel 的同套口径——基准图 parseHierarchy 子章整棵子树递归、
 *   并集语义（共享知识点多章同现，不藏题），未挂接知识点落"未挂接"兜底组。
 * 数据接口：/practice/wrong-records-grouped + /kg/graph/data（章节树），零后端改动。
 */
import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { fetchCourses, fetchWrongRecordsGrouped, type Course, type ExerciseRecordListItem } from '@/api/practice'
import { fetchGraphList, fetchGraphData, type KgGraphInfo } from '@/api/knowledge'
import { parseHierarchy, collectChapterKpIds, type HierarchyResult } from '@/utils/kgHierarchy'
import { formatUtcDateTime } from '@/utils/datetime'
import { accountSnapshot, isCurrentAccount } from '@/utils/accountSession'
import { answerLabel, wrongRecordIssue } from '@/features/visual-entry-sources/entrySources'
import { ReplayGuard } from '@/features/visual-entry-sources/sourceLifecycle'
import AlyIllustration from '@/components/aly/AlyIllustration.vue'

interface WrongGroup {
  course_name: string
  records: ExerciseRecordListItem[]
}

interface ChapterGroup {
  key: string
  name: string
  records: ExerciseRecordListItem[]
  /** 章覆盖的知识点名集合（重练本章的抽题范围）；兜底组为空 */
  names: string[]
}

const router = useRouter()

const loading = ref(true)
const errorText = ref('')
const course = ref<Course | null>(null)
const groupedWrongRecords = ref<Record<number, WrongGroup>>({})
const hierarchy = ref<HierarchyResult | null>(null)
const session = accountSnapshot()
const loads = new ReplayGuard()

// 全部错题平铺（单科平台直接摊开；多科时按所选课程收敛）
const allRecords = computed<ExerciseRecordListItem[]>(() => {
  const lists = Object.values(groupedWrongRecords.value)
  return lists.flatMap(g => g.records)
})

// ---- 章节归属（与 BrowsePanel 同口径：顶层章展开为子章、并集语义、未挂接兜底） ----

/** 章节归属的全部知识点名（含子章节递归；防环版共享函数，环上章只展开一次） */
function collectChapterKpNames(chapterId: string, into: Set<string>) {
  const h = hierarchy.value
  if (!h) return
  for (const kpId of collectChapterKpIds(h, chapterId)) {
    const kp = h.nodeMap.get(kpId)
    if (kp) into.add(kp.name)
  }
}

const chapterGroups = computed<ChapterGroup[]>(() => {
  const h = hierarchy.value
  if (!h) return []
  const groups: ChapterGroup[] = []

  const buildGroup = (node: { id: string; name: string }) => {
    const names = new Set<string>()
    collectChapterKpNames(node.id, names)
    const records = allRecords.value.filter(r => r.kg_node_name && names.has(r.kg_node_name))
    if (!records.length) return
    groups.push({
      key: `chapter:${node.id}`,
      name: node.name,
      records,
      names: [...names],
    })
  }

  for (const top of h.topLevelChapters) {
    const children = h.chapterChildren.get(top.id) || []
    if (children.length) children.forEach(buildGroup)
    else buildGroup(top)
  }
  return groups
})

/** 未挂接知识点/挂接不在任何章子树内的错题兜底组 */
const uncategorizedGroup = computed<ChapterGroup | null>(() => {
  const assigned = new Set<string>()
  chapterGroups.value.forEach(g => g.names.forEach(n => assigned.add(n)))
  const records = allRecords.value.filter(r => !r.kg_node_name || !assigned.has(r.kg_node_name))
  if (!records.length) return null
  return { key: 'uncategorized', name: '未挂接知识点', records, names: [] }
})

const allGroups = computed<ChapterGroup[]>(() => {
  const groups = [...chapterGroups.value]
  if (uncategorizedGroup.value) groups.push(uncategorizedGroup.value)
  return groups
})

// ---- 过滤与搜索 ----

const searchQuery = ref('')
const selectedChapterKey = ref<string | null>(null)
// 默认展开全部章分组；点组头可折叠
const collapsedKeys = ref<Set<string>>(new Set())

const filteredGroups = computed<ChapterGroup[]>(() => {
  let groups = allGroups.value
  if (selectedChapterKey.value) {
    groups = groups.filter(g => g.key === selectedChapterKey.value)
  }
  const keyword = searchQuery.value.trim().toLowerCase()
  if (!keyword) return groups
  return groups
    .map(g => ({
      ...g,
      records: g.records.filter(r =>
        (r.question_description || '').toLowerCase().includes(keyword)
        || (r.kg_node_name || '').toLowerCase().includes(keyword)
        || g.name.toLowerCase().includes(keyword),
      ),
    }))
    .filter(g => g.records.length > 0)
})

const hasNoRecords = computed(() => effectiveGroups.value.length === 0)

function toggleChapterFilter(key: string) {
  selectedChapterKey.value = selectedChapterKey.value === key ? null : key
}

function toggleCollapse(key: string) {
  const next = new Set(collapsedKeys.value)
  if (next.has(key)) next.delete(key)
  else next.add(key)
  collapsedKeys.value = next
}

// ---- 动作 ----

/** 重练本章：带该章知识点集合进刷题流（未做优先 + 错题重现） */
function retrainChapter(group: ChapterGroup) {
  if (!course.value || !group.names.length) return
  router.push({
    path: STUDENT_PRACTICE_PANEL,
    query: {
      mode: 'flow',
      module: String(course.value.course_id),
      names: group.names.join(','),
    },
  })
}

/** 点击错题行直接重做（原为双击，隐藏交互改明示） */
function redoRecord(record: ExerciseRecordListItem) {
  const cid = course.value?.course_id
  if (!cid) return
  router.push({
    path: STUDENT_PRACTICE_PANEL,
    query: { questionId: String(record.question_id), module: String(cid) },
  })
}

// ---- 加载 ----

async function load() {
  if (!isCurrentAccount(session)) {
    loading.value = false
    errorText.value = '账号已在其他标签页切换，请刷新页面。'
    return
  }
  const token = loads.begin()
  loading.value = true
  errorText.value = ''
  try {
    const [courses, grouped] = await Promise.all([
      fetchCourses(),
      fetchWrongRecordsGrouped(),
    ])
    if (!loads.isCurrent(token) || !isCurrentAccount(session)) return
    course.value = courses.find(c => c.kg_id) || courses[0] || null
    groupedWrongRecords.value = grouped || {}

    // 章节树：课程绑定基准图 → parseHierarchy（失败安静降级为不分组的单列表）
    if (course.value?.kg_id) {
      try {
        const graphs = await fetchGraphList()
        if (!loads.isCurrent(token) || !isCurrentAccount(session)) return
        const g: KgGraphInfo | undefined = (graphs || []).find(x => x.id === course.value!.kg_id)
        if (g) {
          const data = await fetchGraphData(g.graph_name)
          if (!loads.isCurrent(token) || !isCurrentAccount(session)) return
          hierarchy.value = parseHierarchy(data)
        }
      } catch {
        if (loads.isCurrent(token)) hierarchy.value = null
      }
    }
  } catch (e: any) {
    if (!loads.isCurrent(token) || !isCurrentAccount(session)) return
    console.error('获取数据失败:', e)
    errorText.value = e?.message || '获取数据失败'
    ElMessage.error('获取错题记录失败')
  } finally {
    if (loads.isCurrent(token)) loading.value = false
  }
}

function onStorage() {
  if (isCurrentAccount(session)) return
  loads.invalidate()
  course.value = null
  groupedWrongRecords.value = {}
  hierarchy.value = null
  selectedChapterKey.value = null
  searchQuery.value = ''
  collapsedKeys.value = new Set()
  errorText.value = '账号已在其他标签页切换，请刷新页面。'
  loading.value = false
}

onMounted(() => {
  window.addEventListener('storage', onStorage)
  void load()
})
onBeforeUnmount(() => window.removeEventListener('storage', onStorage))

// 无章节树时的兜底：全部错题归入一个组，保证记录不丢
const effectiveGroups = computed<ChapterGroup[]>(() => {
  if (filteredGroups.value.length) return filteredGroups.value
  if (!hierarchy.value && allRecords.value.length) {
    return [{ key: 'all', name: course.value?.course_name || '全部错题', records: allRecords.value, names: [] }]
  }
  return filteredGroups.value
})

// created_at 由数据库按 UTC 存储，必须按 UTC 解析后转本地时区展示
const formatDate = (dateStr: string) => formatUtcDateTime(dateStr)
</script>

<template>
  <div class="panel-body">
    <div v-if="loading" class="skel-list">
      <div v-for="i in 4" :key="i" class="aly-skeleton skel-row" :style="{ width: 100 - (i % 3) * 10 + '%' }" />
    </div>
    <div v-else-if="errorText" class="error-box">
      <span>{{ errorText }}</span>
      <button class="aly-btn-ghost" @click="load">重试</button>
    </div>

    <div v-else class="records-layout">
      <!-- 左侧：章节过滤（单科平台不保留学科层） -->
      <div class="left-col">
        <div class="aly-section-title">按章节查看</div>
        <div class="chapter-grid">
          <button
            v-for="g in allGroups"
            :key="g.key"
            class="aly-card chapter-card"
            :class="{ active: selectedChapterKey === g.key }"
            @click="toggleChapterFilter(g.key)"
          >
            <span class="chapter-name" :title="g.name">{{ g.name }}</span>
            <span class="chapter-count mono">{{ g.records.length }} 道当前错题</span>
          </button>
          <div v-if="!allGroups.length" class="aly-empty chapter-empty">
            <span>暂无错题</span>
          </div>
        </div>
      </div>

      <!-- 右侧：章节分组错题 -->
      <div class="right-col aly-panel">
        <div class="right-head">
          <div class="aly-section-title">错题记录（按章分组）</div>
          <div class="search-box">
            <svg viewBox="0 0 24 24" class="search-ico"><path d="M21 21l-4.35-4.35M17 11a6 6 0 1 1-12 0 6 6 0 0 1 12 0z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" /></svg>
            <input
              v-model="searchQuery"
              type="text"
              class="search-input"
              placeholder="搜索错题 / 知识点 / 章节..."
            />
          </div>
        </div>

        <div class="records-list">
          <div v-for="group in effectiveGroups" :key="group.key" class="group-section">
            <div class="group-header">
              <button class="group-toggle" @click="toggleCollapse(group.key)">
                <span class="toggle-arrow" :class="{ collapsed: collapsedKeys.has(group.key) }">▾</span>
                <span class="group-name">{{ group.name }}</span>
                <span class="group-count mono">{{ group.records.length }}</span>
              </button>
              <button
                v-if="group.names.length"
                class="aly-btn-ghost retrain-btn"
                @click="retrainChapter(group)"
              >重练本章 →</button>
            </div>
            <div v-if="!collapsedKeys.has(group.key)" class="group-body">
              <div
                v-for="record in group.records"
                :key="record.do_id"
                class="record-item"
                title="点击重做此题"
                @click="redoRecord(record)"
              >
                <div class="record-stem" :title="record.question_description">
                  {{ record.question_description }}
                </div>
                <div class="record-meta">
                  <span v-if="record.kg_node_name" class="aly-badge aly-badge-accent">{{ record.kg_node_name }}</span>
                  <span class="date mono">{{ formatDate(record.created_at) }}</span>
                  <span class="redo-hint">重做 →</span>
                </div>
                <div class="record-answer">你的作答：{{ answerLabel(record) }}</div>
                <VisualLab v-if="!wrongRecordIssue(record)" kind="wrong" :id="String(record.do_id)" />
                <div v-else class="record-blocked">{{ wrongRecordIssue(record) }}</div>
              </div>
            </div>
          </div>

          <!-- 空态 -->
          <div v-if="hasNoRecords" class="aly-empty">
            <AlyIllustration name="notes" />
            <span>暂无错题记录——继续保持！</span>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped lang="scss">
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

.records-layout {
  display: grid;
  grid-template-columns: 300px 1fr;
  gap: 16px;
  align-items: start;
}

.left-col {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.chapter-grid {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.chapter-empty {
  padding: 16px 0;
}

.chapter-card {
  padding: 12px 16px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;

  &.active {
    border-color: var(--accent-border);
    background: var(--accent-soft);

    .chapter-count {
      color: var(--color-primary);
    }
  }

  .chapter-name {
    font-size: 13px;
    font-weight: 700;
    color: var(--text-primary);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .chapter-count {
    font-size: 11px;
    color: var(--text-tertiary);
    flex-shrink: 0;
  }
}

.right-col {
  display: flex;
  flex-direction: column;
  gap: 14px;
  min-height: 480px;
  min-width: 0;
}

.right-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  flex-wrap: wrap;
}

.search-box {
  display: flex;
  align-items: center;
  gap: 8px;
  background: var(--bg-primary);
  border: 1px solid var(--bg-divider);
  border-radius: 999px;
  padding: 6px 8px 6px 14px;
  width: 300px;
  box-sizing: border-box;
  transition: border-color 0.2s ease;

  &:focus-within {
    border-color: var(--accent-border);
  }

  .search-ico {
    width: 14px;
    height: 14px;
    color: var(--text-tertiary);
    flex-shrink: 0;
  }

  .search-input {
    flex: 1;
    min-width: 0;
    background: transparent;
    border: none;
    outline: none;
    font-size: 12px;
    color: var(--text-primary);
    font-family: var(--font-sans);

    &::placeholder {
      color: var(--text-tertiary);
    }
  }
}

.records-list {
  display: flex;
  flex-direction: column;
  gap: 16px;
  max-height: 62vh;
  overflow-y: auto;
  padding-right: 6px;
}

.group-section {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.group-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  border-bottom: 1px solid var(--bg-divider);
  padding-bottom: 6px;

  .group-toggle {
    display: flex;
    align-items: center;
    gap: 8px;
    background: transparent;
    border: none;
    cursor: pointer;
    padding: 0;
    color: inherit;

    .toggle-arrow {
      font-size: 11px;
      color: var(--text-tertiary);
      transition: transform 0.15s ease;

      &.collapsed {
        transform: rotate(-90deg);
      }
    }

    .group-name {
      font-size: 13px;
      font-weight: 700;
      color: var(--color-primary);
    }

    .group-count {
      font-size: 11px;
      color: var(--text-tertiary);
    }
  }

  .retrain-btn {
    font-size: 11px;
    padding: 3px 10px;
    flex-shrink: 0;
  }
}

.record-item {
  display: flex;
  flex-wrap: wrap;
  .lab:has(article), .lab:has(input:enabled):has(> div:not([style*="display: none"])) {order:3;flex-basis:100%}
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  padding: 10px 14px;
  background: var(--bg-secondary);
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  cursor: pointer;
  transition: all 0.2s ease;

  &:hover {
    background: var(--bg-content);
    border-color: var(--accent-border);

    .redo-hint {
      color: var(--color-primary);
      opacity: 1;
    }
  }

  .record-stem {
    flex: 1;
    min-width: 0;
    font-size: 12px;
    color: var(--text-secondary);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .record-meta {
    display: flex;
    align-items: center;
    gap: 10px;
    flex-shrink: 0;

    .date {
      font-size: 11px;
      color: var(--text-tertiary);
    }

    .redo-hint {
      font-size: 11px;
      color: var(--text-tertiary);
      opacity: 0.65;
      transition: all 0.15s ease;
    }
  }

  .record-answer,
  .record-blocked {
    flex-basis: 100%;
    font-size: 11px;
    color: var(--text-tertiary);
    text-align: left;
    overflow-wrap: anywhere;
  }

  .record-blocked {
    color: var(--orange);
    border-left: 2px solid var(--orange);
    padding-left: 8px;
  }
}

@media (max-width: 900px) {
  .records-layout {
    grid-template-columns: 1fr;
  }

  .right-col {
    min-height: 0;
  }

  .search-box {
    width: 100%;
  }
}

@media (max-width: 600px) {
  .chapter-grid {
    flex-direction: row;
    flex-wrap: wrap;
  }

  .chapter-card {
    flex: 1 1 140px;
  }

  .right-head {
    flex-direction: column;
    align-items: stretch;
  }
}

/* 加载骨架行（与 GraphListPanel 同语言） */
.skel-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.skel-row {
  height: 40px;
}
</style>
