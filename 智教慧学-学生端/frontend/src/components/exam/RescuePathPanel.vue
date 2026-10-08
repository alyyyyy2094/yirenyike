<script setup lang="ts">
/**
 * 复习路径面板 —— M2 聚合与冲刺排序（规则引擎，可复算）。
 * ROI = 考频权重 × 分值权重 × (1 − 掌握度)：越常考、分越重、越薄弱排得越前。
 * 展示粒度为"章 → 知识点"两级下钻（2026-10-08 按用户反馈改版）：知识点按基准图
 * 章节归属归章（parseHierarchy 子章子树递归、并集语义），章按章内 ROI 合计降序，
 * 默认展开前 3 章；LLM 只补"怎么补"的建议文案（手动生成，失败回退，不阻断排序）。
 * 明牌：卷数 <3 时样本不足提示；无作答记录的掌握度按 0 计并单独标注。
 */
import { onActivated, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  fetchRescueAdvice,
  fetchRescueOverview,
  type RescueOverview,
  type RescuePathItem,
} from '@/api/exam'
import { fetchCourses } from '@/api/practice'
import { fetchGraphList, fetchGraphData, type KgGraphInfo } from '@/api/knowledge'
import { parseHierarchy, type HierarchyResult } from '@/utils/kgHierarchy'

const emit = defineEmits<{ (e: 'goUpload'): void }>()

const router = useRouter()

const loading = ref(true)
const errorText = ref('')
const overview = ref<RescueOverview | null>(null)

const advising = ref(false)

// ---- 章节归属（与题库/错题页同口径：并集语义，未挂接兜底） ----
const hierarchy = ref<HierarchyResult | null>(null)
const courseId = ref<number | null>(null)

async function loadHierarchy() {
  try {
    const courses = await fetchCourses()
    const course = courses.find(c => c.kg_id) || courses[0]
    courseId.value = course?.course_id ?? null
    if (!course?.kg_id) return
    const graphs: KgGraphInfo[] = await fetchGraphList()
    const g = graphs.find(x => x.id === course.kg_id)
    if (!g) return
    const data = await fetchGraphData(g.graph_name)
    hierarchy.value = parseHierarchy(data)
  } catch {
    hierarchy.value = null // 拉不到章节树：安静降级为不分组平铺
  }
}

/** 章节覆盖的全部知识点名（含子章递归） */
function collectChapterKpNames(chapterId: string, into: Set<string>) {
  const h = hierarchy.value
  if (!h) return
  ;(h.chapterKnowledgePoints.get(chapterId) || []).forEach(kp => into.add(kp.name))
  ;(h.chapterChildren.get(chapterId) || []).forEach(c => collectChapterKpNames(c.id, into))
}

interface ChapterSection {
  key: string
  name: string
  items: RescuePathItem[]
  /** 章内知识点集合（重练本章的抽题范围） */
  names: string[]
  questionCount: number
  totalScore: number
  roiSum: number
  masteryKnownCount: number
  masteryAvg: number | null
  expanded: boolean
}

/** 章节 sections：章按 ROI 合计降序；无章节树时整体退化为一个平铺组 */
const chapterSections = ref<ChapterSection[]>([])

