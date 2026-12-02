<script setup lang="ts">
/**
 * 错题共性 —— 文本型状态输入（输入与消费思路·输入 4）。
 * 单题是噪声，共性才是信号。客观统计"当前错几道"（每题最后保存的判分），
 * 不统计作答次数、不做时间趋势；LLM 误区归纳为可选增强（手动触发，
 * 软证据明牌仅供参考，不落库、不影响统计与掌握度）。
 */
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { fetchMistakePatterns, fetchMistakeInsight, fetchMistakePatternBook, confirmMistakePattern, patchMistakePattern, removeMistakePattern, type MistakePattern, type MistakeInsightItem, type MistakePatternEntry } from '@/api/mistakes'
import { formatUtcDate } from '@/utils/datetime'
import { stateTypeLabel } from '@/utils/stateDetails'
import { queryList } from '@/features/study-plan/model'

const route = useRoute()
const router = useRouter()

const loading = ref(false)
const errorText = ref('')
const totalWrong = ref(0)
const totalPatterns = ref(0)
const basis = ref('')
const items = ref<MistakePattern[]>([])

// ---- LLM 误区归纳（软证据）：手动触发，按知识点匹配展示 ----
const insightLoading = ref(false)
const insightMap = ref<Map<string, MistakeInsightItem>>(new Map())
const insightNote = ref('')

// ---- 共性本（确认制落库；与卡点同纪律，按账号隔离） ----
const bookLoading = ref(false)
const bookItems = ref<MistakePatternEntry[]>([])
const savingKey = ref('')
const activeTab = ref<'patterns' | 'book'>('patterns')

// ---- 可视化与降噪：按严重度分层 + 图表 + 搜索 + 分段加载 ----
type MistakeFilter = 'high' | 'medium' | 'low' | 'all'
const mistakeFilter = ref<MistakeFilter>('high')
const patternSearch = ref('')
const listLimit = ref(24)

const focusNodes = computed(() => new Set(queryList(route.query.focus_nodes)))
const focusActive = computed(() => focusNodes.value.size > 0)
const focusSectionName = computed(() =>
  typeof route.query.section_name === 'string' ? route.query.section_name : '')
const focusFoundCount = computed(() =>
  items.value.filter(item => item.node_name && focusNodes.value.has(item.node_name)).length)

function isFocusedNode(name: string | null) {
  return Boolean(name && focusNodes.value.has(name))
}

function clearFocus() {
  void router.replace({
    query: { ...route.query, focus_nodes: undefined, section_name: undefined },
  })
  mistakeFilter.value = highItems.value.length ? 'high' : 'all'
  listLimit.value = 24
}

async function applyFocus() {
  if (!focusActive.value) return
  activeTab.value = 'patterns'
  mistakeFilter.value = 'all'
  patternSearch.value = ''
  listLimit.value = 100
  await nextTick()
  document.querySelector('.pattern-row.focus')?.scrollIntoView({ behavior: 'smooth', block: 'center' })
}

watch(() => route.query.focus_nodes, () => { void applyFocus() })

const highItems = computed(() => items.value.filter((p) => p.wrong_question_count >= 3))
const mediumItems = computed(() => items.value.filter((p) => p.wrong_question_count === 2))
const lowItems = computed(() => items.value.filter((p) => p.wrong_question_count <= 1))
const maxWrong = computed(() => Math.max(1, ...items.value.map((p) => p.wrong_question_count)))
const chartItems = computed(() =>
  [...items.value].sort((a, b) => b.wrong_question_count - a.wrong_question_count).slice(0, 8),
)

const filteredPatterns = computed(() => {
  const keyword = patternSearch.value.trim().toLowerCase()
  if (keyword) {
    return items.value.filter((p) => (p.node_name ?? '').toLowerCase().includes(keyword))
  }
  if (mistakeFilter.value === 'high') return highItems.value
  if (mistakeFilter.value === 'medium') return mediumItems.value
  if (mistakeFilter.value === 'low') return lowItems.value
  return items.value
})

const visiblePatterns = computed(() => filteredPatterns.value.slice(0, listLimit.value))
const remainingPatterns = computed(() => Math.max(0, filteredPatterns.value.length - visiblePatterns.value.length))
const severityPercent = (count: number) => items.value.length ? `${(count / items.value.length) * 100}%` : '0%'
const barWidth = (count: number) => `${Math.max(8, Math.round((count / maxWrong.value) * 100))}%`
const severityClass = (count: number) => count >= 3 ? 'high' : count === 2 ? 'medium' : 'low'

watch([mistakeFilter, patternSearch], () => {
  listLimit.value = 24
})

function setFilter(kind: MistakeFilter) {
  patternSearch.value = ''
  mistakeFilter.value = kind
}

async function focusPatternNode(name: string | null) {
  if (!name) return
  patternSearch.value = name
  await nextTick()
  document.querySelector('.pattern-toolbar')?.scrollIntoView({ behavior: 'smooth', block: 'center' })
}

