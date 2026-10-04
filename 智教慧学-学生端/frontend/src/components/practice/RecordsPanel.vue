<script setup lang="ts">
/**
 * 做题记录面板 —— 分组错题列表（搜索、双击重做）+ 按学科过滤。
 * 原「做题记录」页的主体；学科卡点击过滤列表（不再跳独立子页）。
 * 数据接口：/practice/questions（fetchCourses）、/practice/wrong-records-grouped。
 */
import { ref, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { fetchCourses, fetchWrongRecordsGrouped, type Course, type ExerciseRecordListItem } from '@/api/practice'
import AlyIllustration from '@/components/aly/AlyIllustration.vue'

interface WrongGroup {
  course_name: string
  records: ExerciseRecordListItem[]
}

const router = useRouter()

const subjects = ref<Course[]>([])
const groupedWrongRecords = ref<Record<number, WrongGroup>>({})
const loading = ref(true)

const hasNoRecords = computed(() => {
  return Object.keys(filteredGroups.value).length === 0
})

// 搜索错题 + 学科过滤
const searchQuery = ref('')
const selectedCourseId = ref<number | null>(null)

const filteredGroups = ref<Record<number, WrongGroup>>({})
const buildFilteredGroups = (): Record<number, WrongGroup> => {
  let source = groupedWrongRecords.value
  if (selectedCourseId.value !== null) {
    const group = groupedWrongRecords.value[selectedCourseId.value]
    source = group ? { [selectedCourseId.value]: group } : {}
  }

  const keyword = searchQuery.value.trim().toLowerCase()
  if (!keyword) return source

  const result: Record<number, WrongGroup> = {}
  for (const [cid, group] of Object.entries(source)) {
    const matched = group.records.filter((record) => {
      const stem = (record.question_description || '').toLowerCase()
      const kg = (record.kg_node_name || '').toLowerCase()
      const course = (record.course_name || group.course_name || '').toLowerCase()
      return stem.includes(keyword) || kg.includes(keyword) || course.includes(keyword)
    })
    if (matched.length > 0) {
      result[Number(cid)] = { course_name: group.course_name, records: matched }
    }
  }
  return result
}

const handleSearch = () => {
  // 触发 filteredGroups 重新计算
  filteredGroups.value = buildFilteredGroups()
}

function toggleSubject(courseId: number) {
  selectedCourseId.value = selectedCourseId.value === courseId ? null : courseId
  handleSearch()
}

onMounted(async () => {
  try {
    // 并行获取学科列表和分组错题
    const [courses, grouped] = await Promise.all([
      fetchCourses(),
      fetchWrongRecordsGrouped(),
    ])
    subjects.value = courses || []
    groupedWrongRecords.value = grouped || {}
    filteredGroups.value = grouped || {}
  } catch (error) {
    console.error('获取数据失败:', error)
    ElMessage.error('获取数据失败')
  } finally {
    loading.value = false
  }
})

// 双击跳转到错题练习面板（携带学科 ID 和题目 ID）
const goToPracticePanel = (questionId: number, courseId: number) => {
  router.push({
    path: '/student/practice/panel',
    query: {
      questionId: String(questionId),
      module: String(courseId),
    }
  })
}

// 格式化日期
const formatDate = (dateStr: string) => {
  if (!dateStr) return ''
  const d = new Date(dateStr)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}
</script>

<template>
  <div class="panel-body">
    <div class="records-layout">
      <!-- 左侧：学科过滤 -->
      <div class="left-col">
        <div class="aly-section-title">按学科查看</div>
        <div class="subject-grid">
          <template v-if="loading">
            <div v-for="i in 3" :key="i" class="aly-skeleton skel-subject" />
          </template>
          <button
            v-else
            v-for="subject in subjects"
            :key="subject.course_id"
            class="aly-card subject-card"
            :class="{ active: selectedCourseId === subject.course_id }"
            @click="toggleSubject(subject.course_id)"
          >
            <span class="subject-name">{{ subject.course_name }}</span>
            <span class="subject-hint">{{ selectedCourseId === subject.course_id ? '点击取消过滤' : '过滤错题' }}</span>
          </button>
        </div>
      </div>

      <!-- 右侧：分组错题 -->
      <div class="right-col aly-panel">
        <div class="right-head">
          <div class="aly-section-title">错题记录</div>
          <div class="search-box">
            <svg viewBox="0 0 24 24" class="search-ico"><path d="M21 21l-4.35-4.35M17 11a6 6 0 1 1-12 0 6 6 0 0 1 12 0z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" /></svg>
            <input
              v-model="searchQuery"
              type="text"
              class="search-input"
              placeholder="搜索错题..."
              @keyup.enter="handleSearch"
            />
            <button class="search-btn" @click="handleSearch">搜索</button>
          </div>
        </div>

        <div class="records-list">
          <div v-for="(group, cid) in filteredGroups" :key="cid" class="group-section">
            <div class="group-header">{{ group.course_name }}</div>
            <div
              v-for="record in group.records"
              :key="record.do_id"
              class="record-item"
              title="双击重做此题"
              @dblclick="goToPracticePanel(record.question_id, Number(cid))"
            >
              <div class="record-stem" :title="record.question_description">
                {{ record.question_description }}
              </div>
              <div class="record-meta">
                <span v-if="record.kg_node_name" class="aly-badge aly-badge-accent">{{ record.kg_node_name }}</span>
                <span class="date mono">{{ formatDate(record.created_at) }}</span>
              </div>
            </div>
          </div>
          <!-- 加载骨架 -->
          <div v-if="loading" class="skel-list">
            <div v-for="i in 5" :key="i" class="aly-skeleton skel-row" :style="{ width: 94 - (i % 3) * 9 + '%' }" />
          </div>

          <!-- 空态 -->
          <div v-else-if="hasNoRecords" class="aly-empty">
            <AlyIllustration name="notes" />
            <span>暂无错题记录——继续保持！</span>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped lang="scss">
.records-layout {
  display: grid;
  grid-template-columns: 300px 1fr;
  gap: 16px;
  align-items: start;
}

.left-col {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.subject-grid {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.skel-subject {
  height: 58px;
}

.skel-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.skel-row {
  height: 40px;
}

.subject-card {
  padding: 16px 18px;

  &.active {
    border-color: var(--accent-border);
    background: var(--accent-soft);

    .subject-hint {
      color: var(--color-primary);
    }
  }

  .subject-name {
    font-size: 14px;
    font-weight: 700;
    color: var(--text-primary);
  }

  .subject-hint {
    font-size: 11px;
    color: var(--text-tertiary);
  }
}

.right-col {
  display: flex;
  flex-direction: column;
  gap: 14px;
  min-height: 480px;
}

.right-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  flex-wrap: wrap;
}

.search-box {
  display: flex;
  align-items: center;
  gap: 8px;
  background: var(--bg-primary);
  border: 1px solid var(--bg-divider);
  border-radius: 999px;
  padding: 6px 8px 6px 14px;
  width: 300px;
  transition: border-color 0.2s ease;

  &:focus-within {
    border-color: var(--accent-border);
  }

  .search-ico {
    width: 14px;
    height: 14px;
    color: var(--text-tertiary);
    flex-shrink: 0;
  }

  .search-input {
    flex: 1;
    min-width: 0;
    background: transparent;
    border: none;
    outline: none;
    font-size: 12px;
    color: var(--text-primary);
    font-family: var(--font-sans);

    &::placeholder {
      color: var(--text-tertiary);
    }
  }

  .search-btn {
    flex-shrink: 0;
    font-size: 11px;
    font-weight: 700;
    color: var(--color-primary);
    padding: 4px 10px;
    border-radius: 999px;

    &:hover {
      background: var(--accent-soft);
    }
  }
}

.records-list {
  display: flex;
  flex-direction: column;
  gap: 16px;
  max-height: 62vh;
  overflow-y: auto;
  padding-right: 6px;
}

.group-section {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.group-header {
  font-size: 13px;
  font-weight: 700;
  color: var(--color-primary);
  padding-bottom: 6px;
  border-bottom: 1px solid var(--bg-divider);
}

.record-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  padding: 10px 14px;
  background: var(--bg-secondary);
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  cursor: pointer;
  transition: all 0.2s ease;

  &:hover {
    background: var(--bg-content);
    border-color: var(--accent-border);
  }

  .record-stem {
    flex: 1;
    min-width: 0;
    font-size: 12px;
    color: var(--text-secondary);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .record-meta {
    display: flex;
    align-items: center;
    gap: 10px;
    flex-shrink: 0;

    .date {
      font-size: 11px;
      color: var(--text-tertiary);
    }
  }
}
</style>
