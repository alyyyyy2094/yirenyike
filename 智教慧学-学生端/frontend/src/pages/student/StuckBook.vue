<script setup lang="ts">
import { STUDENT_PLAN } from '@/router/paths'
/**
 * 卡点本 —— 对话困惑的结构化沉淀（落地方案·方向三 3.1，已接真实接口 2026-10-08）。
 * 按知识点分组的面板列表 + 来源/状态徽标 + 只看未解决过滤；
 * 「去重做」取该知识点题目 idList 进练习面板；「标记解决」PATCH 落库。
 */
import { computed, onActivated, onMounted, onScopeDispose, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  confirmStuckDistill,
  deleteStuckPoint,
  fetchStuckPoints,
  previewStuckDistill,
  redoStuckPoint,
  updateStuckPoint,
  type StuckDistillPreview,
  type StuckPointItem,
} from '@/api/consolidation'
import { useAuthStore } from '@/stores/auth'
import {
  concentratedStuckGroups, groupStuckPoints, maxStuckGroupSize, openStuckCount,
  parseFocusedId, remainingStuckGroups, resolvedStuckCount, stuckNodeCount,
  stuckRedoLocation, visibleStuckGroups, STUCK_GROUP_PAGE_SIZE,
} from '@/features/stuck/model'
import StuckOverviewPanel from '@/features/stuck/StuckOverviewPanel.vue'
import StuckGroupList from '@/features/stuck/StuckGroupList.vue'
import StuckDistillDialog from '@/features/stuck/StuckDistillDialog.vue'

const router = useRouter()
const route = useRoute()
const auth = useAuthStore()
const focusedId = computed(() => parseFocusedId(route.query.focus_stuck))

const onlyOpen = ref(true)
const stuckSearch = ref('')
const groupLimit = ref(STUCK_GROUP_PAGE_SIZE)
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
  } catch (error: any) {
    if (started !== loadEpoch) return
    const detail = error?.response?.data?.detail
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

const groups = computed(() => groupStuckPoints(items.value, {
  onlyOpen: onlyOpen.value,
  keyword: stuckSearch.value,
  focusedId: focusedId.value,
}))
const visibleGroups = computed(() =>
  visibleStuckGroups(groups.value, groupLimit.value, focusedId.value))
const remainingGroups = computed(() =>
  remainingStuckGroups(groups.value, visibleGroups.value))
const concentratedGroups = computed(() => concentratedStuckGroups(groups.value))
const maxGroupSize = computed(() => maxStuckGroupSize(groups.value))

watch([onlyOpen, stuckSearch], () => {
  groupLimit.value = STUCK_GROUP_PAGE_SIZE
})

const openCount = computed(() => openStuckCount(items.value))
const resolvedCount = computed(() => resolvedStuckCount(items.value))
const nodeCount = computed(() => stuckNodeCount(items.value))

async function resolve(item: StuckPointItem) {
  try {
    const updated = await updateStuckPoint(item.id, { status: 'resolved' })
    item.status = updated.status
    ElMessage.success('已标记解决')
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || '操作失败')
  }
}

async function remove(item: StuckPointItem) {
  try {
    await ElMessageBox.confirm(
      `确定删除卡点「${item.description.slice(0, 30)}${item.description.length > 30 ? '…' : ''}」？删除后不可恢复。`,
      '删除卡点',
      { confirmButtonText: '删除', cancelButtonText: '取消', type: 'warning' },
    )
  } catch {
    return
  }
  try {
    await deleteStuckPoint(item.id)
    items.value = items.value.filter(row => row.id !== item.id)
    ElMessage.success('已删除该卡点')
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || '删除失败')
  }
}

/** 去重做：取该知识点题目 idList 进练习面板（面板内可前后切换） */
async function redo(item: StuckPointItem) {
  if (!item.kg_node_name) {
    ElMessage.info('该卡点未挂接知识点，无法生成重做练习')
    return
  }
  try {
    const response = await redoStuckPoint(item.id)
    if (!response.question_ids.length) {
      ElMessage.info(`「${item.kg_node_name}」暂无题库题目——先去别处练习，题目入库后这里可重做`)
      return
    }
    router.push(stuckRedoLocation(item, response.question_ids))
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || '重做练习获取失败')
  }
}

