<script setup lang="ts">
/**
 * 卡点本 —— 对话困惑的结构化沉淀（落地方案·方向三 3.1，已接真实接口 2026-10-08）。
 * 按知识点分组的面板列表 + 来源/状态徽标 + 只看未解决过滤；
 * 「去重做」取该知识点题目 idList 进练习面板；「标记解决」PATCH 落库。
 */
import { computed, onActivated, onMounted, onScopeDispose, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  fetchStuckPoints,
  updateStuckPoint,
  deleteStuckPoint,
  redoStuckPoint,
  previewStuckDistill,
  confirmStuckDistill,
  type StuckPointItem,
  type StuckDistillPreview,
} from '@/api/consolidation'
import { formatUtcDate } from '@/utils/datetime'
import { useAuthStore } from '@/stores/auth'

const router = useRouter()
const route = useRoute()
const auth = useAuthStore()
const focusedId = computed(() => {
  const value = route.query.focus_stuck
  return typeof value === 'string' && /^[1-9]\d*$/.test(value) && Number.isSafeInteger(Number(value)) ? Number(value) : null
})

const onlyOpen = ref(true)
const stuckSearch = ref('')
const groupLimit = ref(10)
const loading = ref(true)
const items = ref<StuckPointItem[]>([])
let loadEpoch = 0
onScopeDispose(() => { loadEpoch += 1 })
watch(() => auth.token, () => {
  loadEpoch += 1
  items.value = []
  if (auth.token) void load()
  else loading.value = false
}, { flush: 'sync' })
watch(focusedId, focus => {
  if (!focus) return
  stuckSearch.value = ''
  if (auth.token && !items.value.some(item => item.id === focus)) void load()
})
watch([focusedId, items, loading], () => {
  if (!loading.value && focusedId.value)
    document.getElementById(`stuck-${focusedId.value}`)?.scrollIntoView({ block: 'nearest' })
}, { flush: 'post' })

async function load() {
  const started = ++loadEpoch
  loading.value = true
  try {
    const result = await fetchStuckPoints()
    // 原卡点可能已排到默认第一页之外；精确补读仍由服务端限定本人。
    const focus = focusedId.value
    if (started === loadEpoch && focus && !result.some(item => item.id === focus))
      result.push(...await fetchStuckPoints({ item_id: focus }))
    if (started === loadEpoch) items.value = result
  } catch (e: any) {
    if (started !== loadEpoch) return
    const detail = e?.response?.data?.detail
    ElMessage.error(typeof detail === 'string' ? detail : '卡点清单获取失败')
  } finally {
    if (started === loadEpoch) loading.value = false
  }
}
onMounted(load)
// KeepAlive 场景回来时静默刷新
onActivated(() => {
  if (!loading.value) load()
})

const groups = computed(() => {
  const keyword = stuckSearch.value.trim().toLowerCase()
  const filtered = items.value.filter((i) => {
    if (onlyOpen.value && i.status !== 'open' && i.id !== focusedId.value) return false
    if (!keyword) return true
    return (i.kg_node_name ?? '').toLowerCase().includes(keyword)
      || i.description.toLowerCase().includes(keyword)
      || (i.evidence ?? '').toLowerCase().includes(keyword)
  })
  const map = new Map<string, StuckItem[]>()
  for (const it of filtered) {
    // 未知识点卡点归"未挂接知识点"兜底组（与题库/错题页口径一致）
    const key = JSON.stringify([it.kg_id, it.kg_node_name])
    if (!map.has(key)) map.set(key, [])
    map.get(key)!.push(it)
  }
  return Array.from(map.entries())
    .map(([key, list]) => ({ key, node: list[0].kg_node_name || '未挂接知识点', items: list }))
    .sort((a, b) => {
      const openDiff = b.items.filter((i) => i.status === 'open').length - a.items.filter((i) => i.status === 'open').length
      return openDiff || b.items.length - a.items.length
    })
})

