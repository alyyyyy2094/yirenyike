<script setup lang="ts">
import { computed } from 'vue'
import { ArrowRight, BookOpen, RefreshCw, Sparkles } from 'lucide-vue-next'
import type { CourseStatus } from '@/api/studyPlan'
import { formatCapturedAt } from './model'

const props = defineProps<{
  status: CourseStatus | null
  loading?: boolean
  error?: string
}>()
const emit = defineEmits<{ retry: []; route: []; archive: [] }>()

const learner = computed(() => props.status?.learner ?? null)
const headline = computed(() => props.status?.headline
  || props.status?.conclusions?.[0]
  || props.status?.message
  || '')
const attentionCount = computed(() => props.status?.attention?.length ?? 0)
const verified = computed(() => learner.value?.verified ?? 0)
const total = computed(() => learner.value?.total ?? 0)
const reviewDue = computed(() => learner.value?.review_due ?? 0)
const hasRecords = computed(() => Boolean(learner.value?.has_records))
</script>

<template>
  <section class="study-hero aly-panel" aria-label="课程学情结论">
    <div class="hero-glow" aria-hidden="true" />
    <div v-if="loading && !status" class="hero-state">
      <span class="hero-spinner" />
      <p>正在读取课程学情…</p>
    </div>
    <div v-else-if="error && !status" class="hero-state error" role="alert">
      <p>{{ error }}</p>
      <button class="aly-btn-ghost" type="button" @click="emit('retry')">
        <RefreshCw :size="14" /> 重新读取
      </button>
    </div>
    <template v-else-if="status">
      <div class="hero-copy">
        <p class="hero-eyebrow mono">
          <Sparkles :size="13" />
          课程学情 · {{ status.course_name }}
        </p>
        <h2 class="hero-title">{{ headline }}</h2>
        <p class="hero-meta">
          采集于 {{ formatCapturedAt(status.captured_at) }}
          <span v-if="status.window_days">· 近 {{ status.window_days }} 天窗口</span>
          <span v-if="!hasRecords" class="hero-meta-strong">· 记录不足时不计算掌握度</span>
        </p>
      </div>

      <div class="hero-metrics stagger" aria-label="整课关键数字">
        <div class="hero-metric">
          <span :key="'verified-' + verified" class="metric-number mono">{{ verified }}<small>/{{ total }}</small></span>
          <span class="metric-label">独立通过小节</span>
        </div>
        <div class="hero-metric">
          <span :key="'attentionCount-' + attentionCount" class="metric-number mono">{{ attentionCount }}</span>
          <span class="metric-label">条优先项</span>
        </div>
        <div class="hero-metric">
          <span :key="'reviewDue-' + reviewDue" class="metric-number mono">{{ reviewDue }}</span>
          <span class="metric-label">项今日到期复习</span>
        </div>
      </div>

      <div class="hero-actions">
        <button class="aly-btn" type="button" @click="emit('route')">
          去学习路线 <ArrowRight :size="15" />
        </button>
        <button class="aly-btn-ghost" type="button" @click="emit('archive')">
          <BookOpen :size="14" /> 学习档案
        </button>
        <button class="hero-refresh" type="button" :disabled="loading" @click="emit('retry')">
          <RefreshCw :size="13" :class="{ spin: loading }" />
          {{ loading ? '刷新中…' : '刷新学情' }}
        </button>
      </div>
    </template>
  </section>
</template>

<style scoped lang="scss">
.study-hero {
  position: relative;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  gap: 22px;
  padding: 28px 30px;
  background: var(--bg-secondary);
}

.hero-glow {
  position: absolute;
  top: -90px;
  right: -60px;
  width: 260px;
  height: 260px;
  border-radius: 50%;
  background: radial-gradient(circle, var(--accent-glow), transparent 68%);
  pointer-events: none;
  filter: blur(10px);
}

.hero-copy {
  position: relative;
  z-index: 1;
  display: flex;
  flex-direction: column;
  gap: 9px;
  max-width: 780px;
}

.hero-eyebrow {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin: 0;
  font-size: 11px;
  letter-spacing: .06em;
  color: var(--color-primary);
}

.hero-title {
  margin: 0;
  max-width: 860px;
  font-size: 21px;
  line-height: 1.6;
  font-weight: 700;
  letter-spacing: -0.01em;
  color: var(--text-primary);
}

.hero-sub {
  margin: 0;
  font-size: 11px;
  line-height: 1.6;
  color: var(--text-tertiary);
}

.hero-meta {
  margin: 0;
  font-size: 11px;
  line-height: 1.6;
  color: var(--text-tertiary);
}

.hero-meta-strong {
  color: var(--orange);
}

.hero-metrics {
  position: relative;
  z-index: 1;
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
  max-width: 660px;
}

.hero-metric {
  display: flex;
  flex-direction: column;
  gap: 7px;
  padding: 8px 0;

  + .hero-metric {
    padding-left: clamp(10px, 1.6vw, 24px);
    border-left: 1px solid var(--bg-divider);
  }
}

.metric-number {
  font-size: 28px;
  line-height: 1.05;
  font-weight: 800;
  color: var(--text-primary);
}

.metric-number small {
  margin-left: 1px;
  font-size: 14px;
  font-weight: 700;
  color: var(--text-tertiary);
}

.metric-label {
  font-size: 11px;
  color: var(--text-tertiary);
}

.hero-actions {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.hero-refresh {
  margin-left: auto;
  display: inline-flex;
  align-items: center;
  gap: 5px;
  border: 0;
  background: transparent;
  color: var(--text-tertiary);
  font-size: 11px;
}

.hero-refresh:hover {
  color: var(--color-primary);
}

.hero-refresh:disabled {
  opacity: .6;
}

.hero-state {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 10px;
  padding: 6px 0;
  color: var(--text-secondary);
  font-size: 13px;
}

.hero-state p {
  margin: 0;
}

.hero-state.error {
  color: var(--red);
}

.hero-spinner {
  width: 22px;
  height: 22px;
  border-radius: 50%;
  border: 2px solid var(--bg-divider);
  border-top-color: var(--color-primary);
  animation: hero-spin .9s linear infinite;
}

.hero-refresh .spin {
  animation: hero-spin .9s linear infinite;
}

@keyframes hero-spin {
  to { transform: rotate(360deg); }
}

@media (max-width: 720px) {
  .study-hero {
    padding: 22px 18px;
    gap: 18px;
  }

  .hero-title {
    font-size: 18px;
  }

  .hero-metrics {
    grid-template-columns: 1fr;
  }

  .hero-metric {
    flex-direction: row;
    align-items: baseline;
    justify-content: space-between;

    + .hero-metric {
      border-left: 0;
      border-top: 1px solid var(--bg-divider);
      padding-left: 0;
    }
  }

  .metric-number {
    font-size: 24px;
  }

  .hero-refresh {
    margin-left: 0;
  }
}
.metric-number { animation: rise 280ms var(--out); font-variant-numeric: tabular-nums; }
</style>