const insightFor = (p: MistakePattern): MistakeInsightItem | undefined =>
  (p.node_name ? insightMap.value.get(p.node_name) : undefined)

/** 条目主粒度＝知识点×题型；题型取该知识点当前错题里最多的那类 */
function dominantType(p: MistakePattern): string | null {
  const entries = Object.entries(p.question_type_counts)
  if (entries.length === 0) return null
  return entries.sort((a, b) => b[1] - a[1])[0][0]
}

/** 与后端 active_entries 的幂等键一致的展示键（图+知识点+题型） */
function entryKey(kgId: number | null, nodeName: string | null, qtype: string | null): string {
  return `${kgId ?? ''}:${nodeName ?? ''}:${qtype ?? ''}`
}

function patternKey(p: MistakePattern): string {
  return entryKey(p.kg_id, p.node_name, dominantType(p))
}

function bookHas(p: MistakePattern): boolean {
  return bookItems.value.some(b => b.status === 'active' && entryKey(b.kg_id, b.kg_node_name, b.question_type) === patternKey(p))
}

async function confirmInsight(p: MistakePattern) {
  const insight = insightFor(p)
  if (!insight) return
  const key = patternKey(p)
  if (savingKey.value) return
  savingKey.value = key
  // kg_id 与 node_name 必须成对（后端校验）；缺一即作为"未关联"共性保存（不参与对话注入）。
  const paired = p.kg_id != null && p.node_name != null
  try {
    await confirmMistakePattern({
      confirmed: true,
      description: insight.mistake,
      suggestion: insight.suggestion,
      evidence: p.summary,
      question_type: dominantType(p),
      kg_id: paired ? p.kg_id : null,
      node_name: paired ? p.node_name : null,
      course_id: p.course_id ?? null,
    })
    ElMessage.success('已记入共性本')
    await loadBook()
  } catch (err: any) {
    ElMessage.error(extractError(err, '记入共性本失败，请稍后重试'))
  } finally {
    savingKey.value = ''
  }
}

async function loadBook() {
  bookLoading.value = true
  try {
    const data = await fetchMistakePatternBook()
    bookItems.value = data.items
  } catch (err) {
    // 共性本是增强项：读取失败安静降级，不阻断错题统计主体
    console.error('读取共性本失败:', err)
  } finally {
    bookLoading.value = false
  }
}

async function toggleEntry(b: MistakePatternEntry) {
  try {
    await patchMistakePattern(b.id, { status: b.status === 'resolved' ? 'active' : 'resolved' })
    await loadBook()
  } catch (err: any) {
    ElMessage.error(extractError(err, '更新共性条目失败'))
  }
}

async function removeEntry(b: MistakePatternEntry) {
  try {
    await removeMistakePattern(b.id)
    await loadBook()
  } catch (err: any) {
    ElMessage.error(extractError(err, '移除共性条目失败'))
  }
}

async function requestInsight() {
  if (insightLoading.value || items.value.length === 0) return
  insightLoading.value = true
  insightNote.value = ''
  try {
    const data = await fetchMistakeInsight()
    insightMap.value = new Map(data.insights.map(i => [i.node_name, i]))
    if (data.insights.length === 0) {
      insightNote.value = data.detail_count > 0
        ? 'AI 未能从当前错题中归纳出共性误区（证据不足时不硬凑）'
        : '当前没有错题，无需归纳'
    }
  } catch (err: any) {
    const detail = err?.response?.data?.detail
    ElMessage.error(typeof detail === 'string' ? detail : '误区归纳失败，请稍后重试')
  } finally {
    insightLoading.value = false
  }
}

/** 再练一组：带该知识点进刷题流（未做优先 + 错题重现，与"重练本章"同款通道） */
function practiceOne(p: MistakePattern) {
  if (!p.node_name || !p.course_id) return
  router.push({
    path: '/student/practice/panel',
    query: { mode: 'flow', module: String(p.course_id), names: p.node_name },
  })
}

const typeChips = (p: MistakePattern) =>
  Object.entries(p.question_type_counts)
    .map(([t, n]) => `${stateTypeLabel(t)} ${n}`)
    .join(' · ')

/** 记录创建时间只展示日期——接口明确该字段不可用于推断趋势；created_at 为 UTC 存储，转本地日期 */
const formatRecordedAt = (iso: string | null) => formatUtcDate(iso)

/** 提取 FastAPI 错误 detail 为可读消息（惯例同 Dashboard） */
const extractError = (err: any, fallback: string): string => {
  const detail = err?.response?.data?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail) && detail.length > 0) {
    return detail.map((d: any) => d.msg || JSON.stringify(d)).join('；')
  }
  return err?.message || fallback
}

