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
import { fetchCourses, fetchQuestionStatus, type Course } from '@/api/practice'
import { fetchOperationStatus, type OperationStatus } from '@/api/operation'
import RecordsPanel from '@/components/practice/RecordsPanel.vue'
import BrowsePanel from '@/components/practice/BrowsePanel.vue'
import CoveragePanel from '@/components/practice/CoveragePanel.vue'
import ShaderAmbient from '@/components/ShaderAmbient.vue'
import { useStudyTimer } from '@/composables/useStudyTimer'

// 学习时长埋点（time-on-task）：页面可见时长近似，卸载/隐藏时安静上报
useStudyTimer('practice')

const route = useRoute()
const router = useRouter()

type TabKey = 'practice' | 'browse' | 'records' | 'coverage'
const VALID_TABS: TabKey[] = ['practice', 'browse', 'records', 'coverage']

// 支持 ?tab= 深链直达（如从其他页面跳"做题记录"）；切换回写 URL，刷新不丢
const tabFromQuery = route.query.tab as string
const activeKey = ref<TabKey>(
  VALID_TABS.includes(tabFromQuery as TabKey) ? (tabFromQuery as TabKey) : 'practice'
)

function switchTab(key: TabKey) {
  activeKey.value = key
  router.replace({ query: { ...route.query, tab: key } })
}

// ---------- 练习标签：学科模块网格 ----------
const courses = ref<Course[]>([])
const loading = ref(true)

/** 课程卡三态统计（question-status：每题最新判分对/错，无键 = 未做） */
interface CourseTriStat { total: number; right: number; wrong: number; untouched: number }
const courseStats = ref<Record<number, CourseTriStat>>({})

function startFlow(course: Course) {
  router.push({
    path: '/student/practice/panel',
    query: { mode: 'flow', module: String(course.course_id) },
  })
}

// ---------- 结构操作模块卡（过程性知识载体，题卡同款三态统计） ----------
const opStats = ref<OperationStatus | null>(null)

function startOperation() {
  router.push('/student/practice/operation')
}

const moduleIcons: Record<string, string> = {
  数据结构: 'M5 9a2 2 0 1 0 0-4 2 2 0 0 0 0 4zm14 10a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM5 22a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM19 4a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM7 8l10 8M7 18.5 17 6',
  计算机组成原理: 'M4 4h16v12H4zM8 20h8m-4-4v4M8 8h.01M12 8h.01M16 8h.01M8 12h.01M12 12h.01M16 12h.01',
  操作系统: 'M12 2v4m0 12v4M2 12h4m12 0h4M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8z',
  计算机网络: 'M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zM2 12h20M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z',
  结构操作: 'M4 5h16M8 5v4a4 4 0 0 0 8 0V5M12 13v3m-3 0h6M6 21h12',
}

