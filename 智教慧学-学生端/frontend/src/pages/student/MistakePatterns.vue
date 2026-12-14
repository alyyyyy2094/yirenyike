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
import {
  confirmMistakePattern, fetchMistakeInsight, fetchMistakePatternBook, fetchMistakePatterns,
  patchMistakePattern, removeMistakePattern,
  type MistakeInsightItem, type MistakePattern, type MistakePatternEntry,
} from '@/api/mistakes'
import { queryList } from '@/features/study-plan/model'
import {
  chartItems as chartMistakes, defaultMistakeFilter, dominantType, extractError,
  filterMistakes, groupMistakes, patternKey, PATTERN_PAGE_SIZE, practiceLocation,
  type MistakeFilter,
} from '@/features/mistakes/model'
import MistakeOverviewPanel from '@/features/mistakes/MistakeOverviewPanel.vue'
import MistakePatternVisual from '@/features/mistakes/MistakePatternVisual.vue'
import MistakePatternList from '@/features/mistakes/MistakePatternList.vue'
import MistakeBookPanel from '@/features/mistakes/MistakeBookPanel.vue'

const route = useRoute()
const router = useRouter()

const loading = ref(false)
const errorText = ref('')
const totalWrong = ref(0)
const totalPatterns = ref(0)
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
const mistakeFilter = ref<MistakeFilter>('high')
const patternSearch = ref('')
const listLimit = ref(PATTERN_PAGE_SIZE)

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
  listLimit.value = PATTERN_PAGE_SIZE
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

const groups = computed(() => groupMistakes(items.value))
const highItems = computed(() => groups.value.high)
const mediumItems = computed(() => groups.value.medium)
const lowItems = computed(() => groups.value.low)
const chartItems = computed(() => chartMistakes(items.value))

const filteredPatterns = computed(() =>
  filterMistakes(items.value, mistakeFilter.value, patternSearch.value))
const visiblePatterns = computed(() => filteredPatterns.value.slice(0, listLimit.value))
const remainingPatterns = computed(() =>
  Math.max(0, filteredPatterns.value.length - visiblePatterns.value.length))

