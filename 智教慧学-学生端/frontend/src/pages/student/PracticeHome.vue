<script setup lang="ts">
/**
 * 题目练习 —— 练习中枢（aly 风格）。
 * 「练习」标签：学科模块卡片（三态统计 + 开始刷题入口）；
 * 「做题记录」标签：分组错题列表（搜索、学科过滤、双击重做，RecordsPanel）。
 * 数据接口：/practice/questions（fetchCourses）、/practice/wrong-records-grouped。
 * RecordsPanel 用 KeepAlive 保活，切标签不丢错题列表状态。
 */
import { ref, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { fetchCourses, fetchQuestions, fetchQuestionStatus, type Course } from '@/api/practice'
import RecordsPanel from '@/components/practice/RecordsPanel.vue'
import BrowsePanel from '@/components/practice/BrowsePanel.vue'

const route = useRoute()
const router = useRouter()

type TabKey = 'practice' | 'browse' | 'records'
const VALID_TABS: TabKey[] = ['practice', 'browse', 'records']

// 支持 ?tab= 深链直达（如从其他页面跳"做题记录"）
const tabFromQuery = route.query.tab as string
const activeKey = ref<TabKey>(
  VALID_TABS.includes(tabFromQuery as TabKey) ? (tabFromQuery as TabKey) : 'practice'
)

// ---------- 练习标签：学科模块网格 ----------
const courses = ref<Course[]>([])
// 课程 → 做题三态计数（未做/做对/做错），总览统计卡数据源
const statusMap = ref<Record<number, { untouched: number; right: number; wrong: number }>>({})

async function loadStatus(course: Course) {
  try {
    const status = await fetchQuestionStatus(course.course_id)
    let right = 0
    let wrong = 0
    Object.values(status).forEach(s => (s === 'right' ? right++ : wrong++))
    const total = await fetchCourseQuestionTotal(course.course_id)
    statusMap.value[course.course_id] = {
      untouched: Math.max(total - right - wrong, 0),
      right,
      wrong,
    }
  } catch {
    // 统计失败不阻断模块卡
  }
}

async function fetchCourseQuestionTotal(courseId: number): Promise<number> {
  const qs = await fetchQuestions(courseId)
  return qs.length
}

function startFlow(course: Course) {
  router.push({
    path: '/student/practice/panel',
    query: { mode: 'flow', module: String(course.course_id) },
  })
}

const moduleIcons: Record<string, string> = {
  数据结构: 'M5 9a2 2 0 1 0 0-4 2 2 0 0 0 0 4zm14 10a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM5 22a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM19 4a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM7 8l10 8M7 18.5 17 6',
  计算机组成原理: 'M4 4h16v12H4zM8 20h8m-4-4v4M8 8h.01M12 8h.01M16 8h.01M8 12h.01M12 12h.01M16 12h.01',
  操作系统: 'M12 2v4m0 12v4M2 12h4m12 0h4M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8z',
  计算机网络: 'M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zM2 12h20M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z',
}

onMounted(async () => {
  try {
    const data = await fetchCourses()
    courses.value = data || []

    // 外部带知识点跳入（期末急救「去练一组」等）：直接转发进刷题流按该知识点抽题
    const nodeName = typeof route.query.kg_node_name === 'string' ? route.query.kg_node_name.trim() : ''
    if (nodeName && courses.value.length) {
      router.replace({
        path: '/student/practice/panel',
        query: { mode: 'flow', module: String(courses.value[0].course_id), names: nodeName },
      })
      return
    }

    // 做题三态统计（未做/做对/做错）
    courses.value.forEach(c => loadStatus(c))
  } catch (error) {
    console.error('Failed to fetch courses:', error)
    ElMessage.error('获取学科列表失败')
  }
})

const navigateToPanel = (course: Course) => {
  router.push({
    path: '/student/practice/panel',
    query: { module: String(course.course_id) }
  })
}
</script>

<template>
  <div class="aly-page dotgrid">
    <div class="aly-container">
      <!-- 页头 -->
      <header class="page-head">
        <h1 class="page-title">题目练习</h1>
      </header>

      <!-- 标签行 -->
      <div class="tab-row">
        <button class="tab-pill" :class="{ active: activeKey === 'practice' }" @click="activeKey = 'practice'">练习</button>
        <button class="tab-pill" :class="{ active: activeKey === 'browse' }" @click="activeKey = 'browse'">分类题库</button>
        <button class="tab-pill" :class="{ active: activeKey === 'records' }" @click="activeKey = 'records'">做题记录</button>
      </div>

      <!-- 练习：模块网格（含三态统计与刷题入口） -->
      <section v-if="activeKey === 'practice'" class="module-grid">
        <button
          v-for="course in courses"
          :key="course.course_id"
          class="module-card"
          @click="navigateToPanel(course)"
        >
          <span class="module-ico">
            <svg viewBox="0 0 24 24"><path :d="moduleIcons[course.course_name] || moduleIcons['数据结构']" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" /></svg>
          </span>
          <span class="module-name">{{ course.course_name }}</span>
          <span class="module-stats mono">
            <i>未做 {{ statusMap[course.course_id]?.untouched ?? '–' }}</i>
            <i class="s-right">做对 {{ statusMap[course.course_id]?.right ?? '–' }}</i>
            <i class="s-wrong">错题 {{ statusMap[course.course_id]?.wrong ?? '–' }}</i>
          </span>
          <span class="module-actions" @click.stop>
            <button class="aly-btn" @click="startFlow(course)">开始刷题 →</button>
            <button class="aly-btn-ghost" @click="activeKey = 'browse'">分类题库</button>
          </span>
        </button>
        <div v-if="!courses.length" class="aly-empty module-empty">
          <span>还没有学科课程——先在知识库建立基准图谱并绑定课程</span>
        </div>
      </section>

      <!-- 分类题库：章节树 + 来源（卷子）+ 题型/难度浏览选题 -->
      <KeepAlive>
        <BrowsePanel v-if="activeKey === 'browse'" />
      </KeepAlive>

      <!-- 做题记录 -->
      <KeepAlive>
        <RecordsPanel v-if="activeKey === 'records'" />
      </KeepAlive>
    </div>
  </div>
</template>

<style scoped lang="scss">
.page-head {
  margin-bottom: 20px;

  .page-title {
    font-size: 20px;
    font-weight: 700;
    color: var(--text-primary);
  }
}

.tab-row {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 18px;
}

.tab-pill {
  padding: 7px 16px;
  border-radius: 999px;
  font-size: 13px;
  font-weight: 600;
  color: var(--text-tertiary);
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  transition: all 0.2s ease;

  &:hover {
    color: var(--text-primary);
  }

  &.active {
    color: var(--color-primary);
    background: var(--accent-soft);
    border-color: var(--accent-border);
  }
}

.module-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 16px;
}