onMounted(async () => {
  try {
    const data = await fetchCourses()
    courses.value = data || []

    // 并行拉每门课的三态统计（失败安静降级为无统计行，不阻断卡片）
    await Promise.all(courses.value.map(async (course) => {
      try {
        const status = await fetchQuestionStatus(course.course_id)
        const entries = Object.values(status ?? {})
        const right = entries.filter(s => s === 'right').length
        const wrong = entries.filter(s => s === 'wrong').length
        const total = Object.keys(status ?? {}).length
        courseStats.value[course.course_id] = { total, right, wrong, untouched: Math.max(0, total - right - wrong) }
      } catch {
        // 单课统计失败不影响卡片
      }
    }))

    // 结构操作模块三态统计（失败安静降级为无统计行）
    fetchOperationStatus().then(s => { opStats.value = s }).catch(() => {})

    // 外部带知识点跳入（期末急救「去练一组」等）：直接转发进刷题流按该知识点抽题
    const nodeName = typeof route.query.kg_node_name === 'string' ? route.query.kg_node_name.trim() : ''
    if (nodeName && courses.value.length) {
      router.replace({
        path: '/student/practice/panel',
        query: { mode: 'flow', module: String(courses.value[0].course_id), names: nodeName },
      })
      return
    }
  } catch (error) {
    console.error('Failed to fetch courses:', error)
    ElMessage.error('获取学科列表失败')
  } finally {
    loading.value = false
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
        <button class="tab-pill" :class="{ active: activeKey === 'practice' }" @click="switchTab('practice')">练习</button>
        <button class="tab-pill" :class="{ active: activeKey === 'browse' }" @click="switchTab('browse')">分类题库</button>
        <button class="tab-pill" :class="{ active: activeKey === 'records' }" @click="switchTab('records')">做题记录</button>
        <button class="tab-pill" :class="{ active: activeKey === 'coverage' }" @click="switchTab('coverage')">覆盖分析</button>
      </div>

      <!-- 练习：模块网格（含三态统计与刷题入口） -->
      <section v-if="activeKey === 'practice'" class="module-grid">
        <!-- 加载中 -->
        <div v-if="loading" class="module-card">
          <div class="aly-empty"><span>正在加载课程…</span></div>
        </div>
        <template v-else>
          <div
            v-for="course in courses"
            :key="course.course_id"
            class="module-card"
            @click="navigateToPanel(course)"
          >
            <span class="module-ico">
              <svg viewBox="0 0 24 24"><path :d="moduleIcons[course.course_name] || moduleIcons['数据结构']" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" /></svg>
            </span>
            <span class="module-name">{{ course.course_name }}</span>
            <!-- 三态统计：未做/做对/错题（做题情况一眼可读） -->
            <span v-if="courseStats[course.course_id]" class="module-stats mono">
              <span class="st-item">共 {{ courseStats[course.course_id].total }}</span>
              <span class="st-right">对 {{ courseStats[course.course_id].right }}</span>
              <span class="st-wrong">错 {{ courseStats[course.course_id].wrong }}</span>
              <span class="st-item">未做 {{ courseStats[course.course_id].untouched }}</span>
            </span>
            <span class="module-actions" @click.stop>
              <button class="aly-btn" @click="startFlow(course)">开始刷题 →</button>
              <button class="aly-btn-ghost" @click="switchTab('browse')">分类题库</button>
            </span>
          </div>
          <div v-if="!courses.length" class="aly-empty module-empty">
            <!-- 冷启动空态流云（shader 氛围层；不支持时安静降级为纯静态空态） -->
            <ShaderAmbient variant="flow" />
            <span>还没有学科课程——先在知识库建立基准图谱并绑定课程</span>
          </div>

          <!-- 结构操作：独立于课程的题型模块（过程性知识载体，M1 栈/队列） -->
          <div class="module-card op-card" @click="startOperation">
            <span class="module-ico">
              <svg viewBox="0 0 24 24"><path :d="moduleIcons['结构操作']" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" /></svg>
            </span>
            <span class="module-name">结构操作</span>
            <span class="module-desc">栈 / 队列动手执行，逐步判分</span>
            <span v-if="opStats" class="module-stats mono">
              <span class="st-item">共 {{ opStats.total }}</span>
              <span class="st-right">对 {{ opStats.right }}</span>
              <span class="st-wrong">错 {{ opStats.wrong }}</span>
              <span class="st-item">未做 {{ opStats.untouched }}</span>
            </span>
            <span class="module-actions" @click.stop>
              <button class="aly-btn" @click="startOperation">开始操作 →</button>
            </span>
          </div>
        </template>
      </section>

      <!-- 分类题库：章节树 + 来源（卷子）+ 题型/难度浏览选题 -->
      <KeepAlive>
        <BrowsePanel v-if="activeKey === 'browse'" />
      </KeepAlive>

      <!-- 做题记录 -->
      <KeepAlive>
        <RecordsPanel v-if="activeKey === 'records'" />
      </KeepAlive>

      <!-- 覆盖分析（M1 只读全景 + M2 缺口补题；实时查询不留状态，不 KeepAlive） -->
      <CoveragePanel v-if="activeKey === 'coverage'" />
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
  position: relative; /* shader 流云层的定位基准 */
  padding: 28px 0;

  /* 文字位于流云层（z-index:0）之上 */
  > span {
    position: relative;
    z-index: 1;
  }
}

.module-card {
  background: var(--bg-secondary);
  border: 1px solid transparent;
  border-radius: var(--radius-md);
  padding: 24px 20px;
  min-height: 150px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  transition: all 0.2s ease;
  cursor: pointer;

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

  .module-desc {
    font-size: 11px;
    color: var(--text-tertiary);
  }

  .module-stats {
    display: flex;
    gap: 10px;
    font-size: 11px;
    color: var(--text-tertiary);

    .st-right {
      color: var(--green);
    }

    .st-wrong {
      color: var(--red);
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
