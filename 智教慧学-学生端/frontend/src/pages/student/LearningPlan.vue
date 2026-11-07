<script setup lang="ts">
/**
 * 学习计划 —— 结构化核销版（个性化落地方案方向五）。
 * 主视图：当前 active 计划（计划项挂知识点坐标、掌握度达标由做题自动核销）；
 * 讲义文字部分（每周计划/优先突破点）随 plan_detail 一并展示。
 * 生成入口：POST /ai/analysis/learning_plan（ai 网关成功后落库，本页重新拉取）。
 * 无计划时自动生成一次；"重新生成"仅在已有结果后出现。
 */
import { ref, computed, watch, onMounted, onUnmounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useAuthStore } from '@/stores/auth'
import { fetchCurrentUser } from '@/api/auth'
import { fetchLearningPlan, type LearningPlanResult } from '@/api/learningPlan'
import { fetchCurrentPlans, deletePlanItem, type CurrentPlan, type PlanItemOut } from '@/api/plans'
import ShaderAmbient from '@/components/ShaderAmbient.vue'
import { pickFreshlyDone, readSeenDoneIds, writeSeenDoneIds } from '@/utils/shaderMilestones'
import { planTaskRoute } from '@/utils/learningSourceRoutes'

const router = useRouter()
const authStore = useAuthStore()

// 计划状态
const plans = ref<CurrentPlan[] | null>(null)
const plansLoading = ref(false)
const generating = ref(false)
const globalError = ref('')
const plansError = ref('')
const generationResult = ref<LearningPlanResult | null>(null)
const restoringUser = ref(false)
let generationRequest = 0
let pageActive = true

async function restoreUser(): Promise<boolean> {
  if (authStore.user?.id) return true
  const token = authStore.token
  if (!token) return false
  restoringUser.value = true
  try {
    const user = await fetchCurrentUser()
    if (!pageActive || authStore.token !== token) return false
    authStore.setUser({ ...user, role: 'student' })
    return true
  } catch {
    if (pageActive && authStore.token === token) globalError.value = '登录信息加载失败，请重试。'
    return false
  } finally {
    restoringUser.value = false
  }
}

const subjectIssues = computed(() => generationResult.value?.subjects.filter(s => s.status !== 'ok' || s.error) ?? [])
const visiblePlans = computed(() => {
  const saved = (plans.value ?? []).map(plan => ({ ...plan, isDraft: false }))
  const result = generationResult.value
  if (!result || result.error || result.plan_persisted?.saved !== false) return saved
  const drafts = result.subjects.filter(s => s.status === 'ok' && !s.error && s.plan).map(s => ({
    plan_id: -s.course_id, course_id: s.course_id, course_name: s.course_name,
    week_label: '本次生成 · 未保存', overall_goal: s.plan!.overall_goal,
    plan_detail: s.plan, progress: { total: 0, done: 0 }, items: [] as PlanItemOut[],
    created_at: null, isDraft: true,
  }))
  return [...drafts, ...saved]
})

const loadCurrent = async () => {
  if (!pageActive) return
  const userId = authStore.user?.id
  plansLoading.value = true
  plansError.value = ''
  try {
    const result = await fetchCurrentPlans()
    if (!pageActive || authStore.user?.id !== userId) return
    plans.value = result.plans || []
    markFreshlyDone(plans.value)
  } catch {
    if (authStore.user?.id === userId) plansError.value = '学习计划加载失败，请重试。'
  } finally {
    if (authStore.user?.id === userId) plansLoading.value = false
  }
}

// ---- 高光时刻：计划项新核销扫光（对比上次见到的 done 快照，只闪"本次新 done"的项） ----
const freshDoneIds = ref<number[]>([])
let freshDoneTimer: number | null = null

/** 拉取后对比每份计划的上次 done 快照：新核销项点亮 2.5s 描边流光；首次见到的计划只记快照不闪 */
function markFreshlyDone(list: CurrentPlan[]) {
  const fresh: number[] = []
  for (const plan of list) {
    const prev = readSeenDoneIds(plan.plan_id)
    fresh.push(...pickFreshlyDone(prev, plan.items))
    writeSeenDoneIds(
      plan.plan_id,
      plan.items.filter((it) => it.status === 'done').map((it) => it.id),
    )
  }
  if (!fresh.length) return
  freshDoneIds.value = fresh
  if (freshDoneTimer !== null) window.clearTimeout(freshDoneTimer)
  freshDoneTimer = window.setTimeout(() => {
    freshDoneIds.value = []
    freshDoneTimer = null
  }, 2500)
}

