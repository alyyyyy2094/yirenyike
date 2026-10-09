<script setup lang="ts">
/**
 * 主页 —— 工作台枢纽（aly 风格）。
 * 信息架构：Hero → 统计卡 → 功能地图（带图标三列分组）。
 * 统计卡全部拉真实接口取数（复习队列/卡点本均已上线），失败安静降级为 "--"。
 */
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { fetchDashboardProgress } from '@/api/learning'
import { fetchReviewDue } from '@/api/consolidation'
import { fetchStuckPoints } from '@/api/consolidation'
import { fetchCurrentPlans } from '@/api/plans'
import request from '@/utils/request'

const router = useRouter()
const authStore = useAuthStore()

interface GraphInfo {
  id: number
  graph_name: string
  original_filename?: string
  status?: string
  total_nodes?: number | null
  total_edges?: number | null
}

const graphCount = ref<number | null>(null)
const avgProgress = ref<number | null>(null)
const dueCount = ref<number | null>(null)
const openStuckCount = ref<number | null>(null)
/** 学习计划进度 "done/total"（方向五；无计划或无计划项显示 "--"） */
const planDoneText = ref<string | null>(null)

onMounted(async () => {
  const [graphs, progress, due, stuck, plans] = await Promise.allSettled([
    request.get<GraphInfo[]>('/knowledge/graphs'),
    fetchDashboardProgress(),
    fetchReviewDue(),
    fetchStuckPoints(),
    fetchCurrentPlans(),
  ])
  if (graphs.status === 'fulfilled' && Array.isArray(graphs.value)) {
    graphCount.value = graphs.value.length
  }
  if (progress.status === 'fulfilled') {
    const values = Object.values(progress.value)
    if (values.length > 0) {
      avgProgress.value = values.reduce((a, b) => a + Number(b || 0), 0) / values.length
    } else {
      avgProgress.value = 0
    }
  }
  if (due.status === 'fulfilled') {
    const data: any = due.value
    dueCount.value = typeof data?.total === 'number' ? data.total : (Array.isArray(data) ? data.length : 0)
  }
  if (stuck.status === 'fulfilled' && Array.isArray(stuck.value)) {
    openStuckCount.value = stuck.value.filter((it: any) => it.status === 'open').length
  }
  if (plans.status === 'fulfilled' && Array.isArray(plans.value?.plans) && plans.value.plans.length > 0) {
    const totals = plans.value.plans.reduce(
      (acc: { done: number; total: number }, p: any) => ({
        done: acc.done + (p?.progress?.done ?? 0),
        total: acc.total + (p?.progress?.total ?? 0),
      }),
      { done: 0, total: 0 },
    )
    if (totals.total > 0) {
      planDoneText.value = `${totals.done}/${totals.total}`
    }
  }
})

const userName = computed(() => authStore.user?.name || '学习者')
const progressText = computed(() =>
  avgProgress.value === null ? '--' : `${Math.round(avgProgress.value * 100)}%`,
)

/** 时段问候 + 中文日期 */
const greeting = computed(() => {
  const h = new Date().getHours()
  if (h < 5) return '夜深了'
  if (h < 9) return '早上好'
  if (h < 12) return '上午好'
  if (h < 14) return '中午好'
  if (h < 18) return '下午好'
  return '晚上好'
})

const dateText = new Intl.DateTimeFormat('zh-CN', { month: 'long', day: 'numeric', weekday: 'long' }).format(new Date())

interface StatCard {
  label: string
  value: string
  icon: string
}

const stats = computed<StatCard[]>(() => [
  { label: '知识图谱', value: graphCount.value === null ? '--' : String(graphCount.value), icon: 'M5 9a2 2 0 1 0 0-4 2 2 0 0 0 0 4zm14 10a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM5 22a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM19 4a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM7 8l10 8M7 18.5 17 6' },
  { label: '学科平均进度', value: progressText.value, icon: 'M3 3v18h18M7 15l4-6 3 3 5-8' },
  { label: '今日待复习', value: dueCount.value === null ? '--' : String(dueCount.value), icon: 'M21 12a9 9 0 1 1-2.64-6.36M21 3v6h-6' },
  { label: '未解决卡点', value: openStuckCount.value === null ? '--' : String(openStuckCount.value), icon: 'M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z' },
  { label: '计划完成', value: planDoneText.value === null ? '--' : planDoneText.value, icon: 'M8 2v4M16 2v4M3 8h18M5 4h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z' },
])

interface FeatureCard {
  path: string
  title: string
  icon: string
}

const featureGroups: { group: string; items: FeatureCard[] }[] = [
  {
    group: '学习主线',
    items: [
      { path: '/student/dashboard', title: '学习仪表盘', icon: 'M3 3v18h18M7 15l4-6 3 3 5-8' },
      { path: '/student/practice', title: '题目练习', icon: 'M17 3a2.83 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z' },
      { path: '/student/review', title: '今日复习', icon: 'M21 12a9 9 0 1 1-2.64-6.36M21 3v6h-6' },
      { path: '/student/plan', title: '学习计划', icon: 'M8 2v4M16 2v4M3 8h18M5 4h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z' },
    ],
  },
  {
    group: '知识资产',
    items: [
      { path: '/student/knowledge', title: '知识图谱', icon: 'M5 9a2 2 0 1 0 0-4 2 2 0 0 0 0 4zm14 10a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM5 22a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM19 4a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM7 8l10 8M7 18.5 17 6' },
      { path: '/student/library', title: '知识库', icon: 'M12 3c4.97 0 9 1.34 9 3s-4.03 3-9 3-9-1.34-9-3 4.03-3 9-3zM3 6v12c0 1.66 4.03 3 9 3s9-1.34 9-3V6M3 12c0 1.66 4.03 3 9 3s9-1.34 9-3' },
      { path: '/student/stuck', title: '卡点本', icon: 'M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z' },
    ],
  },
  {
    group: '助学与工具',
    items: [
      { path: '/student/chat', title: 'AI 助学', icon: 'M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8z' },
      { path: '/student/mistakes', title: '错题共性', icon: 'M3 3v18h18M8 17v-5m4 5V8m4 9v-3' },
      { path: '/student/preferences', title: '偏好设置', icon: 'M4 21v-7m0-4V3m8 18v-9m0-4V3m8 18v-5m0-4V3M1 14h6M9 8h6m2 8h6' },
    ],
  },
]
</script>