const load = async () => {
  loading.value = true
  errorText.value = ''
  try {
    const data = await fetchMistakePatterns()
    totalWrong.value = data.total_wrong_questions
    totalPatterns.value = data.total_patterns
    basis.value = data.basis
    items.value = data.items
    // 默认只看有集中错题的知识点；高优先为空时自动退到需关注/全部
    mistakeFilter.value = highItems.value.length ? 'high' : mediumItems.value.length ? 'medium' : 'all'
    patternSearch.value = ''
    listLimit.value = 24
    // 客观统计刷新后旧归纳过期
    insightMap.value = new Map()
    insightNote.value = ''
    await applyFocus()
  } catch (err: any) {
    console.error('获取错题统计失败:', err)
    // 401 由请求层统一清除 token 并跳登录页，这里兜接口/网络错误
    errorText.value = extractError(err, '获取错题统计失败，请稍后重试')
    ElMessage.error(errorText.value)
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  load()
  loadBook()
})
</script>

<template>
  <div class="aly-page dotgrid patterns-page">
    <div class="aly-container patterns-container">
      <header class="page-head">
        <div class="page-heading">
          <h1 class="page-title">错题共性</h1>
          <p class="page-sub">按当前错题找薄弱知识点；AI 归纳只作参考，不改变统计与掌握度。</p>
        </div>
        <button
          v-if="activeTab === 'patterns' && items.length"
          class="aly-btn-ghost page-action"
          type="button"
          :disabled="insightLoading"
          title="按知识点归纳当前错题暴露的共性理解偏差（LLM，仅供参考）"
          @click="requestInsight"
        >
          {{ insightLoading ? '归纳中…' : (insightMap.size > 0 ? '重新归纳' : 'AI 归纳误区') }}
        </button>
      </header>

      <section v-if="loading" class="home-panel skeleton-panel" aria-label="正在读取错题统计">
        <div class="aly-skeleton sk-line sk-title" />
        <div class="aly-skeleton sk-line" />
        <div class="aly-skeleton sk-line sk-short" />
      </section>

      <section v-else-if="errorText" class="home-panel error-panel">
        <span>{{ errorText }}</span>
        <button class="aly-btn-ghost" type="button" @click="load">重试</button>
      </section>

      <template v-else>
        <!-- 概览：错题总量 + 知识点 + 共性本，不再拆成两张孤立统计卡 -->
        <section class="home-panel overview-panel">
          <div class="overview-copy">
            <span class="overview-kicker">当前错题</span>
            <div class="overview-number">
              <strong class="mono">{{ totalWrong }}</strong>
              <span>道</span>
            </div>
            <p class="overview-note">{{ totalPatterns ? '先看集中错题，长尾可搜索' : '当前没有错题' }}</p>
          </div>
          <div class="overview-metrics">
            <div class="overview-metric">
              <span>涉及知识点</span>
              <strong class="mono">{{ totalPatterns }}</strong>
            </div>
            <div class="overview-metric">
              <span>重点</span>
              <strong class="mono">{{ highItems.length }}</strong>
            </div>
            <div class="overview-metric">
              <span>共性本</span>
              <strong class="mono">{{ bookItems.length }}</strong>
            </div>
          </div>
        </section>

        <section v-if="focusActive" class="home-panel focus-banner">
          <div>
            <strong>已从课程学情定位</strong>
            <p>
              {{ focusSectionName || '相关知识点' }} ·
              <template v-if="focusFoundCount">找到 {{ focusFoundCount }} 个错题知识点，已高亮。</template>
              <template v-else>当前错题列表没有对应知识点，可能已解决或尚无记录。</template>
            </p>
          </div>
          <button class="aly-btn-ghost" type="button" @click="clearFocus">显示全部错题共性</button>
        </section>

        <!-- 单面板双标签：薄弱知识点 / 共性本 -->
        <section class="home-panel patterns-panel">
          <header class="tabs-head">
            <div class="tabs" role="tablist" aria-label="错题共性视图">
              <button
                class="tab"
                :class="{ active: activeTab === 'patterns' }"
                type="button"
                role="tab"
                :aria-selected="activeTab === 'patterns'"
                @click="activeTab = 'patterns'"
              >
                薄弱知识点
                <span class="tab-count">{{ items.length }}</span>
              </button>
              <button
                class="tab"
                :class="{ active: activeTab === 'book' }"
                type="button"
                role="tab"
                :aria-selected="activeTab === 'book'"
                @click="activeTab = 'book'"
              >
                共性本
                <span class="tab-count">{{ bookItems.length }}</span>
              </button>
            </div>
            <span class="panel-note">{{ activeTab === 'patterns' ? '默认只看重点' : '确认后落库 · 仅作软证据' }}</span>
          </header>

          <!-- 薄弱知识点 -->
          <div v-if="activeTab === 'patterns'" class="tab-body" role="tabpanel">
            <!-- 先看整体：集中度排行 + 严重度分布，避免直接铺 88 行 -->
            <div v-if="items.length" class="pattern-visual">
              <div class="rank-block">
                <div class="visual-head">
                  <span class="visual-title">错题集中度</span>
                  <span class="visual-sub">优先处理这 {{ chartItems.length }} 个</span>
                </div>
                <div class="rank-list">
                  <button
                    v-for="(p, i) in chartItems"
                    :key="`chart-${p.course_id}-${p.kg_id}-${p.node_name ?? 'none'}`"
                    class="rank-row"
                    type="button"
                    :title="`查看「${p.node_name ?? '未关联知识点'}」`"
                    @click="focusPatternNode(p.node_name)"
                  >
                    <span class="rank-index mono">{{ i + 1 }}</span>
                    <span class="rank-name">{{ p.node_name ?? '未关联知识点' }}</span>
                    <span class="rank-track" aria-hidden="true">
                      <span class="rank-fill" :class="severityClass(p.wrong_question_count)" :style="{ width: barWidth(p.wrong_question_count) }" />
                    </span>
                    <span class="rank-value mono">{{ p.wrong_question_count }}</span>
                  </button>
                </div>
              </div>

              <div class="dist-block">
                <div class="visual-head">
                  <span class="visual-title">严重度分布</span>
                  <span class="visual-sub">{{ items.length }} 个知识点</span>
                </div>
                <div class="dist-bar" aria-hidden="true">
                  <span class="dist-seg high" :style="{ width: severityPercent(highItems.length) }" />
                  <span class="dist-seg medium" :style="{ width: severityPercent(mediumItems.length) }" />
                  <span class="dist-seg low" :style="{ width: severityPercent(lowItems.length) }" />
                </div>
                <div class="dist-legend">
                  <button class="dist-item high" type="button" title="错 3 道及以上" @click="setFilter('high')"><i aria-hidden="true" />重点 <b>{{ highItems.length }}</b></button>
                  <button class="dist-item medium" type="button" title="错 2 道" @click="setFilter('medium')"><i aria-hidden="true" />需关注 <b>{{ mediumItems.length }}</b></button>
                  <button class="dist-item low" type="button" title="错 1 道" @click="setFilter('low')"><i aria-hidden="true" />单次 <b>{{ lowItems.length }}</b></button>
                </div>
                <p class="dist-note">单次错误 {{ lowItems.length }} 个，已收起；先从重点和需关注开始。</p>
              </div>
            </div>

            <!-- 筛选与搜索：默认只看重点，长尾按需展开 -->
            <div v-if="items.length" class="pattern-toolbar">
              <div class="filter-chips" role="group" aria-label="按严重度筛选">
                <button class="filter-chip" :class="{ active: !patternSearch && mistakeFilter === 'high' }" type="button" :aria-pressed="!patternSearch && mistakeFilter === 'high'" @click="setFilter('high')">重点 <span>{{ highItems.length }}</span></button>
                <button class="filter-chip" :class="{ active: !patternSearch && mistakeFilter === 'medium' }" type="button" :aria-pressed="!patternSearch && mistakeFilter === 'medium'" @click="setFilter('medium')">需关注 <span>{{ mediumItems.length }}</span></button>
                <button class="filter-chip" :class="{ active: !patternSearch && mistakeFilter === 'low' }" type="button" :aria-pressed="!patternSearch && mistakeFilter === 'low'" @click="setFilter('low')">单次 <span>{{ lowItems.length }}</span></button>
                <button class="filter-chip" :class="{ active: !patternSearch && mistakeFilter === 'all' }" type="button" :aria-pressed="!patternSearch && mistakeFilter === 'all'" @click="setFilter('all')">全部 <span>{{ items.length }}</span></button>
              </div>
              <div class="toolbar-search">
                <span v-if="patternSearch" class="result-count">找到 {{ filteredPatterns.length }} 个</span>
                <input v-model="patternSearch" class="search-input" type="search" placeholder="搜索知识点" aria-label="搜索知识点" />
              </div>
            </div>

            <p v-if="insightNote" class="inline-note">{{ insightNote }}</p>
            <p v-else-if="insightMap.size" class="inline-note">AI 已归纳 {{ insightMap.size }} 条，结果附在下方对应知识点中。</p>

            <div v-if="!items.length" class="aly-empty">
              <span>当前没有错题，继续保持！原始作答可在「题目练习 → 做题记录」中按学科查看。</span>
            </div>
            <div v-else-if="!filteredPatterns.length" class="aly-empty compact-empty">
              <span>{{ patternSearch ? '没有匹配的知识点，换个关键词试试。' : '当前筛选下没有知识点，试试「需关注」或「全部」。' }}</span>
            </div>

            <ul v-else class="pattern-list">
              <li
                v-for="p in visiblePatterns"
                :key="`${p.course_id}-${p.kg_id}-${p.node_name ?? 'none'}`"
                class="pattern-row"
                :class="{ focus: isFocusedNode(p.node_name) }"
              >
                <div class="row-main" :title="p.summary">
                  <div class="row-title-line">
                    <span class="p-node">{{ p.node_name ?? '未关联知识点' }}</span>
                    <span class="wrong-count" :class="severityClass(p.wrong_question_count)">{{ p.wrong_question_count }} 道</span>
                  </div>
                  <div class="row-meta">
                    <span class="type-line">{{ typeChips(p) }}</span>
                    <span v-if="formatRecordedAt(p.last_recorded_at)" class="recorded">
                      最近 {{ formatRecordedAt(p.last_recorded_at) }}
                    </span>
                  </div>
                </div>

                <div class="row-actions">
                  <RouterLink
                    v-if="p.course_id && p.node_name"
                    class="meta-link"
                    :to="{ path: '/student/evidence', query: { course_id: p.course_id, topic: p.node_name } }"
                  >查看知识点</RouterLink>
                  <button
                    class="go-btn"
                    type="button"
                    :disabled="!p.node_name"
                    :title="p.node_name ? '按该知识点进刷题流（未做优先 + 错题重现）' : '未关联知识点，无抽题范围'"
                    @click="practiceOne(p)"
                  >
                    再练一组
                    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" /></svg>
                  </button>
                </div>

                <div v-if="insightFor(p)" class="insight-box">
                  <div class="insight-head">
                    <span class="insight-tag">AI 参考</span>
                    <button
                      class="meta-link"
                      type="button"
                      :disabled="savingKey === patternKey(p)"
                      title="把这条共性记入共性本，之后对话会针对性纠正（软证据，不计入掌握度）"
                      @click="confirmInsight(p)"
                    >
                      {{ savingKey === patternKey(p) ? '记入中…' : (bookHas(p) ? '更新共性本' : '记入共性本') }}
                    </button>
                  </div>
                  <p class="insight-line"><span class="insight-label">误区</span>{{ insightFor(p)!.mistake }}</p>
                  <p v-if="insightFor(p)!.suggestion" class="insight-line">
                    <span class="insight-label suggestion">建议</span>{{ insightFor(p)!.suggestion }}
                  </p>
                </div>
              </li>
            </ul>

            <div v-if="remainingPatterns" class="load-more">
              <button class="aly-btn-ghost" type="button" @click="listLimit += 24">
                显示更多（剩余 {{ remainingPatterns }}）
              </button>
            </div>

            <p class="panel-footnote">原始错题可在「题目练习 → 做题记录」中按学科查看；AI 归纳仅供参考，不计入掌握度。</p>
          </div>

          <!-- 共性本 -->
          <div v-else class="tab-body" role="tabpanel">
            <div v-if="bookLoading" class="skel-list">
              <div v-for="i in 3" :key="i" class="aly-skeleton skel-row" :style="{ width: 100 - i * 8 + '%' }" />
            </div>
            <div v-else-if="!bookItems.length" class="aly-empty">
              <span>还没有记录的共性条目——在「薄弱知识点」里生成 AI 归纳后，点「记入共性本」。</span>
            </div>
            <ul v-else class="pattern-list">
              <li
                v-for="b in bookItems"
                :key="b.id"
                class="pattern-row book-row"
                :class="{ 'is-resolved': b.status === 'resolved' }"
              >
                <div class="row-main">
                  <div class="row-title-line">
                    <span class="p-node">{{ b.kg_node_name ?? '未关联知识点' }}</span>
                    <span v-if="b.question_type" class="type-badge">{{ stateTypeLabel(b.question_type) }}</span>
                    <span class="status-chip" :class="{ resolved: b.status === 'resolved' }">
                      {{ b.status === 'resolved' ? '已解决' : '进行中' }}
                    </span>
                  </div>
                  <div class="row-meta">
                    <span class="recorded">记于 {{ formatRecordedAt(b.created_at) }}</span>
                  </div>
                  <div class="book-insight">
                    <p><span class="book-label">误区</span>{{ b.description }}</p>
                    <p v-if="b.suggestion"><span class="book-label suggestion">建议</span>{{ b.suggestion }}</p>
                  </div>
                </div>

                <div class="row-actions">
                  <button class="meta-link" type="button" @click="toggleEntry(b)">
                    {{ b.status === 'resolved' ? '重新打开' : '标记解决' }}
                  </button>
                  <button class="icon-btn danger" type="button" title="移除共性条目" aria-label="移除共性条目" @click="removeEntry(b)">
                    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 6h18M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2M19 6l-1 15a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6M10 11v6M14 11v6" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" /></svg>
                  </button>
                </div>
              </li>
            </ul>
          </div>
        </section>
      </template>
    </div>
  </div>