function buildSections() {
  if (!overview.value?.items.length) {
    chapterSections.value = []
    return
  }
  const items = overview.value.items
  if (!hierarchy.value) {
    chapterSections.value = [{
      key: 'all', name: '全部薄弱知识点', items, names: items.map(i => i.kg_node_name),
      questionCount: items.reduce((s, i) => s + i.question_count, 0),
      totalScore: items.reduce((s, i) => s + i.total_score, 0),
      roiSum: items.reduce((s, i) => s + i.roi, 0),
      masteryKnownCount: items.filter(i => i.mastery_known).length,
      masteryAvg: avgMastery(items),
      expanded: true,
    }]
    return
  }

  const h = hierarchy.value
  const sections: ChapterSection[] = []

  const buildSection = (node: { id: string; name: string }) => {
    const names = new Set<string>()
    collectChapterKpNames(node.id, names)
    const inner = items.filter(i => names.has(i.kg_node_name))
    if (!inner.length) return
    sections.push({
      key: `chapter:${node.id}`,
      name: node.name,
      items: inner,
      names: inner.map(i => i.kg_node_name),
      questionCount: inner.reduce((s, i) => s + i.question_count, 0),
      totalScore: inner.reduce((s, i) => s + i.total_score, 0),
      roiSum: inner.reduce((s, i) => s + i.roi, 0),
      masteryKnownCount: inner.filter(i => i.mastery_known).length,
      masteryAvg: avgMastery(inner),
      expanded: false,
    })
  }

  for (const top of h.topLevelChapters) {
    const children = h.chapterChildren.get(top.id) || []
    if (children.length) children.forEach(buildSection)
    else buildSection(top)
  }

  // 未挂接任何章的知识点兜底组（不丢点）
  const assigned = new Set<string>()
  sections.forEach(s => s.items.forEach(i => assigned.add(i.kg_node_name)))
  const orphan = items.filter(i => !assigned.has(i.kg_node_name))
  if (orphan.length) {
    sections.push({
      key: 'uncategorized',
      name: '未挂接知识点',
      items: orphan,
      names: orphan.map(i => i.kg_node_name),
      questionCount: orphan.reduce((s, i) => s + i.question_count, 0),
      totalScore: orphan.reduce((s, i) => s + i.total_score, 0),
      roiSum: orphan.reduce((s, i) => s + i.roi, 0),
      masteryKnownCount: orphan.filter(i => i.mastery_known).length,
      masteryAvg: avgMastery(orphan),
      expanded: false,
    })
  }

  sections.sort((a, b) => b.roiSum - a.roiSum)
  // 默认展开 ROI 最高的前 3 章
  sections.slice(0, 3).forEach(s => { s.expanded = true })
  chapterSections.value = sections
}

function avgMastery(items: RescuePathItem[]): number | null {
  const known = items.filter(i => i.mastery_known)
  if (!known.length) return null
  return known.reduce((s, i) => s + i.mastery, 0) / known.length
}

function toggleSection(key: string) {
  const s = chapterSections.value.find(x => x.key === key)
  if (s) s.expanded = !s.expanded
}

/** 重练本章：该章进入路径的知识点集合进刷题流 */
function retrainChapter(section: ChapterSection) {
  if (!section.names.length || !courseId.value) return
  router.push({
    path: '/student/practice/panel',
    query: { mode: 'flow', module: String(courseId.value), names: section.names.join(',') },
  })
}

async function load() {
  loading.value = true
  errorText.value = ''
  try {
    const [ov, _] = await Promise.all([fetchRescueOverview(), loadHierarchy()])
    overview.value = ov
    buildSections()
  } catch (e: any) {
    errorText.value = extractError(e, '复习路径获取失败')
  } finally {
    loading.value = false
  }
}
onMounted(load)
// KeepAlive 缓存下面板切换不重挂载：新卷确认落定后切过来需重新聚合
onActivated(load)

function extractError(e: any, fallback: string): string {
  const detail = e?.response?.data?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) return detail.map((d: any) => d.msg).join('；')
  return e?.message || fallback
}

async function genAdvice() {
  if (!overview.value?.items.length || advising.value) return
  advising.value = true
  try {
    const resp = await fetchRescueAdvice(
      overview.value.items.map(i => ({
        node_name: i.kg_node_name,
        mastery: i.mastery,
        paper_count: i.paper_count,
        question_count: i.question_count,
        total_score: i.total_score,
      }))
    )
    for (const item of overview.value.items) {
      item.advice = resp.advices[item.kg_node_name] ?? null
    }
    ElMessage.success('建议已生成')
  } catch (e: any) {
    ElMessage.warning('建议生成失败（LLM 不可用）——排序不受影响，可稍后重试')
  } finally {
    advising.value = false
  }
}

function goPractice(nodeName: string) {
  router.push({ path: '/student/practice', query: { kg_node_name: nodeName } })
}

function masteryText(item: { mastery: number; mastery_known: boolean }): string {
  if (!item.mastery_known) return '未做题（按 0 计）'
  return `${(item.mastery * 100).toFixed(0)}%`
}
</script>