<template>
  <div class="aly-page dotgrid">
    <div class="aly-container">
      <!-- Hero -->
      <section class="hero">
        <div class="hero-glow" aria-hidden="true" />
        <h1 class="hero-title">{{ greeting }}，{{ userName }}</h1>
        <p class="hero-date mono">{{ dateText }}</p>
      </section>

      <!-- 统计卡 -->
      <section class="stat-grid">
        <div v-for="(s, i) in stats" :key="s.label" class="stat-card stagger" :style="{ animationDelay: i * 0.05 + 's' }">
          <div class="stat-top">
            <span class="stat-ico">
              <svg viewBox="0 0 24 24"><path :d="s.icon" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" /></svg>
            </span>
            <span class="stat-label">{{ s.label }}</span>
          </div>
          <span class="stat-value mono">{{ s.value }}</span>
        </div>
      </section>

      <!-- 功能地图：三列分组，卡片带图标 -->
      <section class="section">
        <div class="aly-section-title">功能地图</div>
        <div class="map-grid">
          <div v-for="(g, gi) in featureGroups" :key="g.group" class="feat-group stagger" :style="{ animationDelay: 0.15 + gi * 0.06 + 's' }">
            <div class="feat-group-title">{{ g.group }}</div>
            <div class="feat-list">
              <button v-for="f in g.items" :key="f.path" class="feat-card" @click="router.push(f.path)">
                <span class="feat-icon">
                  <svg viewBox="0 0 24 24"><path :d="f.icon" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" /></svg>
                </span>
                <span class="feat-title">{{ f.title }}</span>
              </button>
            </div>
          </div>
        </div>
      </section>

      <!-- 接口清单 -->
      <section class="section">
      </section>
    </div>
  </div>
</template>

<style scoped lang="scss">
.hero {
  position: relative;
  padding: 8px 0 0;

  /* 粉调柔光（纯装饰） */
  .hero-glow {
    position: absolute;
    top: -90px;
    left: -60px;
    width: 460px;
    height: 280px;
    background: radial-gradient(closest-side, var(--accent-glow), transparent 72%);
    filter: blur(46px);
    pointer-events: none;
  }

  .hero-title {
    position: relative;
    font-size: 26px;
    font-weight: 700;
    color: var(--text-primary);
  }

  .hero-date {
    position: relative;
    margin-top: 6px;
    font-size: 12px;
    color: var(--text-tertiary);
  }
}

/* 统计卡 */
.stat-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
  gap: 14px;
}

.stat-card {
  background: var(--bg-secondary);
  border-radius: var(--radius-md);
  padding: 16px 18px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  border: 1px solid transparent;
  transition: all 0.2s ease;

  &:hover {
    background: var(--bg-content);
    transform: translateY(-2px);
    border-color: var(--accent-border);
  }

  .stat-top {
    display: flex;
    align-items: center;
    gap: 10px;
  }

  .stat-ico {
    width: 32px;
    height: 32px;
    border-radius: var(--radius-sm);
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
    color: var(--color-primary);
    background: var(--accent-soft);

    svg {
      width: 16px;
      height: 16px;
    }
  }

  .stat-label {
    font-size: 12px;
    font-weight: 600;
    color: var(--text-tertiary);
    display: flex;
    align-items: center;
    gap: 8px;
  }

  .stat-value {
    font-size: 28px;
    font-weight: 700;
    color: var(--text-primary);
    line-height: 1.1;
    padding-left: 2px;
  }
}

/* 入场错峰动画（配合 aly.scss 的 .stagger 弱动效豁免） */
.stagger {
  animation: aly-slide-up 0.45s ease backwards;
}

.section {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

/* 功能地图：三列分组 */
.map-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 16px;
  align-items: start;
}

.feat-group {
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-lg);
  padding: 14px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.feat-group-title {
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.08em;
  color: var(--text-tertiary);
}

.feat-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.feat-card {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 9px 10px;
  border-radius: var(--radius-md);
  transition: all 0.15s ease;
  text-align: left;

  &:hover {
    background: var(--bg-content);

    .feat-icon {
      color: var(--color-primary);
      background: var(--accent-soft);
    }
  }

  .feat-icon {
    width: 34px;
    height: 34px;
    border-radius: var(--radius-sm);
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
    color: var(--color-primary);
    background: var(--accent-soft);
    transition: all 0.15s ease;

    svg {
      width: 17px;
      height: 17px;
    }
  }

  .feat-title {
    flex: 1;
    min-width: 0;
    font-size: 13px;
    font-weight: 700;
    color: var(--text-primary);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
}

/* 窄屏回退单列 */
@media (max-width: 980px) {
  .map-grid {
    grid-template-columns: 1fr;
  }
}
</style>