function goPlan(item: StuckPointItem) {
  router.push({ path: STUDENT_PLAN, query: { from_stuck: String(item.id) } })
}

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
    const response = await previewStuckDistill()
    distillPreviews.value = response.previews
    distillChecks.value = Object.fromEntries(response.previews.map(preview => [preview.kg_node_name, true]))
    if (response.group_count === 0) {
      ElMessage.info('没有同知识点 ≥2 条的卡点，无需归并')
      distillDialog.value = false
    } else if (response.previews.length === 0) {
      ElMessage.warning('归并建议生成失败，请稍后重试')
      distillDialog.value = false
    }
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || '归并预览失败')
    distillDialog.value = false
  } finally {
    distillLoading.value = false
  }
}

function toggleDistillCheck(nodeName: string, checked: boolean) {
  distillChecks.value = { ...distillChecks.value, [nodeName]: checked }
}

async function doDistillConfirm() {
  const picked = distillPreviews.value.filter(preview => distillChecks.value[preview.kg_node_name])
  if (!picked.length || distillConfirming.value) return
  distillConfirming.value = true
  try {
    const stats = await confirmStuckDistill(picked.map(preview => ({
      kg_node_name: preview.kg_node_name,
      merged_description: preview.merged_description,
      merged_evidence: preview.merged_evidence,
      source_ids: preview.source_ids,
    })))
    ElMessage.success(`已归并 ${stats.groups_merged} 组（${stats.cards_resolved} 条旧卡点转为已解决）`)
    distillDialog.value = false
    await load()
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || '归并执行失败')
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

      <StuckOverviewPanel
        :open-count="openCount"
        :resolved-count="resolvedCount"
        :node-count="nodeCount"
        :total="items.length"
      />

      <StuckGroupList
        :loading="loading"
        :only-open="onlyOpen"
        :search="stuckSearch"
        :groups="groups"
        :visible-groups="visibleGroups"
        :concentrated-groups="concentratedGroups"
        :max-group-size="maxGroupSize"
        :remaining-groups="remainingGroups"
        :focused-id="focusedId"
        @update:search="stuckSearch = $event"
        @load-more="groupLimit += STUCK_GROUP_PAGE_SIZE"
        @redo="redo"
        @resolve="resolve"
        @remove="remove"
        @plan="goPlan"
      />

      <StuckDistillDialog
        :open="distillDialog"
        :loading="distillLoading"
        :previews="distillPreviews"
        :checks="distillChecks"
        :confirming="distillConfirming"
        @close="distillDialog = false"
        @toggle="toggleDistillCheck"
        @confirm="doDistillConfirm"
      />
    </div>
  </div>
</template>

<style scoped lang="scss">
.stuck-page {
  padding-inline: var(--page-gutter);
}

.stuck-container {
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
  gap: 10px;
  flex-shrink: 0;
}

.filter-toggle {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  min-height: 34px;
  padding: 0 12px;
  border: 1px solid var(--bg-divider);
  border-radius: 999px;
  background: transparent;
  color: var(--text-tertiary);
  font-family: var(--font-sans);
  font-size: 11px;
  font-weight: 600;
  cursor: pointer;

  &.on {
    color: var(--color-primary);
    border-color: var(--accent-border);
    background: var(--accent-soft);
  }
}

.filter-dot {
  width: 7px;
  height: 7px;
  border-radius: 999px;
  background: currentColor;
}

@media (max-width: 900px) {
  .stuck-page {
    padding-inline: var(--page-gutter);
  }

  .page-head {
    flex-direction: column;
    gap: 12px;
  }
}

@media (max-width: 740px) {
  .stuck-page {
    padding-inline: var(--page-gutter);
  }

  .page-title {
    font-size: 22px;
  }

  .head-actions {
    width: 100%;
    flex-wrap: wrap;
  }
}
</style>