.module-empty {
  grid-column: 1 / -1;
}

.module-card {
  /* 对错柔和色：与分类题库列表同款薄荷绿/豆沙粉（饱和绿红在粉调卡面突兀；浅色主题加深） */
  --soft-right: #8fcbaa;
  --soft-wrong: #dd97a3;

  html[data-theme='light'] & {
    --soft-right: #3e8f68;
    --soft-wrong: #bb5f6f;
  }

  background: var(--bg-secondary);
  border: 1px solid transparent;
  border-radius: var(--radius-md);
  padding: 28px 20px;
  min-height: 150px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  transition: all 0.2s ease;

  &:hover {
    background: var(--bg-content);
    transform: translateY(-2px);
    border-color: var(--accent-border);
  }

  .module-ico {
    width: 38px;
    height: 38px;
    border-radius: var(--radius-sm);
    background: var(--accent-soft);
    color: var(--color-primary);
    display: flex;
    align-items: center;
    justify-content: center;

    svg {
      width: 20px;
      height: 20px;
    }
  }

  .module-name {
    font-size: 15px;
    font-weight: 700;
    color: var(--text-primary);
  }

  .module-stats {
    display: flex;
    gap: 10px;
    font-size: 11px;

    i {
      font-style: normal;
      color: var(--text-tertiary);
    }

    .s-right {
      color: var(--soft-right);
    }

    .s-wrong {
      color: var(--soft-wrong);
    }
  }

  .module-actions {
    display: flex;
    gap: 8px;

    .aly-btn,
    .aly-btn-ghost {
      font-size: 12px;
      padding: 5px 12px;
    }
  }
}
</style>