const visibleGroups = computed(() => {
  const visible = groups.value.slice(0, groupLimit.value)
  const focus = focusedId.value
  if (!focus) return visible

  // 深链接命中后续分组时，额外显示目标组，保留常规分段加载。
  const focusedGroup = groups.value.find(group => group.items.some(item => item.id === focus))
  return focusedGroup && !visible.includes(focusedGroup) ? [focusedGroup, ...visible] : visible
})
const remainingGroups = computed(() => Math.max(0, groups.value.length - visibleGroups.value.length))
const concentratedGroups = computed(() => groups.value.filter((g) => g.items.length > 1))
const maxGroupSize = computed(() => Math.max(1, ...groups.value.map((g) => g.items.length)))

watch([onlyOpen, stuckSearch], () => {
  groupLimit.value = 10
})

const openCount = computed(() => items.value.filter((i) => i.status === 'open').length)
const resolvedCount = computed(() => items.value.filter((i) => i.status === 'resolved').length)
const nodeCount = computed(() => new Set(items.value.map((i) => i.kg_node_name || '未挂接知识点')).size)

interface StuckView extends StuckItem {}

type StuckItem = StuckPointItem

const SOURCE_LABEL: Record<string, string> = { chat: '对话', review: '点评', manual: '手动', feedback: '反馈' }

async function resolve(it: StuckItem) {
  try {
    const updated = await updateStuckPoint(it.id, { status: 'resolved' })
    it.status = updated.status
    ElMessage.success('已标记解决')
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || '操作失败')
  }
}

async function remove(it: StuckItem) {
  try {
    await ElMessageBox.confirm(
      `确定删除卡点「${it.description.slice(0, 30)}${it.description.length > 30 ? '…' : ''}」？删除后不可恢复。`,
      '删除卡点',
      { confirmButtonText: '删除', cancelButtonText: '取消', type: 'warning' },
    )
  } catch {
    return
  }
  try {
    await deleteStuckPoint(it.id)
    items.value = items.value.filter((x) => x.id !== it.id)
    ElMessage.success('已删除该卡点')
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || '删除失败')
  }
}

/** 去重做：取该知识点题目 idList 进练习面板（面板内可前后切换） */
async function redo(it: StuckItem) {
  if (!it.kg_node_name) {
    ElMessage.info('该卡点未挂接知识点，无法生成重做练习')
    return
  }
  try {
    const resp = await redoStuckPoint(it.id)
    if (!resp.question_ids.length) {
      ElMessage.info(`「${it.kg_node_name}」暂无题库题目——先去别处练习，题目入库后这里可重做`)
      return
    }
    router.push({
      path: '/student/practice/panel',
      query: {
        module: String(it.kg_id ?? 1),
        idList: resp.question_ids.join(','),
        randomIndex: '0',
      },
    })
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || '重做练习获取失败')
  }
}

// created_at 由数据库按 UTC 存储，日期粒度也要先按 UTC 解析再转本地
const formatDate = (dateStr: string) => formatUtcDate(dateStr)

// ---- 卡点归并（stuck distill）：同一知识点多条卡点由 LLM 归并为一条（确认制） ----
const distillDialog = ref(false)
const distillLoading = ref(false)
const distillPreviews = ref<StuckDistillPreview[]>([])
const distillChecks = ref<Record<string, boolean>>({})
const distillConfirming = ref(false)

async function openDistill() {
  distillLoading.value = true
  distillDialog.value = true
  try {
    const resp = await previewStuckDistill()
    distillPreviews.value = resp.previews
    distillChecks.value = Object.fromEntries(resp.previews.map(p => [p.kg_node_name, true]))
    if (resp.group_count === 0) {
      ElMessage.info('没有同知识点 ≥2 条的卡点，无需归并')
      distillDialog.value = false
    } else if (resp.previews.length === 0) {
      ElMessage.warning('归并建议生成失败，请稍后重试')
      distillDialog.value = false
    }
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || '归并预览失败')
    distillDialog.value = false
  } finally {
    distillLoading.value = false
  }
}