watch([mistakeFilter, patternSearch], () => {
  listLimit.value = PATTERN_PAGE_SIZE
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

function insightFor(pattern: MistakePattern): MistakeInsightItem | undefined {
  return pattern.node_name ? insightMap.value.get(pattern.node_name) : undefined
}

async function confirmInsight(pattern: MistakePattern) {
  const insight = insightFor(pattern)
  if (!insight) return
  const key = patternKey(pattern)
  if (savingKey.value) return
  savingKey.value = key
  // kg_id 与 node_name 必须成对（后端校验）；缺一即作为"未关联"共性保存（不参与对话注入）。
  const paired = pattern.kg_id != null && pattern.node_name != null
  try {
    await confirmMistakePattern({
      confirmed: true,
      description: insight.mistake,
      suggestion: insight.suggestion,
      evidence: pattern.summary,
      question_type: dominantType(pattern),
      kg_id: paired ? pattern.kg_id : null,
      node_name: paired ? pattern.node_name : null,
      course_id: pattern.course_id ?? null,
    })
    ElMessage.success('已记入共性本')
    await loadBook()
  } catch (error: any) {
    ElMessage.error(extractError(error, '记入共性本失败，请稍后重试'))
  } finally {
    savingKey.value = ''
  }
}

async function loadBook() {
  bookLoading.value = true
  try {
    const data = await fetchMistakePatternBook()
    bookItems.value = data.items
  } catch (error) {
    // 共性本是增强项：读取失败安静降级，不阻断错题统计主体
    console.error('读取共性本失败:', error)
  } finally {
    bookLoading.value = false
  }
}

async function toggleEntry(entry: MistakePatternEntry) {
  try {
    await patchMistakePattern(entry.id, { status: entry.status === 'resolved' ? 'active' : 'resolved' })
    await loadBook()
  } catch (error: any) {
    ElMessage.error(extractError(error, '更新共性条目失败'))
  }
}

async function removeEntry(entry: MistakePatternEntry) {
  try {
    await removeMistakePattern(entry.id)
    await loadBook()
  } catch (error: any) {
    ElMessage.error(extractError(error, '移除共性条目失败'))
  }
}

async function requestInsight() {
  if (insightLoading.value || items.value.length === 0) return
  insightLoading.value = true
  insightNote.value = ''
  try {
    const data = await fetchMistakeInsight()
    insightMap.value = new Map(data.insights.map(item => [item.node_name, item]))
    if (data.insights.length === 0) {
      insightNote.value = data.detail_count > 0
        ? 'AI 未能从当前错题中归纳出共性误区（证据不足时不硬凑）'
        : '当前没有错题，无需归纳'
    }
  } catch (error: any) {
    const detail = error?.response?.data?.detail
    ElMessage.error(typeof detail === 'string' ? detail : '误区归纳失败，请稍后重试')
  } finally {
    insightLoading.value = false
  }
}

/** 再练一组：带该知识点进刷题流（未做优先 + 错题重现，与"重练本章"同款通道） */
function practiceOne(pattern: MistakePattern) {
  const location = practiceLocation(pattern)
  if (location) router.push(location)
}

const load = async () => {
  loading.value = true
  errorText.value = ''
  try {
    const data = await fetchMistakePatterns()
    totalWrong.value = data.total_wrong_questions
    totalPatterns.value = data.total_patterns
    items.value = data.items
    // 默认只看有集中错题的知识点；高优先为空时自动退到需关注/全部
    mistakeFilter.value = defaultMistakeFilter(groups.value)
    patternSearch.value = ''
    listLimit.value = PATTERN_PAGE_SIZE
    // 客观统计刷新后旧归纳过期
    insightMap.value = new Map()
    insightNote.value = ''
    await applyFocus()
  } catch (error: any) {
    console.error('获取错题统计失败:', error)
    // 401 由请求层统一清除 token 并跳登录页，这里兜接口/网络错误
    errorText.value = extractError(error, '获取错题统计失败，请稍后重试')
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
  <div class="aly-page patterns-page">
    <div class="aly-container patterns-container">
      <header class="page-head course-heading">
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
        <MistakeOverviewPanel
          :total-wrong="totalWrong"
          :total-patterns="totalPatterns"
          :high-count="highItems.length"
          :book-count="bookItems.length"
        />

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

          <div v-if="activeTab === 'patterns'" class="tab-body" role="tabpanel">
            <MistakePatternVisual
              :items="items"
              :high-items="highItems"
              :medium-items="mediumItems"
              :low-items="lowItems"
              :chart-items="chartItems"
              :match-count="filteredPatterns.length"
              :filter="mistakeFilter"
              :search="patternSearch"
              @set-filter="setFilter"
              @update:search="patternSearch = $event"
              @focus-node="focusPatternNode"
            />
            <MistakePatternList
              :visible-items="visiblePatterns"
              :total-items="items.length"
              :match-count="filteredPatterns.length"
              :remaining="remainingPatterns"
              :search="patternSearch"
              :focus-nodes="focusNodes"
              :insights="insightMap"
              :book-items="bookItems"
              :saving-key="savingKey"
              :insight-note="insightNote"
              @confirm="confirmInsight"
              @practice="practiceOne"
              @load-more="listLimit += PATTERN_PAGE_SIZE"
            />
          </div>

          <MistakeBookPanel
            v-else
            :loading="bookLoading"
            :items="bookItems"
            @toggle="toggleEntry"
            @remove="removeEntry"
          />
        </section>
      </template>
    </div>
  </div>
</template>

<style scoped lang="scss">
.patterns-page {
  padding-inline: var(--page-gutter);
}

.patterns-container {
  gap: var(--section-gap);
}

.page-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;

  .page-title {
    margin: 0;
    font-size: var(--page-heading-size);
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
    padding-inline: var(--page-gutter);
  }

  .page-head {
    flex-direction: column;
    gap: 12px;
  }
}

@media (max-width: 740px) {
  .patterns-page {
    padding-inline: var(--page-gutter);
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

  .page-action {
    width: 100%;
  }
}
.tab-body > * { animation: aly-fade-in 180ms; }
</style>
