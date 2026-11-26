<script setup lang="ts">
/**
 * 今日复习 —— SM-2 间隔重复队列（落地方案·方向四 4.2，已接真实接口 2026-10-08）。
 * 到期清单 + 概念闪卡（知识点闪卡立项 2026-10-11）+ 未来 7 天前瞻 + 三档回忆自评。
 * 到期清单与闪卡分区呈现（拍板：做题跳练习面板、翻卡在本页闭环，交互不同不混排）。
 * 入队来源：做题判分后自动入队（错题立即到期）/ 图谱节点「加入复习」生成概念卡（次日到期）。
 */
import { computed, onActivated, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useStudyTimer } from '@/composables/useStudyTimer'
import {
  fetchReviewDue,
  fetchReviewForecast,
  gradeReviewItem,
  removeReviewItem,
  type ReviewItem,
} from '@/api/consolidation'
import ShaderAmbient from '@/components/ShaderAmbient.vue'
import ReviewRecallCard from '@/features/learning-runs/ReviewRecallCard.vue'
import { useAuthStore } from '@/stores/auth'
import { accountSnapshot, isCurrentAccount } from '@/utils/accountSession'
import { reviewTaskRoute } from '@/utils/learningSourceRoutes'

// 学习时长埋点（time-on-task）：页面可见时长近似，卸载/隐藏时安静上报
useStudyTimer('review')

const router = useRouter()
const auth = useAuthStore()

const loading = ref(true)
const items = ref<ReviewItem[]>([])
const forecast = ref<{ date: string; count: number }[]>([])
const gradingId = ref<number | null>(null)

/** 拍板：卡与题分区——题/知识点跳练习，卡在复习页翻卡闭环 */
const practiceItems = computed(() => items.value.filter((i) => i.target_type !== 'card'))
const isRecall = (item: ReviewItem) => item.card_meta?.kind === 'learning_recall' || item.card_meta?.kind === 'method_recall'
const cardItems = computed(() => items.value.filter(item => item.target_type === 'card' && !isRecall(item)))
const recallItems = computed(() => items.value.filter(isRecall))
const flippedIds = ref<Set<number>>(new Set())