async function doDistillConfirm() {
  const picked = distillPreviews.value.filter(p => distillChecks.value[p.kg_node_name])
  if (!picked.length || distillConfirming.value) return
  distillConfirming.value = true
  try {
    const stats = await confirmStuckDistill(picked.map(p => ({
      kg_node_name: p.kg_node_name,
      merged_description: p.merged_description,
      merged_evidence: p.merged_evidence,
      source_ids: p.source_ids,
    })))
    ElMessage.success(`已归并 ${stats.groups_merged} 组（${stats.cards_resolved} 条旧卡点转为已解决）`)
    distillDialog.value = false
    await load()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || '归并执行失败')
  } finally {
    distillConfirming.value = false
  }
}
</script>

<template>
  <div class="aly-page stuck-page">
    <div class="aly-container stuck-container">
      <header class="page-head course-heading">
        <div class="page-heading">
          <h1 class="page-title">卡点本</h1>
          <p class="page-sub">把对话中暴露的困惑按知识点收好；重做后即可标记解决。</p>
        </div>
        <div class="head-actions">
          <button class="aly-btn-ghost" type="button" @click="openDistill">归并同点卡点</button>
          <button
            class="filter-toggle"
            :class="{ on: onlyOpen }"
            type="button"
            :aria-pressed="onlyOpen"
            @click="onlyOpen = !onlyOpen"
          >
            <span class="filter-dot" aria-hidden="true" />
            只看未解决
          </button>
        </div>
      </header>

      <!-- 概览：未解决总量和知识点分布，替代逐组卡片头 -->
      <section class="home-panel overview-panel">
        <div class="overview-copy">
          <span class="overview-kicker">待解决</span>
          <div class="overview-number">
            <strong class="mono">{{ openCount }}</strong>
            <span>条</span>
          </div>
          <p class="overview-note">{{ resolvedCount ? `已解决 ${resolvedCount} 条` : '先从最容易复述的一条开始' }}</p>
        </div>
        <div class="overview-metrics">
          <div class="overview-metric">
            <span>涉及知识点</span>
            <strong class="mono">{{ nodeCount }}</strong>
          </div>
          <div class="overview-metric">
            <span>已解决</span>
            <strong class="mono">{{ resolvedCount }}</strong>
          </div>
          <div class="overview-metric">
            <span>总记录</span>
            <strong class="mono">{{ items.length }}</strong>
          </div>
        </div>
      </section>

      <!-- 单面板分组列表：组是分隔区，不再每组一张独立卡 -->
      <section class="home-panel stuck-panel">
        <div v-if="!loading" class="stuck-toolbar">
          <span class="toolbar-summary">{{ onlyOpen ? '未解决' : '全部' }} · {{ groups.length }} 个知识点</span>
          <div class="toolbar-search">
            <span v-if="stuckSearch" class="result-count">找到 {{ groups.length }} 个</span>
            <input v-model="stuckSearch" class="search-input" type="search" placeholder="搜索知识点或描述" aria-label="搜索卡点" />
          </div>
        </div>

        <div v-if="loading" class="skel-list">
          <div v-for="i in 3" :key="i" class="aly-skeleton skel-row" :style="{ width: 100 - i * 8 + '%' }" />
        </div>

        <div v-else-if="groups.length === 0" class="aly-empty stuck-empty">
          <span>{{ stuckSearch ? '没有匹配的卡点，换个关键词试试。' : (onlyOpen ? '没有未解决的卡点——对话中暴露困惑后，这里会出现重做清单。' : '还没有卡点记录。') }}</span>
        </div>

        <div v-else class="stuck-groups">
          <!-- 有同一知识点多条卡点时才显示集中度；没有集中问题就保持简洁 -->
          <div v-if="concentratedGroups.length" class="stuck-visual">
            <div class="visual-head">
              <span class="visual-title">卡点集中度</span>
              <span class="visual-sub">同一知识点 ≥2 条</span>
            </div>
            <div class="concentrated-list">
              <button
                v-for="g in concentratedGroups.slice(0, 5)"
                :key="`conc-${g.key}`"
                class="concentrated-row"
                type="button"
                :title="`查看「${g.node}」的卡点`"
                @click="stuckSearch = g.node"
              >
                <span class="concentrated-name">{{ g.node }}</span>
                <span class="concentrated-track" aria-hidden="true"><span :style="{ width: (g.items.length / maxGroupSize) * 100 + '%' }" /></span>
                <span class="concentrated-count mono">{{ g.items.length }}</span>
              </button>
            </div>
          </div>

          <section v-for="g in visibleGroups" :key="g.key" class="stuck-group">
            <header class="group-head">
              <div class="group-title">
                <span class="group-dot" aria-hidden="true" />
                <span>{{ g.node }}</span>
              </div>
              <span class="group-count mono">{{ g.items.length }} 条</span>
            </header>

            <article
              v-for="it in g.items"
              :id="`stuck-${it.id}`"
              :key="it.id"
              class="stuck-row"
              :class="{ resolved: it.status === 'resolved', 'source-focus': it.id === focusedId }"
            >
              <div class="stuck-body">
                <div class="stuck-meta">
                  <span class="source-badge" :class="it.source === 'chat' ? 'is-chat' : 'is-other'">
                    {{ SOURCE_LABEL[it.source] ?? it.source }}
                  </span>
                  <span v-if="it.status === 'resolved'" class="status-badge">已解决</span>
                  <span class="stuck-date mono">{{ formatDate(it.created_at) }}</span>
                </div>
                <p class="stuck-desc">{{ it.description }}</p>
                <p v-if="it.evidence" class="stuck-evidence" :title="it.evidence">{{ it.evidence }}</p>
              </div>

              <div class="stuck-actions">
                <button class="go-btn" type="button" @click="redo(it)">
                  去重做
                  <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" /></svg>
                </button>
                <div class="icon-actions">
                  <button
                    v-if="it.status === 'open'"
                    class="icon-btn"
                    type="button"
                    title="带入学习目标"
                    aria-label="带入学习目标"
                    @click="router.push({ path: '/student/plan', query: { from_stuck: String(it.id) } })"
                  >
                    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 3h7v7M21 3l-9 9M10 5H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" /></svg>
                  </button>
                  <button
                    v-if="it.status === 'open'"
                    class="icon-btn"
                    type="button"
                    title="标记解决"
                    aria-label="标记解决"
                    @click="resolve(it)"
                  >
                    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 6 9 17l-5-5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" /></svg>
                  </button>
                  <button
                    class="icon-btn danger"
                    type="button"
                    title="删除"
                    aria-label="删除卡点"
                    @click="remove(it)"
                  >
                    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 6h18M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2M19 6l-1 15a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6M10 11v6M14 11v6" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" /></svg>
                  </button>
                </div>
              </div>
            </article>
          </section>
        </div>

        <div v-if="remainingGroups" class="load-more">
          <button class="aly-btn-ghost" type="button" @click="groupLimit += 10">
            显示更多知识点（剩余 {{ remainingGroups }}）
          </button>
        </div>
      </section>

      <!-- 卡点归并弹层（确认制） -->
      <el-dialog v-model="distillDialog" title="归并同点卡点" width="560px">
        <p class="distill-hint">同一知识点下 ≥2 条的卡点已由 AI 归并为一条建议——勾选确认后旧卡点转为已解决、新建归并条目（可追溯，不删除）。</p>
        <div v-for="p in distillPreviews" :key="p.kg_node_name" class="distill-item">
          <label class="distill-head">
            <input v-model="distillChecks[p.kg_node_name]" type="checkbox" />
            <span class="d-node">{{ p.kg_node_name }}</span>
            <span class="d-count mono">{{ p.card_count }} 条 → 1 条</span>
          </label>
          <p class="d-desc">{{ p.merged_description }}</p>
          <p v-if="p.merged_evidence" class="d-evi">{{ p.merged_evidence }}</p>
        </div>
        <template #footer>
          <button class="aly-btn-ghost" type="button" @click="distillDialog = false">取消</button>
          <button class="aly-btn" type="button" :disabled="distillConfirming || !distillPreviews.some(p => distillChecks[p.kg_node_name])" @click="doDistillConfirm">
            {{ distillConfirming ? '归并中…' : '确认归并' }}
          </button>
        </template>
      </el-dialog>
    </div>
  </div>