</template>

<style scoped lang="scss">
.patterns-page {
  padding: 28px 36px 44px;
}

.patterns-container {
  gap: 20px;
}

.page-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;

  .page-title {
    margin: 0;
    font-size: 24px;
    font-weight: 700;
    color: var(--text-primary);
    display: flex;
    align-items: center;
    gap: 10px;
  }

  .page-sub {
    margin: 6px 0 0;
    max-width: 620px;
    font-size: 12px;
    color: var(--text-tertiary);
    line-height: 1.7;
  }

  .page-action {
    flex-shrink: 0;
  }
}

.home-panel {
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-lg);
  padding: 20px;
}

/* 概览条 */
.overview-panel {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 24px;
  padding: 18px 24px;
  background:
    linear-gradient(135deg, var(--bg-secondary) 0%, color-mix(in srgb, var(--color-primary) 4%, var(--bg-secondary)) 100%);
}

.overview-copy {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.overview-kicker {
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.1em;
  color: var(--text-tertiary);
}

.overview-number {
  display: flex;
  align-items: baseline;
  gap: 6px;
  margin-top: 2px;

  strong {
    font-size: 34px;
    line-height: 1.05;
    font-weight: 800;
    color: var(--color-primary);
  }

  span {
    font-size: 12px;
    font-weight: 600;
    color: var(--text-tertiary);
  }
}

.overview-note {
  margin: 4px 0 0;
  font-size: 11px;
  color: var(--text-tertiary);
}

.overview-metrics {
  display: grid;
  grid-template-columns: repeat(3, minmax(86px, 1fr));
  flex-shrink: 0;
}

.overview-metric {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 0 22px;
  border-left: 1px solid var(--bg-divider);

  span {
    font-size: 10.5px;
    color: var(--text-tertiary);
    white-space: nowrap;
  }

  strong {
    font-size: 20px;
    line-height: 1.1;
    font-weight: 700;
    color: var(--text-primary);
  }
}

/* 标签面板 */
.patterns-panel {
  padding: 0 20px 10px;
}

.tabs-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  min-height: 52px;
  margin: 0 -20px;
  padding: 0 20px;
  border-bottom: 1px solid var(--bg-divider);
}