function toggleFlip(id: number) {
  const next = new Set(flippedIds.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  flippedIds.value = next
}

async function load() {
  loading.value = true
  let account: ReturnType<typeof accountSnapshot> | undefined
  try {
    account = accountSnapshot()
    const [due, fc] = await Promise.all([
      fetchReviewDue(),
      fetchReviewForecast(7).catch(() => []),
    ])
    if (!isCurrentAccount(account)) return
    items.value = due.items
    forecast.value = fc
    const dueIds = new Set(due.items.map((i) => i.id))
    flippedIds.value = new Set([...flippedIds.value].filter((id) => dueIds.has(id)))
  } catch (e: any) {
    if (account && !isCurrentAccount(account)) return
    const detail = e?.response?.data?.detail
    ElMessage.error(typeof detail === 'string' ? detail : '复习队列获取失败')
  } finally {
    if (!account || isCurrentAccount(account)) loading.value = false
  }
}
onMounted(load)
onActivated(() => {
  if (!loading.value) load()
})
watch(() => auth.token, token => {
  items.value = []
  forecast.value = []
  flippedIds.value = new Set()
  if (token) {
    queueMicrotask(() => { if (auth.token === token) void load() })
  } else {
    loading.value = false
  }
}, { flush: 'sync' })

function itemTitle(it: ReviewItem): string {
  if (it.target_type === 'question') return it.question_stem || `题目 #${it.question_id}`
  return it.kg_node_name || '未知知识点'
}

function itemBadge(it: ReviewItem): string {
  if (it.target_type === 'question') return '题'
  if (it.target_type === 'card') return '概念卡'
  return '知识点'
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

/** 概念卡移除（拍板：复用 DELETE /review/{id} 既有语义）——破坏性操作加确认 */
async function removeCard(it: ReviewItem) {
  try {
    await ElMessageBox.confirm(
      `将「${it.kg_node_name}」移出复习队列？该概念的复习进度会被删除。`,
      '移除概念卡',
      { confirmButtonText: '移除', cancelButtonText: '取消', type: 'warning' },
    )
  } catch {
    return
  }
  try {
    await removeReviewItem(it.id)
    ElMessage.success('概念卡已移除')
    await load()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || '移除失败')
  }
}

/** 到期题/知识点：带入持续学习任务；课程、专题与身份由服务端核对 */
function goLearningTask(it: ReviewItem) {
  router.push(reviewTaskRoute(it.id))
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
          <p class="page-sub">错题、知识点与复习卡共用 SM-2 排期。</p>
        </div>
      </header>

      <section v-if="recallItems.length" class="section">
        <h2 class="aly-section-title">到期独立复习</h2>
        <ReviewRecallCard v-for="item in recallItems" :key="item.id" :item="item" @done="load" />
      </section>

      <section class="section">
        <div class="aly-section-title">到期项（{{ practiceItems.length }}）</div>
        <div v-if="loading" class="skel-list">
          <div v-for="i in 3" :key="i" class="aly-skeleton skel-row" :style="{ width: 100 - i * 8 + '%' }" />
        </div>
        <div v-else-if="!practiceItems.length" class="aly-empty review-done-empty">
          <!-- 清空态流云（shader 氛围层；不支持时安静降级为纯静态空态） -->
          <ShaderAmbient variant="flow" />
          <span>今天没有到期的题目复习——做错的题会自动进入队列，明天回来看看</span>
        </div>
        <ul v-else class="review-list">
          <li v-for="it in practiceItems" :key="it.id" class="review-row">
            <span class="aly-badge aly-badge-accent">{{ itemBadge(it) }}</span>
            <span class="review-meta mono">{{ itemMeta(it) }}</span>
            <span class="review-title" :title="itemTitle(it)">{{ itemTitle(it) }}</span>
            <span class="review-tag">{{ it.kg_node_name || '' }}</span>
            <span class="review-go">
              <button class="aly-btn-ghost go-btn" @click="goPractice(it)">去做 →</button>
              <button class="aly-btn-ghost go-btn" @click="goLearningTask(it)">带入学习</button>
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
        <div class="aly-section-title">概念闪卡（{{ cardItems.length }}）</div>
        <div v-if="loading" class="skel-list">
          <div v-for="i in 2" :key="i" class="aly-skeleton skel-row" :style="{ width: 100 - i * 12 + '%' }" />
        </div>
        <div v-else-if="!cardItems.length" class="aly-empty">
          <span>没有到期的概念卡——在图谱节点详情点「加入复习」生成，次日进入队列</span>
        </div>
        <div v-else class="card-grid">
          <div v-for="it in cardItems" :key="it.id" class="flash-card" :class="{ flipped: flippedIds.has(it.id) }">
            <div class="flash-inner" @click="toggleFlip(it.id)">
              <div class="flash-face flash-front">
                <span class="flash-round mono">{{ itemMeta(it) }}</span>
                <span class="flash-name">{{ it.kg_node_name }}</span>
                <span class="flash-hint">点击翻面 · 先自己回忆</span>
              </div>
              <div class="flash-face flash-back">
                <span class="flash-desc">{{ it.card_meta?.description || '生成时该节点暂无描述' }}</span>
                <span v-if="it.card_meta?.chapter_path" class="flash-src">📖 {{ it.card_meta.chapter_path }}</span>
                <span class="flash-snap">生成时点快照 · 仅供参考</span>
              </div>
            </div>
            <div class="flash-actions">
              <button class="grade-btn forget" :disabled="gradingId !== null" @click.stop="grade(it, 'forget')">忘了</button>
              <button class="grade-btn hard" :disabled="gradingId !== null" @click.stop="grade(it, 'hard')">费劲</button>
              <button class="grade-btn good" :disabled="gradingId !== null" @click.stop="grade(it, 'good')">顺利</button>
              <button class="flash-remove" :disabled="gradingId !== null" @click.stop="removeCard(it)">移除</button>
            </div>
          </div>
        </div>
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
/* 清空态流云层定位基准；文字位于流云（z-index:0）之上 */
.review-done-empty {
  position: relative;
  padding: 30px 0;

  > span {
    position: relative;
    z-index: 1;
  }
}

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

/* 概念闪卡：点击翻面（先回忆后看答案），评分/移除在卡外操作行 */
.card-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
  gap: 12px;
}

.flash-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.flash-inner {
  position: relative;
  min-height: 150px;
  cursor: pointer;
  perspective: 900px;
}

.flash-face {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  padding: 14px;
  border-radius: var(--radius-md);
  border: 1px solid var(--bg-divider);
  background: var(--bg-secondary);
  backface-visibility: hidden;
  transition: transform 0.35s ease, border-color 0.2s ease, background 0.2s ease;
  text-align: center;
}

.flash-inner:hover .flash-face {
  border-color: var(--accent-border);
}

.flash-back {
  transform: rotateY(180deg);
  background: var(--bg-content);
}

/* 翻面：flipped 类挂在外层 .flash-card（模板），故选择器必须从 .flash-card 起——
   原写成 .flash-inner.flipped 永不匹配，卡片点不开背面（2026-10-17 修复） */
.flash-card.flipped .flash-front {
  transform: rotateY(180deg);
}

.flash-card.flipped .flash-back {
  transform: rotateY(0deg);
}
.flash-name {
  font-size: 15px;
  font-weight: 700;
  color: var(--text-primary);
}

.flash-round {
  font-size: 10px;
  color: var(--text-tertiary);
}

.flash-hint {
  font-size: 10px;
  color: var(--text-tertiary);
}

.flash-desc {
  font-size: 12px;
  line-height: 1.7;
  color: var(--text-primary);
  overflow: hidden;
  display: -webkit-box;
  -webkit-line-clamp: 5;
  -webkit-box-orient: vertical;
}

.flash-src {
  font-size: 10px;
  color: var(--color-primary);
}

.flash-snap {
  font-size: 9px;
  color: var(--text-tertiary);
  opacity: 0.8;
}

.flash-actions {
  display: flex;
  gap: 6px;
  align-items: center;
}

.flash-remove {
  margin-left: auto;
  padding: 5px 10px;
  border-radius: 999px;
  border: 1px solid transparent;
  background: none;
  font-size: 11px;
  color: var(--text-tertiary);
  transition: all 0.2s ease;

  &:hover {
    color: var(--red);
    border-color: var(--red);
  }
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