<template>
  <div class="panel-body">
    <div v-if="loading" class="aly-empty"><span>正在聚合试卷考点…</span></div>
    <div v-else-if="errorText" class="error-box">
      <span>{{ errorText }}</span>
      <button class="aly-btn-ghost" @click="load">重试</button>
    </div>
    <div v-else-if="!overview || overview.paper_count === 0" class="aly-empty path-empty">
      <span>还没有已确认的试卷——复习路径由多张卷子的考点聚合而来</span>
      <button class="aly-btn" @click="emit('goUpload')">去上传往年卷 →</button>
    </div>

    <template v-else>
      <!-- 样本量明牌 -->
      <div v-if="overview.sample_warning" class="sample-warn">
        ⚠ 当前只有 {{ overview.paper_count }} 张卷：考频分布样本量不足，路径仅供参考——传更多卷子会让排序更可信
      </div>

      <!-- 统计卡 -->
      <div class="stat-cards">
        <div class="stat-card">
          <span class="sc-num">{{ overview.paper_count }}</span>
          <span class="sc-label">已确认试卷</span>
        </div>
        <div class="stat-card">
          <span class="sc-num">{{ overview.node_count }}</span>
          <span class="sc-label">覆盖知识点</span>
        </div>
        <div class="stat-card">
          <span class="sc-num">{{ overview.linked_question_count }}</span>
          <span class="sc-label">已归类题目</span>
        </div>
        <div class="stat-card" :class="{ warn: overview.unlinked_question_count > 0 }">
          <span class="sc-num">{{ overview.unlinked_question_count }}</span>
          <span class="sc-label">未归类题（不计入）</span>
        </div>
      </div>

      <!-- 复习路径：章 → 知识点 两级下钻 -->
      <div class="path-head">
        <span class="path-mode-note">按章汇总、章内按知识点 ROI 排序——点章头展开细看</span>
        <button class="aly-btn-ghost" :disabled="advising" @click="genAdvice">
          {{ advising ? '生成中…' : '生成复习建议' }}
        </button>
      </div>

      <div class="path-list">
        <div v-for="section in chapterSections" :key="section.key" class="chapter-section">
          <div class="chapter-head" @click="toggleSection(section.key)">
            <span class="ch-toggle" :class="{ collapsed: !section.expanded }">▾</span>
            <span class="ch-name mono">{{ section.name }}</span>
            <span class="ch-meta">
              {{ section.items.length }} 个知识点 · {{ section.questionCount }} 题 · 共 {{ section.totalScore }} 分
            </span>
            <span class="ch-mastery" :class="{ unknown: section.masteryAvg == null }">
              {{ section.masteryAvg == null
                ? '全部未做题'
                : `掌握度均值 ${(section.masteryAvg * 100).toFixed(0)}%${section.masteryKnownCount < section.items.length ? `（${section.items.length - section.masteryKnownCount} 点未做题按 0）` : ''}` }}
            </span>
            <span class="ch-roi mono">ROI 合计 {{ section.roiSum.toFixed(2) }}</span>
            <button v-if="section.expanded" class="aly-btn-ghost ch-retrain" @click.stop="retrainChapter(section)">重练本章 →</button>
          </div>

          <div v-if="section.expanded" class="path-rows">
            <div v-for="item in section.items" :key="item.kg_node_name" class="path-row">
              <span class="rank" :class="{ top: item.rank <= 3 }">{{ item.rank }}</span>
              <div class="main">
                <div class="line-1">
                  <span class="name mono">{{ item.kg_node_name }}</span>
                  <span class="meta">考过 {{ item.paper_count }} 卷 · {{ item.question_count }} 题 · 共 {{ item.total_score }} 分</span>
                  <span class="roi mono">ROI {{ item.roi.toFixed(2) }}</span>
                </div>
                <div class="line-2">
                  <span class="mastery" :class="{ unknown: !item.mastery_known }">
                    掌握度 {{ masteryText(item) }}
                  </span>
                  <span class="freq">考频 {{ (item.freq_ratio * 100).toFixed(0) }}% · 分值权重 {{ (item.score_ratio * 100).toFixed(0) }}%</span>
                  <button class="aly-btn-ghost go-practice" @click="goPractice(item.kg_node_name)">去练一组 →</button>
                </div>
                <p v-if="item.advice" class="advice">{{ item.advice }}</p>
              </div>
            </div>
          </div>
        </div>
      </div>
      <p class="honest-note">基于你上传的 {{ overview.paper_count }} 张卷子计算，仅供参考；掌握度取自做题账本，没做过题的知识点按 0 计。</p>
    </template>

  </div>