.tabs {
  display: flex;
  align-items: center;
  gap: 18px;
  align-self: stretch;
}

.tab {
  position: relative;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 52px;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--text-tertiary);
  font-family: var(--font-sans);
  font-size: 12.5px;
  font-weight: 600;
  cursor: pointer;
  transition: color 0.15s ease;

  &:hover {
    color: var(--text-primary);
  }

  &.active {
    color: var(--color-primary);

    &::after {
      content: '';
      position: absolute;
      left: 0;
      right: 0;
      bottom: -1px;
      height: 2px;
      border-radius: 2px;
      background: var(--color-primary);
    }

    .tab-count {
      background: var(--accent-soft);
      color: var(--color-primary);
    }
  }
}

.tab-count {
  padding: 1px 6px;
  border-radius: 999px;
  background: var(--bg-content);
  color: var(--text-tertiary);
  font-size: 9.5px;
  font-family: var(--font-code);
}

.panel-note {
  font-size: 10px;
  color: var(--text-tertiary);
  white-space: nowrap;
}

.tab-body {
  padding-top: 2px;
}

.inline-note {
  margin: 10px 0 0;
  font-size: 10.5px;
  line-height: 1.6;
  color: var(--text-tertiary);
}

/* ========== 整体可视化：集中度排行 + 严重度分布 ========== */
.pattern-visual {
  display: grid;
  grid-template-columns: minmax(0, 1.55fr) minmax(280px, 1fr);
  gap: 24px;
  margin: 12px 0 14px;
  padding: 14px 16px;
  border: 1px solid var(--bg-divider);
  border-radius: 12px;
  background: var(--bg-container);
}