/** 生成新规划（ai 网关成功后已落库，成功后重新拉取当前计划） */
const generate = async () => {
  if (generating.value || restoringUser.value || !pageActive) return
  if (!(await restoreUser())) return
  const userId = authStore.user?.id
  if (!userId) {
    ElMessage.warning('无法获取用户信息，请重新登录')
    return
  }
  generating.value = true
  const requestId = ++generationRequest
  globalError.value = ''
  try {
    const result = await fetchLearningPlan(userId)
    if (authStore.user?.id !== userId || requestId !== generationRequest) return
    generationResult.value = result
    if (result.error) {
      globalError.value = result.error_message || '学习规划生成失败，请稍后重试'
    } else {
      await loadCurrent()
    }
  } catch (err: any) {
    if (authStore.user?.id !== userId || requestId !== generationRequest) return
    console.error('学习规划请求失败:', err)
    let msg = '学习规划请求失败，请稍后重试'
    const detail = err?.response?.data?.detail
    if (typeof detail === 'string') {
      msg = detail
    } else if (err?.message) {
      msg = err.message
    }
    globalError.value = msg
  } finally {
    if (authStore.user?.id === userId && requestId === generationRequest) generating.value = false
  }
}

/** 计划项掌握度展示值：优先账本现值，无记录回退生成时快照 */
const itemMastery = (item: PlanItemOut): number =>
  item.live_mastery ?? item.current_mastery

const masteryPercent = (v: number): string => `${Math.round(v * 100)}%`

/** 带入持续学习任务：只填来源草稿，课程/专题与身份由服务端核对 */
const goTask = (item: PlanItemOut) => {
  router.push(planTaskRoute(item.id))
}

/** 去练：带知识点进刷题流（未做优先+错题重现） */
const goPractice = (plan: CurrentPlan, item: PlanItemOut) => {
  router.push({
    path: '/student/practice/panel',
    query: { mode: 'flow', module: String(plan.course_id), names: item.kg_node_name },
  })
}