</template>

<style scoped lang="scss">
.panel-body {
  display: flex;
  flex-direction: column;
  gap: 16px;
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

.sample-warn {
  border: 1px solid var(--orange);
  border-radius: var(--radius-md);
  padding: 10px 16px;
  font-size: 12px;
  color: var(--orange);
  background: color-mix(in srgb, var(--orange) 8%, transparent);
}

.stat-cards {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 10px;
}

.stat-card {
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-md);
  padding: 14px 16px;
  display: flex;
  flex-direction: column;
  gap: 4px;

  .sc-num {
    font-size: 22px;
    font-weight: 700;
    color: var(--text-primary);
  }

  .sc-label {
    font-size: 11px;
    color: var(--text-tertiary);
  }

  &.warn .sc-num {
    color: var(--orange);
  }
}

.path-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;

  .path-mode-note {
    font-size: 11px;
    color: var(--text-tertiary);
  }
}

.path-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.chapter-section {
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-md);
  overflow: hidden;
}

.chapter-head {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 16px;
  cursor: pointer;
  user-select: none;
  flex-wrap: wrap;
  transition: background 0.15s ease;

  &:hover {
    background: var(--accent-soft);
  }

  .ch-toggle {
    font-size: 11px;
    color: var(--text-tertiary);
    transition: transform 0.15s ease;

    &.collapsed {
      transform: rotate(-90deg);
    }
  }

  .ch-name {
    font-size: 14px;
    font-weight: 700;
    color: var(--color-primary);
  }

  .ch-meta {
    font-size: 11px;
    color: var(--text-tertiary);
  }

  .ch-mastery {
    font-size: 11px;
    color: var(--text-secondary);

    &.unknown {
      color: var(--orange);
    }
  }

  .ch-roi {
    margin-left: auto;
    font-size: 12px;
    font-weight: 700;
    color: var(--color-primary);
  }

  .ch-retrain {
    font-size: 11px;
    padding: 3px 10px;
    flex-shrink: 0;
  }
}

.path-rows {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 0 12px 12px;
}

.path-row {
  display: flex;
  gap: 14px;
  background: var(--bg-primary);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-md);
  padding: 12px 16px;

  .rank {
    width: 28px;
    height: 28px;
    border-radius: 50%;
    background: var(--bg-primary);
    border: 1px solid var(--bg-divider);
    color: var(--text-tertiary);
    font-size: 13px;
    font-weight: 700;
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;

    &.top {
      color: var(--color-primary);
      border-color: var(--accent-border);
      background: var(--accent-soft);
    }
  }

  .main {
    flex: 1;
    display: flex;
    flex-direction: column;
    gap: 4px;
    min-width: 0;
  }

  .line-1 {
    display: flex;
    align-items: baseline;
    gap: 12px;

    .name {
      font-size: 13px;
      font-weight: 700;
      color: var(--text-primary);
    }

    .meta {
      font-size: 11px;
      color: var(--text-tertiary);
    }

    .roi {
      margin-left: auto;
      font-size: 12px;
      color: var(--color-primary);
      font-weight: 700;
    }
  }

  .line-2 {
    display: flex;
    align-items: center;
    gap: 14px;
    font-size: 11px;
    color: var(--text-tertiary);

    .mastery.unknown {
      color: var(--orange);
    }

    .go-practice {
      margin-left: auto;
      font-size: 11px;
      padding: 2px 10px;
    }
  }

  .advice {
    font-size: 12px;
    color: var(--text-secondary);
    border-top: 1px dashed var(--bg-divider);
    padding-top: 6px;
  }
}

.honest-note {
  font-size: 11px;
  color: var(--text-tertiary);
}

.path-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
}
</style>
