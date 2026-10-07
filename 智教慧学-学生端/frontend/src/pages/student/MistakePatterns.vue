<script setup lang="ts">
/**
 * 错题共性 —— 文本型状态输入（输入与消费思路·输入 4）。
 * 单题是噪声，共性才是信号。本页只做客观汇总：统计"当前错几道"，
 * 不统计作答次数、不做时间趋势，也不诊断具体误区（口径见接口 basis）。
 */
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import ApiPanel from '@/components/aly/ApiPanel.vue'
import { MISTAKE_ENDPOINTS } from '@/api/planned'
import { fetchMistakePatterns, type MistakePattern } from '@/api/mistakes'

const loading = ref(false)
const errorText = ref('')
const totalWrong = ref(0)
const totalPatterns = ref(0)
const basis = ref('')
const items = ref<MistakePattern[]>([])

const TYPE_LABELS: Record<string, string> = {
  single_choice: '单选',
  multi_choice: '多选',
  true_false: '判断',
  fill_blank: '填空',
  Q_A: '简答',
  unknown: '未知',
}
const typeLabel = (t: string) => TYPE_LABELS[t] ?? t

const typeChips = (p: MistakePattern) =>
  Object.entries(p.question_type_counts)
    .map(([t, n]) => `${typeLabel(t)} ${n}`)
    .join(' · ')

/** 记录创建时间只展示日期——接口明确该字段不可用于推断趋势 */
const formatRecordedAt = (iso: string | null) => (iso ? iso.slice(0, 10) : '')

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
  } catch (err: any) {
    console.error('获取错题统计失败:', err)
    // 401 由请求层统一清除 token 并跳登录页，这里兜接口/网络错误
    errorText.value = extractError(err, '获取错题统计失败，请稍后重试')
    ElMessage.error(errorText.value)
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="aly-page dotgrid">
    <div class="aly-container">
      <header class="page-head">
        <div>
          <h1 class="page-title">错题共性</h1>
          <p class="page-sub">
            单题是噪声，共性才是信号。本页只统计"当前错几道"（按每道题最后保存的判分），
            不统计作答次数、不做近期趋势，也不诊断具体误区。
          </p>
        </div>
      </header>

      <!-- 加载态 -->
      <section v-if="loading" class="section">
        <div class="aly-empty"><span>正在获取错题统计…</span></div>
      </section>

      <!-- 错误态：401 已由请求层跳登录，这里兜接口/网络错误并可重试 -->
      <section v-else-if="errorText" class="section">
        <div class="error-box">
          <span>{{ errorText }}</span>
          <button class="aly-btn-ghost" @click="load">重试</button>
        </div>
      </section>

      <template v-else>
        <!-- 统计卡：口径 = 当前不同错题数 -->
        <section class="stat-row">
          <div class="stat-card">
            <div class="stat-num mono">{{ totalWrong }}</div>
            <div class="stat-label">当前错题（道）</div>
          </div>
          <div class="stat-card">
            <div class="stat-num mono">{{ totalPatterns }}</div>
            <div class="stat-label">涉及知识点（个）</div>
          </div>
          <div class="stat-card stat-basis">
            <div class="stat-basis-text">统计口径：{{ basis || '每道题最后保存的答题结果；非作答次数或误区诊断' }}</div>
          </div>
        </section>

        <!-- 空状态 -->
        <section v-if="items.length === 0" class="section">
          <div class="aly-empty">
            <span>当前没有错题，继续保持！历史作答可在「题目练习」的做题记录中按学科查看。</span>
          </div>
        </section>

        <!-- 薄弱知识点条目（按当前错题数降序，后端已排序） -->
        <section v-else class="section">
          <div class="aly-section-title">薄弱知识点</div>
          <ul class="pattern-list">
            <li
              v-for="p in items"
              :key="`${p.course_id}-${p.kg_id}-${p.node_name ?? 'none'}`"
              class="pattern-row"
              :title="p.summary"
            >
              <span class="p-node">{{ p.node_name ?? '未关联知识点' }}</span>
              <span class="aly-badge aly-badge-accent">{{ typeChips(p) }}</span>
              <span class="p-count mono">当前错 {{ p.wrong_question_count }} 道</span>
              <span v-if="formatRecordedAt(p.last_recorded_at)" class="p-recorded">
                记录于 {{ formatRecordedAt(p.last_recorded_at) }}
              </span>
              <button class="aly-btn-ghost act" disabled title="按模式再练一组：接口尚未实现">
                再练一组<span class="aly-badge aly-badge-orange planned-tag">待接入</span>
              </button>
            </li>
          </ul>
          <p class="hint-line">
            原始错题可在「题目练习」的做题记录中按学科查看；消费方式：结构化条目拼接进提示词，由 LLM 调整讲解侧重（定"讲法"）——不进图、不改变知识内容。
          </p>
        </section>
      </template>

      <ApiPanel :endpoints="MISTAKE_ENDPOINTS" title="错题共性接口" />
    </div>
  </div>
</template>

<style scoped lang="scss">
.page-head {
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
    max-width: 620px;
  }
}

.section {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.error-box {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  background: var(--bg-secondary);
  border: 1px solid var(--orange);
  border-radius: var(--radius-md);
  padding: 13px 16px;
  font-size: 12px;
  color: var(--orange);
}

.stat-row {
  display: flex;
  gap: 12px;
  align-items: stretch;
}

.stat-card {
  flex: 0 0 auto;
  min-width: 150px;
  background: var(--bg-secondary);
  border-radius: var(--radius-md);
  padding: 14px 18px;
  display: flex;
  flex-direction: column;
  gap: 4px;

  .stat-num {
    font-size: 24px;
    font-weight: 700;
    color: var(--orange);
  }

  .stat-label {
    font-size: 11px;
    color: var(--text-tertiary);
  }

  &.stat-basis {
    flex: 1;
    min-width: 0;
    justify-content: center;
  }

  .stat-basis-text {
    font-size: 11px;
    color: var(--text-tertiary);
    line-height: 1.6;
  }
}

.pattern-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.pattern-row {
  display: flex;
  align-items: center;
  gap: 12px;
  background: var(--bg-secondary);
  border: 1px solid transparent;
  border-radius: var(--radius-md);
  padding: 13px 16px;
  transition: all 0.2s ease;

  &:hover {
    background: var(--bg-content);
    border-color: var(--accent-border);
  }

  .p-node {
    font-size: 13px;
    font-weight: 700;
    color: var(--text-primary);
    width: 140px;
  }

  .p-count {
    font-size: 12px;
    color: var(--orange);
    font-weight: 700;
  }

  .p-recorded {
    flex: 1;
    font-size: 11px;
    color: var(--text-tertiary);
  }

  .act {
    padding: 4px 12px;
    font-size: 11px;
    cursor: not-allowed;
    opacity: 0.75;

    .planned-tag {
      margin-left: 6px;
    }
  }
}

.hint-line {
  font-size: 11px;
  color: var(--text-tertiary);
}
</style>