const removeItem = async (item: PlanItemOut) => {
  try {
    await ElMessageBox.confirm(
      `确定移除计划项「${item.kg_node_name}」吗？该知识点不再计入本计划进度。`,
      '移除计划项',
      { type: 'warning', confirmButtonText: '移除', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  try {
    await deletePlanItem(item.id)
    ElMessage.success('已移除')
    await loadCurrent()
  } catch {
    ElMessage.error('移除失败，请稍后重试')
  }
}

onMounted(async () => {
  if (!(await restoreUser())) return
  await loadCurrent()
  // 冷启动：请求成功但无任何计划时自动生成一次（与旧版"进页生成"行为一致；
  // 请求失败时 plans 为 null，不自动重试生成，交由用户手动）
  if (pageActive && !plansError.value && Array.isArray(plans.value) && plans.value.length === 0) {
    await generate()
  }
})

watch(() => authStore.user?.id, () => {
  generationRequest++
  generationResult.value = null
  plans.value = null
  globalError.value = ''
  generating.value = false
  if (!restoringUser.value) void loadCurrent()
}, { flush: 'sync' })

onUnmounted(() => {
  pageActive = false
  generationRequest++
  if (freshDoneTimer !== null) window.clearTimeout(freshDoneTimer)
})
</script>

<template>
  <div class="aly-page dotgrid">
    <div class="aly-container">
      <!-- 页头 -->
      <header class="page-head">
        <div>
          <h1 class="page-title">学习计划</h1>
        </div>
        <div class="page-actions">
        <button v-if="(visiblePlans.length > 0 || generationResult) && !generating" class="aly-btn-ghost" @click="generate">
          <svg viewBox="0 0 24 24" class="btn-ico"><path d="M21 12a9 9 0 1 1-2.64-6.36M21 3v6h-6" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" /></svg>
          重新生成
        </button>
        </div>
      </header>

      <section v-if="!generating && subjectIssues.length" class="aly-panel generation-notice" aria-label="学习规划所需资料">
        <div v-for="subject in subjectIssues" :key="subject.course_id">
          <h3>{{ subject.course_name }}：{{ subject.status === 'insufficient' ? '暂不能生成学习计划' : '学习规划暂不可用' }}</h3>
          <p>{{ subject.error_message || (subject.status === 'insufficient' ? '学习资料不足，请补齐后重试。' : '获取学习数据失败，请稍后重试。') }}</p>
          <p v-if="subject.missing_dimensions.length">缺少：{{ subject.missing_dimensions.join('、') }}</p>
          <button v-if="subject.status === 'insufficient' && subject.missing_dimensions.includes('学生端 AI 分析内容')"
            class="aly-btn-ghost" @click="router.push('/student/home')">去首页生成学习分析</button>
          <button v-if="subject.status === 'insufficient' && subject.missing_dimensions.some(d => d !== '学生端 AI 分析内容')"
            class="aly-btn-ghost" @click="router.push('/student/practice')">去做题积累学习数据</button>
          <p v-if="subject.status === 'insufficient'">补齐后回到这里重新生成，已有学习计划会保留。</p>
        </div>
      </section>

      <section v-if="!generating && plansError" class="aly-panel generation-notice" role="alert">
        <p>{{ plansError }}</p><button class="aly-btn-ghost" @click="loadCurrent">重新加载</button>
      </section>

      <!-- 生成中 -->
      <section v-if="generating || restoringUser" class="plan-state aly-panel">
        <span class="spinner" />
        <p class="state-text">{{ restoringUser ? '正在恢复登录信息...' : 'AI 正在制定数据结构学习规划...' }}</p>
        <p v-if="!restoringUser" class="state-sub">正在综合 AI 分析、知识图谱与习题情况</p>
      </section>

      <!-- 全局错误 -->
      <section v-else-if="globalError" class="plan-state aly-panel">
        <p class="state-err">{{ globalError }}</p>
        <button class="aly-btn-ghost" @click="generate">重试</button>
      </section>

      <!-- 计划加载中 -->
      <section v-else-if="plansLoading && !plans" class="plan-state aly-panel">
        <span class="spinner" />
        <p class="state-text">正在加载学习计划...</p>
      </section>

      <!-- 计划列表 -->
      <template v-else-if="visiblePlans.length > 0">
        <section v-for="plan in visiblePlans" :key="plan.plan_id" class="aly-panel subject-plan">
          <!-- 计划头：学科 + 周期 + 进度 -->
          <div class="subject-head">
            <h3 class="subject-name">{{ plan.course_name }}</h3>
            <span class="aly-badge week-badge">{{ plan.week_label }}</span>
            <span
              v-if="!plan.isDraft"
              class="aly-badge"
              :class="plan.progress.total > 0 && plan.progress.done >= plan.progress.total ? 'aly-badge-green' : 'aly-badge-accent'"
            >
              {{ plan.progress.done }}/{{ plan.progress.total }} 项已完成
            </span>
          </div>

          <div v-if="plan.progress.total > 0" class="progress-track">
            <div
              class="progress-fill"
              :style="{ width: (plan.progress.total > 0 ? (plan.progress.done / plan.progress.total) * 100 : 0) + '%' }"
            />
          </div>

          <p v-if="plan.overall_goal" class="goal-text">{{ plan.overall_goal }}</p>
          <p v-if="plan.isDraft" class="draft-notice" role="alert">
            {{ generationResult?.plan_persisted?.reason === 'validation_failed'
              ? '本次规划尚未通过保存校验，下面是生成内容；已有计划仍保留。'
              : '本次规划已生成，但未能保存。下面的内容可供参考，暂不能跟踪完成进度；请稍后重新生成。' }}
          </p>

          <!-- 结构化计划项 -->
          <ul v-if="plan.items.length > 0" class="item-list">
            <li
              v-for="item in plan.items"
              :key="item.id"
              class="plan-item"
              :class="{ 'item-done': item.status === 'done', 'item-fresh-done': freshDoneIds.includes(item.id) }"
            >
              <!-- 新核销描边流光（shader 高光时刻；2.5s 后熄灭） -->
              <ShaderAmbient v-if="freshDoneIds.includes(item.id)" variant="edge" />
              <div class="item-top">
                <span class="item-node">{{ item.kg_node_name }}</span>
                <span class="aly-badge" :class="item.status === 'done' ? 'aly-badge-green' : 'aly-badge-orange'">
                  {{ item.status === 'done' ? '已完成' : '进行中' }}
                </span>
              </div>
              <div class="item-progress">
                <div class="mastery-track">
                  <div
                    class="mastery-fill"
                    :class="itemMastery(item) >= item.target_mastery ? 'fill-done' : ''"
                    :style="{ width: Math.min(100, itemMastery(item) * 100) + '%' }"
                  />
                  <div class="target-mark" :style="{ left: item.target_mastery * 100 + '%' }" />
                </div>
                <span class="mastery-text mono">
                  {{ masteryPercent(itemMastery(item)) }} / 目标 {{ masteryPercent(item.target_mastery) }}
                </span>
              </div>
              <ul v-if="item.actions.length > 0" class="action-list">
                <li v-for="(a, idx) in item.actions" :key="idx">{{ a.note }}</li>
              </ul>
              <div class="item-actions">
                <button
                  v-if="item.status === 'pending'"
                  class="aly-btn-ghost btn-practice"
                  @click="goPractice(plan, item)"
                >
                  去练一组
                </button>
                <button
                  v-if="item.status === 'pending'"
                  class="aly-btn-ghost btn-practice"
                  @click="goTask(item)"
                >
                  带入学习
                </button>
                <button class="aly-btn-ghost btn-remove" @click="removeItem(item)">移除</button>
              </div>
            </li>
          </ul>
          <p v-else-if="!plan.isDraft" class="state-sub">本期规划为讲义文字版，暂无结构化计划项。</p>

          <!-- 讲义文字部分 -->
          <div v-if="plan.plan_detail" class="plan-detail">
            <div v-if="plan.plan_detail.weak_points?.length" class="plan-section">
              <h4 class="sec-title">薄弱知识点</h4>
              <div class="chip-list">
                <span v-for="(wp, idx) in plan.plan_detail.weak_points" :key="idx" class="aly-badge aly-badge-orange chip">{{ wp }}</span>
              </div>
            </div>

            <div v-if="plan.plan_detail.weekly_plan?.length" class="plan-section">
              <h4 class="sec-title">每周计划</h4>
              <div v-for="week in plan.plan_detail.weekly_plan" :key="week.week" class="week-item">
                <div class="week-head">
                  <span class="week-badge2">第 {{ week.week }} 周</span>
                  <span class="week-theme">{{ week.theme }}</span>
                </div>
                <ul class="week-tasks">
                  <li v-for="(task, idx) in week.tasks" :key="idx">{{ task }}</li>
                </ul>
                <p v-if="week.exercises" class="week-exercises">练习量：{{ week.exercises }}</p>
              </div>
            </div>

            <div v-if="plan.plan_detail.priority_focus?.length" class="plan-section">
              <h4 class="sec-title">优先突破点</h4>
              <div class="chip-list">
                <span v-for="(pf, idx) in plan.plan_detail.priority_focus" :key="idx" class="aly-badge aly-badge-accent chip">
                  {{ idx + 1 }}. {{ pf }}
                </span>
              </div>
            </div>
          </div>
        </section>
      </template>

      <!-- 未加载 -->
      <section v-else-if="!subjectIssues.length && !plansError" class="plan-state aly-panel">
        <p class="state-text">点击“生成学习规划”，AI 将根据你的学习分析、掌握度和做题记录制定数据结构学习计划。</p>
        <button class="aly-btn" @click="generate">生成学习规划</button>
      </section>
    </div>
  </div>
</template>

<style scoped lang="scss">
.generation-notice {
  padding: 20px 24px;
  margin-bottom: 16px;
  h3 { margin: 0 0 10px; font-size: 15px; }
  p { color: var(--text-secondary); line-height: 1.7; font-size: 13px; }
}
.draft-notice { color: var(--orange); font-size: 13px; line-height: 1.7; }
.page-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;

  .page-title {
    font-size: 20px;
    font-weight: 700;
    color: var(--text-primary);
  }
}
.page-actions { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 10px; }

.btn-ico {
  width: 14px;
  height: 14px;
}

.plan-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  padding: 40px 24px;
  text-align: center;

  .state-text {
    margin: 0;
    font-size: 13px;
    color: var(--text-secondary);
  }

  .state-sub {
    margin: 0;
    font-size: 11px;
    color: var(--text-tertiary);
  }

  .state-err {
    margin: 0;
    font-size: 13px;
    color: var(--orange);
  }
}

.spinner {
  width: 24px;
  height: 24px;
  border-radius: 50%;
  border: 2px solid var(--bg-divider);
  border-top-color: var(--color-primary);
  animation: spin 0.9s linear infinite;
}

@keyframes spin {
  to { transform: rotate(360deg); }
}

.subject-plan {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.subject-head {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;

  .subject-name {
    margin: 0;
    font-size: 15px;
    font-weight: 700;
    color: var(--text-primary);
  }

  .week-badge {
    background: var(--bg-content);
    color: var(--text-tertiary);
  }
}

.progress-track {
  height: 6px;
  border-radius: 999px;
  background: var(--bg-divider);
  overflow: hidden;

  .progress-fill {
    height: 100%;
    border-radius: 999px;
    background: var(--color-primary);
    transition: width 0.3s ease;
  }
}

.goal-text {
  margin: 0;
  font-size: 12px;
  color: var(--text-secondary);
  line-height: 1.7;
}

.item-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.plan-item {
  position: relative; /* shader 核销流光层的定位基准 */
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-sm);
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  gap: 8px;

  &.item-done {
    opacity: 0.75;
  }

  /* 新核销：流光期间保持全亮（2.5s 后回落到 done 灰度） */
  &.item-fresh-done {
    opacity: 1;

    > * {
      position: relative; /* 内容位于 shader 层（z-index:0）之上 */
    }
  }
}

.item-top {
  display: flex;
  align-items: center;
  gap: 10px;

  .item-node {
    font-size: 13px;
    font-weight: 700;
    color: var(--text-primary);
  }
}

.item-progress {
  display: flex;
  align-items: center;
  gap: 10px;

  .mastery-track {
    position: relative;
    flex: 1;
    height: 6px;
    border-radius: 999px;
    background: var(--bg-divider);

    .mastery-fill {
      height: 100%;
      border-radius: 999px;
      background: var(--color-primary);
      transition: width 0.3s ease;

      &.fill-done {
        background: var(--green, var(--color-primary));
      }
    }

    /* 目标阈值刻度线 */
    .target-mark {
      position: absolute;
      top: -3px;
      width: 2px;
      height: 12px;
      border-radius: 1px;
      background: var(--text-tertiary);
      opacity: 0.6;
    }
  }

  .mastery-text {
    font-size: 11px;
    color: var(--text-tertiary);
    white-space: nowrap;
  }
}

.action-list {
  margin: 0;
  padding-left: 18px;
  display: flex;
  flex-direction: column;
  gap: 3px;

  li {
    font-size: 12px;
    color: var(--text-secondary);
    line-height: 1.6;
  }
}

.item-actions {
  display: flex;
  gap: 8px;

  .btn-remove {
    color: var(--text-tertiary);
  }
}

.plan-detail {
  display: flex;
  flex-direction: column;
  gap: 16px;
  border-top: 1px solid var(--bg-divider);
  padding-top: 14px;
}

.plan-section {
  .sec-title {
    margin: 0 0 6px;
    font-size: 12px;
    font-weight: 700;
    color: var(--text-primary);
  }
}

.chip-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;

  .chip {
    font-size: 11px;
  }
}

.week-item {
  background: var(--bg-content);
  border-radius: var(--radius-sm);
  padding: 12px 14px;
  margin-bottom: 8px;

  &:last-child {
    margin-bottom: 0;
  }

  .week-head {
    display: flex;
    align-items: center;
    gap: 10px;
    margin-bottom: 6px;

    .week-badge2 {
      font-size: 11px;
      font-weight: 700;
      color: var(--color-primary);
      background: var(--accent-soft);
      border-radius: 999px;
      padding: 2px 10px;
      flex-shrink: 0;
    }

    .week-theme {
      font-size: 12px;
      font-weight: 600;
      color: var(--text-primary);
    }
  }

  .week-tasks {
    margin: 0;
    padding-left: 18px;
    display: flex;
    flex-direction: column;
    gap: 3px;

    li {
      font-size: 12px;
      color: var(--text-secondary);
      line-height: 1.6;
    }
  }

  .week-exercises {
    margin: 6px 0 0;
    font-size: 11px;
    color: var(--text-tertiary);
  }
}
</style>