</template>

<style scoped lang="scss">
.stuck-page {
  padding-inline: var(--page-gutter);
}

.stuck-container {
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
}

.head-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.filter-toggle {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 7px 13px;
  border: 1px solid var(--bg-divider);
  border-radius: 999px;
  background: transparent;
  color: var(--text-tertiary);
  font-family: var(--font-sans);
  font-size: 12px;
  font-weight: 600;
  transition: all 0.15s ease;

  .filter-dot {
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: var(--bg-divider);
    transition: background 0.15s ease;
  }

  &:hover {
    color: var(--text-primary);
    border-color: var(--border-strong);
  }

  &.on {
    color: var(--color-primary);
    border-color: var(--accent-border);
    background: var(--accent-soft);

    .filter-dot {
      background: var(--color-primary);
    }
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
  background: var(--bg-secondary);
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

/* 分组列表 */
.stuck-panel {
  padding: 4px 20px 10px;
}

/* 搜索与集中度：长尾多时先给摘要，不在没有集中问题时强行加图 */
.stuck-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 10px 4px 8px;
  border-bottom: 1px solid var(--bg-divider);
}

.toolbar-summary {
  color: var(--text-tertiary);
  font-size: 10px;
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
  width: 170px;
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

.stuck-visual {
  margin: 12px 4px 4px;
  padding: 12px 14px;
  border: 1px solid var(--bg-divider);
  border-radius: 12px;
  background: var(--bg-container);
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
}

.concentrated-list {
  display: flex;
  flex-direction: column;
  gap: 3px;
  margin-top: 8px;
}

.concentrated-row {
  display: grid;
  grid-template-columns: minmax(90px, 1fr) minmax(80px, 2fr) 24px;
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

.concentrated-name {
  overflow: hidden;
  color: var(--text-secondary);
  font-size: 10.5px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.concentrated-track {
  display: block;
  height: 6px;
  border-radius: 999px;
  background: var(--bg-content);
  overflow: hidden;

  span {
    display: block;
    height: 100%;
    border-radius: 999px;
    background: var(--color-primary);
  }
}

.concentrated-count {
  color: var(--text-primary);
  font-size: 11px;
  font-weight: 700;
  text-align: right;
}

.load-more {
  display: flex;
  justify-content: center;
  padding: 12px 0 2px;
  border-top: 1px solid var(--bg-divider);
}

.stuck-group + .stuck-group {
  border-top: 1px solid var(--bg-divider);
}

.group-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 15px 4px 8px;
}

.group-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  font-weight: 700;
  color: var(--text-primary);
}

.group-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--color-primary);
  flex-shrink: 0;
}

