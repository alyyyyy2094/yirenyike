<script setup lang="ts">
/**
 * 卡点本 —— 对话困惑的结构化沉淀（落地方案·方向三 3.1，已接真实接口 2026-10-08）。
 * 按知识点分组的折叠卡 + 来源/状态徽标 + 只看未解决过滤；
 * 「去重做」取该知识点题目 idList 进练习面板；「标记解决」PATCH 落库。
 */
import { computed, onActivated, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  fetchStuckPoints,
  updateStuckPoint,
  deleteStuckPoint,
  redoStuckPoint,
  type StuckPointItem,
} from '@/api/consolidation'

const router = useRouter()

const onlyOpen = ref(true)
const loading = ref(true)
const items = ref<StuckPointItem[]>([])

async function load() {
  loading.value = true
  try {
    items.value = await fetchStuckPoints()
  } catch (e: any) {
    const detail = e?.response?.data?.detail
    ElMessage.error(typeof detail === 'string' ? detail : '卡点清单获取失败')
  } finally {
    loading.value = false
  }
}
onMounted(load)
// KeepAlive 场景回来时静默刷新
onActivated(() => {
  if (!loading.value) load()
})

const groups = computed(() => {
  const filtered = items.value.filter((i) => (onlyOpen.value ? i.status === 'open' : true))
  const map = new Map<string, StuckItem[]>()
  for (const it of filtered) {
    // 未知识点卡点归"未挂接知识点"兜底组（与题库/错题页口径一致）
    const key = it.kg_node_name || '未挂接知识点'
    if (!map.has(key)) map.set(key, [])
    map.get(key)!.push(it)
  }
  return Array.from(map.entries()).map(([node, list]) => ({ node, items: list }))
})

interface StuckView extends StuckItem {}

type StuckItem = StuckPointItem

const SOURCE_LABEL: Record<string, string> = { chat: '对话', review: '点评' }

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

const formatDate = (dateStr: string) => (dateStr || '').slice(0, 10)
</script>

<template>
  <div class="aly-page dotgrid">
    <div class="aly-container">
      <header class="page-head">
        <div>
          <h1 class="page-title">卡点本</h1>
        </div>
        <button class="aly-btn-ghost filter-btn" :class="{ on: onlyOpen }" @click="onlyOpen = !onlyOpen">
          {{ onlyOpen ? '只看未解决 ✓' : '只看未解决' }}
        </button>
      </header>

      <section class="section">
        <div v-if="loading" class="aly-empty"><span>正在加载卡点…</span></div>
        <div v-else-if="groups.length === 0" class="aly-empty">
          <span>{{ onlyOpen ? '没有未解决的卡点——对话中暴露困惑后，这里会出现重做清单' : '还没有卡点记录' }}</span>
        </div>

        <div v-for="g in groups" :key="g.node" class="stuck-group">
          <div class="group-head">
            <span class="group-node">{{ g.node }}</span>
            <span class="group-count mono">{{ g.items.length }} 条</span>
          </div>
          <div v-for="it in g.items" :key="it.id" class="stuck-row" :class="{ resolved: it.status === 'resolved' }">
            <div class="row-meta">
              <span class="aly-badge" :class="it.source === 'chat' ? 'aly-badge-accent' : 'aly-badge-orange'">{{ SOURCE_LABEL[it.source] ?? it.source }}</span>
              <span v-if="it.status === 'resolved'" class="aly-badge aly-badge-green">已解决</span>
              <span class="row-time mono">{{ formatDate(it.created_at) }}</span>
            </div>
            <div class="row-desc">{{ it.description }}</div>
            <div v-if="it.evidence" class="row-evidence">{{ it.evidence }}</div>
            <div class="row-actions">
              <button v-if="it.status === 'open'" class="aly-btn-ghost act" @click="resolve(it)">标记解决</button>
              <button class="aly-btn-ghost act" @click="redo(it)">去重做</button>
              <button class="aly-btn-ghost act act-danger" @click="remove(it)">删除</button>
            </div>
          </div>
        </div>
      </section>

    </div>
  </div>
</template>

<style scoped lang="scss">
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
</style>
