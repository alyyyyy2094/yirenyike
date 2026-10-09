<script setup lang="ts">
/**
 * 学习计划 —— aly 风格重写版。
 * 功能与旧版一致：按学科生成 AI 学习规划（总体目标/薄弱点/每周计划/优先突破点）。
 * 数据接口：/ai/analysis/learning_plan（经 backend 网关）。
 * 方向五落地后，这里将升级为结构化计划（计划项挂图谱坐标、自动核销）。
 */
import { ref, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { useAuthStore } from '@/stores/auth'
import { fetchLearningPlan, type LearningPlanResult, type SubjectPlan } from '@/api/learningPlan'
import AlyIllustration from '@/components/aly/AlyIllustration.vue'

const authStore = useAuthStore()

// 学生姓名（优先从 Store 获取）
const studentName = ref(authStore.user?.name || '学习者')

// 规划状态
const planLoading = ref(false)
const planResult = ref<LearningPlanResult | null>(null)
const globalError = ref('')

// 四维度元数据
const dimensionMeta = [
  { key: 'ai_analysis', label: 'AI 分析' },
  { key: 'knowledge_mastery', label: '知识图谱' },
  { key: 'exercise', label: '习题情况' },
  { key: 'teacher_opinion', label: '老师意见' },
] as const

/** 判断某学科某维度是否可用 */
const dimAvailable = (subject: SubjectPlan, dimKey: string): boolean => {
  const detail = subject.dimensions_detail?.[dimKey] as { available?: boolean } | undefined
  return !!detail?.available
}

/** 状态文案 */
const statusText = (status: string): string => {
  if (status === 'ok') return '已生成规划'
  if (status === 'insufficient') return '维度不足'
  if (status === 'db_error') return '数据异常'
  return status
}

/** 加载学习规划 */
const loadPlan = async () => {
  const userId = authStore.user?.id
  if (!userId) {
    ElMessage.warning('无法获取用户信息，请重新登录')
    return
  }

  planLoading.value = true
  globalError.value = ''
  planResult.value = null

  try {
    const result = await fetchLearningPlan(userId)
    if (result.error) {
      // 全局错误（数据库异常 / 无学科）
      globalError.value = result.error_message || '学习规划生成失败，请稍后重试'
    } else {
      planResult.value = result
    }
  } catch (err: any) {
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
    planLoading.value = false
  }
}

onMounted(() => {
  // 页面加载时自动生成一次规划
  loadPlan()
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
        <button v-if="planResult && !planLoading" class="aly-btn-ghost" @click="loadPlan">
          <svg viewBox="0 0 24 24" class="btn-ico"><path d="M21 12a9 9 0 1 1-2.64-6.36M21 3v6h-6" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" /></svg>
          重新生成
        </button>
      </header>

      <!-- 加载状态 -->
      <section v-if="planLoading" class="plan-state aly-panel">
        <span class="spinner" />
        <p class="state-text">AI 正在为各学科制定学习规划...</p>
        <p class="state-sub">正在综合 AI 分析、知识图谱与习题情况</p>
      </section>

      <!-- 全局错误 -->
      <section v-else-if="globalError" class="plan-state aly-panel">
        <p class="state-err">{{ globalError }}</p>
        <button class="aly-btn-ghost" @click="loadPlan">重试</button>
      </section>

      <!-- 未加载 -->
      <section v-else-if="!planResult" class="plan-state aly-panel">
        <AlyIllustration name="notes" />
        <p class="state-text">点击"生成学习规划"，AI 将为你的各门学科制定个性化学习规划。</p>
        <button class="aly-btn" @click="loadPlan">生成学习规划</button>
      </section>

      <!-- 规划结果 -->
      <template v-else>
        <section
          v-for="subject in planResult.subjects"
          :key="subject.course_id"
          class="aly-panel subject-plan"
        >
          <!-- 学科标题 + 状态 -->
          <div class="subject-head">
            <h3 class="subject-name">{{ subject.course_name }}</h3>
            <span
              class="aly-badge"
              :class="subject.status === 'ok' ? 'aly-badge-green' : subject.status === 'insufficient' ? 'aly-badge-orange' : 'aly-badge-red'"
            >
              {{ statusText(subject.status) }}
            </span>
          </div>

          <!-- 维度可用性 -->
          <div class="dim-row">
            <span
              v-for="dim in dimensionMeta"
              :key="dim.key"
              class="aly-badge"
              :class="dimAvailable(subject, dim.key) ? 'aly-badge-green' : 'aly-badge-orange'"
            >
              {{ dim.label }}
            </span>
          </div>

          <!-- 权重说明 -->
          <div v-if="subject.status === 'ok'" class="weight-row">
            <span class="weight-label">维度权重</span>
            <span v-for="dim in dimensionMeta" :key="dim.key" class="weight-chip mono">
              {{ dim.label }} {{ ((subject.weights[dim.key] || 0) * 100).toFixed(0) }}%
            </span>
          </div>

          <!-- 维度不足 -->
          <div v-if="subject.status === 'insufficient'" class="subject-err">
            <p class="err-text">{{ subject.error_message }}</p>
            <p class="err-hint">可能这门学科还没开始学习哦～</p>
          </div>

          <!-- 数据库异常 -->
          <div v-else-if="subject.status === 'db_error'" class="subject-err">
            <p class="err-text">{{ subject.error_message }}</p>
          </div>

          <!-- 规划成功 -->
          <div v-else-if="subject.plan" class="plan-detail">
            <div class="plan-section">
              <h4 class="sec-title">总体目标</h4>
              <p class="sec-text">{{ subject.plan.overall_goal }}</p>
            </div>

            <div v-if="subject.plan.weak_points?.length" class="plan-section">
              <h4 class="sec-title">薄弱知识点</h4>
              <div class="chip-list">
                <span v-for="(wp, idx) in subject.plan.weak_points" :key="idx" class="aly-badge aly-badge-orange chip">{{ wp }}</span>
              </div>
            </div>

            <div v-if="subject.plan.weekly_plan?.length" class="plan-section">
              <h4 class="sec-title">每周计划</h4>
              <div v-for="week in subject.plan.weekly_plan" :key="week.week" class="week-item">
                <div class="week-head">
                  <span class="week-badge">第 {{ week.week }} 周</span>
                  <span class="week-theme">{{ week.theme }}</span>
                </div>
                <ul class="week-tasks">
                  <li v-for="(task, idx) in week.tasks" :key="idx">{{ task }}</li>
                </ul>
                <p v-if="week.exercises" class="week-exercises">练习量：{{ week.exercises }}</p>
              </div>
            </div>

            <div v-if="subject.plan.priority_focus?.length" class="plan-section">
              <h4 class="sec-title">优先突破点</h4>
              <div class="chip-list">
                <span v-for="(pf, idx) in subject.plan.priority_focus" :key="idx" class="aly-badge aly-badge-accent chip">
                  {{ idx + 1 }}. {{ pf }}
                </span>
              </div>
            </div>

            <div v-if="subject.plan.teacher_notes" class="plan-section">
              <h4 class="sec-title">老师意见补充</h4>
              <p class="sec-text">{{ subject.plan.teacher_notes }}</p>
            </div>
          </div>
        </section>
      </template>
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
  }

  .page-sub {
    margin-top: 6px;
    font-size: 12px;
    color: var(--text-tertiary);
  }
}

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

  .subject-name {
    margin: 0;
    font-size: 15px;
    font-weight: 700;
    color: var(--text-primary);
  }
}

.dim-row {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}

.weight-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;

  .weight-label {
    font-size: 11px;
    color: var(--text-tertiary);
  }

  .weight-chip {
    font-size: 11px;
    color: var(--text-secondary);
    background: var(--bg-content);
    border-radius: 999px;
    padding: 2px 10px;
  }
}

.subject-err {
  .err-text {
    margin: 0 0 4px;
    font-size: 12px;
    color: var(--orange);
  }

  .err-hint {
    margin: 0;
    font-size: 11px;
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

  .sec-text {
    margin: 0;
    font-size: 12px;
    color: var(--text-secondary);
    line-height: 1.7;
    white-space: pre-wrap;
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

    .week-badge {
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
