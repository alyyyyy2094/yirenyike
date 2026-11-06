<script setup lang="ts">
/**
 * 卡点本 —— 对话困惑的结构化沉淀（落地方案·方向三 3.1，已接真实接口 2026-10-08）。
 * 按知识点分组的折叠卡 + 来源/状态徽标 + 只看未解决过滤；
 * 「去重做」取该知识点题目 idList 进练习面板；「标记解决」PATCH 落库。
 */
import { computed, nextTick, onActivated, onMounted, onScopeDispose, ref, watch } from 'vue'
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
watch([focusedId, items], async () => {
  await nextTick()
  if (focusedId.value && items.value.some(item => item.id === focusedId.value))
    document.getElementById(`stuck-${focusedId.value}`)?.scrollIntoView({ block: 'nearest' })
})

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
  const filtered = items.value.filter((i) => !onlyOpen.value || i.status === 'open' || i.id === focusedId.value)
  const map = new Map<string, StuckItem[]>()
  for (const it of filtered) {
    // 未知识点卡点归"未挂接知识点"兜底组（与题库/错题页口径一致）
    const key = JSON.stringify([it.kg_id, it.kg_node_name])
    if (!map.has(key)) map.set(key, [])
    map.get(key)!.push(it)
  }
  return Array.from(map.entries()).map(([key, list]) => ({ key, node: list[0].kg_node_name || '未挂接知识点', items: list }))
})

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
  <div class="aly-page dotgrid">
    <div class="aly-container">
      <header class="page-head">
        <div>
          <h1 class="page-title">卡点本</h1>
        </div>
        <div class="head-actions">
          <button class="aly-btn-ghost" @click="openDistill">归并同点卡点</button>
          <button class="aly-btn-ghost filter-btn" :class="{ on: onlyOpen }" @click="onlyOpen = !onlyOpen">
            {{ onlyOpen ? '只看未解决 ✓' : '只看未解决' }}
          </button>
        </div>
      </header>

      <section class="section">
        <div v-if="loading" class="skel-list">
          <div v-for="i in 3" :key="i" class="aly-skeleton skel-row" :style="{ width: 100 - i * 8 + '%' }" />
        </div>
        <div v-else-if="groups.length === 0" class="aly-empty">
          <span>{{ onlyOpen ? '没有未解决的卡点——对话中暴露困惑后，这里会出现重做清单' : '还没有卡点记录' }}</span>
        </div>

        <div v-for="g in groups" :key="g.key" class="stuck-group">
          <div class="group-head">
            <span class="group-node">{{ g.node }}</span>
            <span class="group-count mono">{{ g.items.length }} 条</span>
          </div>
          <div v-for="it in g.items" :key="it.id" :id="`stuck-${it.id}`" class="stuck-row" :class="{ resolved: it.status === 'resolved', 'source-focus': it.id === focusedId }">
            <div class="row-meta">
              <span class="aly-badge" :class="it.source === 'chat' ? 'aly-badge-accent' : 'aly-badge-orange'">{{ SOURCE_LABEL[it.source] ?? it.source }}</span>
              <span v-if="it.status === 'resolved'" class="aly-badge aly-badge-green">已解决</span>
              <span class="row-time mono">{{ formatDate(it.created_at) }}</span>
            </div>
            <div class="row-desc">{{ it.description }}</div>
            <div v-if="it.evidence" class="row-evidence">{{ it.evidence }}</div>
            <div class="row-actions">
              <button v-if="it.status === 'open'" class="aly-btn-ghost act" @click="router.push({ path: '/student/plan', query: { from_stuck: String(it.id) } })">带入学习目标</button>
              <button v-if="it.status === 'open'" class="aly-btn-ghost act" @click="resolve(it)">标记解决</button>
              <button class="aly-btn-ghost act" @click="redo(it)">去重做</button>
              <button class="aly-btn-ghost act act-danger" @click="remove(it)">删除</button>
            </div>
          </div>
        </div>
      </section>

      <!-- 卡点归并弹层（确认制） -->
      <el-dialog v-model="distillDialog" title="归并同点卡点" width="560px">
        <p class="distill-hint">同一知识点下 ≥2 条的卡点已由 AI 归并为一条建议——勾选确认后旧卡点转为已解决、新建归并条目（可追溯，不删除）。</p>
        <div v-for="p in distillPreviews" :key="p.kg_node_name" class="distill-item">
          <label class="distill-head">
            <input type="checkbox" v-model="distillChecks[p.kg_node_name]" />
            <span class="d-node">{{ p.kg_node_name }}</span>
            <span class="d-count mono">{{ p.card_count }} 条 → 1 条</span>
          </label>
          <p class="d-desc">{{ p.merged_description }}</p>
          <p v-if="p.merged_evidence" class="d-evi">{{ p.merged_evidence }}</p>
        </div>
        <template #footer>
          <button class="aly-btn-ghost" @click="distillDialog = false">取消</button>
          <button class="aly-btn" :disabled="distillConfirming || !distillPreviews.some(p => distillChecks[p.kg_node_name])" @click="doDistillConfirm">
            {{ distillConfirming ? '归并中…' : '确认归并' }}
          </button>
        </template>
      </el-dialog>
    </div>
  </div>
</template>

<style scoped lang="scss">
.head-actions {
  display: flex;
  align-items: center;
  gap: 10px;
}

.distill-hint {
  font-size: 12px;
  color: var(--text-tertiary);
  line-height: 1.6;
  margin: 0 0 12px;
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

.page-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;

  .page-title {
    font-size: 20px;
    font-weight: 700;
    color: var(--text-primary);
    display: flex;
    align-items: center;
    gap: 10px;
  }

  .page-sub {
    margin-top: 6px;
    font-size: 12px;
    color: var(--text-tertiary);
    line-height: 1.7;
    max-width: 640px;
  }

  .filter-btn {
    flex-shrink: 0;

    &.on {
      color: var(--color-primary);
      border-color: var(--accent-border);
    }
  }
}

.section {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.stuck-group {
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-md);
  overflow: hidden;
}

.group-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 12px 18px;
  border-bottom: 1px solid var(--bg-divider);

  .group-node {
    font-size: 14px;
    font-weight: 700;
    color: var(--text-primary);
  }

  .group-count {
    font-size: 11px;
    color: var(--color-primary);
  }
}

.stuck-row {
  padding: 14px 18px;
  border-bottom: 1px solid var(--bg-divider);
  display: flex;
  flex-direction: column;
  gap: 6px;

  &:last-child {
    border-bottom: none;
  }

  &.resolved {
    opacity: 0.55;
  }

  .row-meta {
    display: flex;
    align-items: center;
    gap: 8px;

    .row-time {
      font-size: 11px;
      color: var(--text-tertiary);
    }
  }

  .row-desc {
    font-size: 13px;
    font-weight: 600;
    color: var(--text-primary);
  }

  .row-evidence {
    font-size: 12px;
    color: var(--text-tertiary);
    border-left: 2px solid var(--accent-border);
    padding-left: 10px;
  }

  .row-actions {
    display: flex;
    gap: 8px;
    margin-top: 4px;

    .act {
      padding: 4px 12px;
      font-size: 11px;
    }

    .act-danger:hover {
      color: var(--red);
      border-color: var(--red);
    }
  }
}

.stuck-row.source-focus {
  outline: 2px solid var(--color-primary);
  outline-offset: -2px;
  opacity: 1;
}

/* 加载骨架行（与 GraphListPanel 同语言） */
.skel-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.skel-row {
  height: 46px;
}
</style>