.rank-block,
.dist-block {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
}

.visual-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}

.visual-title {
  color: var(--text-primary);
  font-size: 11.5px;
  font-weight: 700;
}

.visual-sub {
  color: var(--text-tertiary);
  font-size: 9.5px;
  white-space: nowrap;
}

.rank-list {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.rank-row {
  display: grid;
  grid-template-columns: 18px minmax(90px, 1.3fr) minmax(60px, 2fr) 22px;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 4px;
  border: 0;
  border-radius: 7px;
  background: transparent;
  color: inherit;
  font: inherit;
  text-align: left;
  cursor: pointer;
  transition: background 0.15s ease;

  &:hover {
    background: var(--bg-secondary);
  }
}

.rank-index {
  color: var(--text-tertiary);
  font-size: 9px;
  text-align: right;
}

.rank-name {
  overflow: hidden;
  color: var(--text-secondary);
  font-size: 10.5px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.rank-track {
  height: 6px;
  border-radius: 999px;
  background: var(--bg-content);
  overflow: hidden;
}

.rank-fill {
  display: block;
  height: 100%;
  border-radius: 999px;

  &.high {
    background: var(--color-primary);
  }

  &.medium {
    background: var(--orange);
    opacity: 0.85;
  }

  &.low {
    background: var(--text-tertiary);
    opacity: 0.45;
  }
}

.rank-value {
  color: var(--text-primary);
  font-size: 11px;
  font-weight: 700;
  text-align: right;
}

.dist-block {
  justify-content: center;
}

.dist-bar {
  display: flex;
  height: 10px;
  border-radius: 999px;
  background: var(--bg-content);
  overflow: hidden;
}

.dist-seg {
  display: block;
  height: 100%;
  min-width: 0;

  &.high { background: var(--color-primary); }
  &.medium { background: var(--orange); }
  &.low { background: var(--border-strong); }
}

.dist-legend {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 12px;
}

.dist-item {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--text-tertiary);
  font-family: var(--font-sans);
  font-size: 9.5px;
  cursor: pointer;
  transition: color 0.15s ease;

  i {
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: var(--text-tertiary);
  }

  b {
    color: var(--text-secondary);
    font-family: var(--font-code);
    font-size: 9.5px;
    font-weight: 700;
  }

  &:hover {
    color: var(--text-primary);
  }

  &.high i { background: var(--color-primary); }
  &.medium i { background: var(--orange); }
  &.low i { background: var(--border-strong); }
}

.dist-note {
  margin: 0;
  color: var(--text-tertiary);
  font-size: 9.5px;
  line-height: 1.5;
}

/* ========== 筛选与搜索 ========== */
.pattern-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 10px 0 8px;
  border-bottom: 1px solid var(--bg-divider);
}