.group-count {
  font-size: 10px;
  color: var(--text-tertiary);
}

.stuck-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 16px;
  align-items: center;
  padding: 12px 8px;
  margin: 0 -8px;
  border-radius: 10px;
  transition: background 0.15s ease;

  &:hover {
    background: var(--bg-container);
  }

  &.resolved {
    opacity: 0.55;
  }
}

.stuck-body {
  min-width: 0;
}

.stuck-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 7px;
}

.source-badge {
  padding: 1px 6px;
  border-radius: 999px;
  font-size: 9.5px;
  font-weight: 600;

  &.is-chat {
    color: var(--color-primary);
    background: var(--accent-soft);
  }

  &.is-other {
    color: var(--orange);
    background: color-mix(in srgb, var(--orange) 12%, transparent);
  }
}

.status-badge {
  padding: 1px 6px;
  border-radius: 999px;
  color: var(--green);
  background: color-mix(in srgb, var(--green) 12%, transparent);
  font-size: 9.5px;
  font-weight: 600;
}

.stuck-date {
  font-size: 9.5px;
  color: var(--text-tertiary);
}

.stuck-desc {
  margin: 5px 0 0;
  font-size: 12.5px;
  line-height: 1.55;
  font-weight: 600;
  color: var(--text-primary);
}

