<script setup lang="ts">
/**
 * 今日复习 —— SM-2 间隔重复队列（落地方案·方向四 4.2，已接真实接口 2026-10-08）。
 * 到期清单 + 未来 7 天前瞻 + 三档回忆自评（忘了=重置明天 / 费劲=微增 / 顺利=进阶）。
 * 入队来源：做题判分后自动入队（错题立即到期）；调度纯本地零 LLM。
 */
import { onActivated, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  fetchReviewDue,
  fetchReviewForecast,
  gradeReviewItem,
  type ReviewItem,
} from '@/api/consolidation'

const router = useRouter()

const loading = ref(true)
const items = ref<ReviewItem[]>([])
const forecast = ref<{ date: string; count: number }[]>([])
const gradingId = ref<number | null>(null)

async function load() {
  loading.value = true
  try {
    const [due, fc] = await Promise.all([
      fetchReviewDue(),
      fetchReviewForecast(7).catch(() => []),
    ])
    items.value = due.items
    forecast.value = fc
  } catch (e: any) {
    const detail = e?.response?.data?.detail
    ElMessage.error(typeof detail === 'string' ? detail : '复习队列获取失败')
  } finally {
    loading.value = false
  }
}
onMounted(load)
onActivated(() => {
  if (!loading.value) load()
})

function itemTitle(it: ReviewItem): string {
  if (it.target_type === 'question') return it.question_stem || `题目 #${it.question_id}`
  return it.kg_node_name || '未知知识点'
}

function itemMeta(it: ReviewItem): string {
  const round = it.reps > 0 ? `第 ${it.reps + 1} 轮` : '首轮'
  const overdue = it.overdue_days > 0 ? ` · 逾期 ${it.overdue_days} 天` : ''
  return `隔 ${it.interval_days} 天 · ${round}${overdue}`
}

async function grade(it: ReviewItem, rating: 'forget' | 'hard' | 'good') {
  if (gradingId.value !== null) return
  gradingId.value = it.id
  try {
    await gradeReviewItem(it.id, rating)
    const label = rating === 'forget' ? '忘了' : rating === 'hard' ? '费劲' : '顺利'
    ElMessage.success(`「${label}」已记录——${rating === 'forget' ? '明天重来' : '已排入下一间隔'}`)
    await load()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || '评分失败')
  } finally {
    gradingId.value = null
  }
}

/** 知识点复习项：直接去刷该知识点的题 */
function goPractice(it: ReviewItem) {
  if (it.target_type === 'question' && it.question_id) {
    router.push({
      path: '/student/practice/panel',
      // 面板按 questionId 加载即可，无需 module（ReviewItem 无课程字段，不硬编码）
      query: { questionId: String(it.question_id) },
    })
    return
  }
  if (it.kg_node_name) {
    router.push({
      path: '/student/practice',
      query: { kg_node_name: it.kg_node_name },
    })
  }
}
</script>

<template>
  <div class="aly-page dotgrid">
    <div class="aly-container">
      <header class="page-head">
        <div>
          <h1 class="page-title">今日复习</h1>
          <p class="page-sub">做错的题与薄弱知识点会自动进入复习队列——按三档回忆自评驱动 SM-2 间隔调度</p>
        </div>
      </header>

      <section class="section">
        <div class="aly-section-title">到期项（{{ items.length }}）</div>
        <div v-if="loading" class="skel-list">
          <div v-for="i in 3" :key="i" class="aly-skeleton skel-row" :style="{ width: 100 - i * 8 + '%' }" />
        </div>
        <div v-else-if="!items.length" class="aly-empty">
          <span>今天没有到期的复习项——做错的题会自动进入队列，明天回来看看</span>
        </div>
        <ul v-else class="review-list">
          <li v-for="it in items" :key="it.id" class="review-row">
            <span class="aly-badge aly-badge-accent">{{ it.target_type === 'question' ? '题' : '知识点' }}</span>
            <span class="review-meta mono">{{ itemMeta(it) }}</span>
            <span class="review-title" :title="itemTitle(it)">{{ itemTitle(it) }}</span>
            <span class="review-tag">{{ it.kg_node_name || '' }}</span>
            <span class="review-go">
              <button class="aly-btn-ghost go-btn" @click="goPractice(it)">去做 →</button>
            </span>
            <span class="review-actions">
              <button class="grade-btn forget" :disabled="gradingId !== null" @click="grade(it, 'forget')">忘了</button>
              <button class="grade-btn hard" :disabled="gradingId !== null" @click="grade(it, 'hard')">费劲</button>
              <button class="grade-btn good" :disabled="gradingId !== null" @click="grade(it, 'good')">顺利</button>
            </span>
          </li>
        </ul>
      </section>

      <section class="section">
        <div class="aly-section-title">未来 7 天前瞻</div>
        <div v-if="!loading && forecast.length" class="forecast-row">
          <div v-for="d in forecast" :key="d.date" class="forecast-cell" :class="{ has: d.count > 0 }">
            <span class="fc-count mono">{{ d.count }}</span>
            <span class="fc-date mono">{{ d.date.slice(5) }}</span>
          </div>
        </div>
        <div v-else-if="!loading" class="aly-empty"><span>暂无前瞻数据</span></div>
      </section>

    </div>
  </div>
</template>

<style scoped lang="scss">
.page-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;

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
  }
}

.section {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.review-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.review-row {
  display: flex;
  align-items: center;
  gap: 12px;
  background: var(--bg-secondary);
  border: 1px solid transparent;
  border-radius: var(--radius-md);
  padding: 12px 16px;
  transition: all 0.2s ease;

  &:hover {
    background: var(--bg-content);
    border-color: var(--accent-border);
  }

  .review-meta {
    font-size: 11px;
    color: var(--text-tertiary);
    flex-shrink: 0;
  }

  .review-title {
    flex: 1;
    min-width: 0;
    font-size: 13px;
    font-weight: 600;
    color: var(--text-primary);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .review-tag {
    font-size: 11px;
    color: var(--text-tertiary);
    flex-shrink: 0;
  }
}

.review-actions {
  display: flex;
  gap: 6px;
  flex-shrink: 0;
}

.review-go {
  flex-shrink: 0;

  .go-btn {
    font-size: 11px;
    padding: 3px 10px;
  }
}

.forecast-row {
  display: flex;
  gap: 8px;
}

.forecast-cell {
  flex: 1;
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-sm);
  padding: 10px 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;

  &.has {
    border-color: var(--accent-border);
    background: var(--accent-soft);

    .fc-count {
      color: var(--color-primary);
    }
  }

  .fc-count {
    font-size: 16px;
    font-weight: 700;
    color: var(--text-primary);
  }

  .fc-date {
    font-size: 10px;
    color: var(--text-tertiary);
  }
}

.grade-btn {
  padding: 5px 14px;
  border-radius: 999px;
  border: 1px solid var(--bg-divider);
  font-size: 11px;
  font-weight: 700;
  color: var(--text-secondary);
  transition: all 0.2s ease;

  &.forget:hover {
    color: var(--orange);
    border-color: var(--orange);
  }

  &.hard:hover {
    color: var(--text-primary);
    border-color: var(--text-primary);
  }

  &.good:hover {
    color: var(--green);
    border-color: var(--green);
  }
}


.empty-sub {
  font-size: 11px;
  opacity: 0.7;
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