.filter-chips {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 3px;
}

.filter-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 9px;
  border: 0;
  border-radius: 999px;
  background: transparent;
  color: var(--text-tertiary);
  font-family: var(--font-sans);
  font-size: 10.5px;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.15s ease;

  span {
    opacity: 0.8;
    font-family: var(--font-code);
    font-size: 9px;
  }

  &:hover {
    color: var(--text-primary);
    background: var(--bg-container);
  }

  &.active {
    color: var(--color-primary);
    background: var(--accent-soft);
  }
}

.toolbar-search {
  display: flex;
  align-items: center;
  gap: 8px;
}

.result-count {
  color: var(--text-tertiary);
  font-size: 9.5px;
  white-space: nowrap;
}

.search-input {
  width: 160px;
  padding: 5px 9px;
  border: 1px solid var(--bg-divider);
  border-radius: 8px;
  background: var(--bg-container);
  color: var(--text-primary);
  font-family: var(--font-sans);
  font-size: 11px;
  outline: none;
  transition: border-color 0.15s ease;

  &::placeholder {
    color: var(--text-tertiary);
  }

  &:focus {
    border-color: var(--accent-border);
  }
}

.load-more {
  display: flex;
  justify-content: center;
  padding: 12px 0 2px;
  border-top: 1px solid var(--bg-divider);
}

.compact-empty {
  padding: 24px 16px;
  border: 0;
}

.pattern-list {
  list-style: none;
  margin: 0;
  padding: 0;
}

.pattern-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 16px;
  align-items: center;
  padding: 14px 2px;
  border-top: 1px solid var(--bg-divider);
  transition: opacity 0.15s ease;

  &:first-child {
    border-top: none;
  }

  &.is-resolved {
    opacity: 0.55;
  }

  &.focus {
    background: var(--accent-soft);
    box-shadow: inset 3px 0 0 var(--color-primary);
  }
}

.focus-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  flex-wrap: wrap;
  padding: 14px 16px;
  border-color: var(--accent-border);
  background:
    linear-gradient(135deg, var(--accent-soft), transparent 60%),
    var(--bg-container);
}

.focus-banner strong {
  font-size: 12px;
  color: var(--color-primary);
}

.focus-banner p {
  margin: 4px 0 0;
  font-size: 11px;
  line-height: 1.6;
  color: var(--text-secondary);
}

.row-main {
  min-width: 0;
}

.row-title-line {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  min-width: 0;
}

.p-node {
  font-size: 13px;
  font-weight: 700;
  color: var(--text-primary);
  overflow-wrap: anywhere;
}

.wrong-count {
  padding: 1px 7px;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--color-primary);
  font-size: 10px;
  font-weight: 700;
  white-space: nowrap;

  &.medium {
    background: color-mix(in srgb, var(--orange) 12%, transparent);
    color: var(--orange);
  }

  &.low {
    background: var(--bg-content);
    color: var(--text-tertiary);
  }
}

.type-badge {
  padding: 1px 6px;
  border-radius: 999px;
  background: var(--bg-content);
  color: var(--text-tertiary);
  font-size: 9.5px;
  white-space: nowrap;
}

.status-chip {
  padding: 1px 7px;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--color-primary);
  font-size: 9.5px;
  font-weight: 700;
  white-space: nowrap;

  &.resolved {
    background: color-mix(in srgb, var(--green) 12%, transparent);
    color: var(--green);
  }
}

.row-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 3px;
  font-size: 10px;
  color: var(--text-tertiary);
}

.type-line {
  color: var(--text-secondary);
}