.stuck-evidence {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  margin: 5px 0 0;
  padding-left: 8px;
  border-left: 2px solid var(--accent-border);
  font-size: 10.5px;
  line-height: 1.6;
  color: var(--text-tertiary);
}

.stuck-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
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
}

.icon-actions {
  display: flex;
  align-items: center;
  gap: 2px;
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
    background: var(--bg-secondary);
    border-color: var(--bg-divider);
    color: var(--color-primary);
  }

  &.danger:hover {
    color: var(--red);
    border-color: var(--red);
  }
}

.stuck-row.source-focus {
  outline: 2px solid var(--color-primary);
  outline-offset: -2px;
  opacity: 1;
}

.stuck-empty {
  padding: 30px 0;
  border: 0;
}

/* 加载骨架行 */
.skel-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px 0;
}

.skel-row {
  height: 46px;
}

/* 归并弹层 */
.distill-hint {
  margin: 0 0 12px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--text-tertiary);
}

.distill-item {
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-md);
  padding: 10px 12px;
  margin-bottom: 10px;

  .distill-head {
    display: flex;
    align-items: center;
    gap: 8px;
    cursor: pointer;

    .d-node {
      font-size: 13px;
      font-weight: 700;
      color: var(--text-primary);
    }

    .d-count {
      font-size: 11px;
      color: var(--orange);
    }
  }

  .d-desc {
    margin: 6px 0 0;
    font-size: 12px;
    color: var(--text-primary);
    line-height: 1.6;
  }

  .d-evi {
    margin: 4px 0 0;
    font-size: 11px;
    color: var(--text-tertiary);
    line-height: 1.5;
  }
}

/* 响应式 */
@media (max-width: 900px) {
  .stuck-page {
    padding-inline: var(--page-gutter);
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
}

@media (max-width: 740px) {
  .stuck-page {
    padding-inline: var(--page-gutter);
  }

  .home-panel {
    padding: 16px;
    border-radius: 14px;
  }

  .page-title {
    font-size: 22px;
  }

  .stuck-panel {
    padding: 2px 16px 8px;
  }

  .stuck-toolbar {
    align-items: flex-start;
  }

  .toolbar-search {
    width: 100%;
  }

  .search-input {
    width: auto;
    flex: 1;
  }

  .stuck-visual {
    margin-left: 0;
    margin-right: 0;
    padding: 10px 12px;
  }

  .concentrated-row {
    grid-template-columns: minmax(80px, 1.35fr) minmax(50px, 1fr) 20px;
    gap: 6px;
  }

  .stuck-row {
    grid-template-columns: 1fr;
    gap: 8px;
    padding: 12px 6px;
    margin: 0 -6px;
  }

  .stuck-actions {
    justify-content: space-between;
    width: 100%;
  }

  .head-actions {
    width: 100%;

    .aly-btn-ghost,
    .filter-toggle {
      flex: 1;
      justify-content: center;
    }
  }
}
</style>
