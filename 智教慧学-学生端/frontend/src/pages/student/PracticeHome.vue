<script setup lang="ts">
/**
 * 题目练习 —— 练习中枢（aly 风格）。
 * 「练习」标签：学科模块卡片（真实学科填充前 4 位，其余为占位）；
 * 「做题记录」标签：分组错题列表（搜索、学科过滤、双击重做，RecordsPanel）。
 * 数据接口：/practice/questions（fetchCourses）、/practice/wrong-records-grouped。
 * RecordsPanel 用 KeepAlive 保活，切标签不丢错题列表状态。
 */
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { fetchCourses, fetchQuestions, fetchQuestionStatus, type Course } from '@/api/practice'
import RecordsPanel from '@/components/practice/RecordsPanel.vue'
import BrowsePanel from '@/components/practice/BrowsePanel.vue'

const router = useRouter()

const activeKey = ref<'practice' | 'browse' | 'records'>('practice')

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

// 固定显示的 6 个模块（包含占位）
const practiceModules = ref([
  { id: 'placeholder-1', name: '学科1', isPlaceholder: true },
  { id: 'placeholder-2', name: '学科2', isPlaceholder: true },
  { id: 'exam', name: '作业与考试', isPlaceholder: true },
  { id: 'placeholder-3', name: '学科3', isPlaceholder: true },
  { id: 'placeholder-4', name: '学科4', isPlaceholder: true },
  { id: 'special', name: '专项练习', isPlaceholder: true }
])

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

    // 将真实学科填充到占位符中 (前 4 个位置)
    let courseIndex = 0;
    for (let i = 0; i < practiceModules.value.length; i++) {
      if (practiceModules.value[i].id.startsWith('placeholder-') && courseIndex < courses.value.length) {
        practiceModules.value[i] = {
          id: courses.value[courseIndex].course_id.toString(),
          name: courses.value[courseIndex].course_name,
          isPlaceholder: false
        }
        courseIndex++;
      }
    }

    // 做题三态统计（未做/做对/做错）
    courses.value.forEach(c => loadStatus(c))
  } catch (error) {
    console.error('Failed to fetch courses:', error)
    ElMessage.error('获取学科列表失败')
  }
})

const navigateToPanel = (module: any) => {
  if (module.isPlaceholder) {
    ElMessage.warning('功能开发中，敬请期待')
    return
  }

  // 直接跳转到题库页面
  router.push({
    path: '/student/practice/panel',
    query: { module: module.id }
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
          v-for="module in practiceModules"
          :key="module.id"
          class="module-card"
          :class="{ placeholder: module.isPlaceholder }"
          @click="navigateToPanel(module)"
        >
          <span v-if="!module.isPlaceholder" class="module-ico">
            <svg viewBox="0 0 24 24"><path :d="moduleIcons[module.name] || moduleIcons['数据结构']" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" /></svg>
          </span>
          <span class="module-name">{{ module.name }}</span>
          <span v-if="module.isPlaceholder" class="aly-badge aly-badge-orange">待接入</span>
          <template v-else>
            <span class="module-stats mono">
              <i>未做 {{ statusMap[Number(module.id)]?.untouched ?? '–' }}</i>
              <i class="s-right">做对 {{ statusMap[Number(module.id)]?.right ?? '–' }}</i>
              <i class="s-wrong">错题 {{ statusMap[Number(module.id)]?.wrong ?? '–' }}</i>
            </span>
            <span class="module-actions" @click.stop>
              <button class="aly-btn" @click="startFlow({ course_id: Number(module.id), course_name: module.name } as Course)">开始刷题 →</button>
              <button class="aly-btn-ghost" @click="activeKey = 'browse'">分类题库</button>
            </span>
          </template>
        </button>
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

.module-card {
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

    .module-hint {
      color: var(--color-primary);
    }
  }

  &.placeholder {
    border-style: dashed;
    border-color: var(--bg-divider);
    cursor: default;

    &:hover {
      background: var(--bg-secondary);
      transform: none;
      border-color: var(--bg-divider);
    }

    .module-name {
      color: var(--text-tertiary);
    }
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

  .module-hint {
    font-size: 11px;
    color: var(--text-tertiary);
    transition: color 0.2s ease;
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
      color: var(--green);
    }

    .s-wrong {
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