.recorded {
  color: var(--text-tertiary);
}

.row-actions {
  display: flex;
  align-items: center;
  gap: 14px;
  flex-shrink: 0;
}

.meta-link {
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--text-tertiary);
  font-family: var(--font-sans);
  font-size: 10.5px;
  text-decoration: none;
  cursor: pointer;
  white-space: nowrap;
  transition: color 0.15s ease;

  &:hover {
    color: var(--color-primary);
    text-decoration: underline;
    text-underline-offset: 2px;
  }

  &:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }
}

.go-btn {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 5px 0;
  border: 0;
  background: transparent;
  color: var(--color-primary);
  font-family: var(--font-sans);
  font-size: 11px;
  font-weight: 700;
  white-space: nowrap;
  cursor: pointer;

  svg {
    width: 13px;
    height: 13px;
    transition: transform 0.15s ease;
  }

  &:hover svg {
    transform: translateX(2px);
  }

  &:disabled {
    opacity: 0.45;
    cursor: not-allowed;
  }
}

.icon-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  padding: 0;
  border: 1px solid transparent;
  border-radius: 8px;
  background: transparent;
  color: var(--text-tertiary);
  transition: all 0.15s ease;

  svg {
    width: 14px;
    height: 14px;
  }

  &:hover {
    background: var(--bg-container);
    border-color: var(--bg-divider);
  }

  &.danger:hover {
    color: var(--red);
    border-color: var(--red);
  }
}

/* AI 归纳：作为行内参考块，而不是第二层卡片 */
.insight-box {
  grid-column: 1 / -1;
  display: flex;
  flex-direction: column;
  gap: 5px;
  margin-top: 2px;
  padding: 10px 12px;
  border-left: 2px solid var(--accent-border);
  border-radius: 0 8px 8px 0;
  background: color-mix(in srgb, var(--accent-soft) 65%, transparent);
}

.insight-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.insight-tag {
  color: var(--color-primary);
  font-size: 9px;
  font-weight: 700;
  letter-spacing: 0.04em;
}

.insight-line {
  margin: 0;
  font-size: 11.5px;
  line-height: 1.6;
  color: var(--text-secondary);
}

.insight-label,
.book-label {
  display: inline-block;
  margin-right: 6px;
  color: var(--color-primary);
  font-size: 9.5px;
  font-weight: 700;

  &.suggestion {
    color: var(--green);
  }
}

.book-insight {
  display: flex;
  flex-direction: column;
  gap: 3px;
  margin-top: 6px;

  p {
    margin: 0;
    font-size: 11.5px;
    line-height: 1.6;
    color: var(--text-secondary);
  }
}

.panel-footnote {
  margin: 10px 0 2px;
  font-size: 10px;
  line-height: 1.6;
  color: var(--text-tertiary);
}

/* 加载/错误态 */
.skeleton-panel {
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 12px;
  min-height: 120px;
}

.sk-line {
  height: 12px;
  width: 46%;
}

.sk-title {
  height: 18px;
  width: 30%;
}

.sk-short {
  width: 22%;
}

.skel-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px 0;
}

.skel-row {
  height: 46px;
}

.error-panel {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  color: var(--orange);
  font-size: 12px;
  border-color: var(--orange);
}

/* 响应式 */
@media (max-width: 900px) {
  .patterns-page {
    padding: 24px 24px 40px;
  }

  .page-head {
    flex-direction: column;
    gap: 12px;
  }

  .overview-panel {
    align-items: flex-start;
    flex-direction: column;
    gap: 16px;
  }

  .overview-metrics {
    width: 100%;
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

  .overview-metric {
    padding: 0 14px;

    &:first-child {
      padding-left: 0;
      border-left: 0;
    }
  }

  .pattern-visual {
    grid-template-columns: 1fr;
    gap: 16px;
  }
}

@media (max-width: 740px) {
  .patterns-page {
    padding: 16px 16px 32px;
  }

  .home-panel {
    padding: 16px;
    border-radius: 14px;
  }

  .page-title {
    font-size: 22px;
  }

  .patterns-panel {
    padding: 0 16px 8px;
  }

  .tabs-head {
    margin: 0 -16px;
    padding: 0 16px;
  }

  .pattern-visual {
    padding: 12px;
  }

  .rank-row {
    grid-template-columns: 18px minmax(0, 1.55fr) minmax(40px, 1fr) 20px;
    gap: 6px;
  }

  .rank-name {
    font-size: 10px;
  }

  .pattern-toolbar {
    align-items: flex-start;
  }

  .toolbar-search {
    width: 100%;
  }

  .search-input {
    width: auto;
    flex: 1;
  }

  .pattern-row {
    grid-template-columns: 1fr;
    gap: 8px;
    align-items: start;
    padding: 14px 2px;
  }

  .row-actions {
    justify-content: space-between;
    width: 100%;
  }

  .page-action {
    width: 100%;
  }
}
</style>
