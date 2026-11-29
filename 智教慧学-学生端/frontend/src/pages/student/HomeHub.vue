<script setup lang="ts">
/**
 * 主页 —— 工作台枢纽（aly 风格）。已合并原"学习仪表盘"页（2026-10-09）：
 * Hero（首字符头像 + 问候 + 评级 + 座右铭 + 编辑入口）→ 统计卡 →
 * 学习概览（课程学情 + 学习路线 + 学科进度与"为你推荐"/巩固跳转）→ 功能地图。
 * 统计卡全部拉真实接口取数（复习队列/卡点本/学习计划均已上线），失败安静降级为 "--"。
 */
import { ref, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { useAuthStore } from '@/stores/auth'
import { fetchDashboardProgress } from '@/api/learning'
import { fetchReviewDue, fetchStuckPoints } from '@/api/consolidation'
import { fetchDailyToday, type DailyToday, type DailyCourseSnapshot } from '@/api/daily'
import { fetchLearningCalendar, fetchWeeklyReport, type LearningCalendar, type WeeklyReport } from '@/api/insights'
import { fetchCourses, fetchDashboardNewQuestion, fetchDashboardRecordQuestion, type Course } from '@/api/practice'
import { fetchCurrentUser, updateProfile } from '@/api/auth'
import ShaderAmbient from '@/components/ShaderAmbient.vue'
import LearningSpineCard from '@/features/study-plan/LearningSpineCard.vue'
import request from '@/utils/request'
import { accountSnapshot, accountStorageKey, isCurrentAccount } from '@/utils/accountSession'
import { stateTypeLabel } from '@/utils/stateDetails'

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
// 是否有过任何作答记录（区分提醒横幅"全部完成"与"从未开始"两态；
// 不用 avgProgress 判断——全错作答掌握度为 0，课程进度聚合也覆盖不到树外知识点）
const hasAnswerRecord = ref<boolean | null>(null)

// ========== 每日触达：今日画像 + 每日一题（接口失败安静降级不渲染该卡） ==========
const dailyToday = ref<DailyToday | null>(null)

// ========== 学习日历 + 周报（纵向触达；接口失败安静降级不渲染） ==========
const learningCalendar = ref<LearningCalendar | null>(null)
const weeklyReport = ref<WeeklyReport | null>(null)
const insightVisible = computed(() => learningCalendar.value !== null || weeklyReport.value !== null)

// ========== 学习主线：首页只保留一张行动卡；详细学情和路线各自成页 ==========
const studyCourseId = ref<number | null>(null)

/** 热力格色阶：按当日做题数分四档（0 / 1~2 / 3~5 / ≥6），aly 粉色由浅到深 */
function heatLevel(answered: number): number {
  if (answered <= 0) return 0
  if (answered <= 2) return 1
  if (answered <= 5) return 2
  return 3
}

/** 日历按周一列对齐的周列（backend 已从周一起返回连续天） */
const calendarColumns = computed<LearningCalendar['days'][]>(() => {
  const days = learningCalendar.value?.days ?? []
  const cols: LearningCalendar['days'][] = []
  for (let i = 0; i < days.length; i += 7) cols.push(days.slice(i, i + 7))
  return cols
})

const cellTitle = (d: { date: string; answered: number; correct: number }) =>
  `${d.date.slice(5)} · ${d.answered} 题 · 答对 ${d.correct}`

const correctRate = (w: { answered: number; correct: number }) =>
  w.answered > 0 ? `${Math.round((w.correct / w.answered) * 100)}%` : '--'
const dailyVisible = computed(() => {
  if (!dailyToday.value) return false
  const hasProfile = (dailyToday.value.profile?.courses ?? []).some(
    (c) => c.mastery_avg !== null || c.weak_top.length > 0 || c.answered_yesterday > 0,
  )
  return hasProfile || dailyToday.value.question !== null
})

/** 薄弱知识点 chip / 再来一道同考点 → 带知识点直达刷题流面板（与错题共性"再练一组"同款） */
const practiceWeakNode = (courseId: number, nodeName: string) => {
  router.push({
    path: '/student/practice/panel',
    query: { mode: 'flow', module: String(courseId), names: nodeName },
  })
}

/** 画像卡做题统计行：今日为主（判分回刷后实时增长），今日未做题回退昨日 */
const dailyPracticeLine = (course: DailyCourseSnapshot) => {
  if (course.answered_today > 0) {
    return `今日 ${course.answered_today} 题 · 答对 ${course.correct_today}`
  }
  if (course.answered_yesterday > 0) {
    return `今日 0 题 · 昨日 ${course.answered_yesterday} 题`
  }
  return '今日 0 题'
}

/** 每日一题 → 直达练习面板（单题 idList，答完自然回到主页流） */
const goDailyQuestion = (questionId: number, courseId: number) => {
  router.push({
    path: '/student/practice/panel',
    query: {
      questionId: String(questionId),
      module: String(courseId),
      randomIndex: '0',
      idList: String(questionId),
    },
  })
}

// ========== 个人信息（原学习仪表盘；从 /auth/me 获取，Store 兜底） ==========
const userName = ref(authStore.user?.name || '学习者')
const userEmail = ref('')
const userGender = ref<string | null>(null)
const stuLevel = ref<string | null>(null)

// 座右铭仅存前端 localStorage，不从数据库获取
const profileAccount = accountSnapshot()
const MOTTO_KEY = accountStorageKey('chuma_user_motto')
const motto = ref((MOTTO_KEY && localStorage.getItem(MOTTO_KEY)) || '')

// 头像：姓名首字符的品牌色圆徽（替换原 emoji 头像）
const avatarInitial = computed(() => {
  const name = (userName.value || '').trim()
  return name ? name.charAt(0).toUpperCase() : '学'
})

// 评级颜色映射（aly 语义色）
const ratingColorMap: Record<string, string> = {
  A: 'var(--green)',
  B: 'var(--color-primary)',
  C: 'var(--orange)',
  D: 'var(--red)',
  E: 'var(--text-tertiary)',
}
const ratingColor = computed(() => {
  if (!stuLevel.value) return 'var(--text-tertiary)'
  const key = stuLevel.value.toUpperCase()
  return ratingColorMap[key] || 'var(--text-tertiary)'
})

/** 加载当前用户信息 */
const loadUserInfo = async () => {
  try {
    const me = await fetchCurrentUser()
    userName.value = me.name || '学习者'
    userEmail.value = me.email || ''
    userGender.value = me.gender || null
    stuLevel.value = me.stu_level || null
    // 同步到 Store
    authStore.setUser({
      id: me.id,
      name: me.name,
      email: me.email,
      gender: me.gender,
      stu_level: me.stu_level,
      role: 'student',
    })
  } catch {
    // 接口失败时降级使用 Store 中的已有信息；两者皆无也不停留"加载中"
    if (authStore.user) {
      userName.value = authStore.user.name
      userEmail.value = authStore.user.email || ''
      userGender.value = authStore.user.gender
      stuLevel.value = authStore.user.stu_level || null
    } else {
      userName.value = '学习者'
    }
  }
}

// ========== 编辑弹窗（aly 自绘） ==========
const editDialogVisible = ref(false)
const saving = ref(false)

const editForm = ref({
  stu_name: '',
  stu_email: '',
  stu_gender: '',
  stu_pwd: '',
  motto: '',
})

const openEditDialog = () => {
  editForm.value = {
    stu_name: userName.value,
    stu_email: userEmail.value,
    stu_gender: userGender.value || '',
    stu_pwd: '',
    motto: motto.value,
  }
  editDialogVisible.value = true
}

const handleSaveProfile = async () => {
  if (!isCurrentAccount(profileAccount)) return
  saving.value = true
  try {
    // 1. 保存数据库字段（姓名、邮箱、性别、密码）到后端
    const updateData: Record<string, string> = {}
    if (editForm.value.stu_name) updateData.stu_name = editForm.value.stu_name
    if (editForm.value.stu_email) updateData.stu_email = editForm.value.stu_email
    if (editForm.value.stu_gender) updateData.stu_gender = editForm.value.stu_gender
    if (editForm.value.stu_pwd) updateData.stu_pwd = editForm.value.stu_pwd

    if (Object.keys(updateData).length > 0) {
      await updateProfile(updateData)
    }

    // 2. 保存座右铭到 localStorage（仅前端）
    if (MOTTO_KEY && isCurrentAccount(profileAccount)) localStorage.setItem(MOTTO_KEY, editForm.value.motto)
    motto.value = editForm.value.motto

    // 3. 更新页面显示和 Store
    userName.value = editForm.value.stu_name || userName.value
    userEmail.value = editForm.value.stu_email || userEmail.value
    userGender.value = editForm.value.stu_gender || userGender.value

    if (authStore.user) {
      authStore.setUser({
        ...authStore.user,
        name: userName.value,
        email: userEmail.value,
        gender: userGender.value,
      })
    }

    editDialogVisible.value = false
    ElMessage.success('个人信息已保存')
  } catch (err: any) {
    console.error('保存个人信息失败:', err)
    // FastAPI 校验错误 detail 可能是数组，统一提取为可读消息
    let msg = '保存失败，请重试'
    const detail = err?.response?.data?.detail
    if (typeof detail === 'string') {
      msg = detail
    } else if (Array.isArray(detail) && detail.length > 0) {
      msg = detail.map((d: any) => d.msg || JSON.stringify(d)).join('；')
    } else if (err?.message) {
      msg = err.message
    }
    ElMessage.error(msg)
  } finally {
    saving.value = false
  }
}

// ========== 学科卡片（原学习仪表盘） ==========
const subjects = ref<Array<{
  id: number
  name: string
  progress: number
  latestMsg: string
  recordMsg: string
  newQuestionId: number | null
  recordQuestionId: number | null
  newRandomIndex: number
  recordRandomIndex: number
  newIdList: number[]
  recordIdList: number[]
}>>([])
const subjectsLoading = ref(true)
const subjectsError = ref(false)

/** 截断题目描述，保留前 maxLen 个字符 */
const truncateDesc = (desc: string, maxLen: number = 28): string => {
  if (!desc) return '暂无记录'
  return desc.length > maxLen ? desc.slice(0, maxLen) + '...' : desc
}

async function loadSubjects(externalProgress?: Record<string, number> | null) {
  subjectsLoading.value = true
  subjectsError.value = false
  try {
    const progressMap = externalProgress ?? await fetchDashboardProgress()
    const courses = await fetchCourses()
    if (!courses || courses.length === 0) {
      // 冷启动诚实空态：不造假数据，引导去建库
      subjects.value = []
      studyCourseId.value = null
      return
    }
    // 先构建基础学科列表（进度取 student_course_mastery.course_process 0~1，无记录按 0）
    const baseSubjects = courses.map((course: Course) => {
      const rawProcess = progressMap[course.course_id]
      const progress = rawProcess != null ? Math.round(rawProcess * 100) : 0
      return {
        id: course.course_id,
        name: course.course_name,
        progress,
        latestMsg: '正在加载…',
        recordMsg: '正在加载…',
        newQuestionId: null as number | null,
        recordQuestionId: null as number | null,
        newRandomIndex: -1,
        recordRandomIndex: -1,
        newIdList: [] as number[],
        recordIdList: [] as number[],
      }
    })
    subjects.value = baseSubjects
    studyCourseId.value = baseSubjects[0]?.id ?? null

    // 并行获取每个学科的随机题目
    const promises = baseSubjects.map(async (s) => {
      try {
        const [newRes, recordRes] = await Promise.all([
          fetchDashboardNewQuestion(s.id),
          fetchDashboardRecordQuestion(s.id),
        ])
        if (newRes.question) {
          s.newQuestionId = newRes.question.question_id
          s.newRandomIndex = newRes.random_index
          s.newIdList = newRes.id_list
          s.latestMsg = truncateDesc(newRes.question.question_description)
        } else {
          s.latestMsg = '暂无未做的新题'
        }
        if (recordRes.question) {
          s.recordQuestionId = recordRes.question.question_id
          s.recordRandomIndex = recordRes.random_index
          s.recordIdList = recordRes.id_list
          s.recordMsg = truncateDesc(recordRes.question.question_description)
        } else {
          s.recordMsg = '暂无记录'
        }
      } catch (e) {
        console.error(`获取学科 ${s.name} 的题目失败:`, e)
        s.latestMsg = '加载失败'
        s.recordMsg = '加载失败'
      }
    })
    await Promise.all(promises)
  } catch (error) {
    console.error('获取学科列表失败:', error)
    ElMessage.error('获取学科列表失败')
    subjects.value = []
    studyCourseId.value = null
    subjectsError.value = true
  } finally {
    subjectsLoading.value = false
  }
}

// 路由跳转逻辑
const navigateTo = (path: string, subjectId?: number | string) => {
  router.push({
    path,
    query: subjectId ? { module: subjectId.toString() } : undefined
  })
}

/** 跳转到练习面板，携带随机题目 ID、随机索引和全量 ID 列表 */
const navigateToPractice = (subject: any, mode: 'new' | 'record') => {
  const questionId = mode === 'new' ? subject.newQuestionId : subject.recordQuestionId
  const randomIndex = mode === 'new' ? subject.newRandomIndex : subject.recordRandomIndex
  const idList = mode === 'new' ? subject.newIdList : subject.recordIdList
  if (!questionId) {
    ElMessage.warning('暂无可用题目')
    return
  }
  router.push({
    path: '/student/practice/panel',
    query: {
      questionId: String(questionId),
      module: String(subject.id),
      randomIndex: String(randomIndex),
      idList: idList.join(','),
    }
  })
}

onMounted(async () => {
  await loadUserInfo()
  // 学科卡片复用统计卡的 dashboard-progress 结果，少打一次接口
  const [graphs, progress, due, stuck, answerRecords, daily, calendar, weekly] = await Promise.allSettled([
    request.get<GraphInfo[]>('/knowledge/graphs'),
    fetchDashboardProgress(),
    fetchReviewDue(),
    fetchStuckPoints(),
    request.get<{ knowledge_mastery: any[] }>('/learning/progress'),
    fetchDailyToday(),
    fetchLearningCalendar(26),
    fetchWeeklyReport(0),
  ])
  if (graphs.status === 'fulfilled' && Array.isArray(graphs.value)) {
    graphCount.value = graphs.value.length
  }
  let progressValue: Record<string, number> | null = null
  if (progress.status === 'fulfilled') {
    const values = Object.values(progress.value)
    if (values.length > 0) {
      avgProgress.value = values.reduce((a, b) => a + Number(b || 0), 0) / values.length
    } else {
      avgProgress.value = 0
    }
    progressValue = progress.value
  }
  if (due.status === 'fulfilled') {
    const data: any = due.value
    dueCount.value = typeof data?.total === 'number' ? data.total : (Array.isArray(data) ? data.length : 0)
  }
  if (stuck.status === 'fulfilled' && Array.isArray(stuck.value)) {
    openStuckCount.value = stuck.value.filter((it: any) => it.status === 'open').length
  }
  if (answerRecords.status === 'fulfilled' && answerRecords.value) {
    hasAnswerRecord.value = (answerRecords.value.knowledge_mastery?.length ?? 0) > 0
  }
  if (daily.status === 'fulfilled' && daily.value) {
    dailyToday.value = daily.value
  }
  if (calendar.status === 'fulfilled' && calendar.value) {
    learningCalendar.value = calendar.value
  }
  if (weekly.status === 'fulfilled' && weekly.value) {
    weeklyReport.value = weekly.value
  }
  loadSubjects(progressValue)
})

const greeting = computed(() => {
  const h = new Date().getHours()
  if (h < 5) return '夜深了'
  if (h < 9) return '早上好'
  if (h < 12) return '上午好'
  if (h < 14) return '中午好'
  if (h < 18) return '下午好'
  return '晚上好'
})

const dateText = new Intl.DateTimeFormat('zh-CN', { month: 'long', day: 'numeric' }).format(new Date())
const weekdayText = new Intl.DateTimeFormat('zh-CN', { weekday: 'long' }).format(new Date())

interface StatCard {
  label: string
  value: string
  icon: string
  to?: string
  nudge?: boolean
}

const stats = computed<StatCard[]>(() => [
  { label: '今日待复习', value: dueCount.value === null ? '--' : String(dueCount.value), icon: 'M21 12a9 9 0 1 1-2.64-6.36M21 3v6h-6', to: '/student/review', nudge: (dueCount.value ?? 0) > 0 },
  { label: '未解决卡点', value: openStuckCount.value === null ? '--' : String(openStuckCount.value), icon: 'M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z', to: '/student/stuck', nudge: (openStuckCount.value ?? 0) > 0 },
  { label: '学科平均进度', value: avgProgress.value === null ? '--' : `${Math.round(avgProgress.value * 100)}%`, icon: 'M3 3v18h18M7 15l4-6 3 3 5-8', to: '/student/study' },
  { label: '知识图谱', value: graphCount.value === null ? '--' : String(graphCount.value), icon: 'M5 9a2 2 0 1 0 0-4 2 2 0 0 0 0 4zm14 10a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM5 22a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM19 4a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM7 8l10 8M7 18.5 17 6', to: '/student/knowledge' },
])

/** 今日学习时长（页面可见时长近似口径，来自日历接口最后一天；时长埋点自 2026-10-11 起积累） */
const todayFocusMinutes = computed<number | null>(() => {
  const days = learningCalendar.value?.days
  return days?.length ? days[days.length - 1].minutes : null
})

const goStat = (s: StatCard) => {
  if (s.to) router.push(s.to)
}

// ── 今日提醒（每日触达）：SM-2 到期 / 卡点 / 计划核销三路聚合，数据在手才渲染 ──
interface NudgeTask {
  text: string
  to: string
  action: string
}

const nudgeTasks = computed<NudgeTask[]>(() => {
  const tasks: NudgeTask[] = []
  if ((dueCount.value ?? 0) > 0) tasks.push({ text: `${dueCount.value} 题到期待复习`, to: '/student/review', action: '去复习' })
  if ((openStuckCount.value ?? 0) > 0) tasks.push({ text: `${openStuckCount.value} 个卡点待解决`, to: '/student/stuck', action: '看卡点' })
  return tasks
})

// 冷启动：零掌握度记录、无计划、无到期——不穿帮，给引导而非空提醒
const nudgeState = computed<'todo' | 'done' | 'guide' | 'hidden'>(() => {
  if (dueCount.value === null || openStuckCount.value === null || hasAnswerRecord.value === null) return 'hidden'
  if (nudgeTasks.value.length > 0) return 'todo'
  // 有作答记录且当前无到期任务 = 全部完成；零记录 = 冷启动引导
  return hasAnswerRecord.value ? 'done' : 'guide'
})

const nudgeVisible = computed(() => nudgeState.value !== 'hidden')

/** Hero 行动区文案：只给方向，不在横幅里重复统计卡的计数 */
const focusHeadline = computed(() => {
  if (nudgeState.value === 'guide') return '从第一道题开始'
  if (nudgeState.value === 'done') return '今日复习已完成'
  const due = dueCount.value ?? 0
  const stuck = openStuckCount.value ?? 0
  if (due > 0 && stuck > 0) return '到期复习与卡点待处理'
  if (due > 0) return '到期复习优先'
  return '卡点待解决'
})

const focusTarget = computed(() => {
  if (nudgeState.value === 'todo') return nudgeTasks.value[0]?.to ?? '/student/practice'
  return '/student/practice'
})

const focusActionLabel = computed(() => {
  if (nudgeState.value === 'todo') return nudgeTasks.value[0]?.action ?? '去处理'
  if (nudgeState.value === 'done') return '继续练习'
  return '开始练习'
})

// ── 周报环比：只显示增减量，避免每行重复「上周 N」──
const weekRateNumber = (w: { answered: number; correct: number }) =>
  w.answered > 0 ? Math.round((w.correct / w.answered) * 100) : null

const weekDelta = (current: number, last: number, unit = '') => {
  const diff = current - last
  return {
    text: diff === 0 ? '持平' : `${diff > 0 ? '+' : ''}${diff}${unit}`,
    tone: diff === 0 ? 'flat' : diff > 0 ? 'up' : 'down',
  }
}

const rateDelta = computed(() => {
  if (!weeklyReport.value) return { text: '—', tone: 'flat' }
  const current = weekRateNumber(weeklyReport.value.this_week)
  const last = weekRateNumber(weeklyReport.value.last_week)
  if (current === null || last === null) return { text: '—', tone: 'flat' }
  return weekDelta(current, last, '%')
})

const weeklyNote = '「新掌握」为练过且当前已掌握的近似口径；复习完成自流水上线起统计；时长为页面可见时长近似'

interface QuickLink {
  path: string
  title: string
  icon: string
}

const quickLinks: QuickLink[] = [
  { path: '/student/practice', title: '题目练习', icon: 'M17 3a2.83 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z' },
  { path: '/student/review', title: '今日复习', icon: 'M21 12a9 9 0 1 1-2.64-6.36M21 3v6h-6' },
  { path: '/student/plan', title: '对话学习', icon: 'M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8z' },
  { path: '/student/knowledge', title: '知识图谱', icon: 'M5 9a2 2 0 1 0 0-4 2 2 0 0 0 0 4zm14 10a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM5 22a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM19 4a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM7 8l10 8M7 18.5 17 6' },
  { path: '/student/library', title: '知识库', icon: 'M12 3c4.97 0 9 1.34 9 3s-4.03 3-9 3-9-1.34-9-3 4.03-3 9-3zM3 6v12c0 1.66 4.03 3 9 3s9-1.34 9-3V6M3 12c0 1.66 4.03 3 9 3s9-1.34 9-3' },
  { path: '/student/stuck', title: '卡点本', icon: 'M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z' },
  { path: '/student/chat', title: 'AI 助学', icon: 'M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8z' },
  { path: '/student/mistakes', title: '错题共性', icon: 'M3 3v18h18M8 17v-5m4 5V8m4 9v-3' },
]
</script>

<template>
  <div class="aly-page dotgrid home-page">
    <div class="aly-container home-container">
      <!-- Hero：身份 + 今日行动 + 关键指标（合并原问候、今日提醒与统计卡） -->
      <section class="hero-card stagger">
        <div class="hero-glow" aria-hidden="true" />
        <ShaderAmbient variant="mesh" />

        <div class="hero-top">
          <span class="hero-avatar mono" aria-hidden="true">{{ avatarInitial }}</span>
          <div class="hero-copy">
            <div class="hero-eyebrow">
              <span class="hero-date mono">{{ dateText }}</span>
              <span class="hero-sep" aria-hidden="true">·</span>
              <span>{{ weekdayText }}</span>
              <span
                v-if="stuLevel"
                class="rating-badge"
                :style="{ color: ratingColor, borderColor: ratingColor }"
                title="学习评级"
              >评级 {{ stuLevel }}</span>
            </div>
            <h1 class="hero-title">{{ greeting }}，{{ userName }}</h1>
            <p v-if="motto" class="hero-motto">“{{ motto }}”</p>
          </div>

          <div class="hero-side">
            <button
              v-if="nudgeVisible"
              class="hero-focus"
              :class="`is-${nudgeState}`"
              type="button"
              @click="router.push(focusTarget)"
            >
              <span class="focus-ico" aria-hidden="true">
                <svg v-if="nudgeState === 'todo'" viewBox="0 0 24 24"><path d="M12 8v4l2.5 2.5M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" /></svg>
                <svg v-else-if="nudgeState === 'done'" viewBox="0 0 24 24"><path d="M20 6 9 17l-5-5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" /></svg>
                <svg v-else viewBox="0 0 24 24"><path d="M13 2 3 14h7l-1 8 10-12h-7l1-8z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" /></svg>
              </span>
              <span class="focus-body">
                <span class="focus-label">今日任务</span>
                <strong class="focus-text">{{ focusHeadline }}</strong>
              </span>
              <span class="focus-cta">
                {{ focusActionLabel }}
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" /></svg>
              </span>
            </button>

            <button class="hero-edit" type="button" aria-label="编辑个人信息" title="编辑个人信息" @click="openEditDialog">
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M17 3a2.83 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" /></svg>
              <span>编辑资料</span>
            </button>
          </div>
        </div>

        <div class="hero-metrics">
          <component
            :is="s.to ? 'button' : 'div'"
            v-for="(s, i) in stats"
            :key="s.label"
            class="metric"
            :class="{ clickable: !!s.to, nudge: s.nudge }"
            :style="{ animationDelay: 0.06 + i * 0.04 + 's' }"
            :type="s.to ? 'button' : undefined"
            @click="goStat(s)"
          >
            <span class="metric-ico" aria-hidden="true">
              <svg viewBox="0 0 24 24"><path :d="s.icon" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" /></svg>
            </span>
            <span class="metric-body">
              <span class="metric-label">{{ s.label }}</span>
              <span class="metric-value mono">{{ s.value }}</span>
            </span>
            <svg v-if="s.to" class="metric-arrow" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" /></svg>
          </component>
        </div>
      </section>

      <!-- 主区：今日学习 + 学习节奏 -->
      <section class="home-grid">
        <LearningSpineCard :course-id="studyCourseId" class="study-spine stagger">
          <template #links>
            <RouterLink class="spine-entry" to="/student/study">课程学情</RouterLink>
            <RouterLink class="spine-entry" to="/student/route">学习路线</RouterLink>
            <RouterLink class="spine-entry" to="/student/evidence">学习档案</RouterLink>
          </template>
        </LearningSpineCard>

        <section v-if="insightVisible" class="home-panel rhythm-panel stagger">
          <header class="panel-head">
            <div class="panel-heading">
              <h2 class="panel-title">学习节奏</h2>
              <p class="panel-sub">近 26 周</p>
            </div>
            <span
              v-if="learningCalendar"
              class="streak-chip"
              :class="{ active: (learningCalendar.streak ?? 0) > 0 }"
            >
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M13 2 3 14h7l-1 8 10-12h-7l1-8z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" /></svg>
              连续 {{ learningCalendar.streak }} 天
            </span>
          </header>

          <div v-if="learningCalendar" class="heatmap-wrap">
            <div class="heatmap" role="img" aria-label="近 26 周每日做题热力图">
              <div v-for="(col, ci) in calendarColumns" :key="ci" class="heat-col">
                <span
                  v-for="cell in col"
                  :key="cell.date"
                  class="heat-cell"
                  :class="`l${heatLevel(cell.answered)}`"
                  :title="cellTitle(cell)"
                />
              </div>
            </div>
            <div class="heat-legend" aria-hidden="true">
              <span>少</span>
              <span class="heat-cell l0" /><span class="heat-cell l1" /><span class="heat-cell l2" /><span class="heat-cell l3" />
              <span>多</span>
            </div>
          </div>

          <div v-if="weeklyReport" class="rhythm-body">
            <div class="week-metrics">
              <div class="week-metric">
                <span class="wm-label">本周做题</span>
                <strong class="wm-value mono">{{ weeklyReport.this_week.answered }}</strong>
                <em class="wm-delta" :class="weekDelta(weeklyReport.this_week.answered, weeklyReport.last_week.answered).tone" :title="`上周 ${weeklyReport.last_week.answered}`">{{ weekDelta(weeklyReport.this_week.answered, weeklyReport.last_week.answered).text }}</em>
              </div>
              <div class="week-metric">
                <span class="wm-label">正确率</span>
                <strong class="wm-value mono">{{ correctRate(weeklyReport.this_week) }}</strong>
                <em class="wm-delta" :class="rateDelta.tone" :title="`上周 ${correctRate(weeklyReport.last_week)}`">{{ rateDelta.text }}</em>
              </div>
              <div class="week-metric">
                <span class="wm-label">学习时长</span>
                <strong class="wm-value mono">{{ weeklyReport.this_week.minutes }}<small> 分</small></strong>
                <em class="wm-delta" :class="weekDelta(weeklyReport.this_week.minutes, weeklyReport.last_week.minutes).tone" :title="`上周 ${weeklyReport.last_week.minutes} 分`">{{ weekDelta(weeklyReport.this_week.minutes, weeklyReport.last_week.minutes).text }}</em>
              </div>
            </div>

            <div class="rhythm-foot">
              <span class="today-focus">今日专注 <b>{{ todayFocusMinutes ?? 0 }}</b> 分</span>
              <details class="week-more">
                <summary>完整周报</summary>
                <div class="week-more-grid">
                  <div class="week-more-item">
                    <span>新掌握</span>
                    <strong class="mono">{{ weeklyReport.this_week.mastered_nodes }}</strong>
                    <em :class="weekDelta(weeklyReport.this_week.mastered_nodes, weeklyReport.last_week.mastered_nodes).tone" :title="`上周 ${weeklyReport.last_week.mastered_nodes}`">{{ weekDelta(weeklyReport.this_week.mastered_nodes, weeklyReport.last_week.mastered_nodes).text }}</em>
                  </div>
                  <div class="week-more-item">
                    <span>卡点解决</span>
                    <strong class="mono">{{ weeklyReport.this_week.stuck_resolved }}</strong>
                    <em :class="weekDelta(weeklyReport.this_week.stuck_resolved, weeklyReport.last_week.stuck_resolved).tone" :title="`上周 ${weeklyReport.last_week.stuck_resolved}`">{{ weekDelta(weeklyReport.this_week.stuck_resolved, weeklyReport.last_week.stuck_resolved).text }}</em>
                  </div>
                  <div class="week-more-item">
                    <span>复习完成</span>
                    <strong class="mono">{{ weeklyReport.this_week.review_done }}</strong>
                    <em :class="weekDelta(weeklyReport.this_week.review_done, weeklyReport.last_week.review_done).tone" :title="`上周 ${weeklyReport.last_week.review_done}`">{{ weekDelta(weeklyReport.this_week.review_done, weeklyReport.last_week.review_done).text }}</em>
                  </div>
                </div>
              </details>
              <span class="info-dot" :title="weeklyNote" :aria-label="weeklyNote" tabindex="0">i</span>
            </div>
          </div>
        </section>
      </section>

      <!-- 今日练习：每日一题 + 课程薄弱点 -->
      <section v-if="dailyVisible" class="home-panel practice-panel stagger">
        <header class="panel-head">
          <div class="panel-heading">
            <h2 class="panel-title">今日练习</h2>
          </div>
        </header>

        <div class="practice-grid">
          <article v-if="dailyToday!.question" class="practice-block question-block">
            <div class="q-meta">
              <span class="q-badge">每日一题</span>
              <span>{{ stateTypeLabel(dailyToday!.question.question_type) }}</span>
              <span class="meta-sep" aria-hidden="true">·</span>
              <span>难度 {{ dailyToday!.question.question_difficulty }}</span>
            </div>
            <p class="q-desc">{{ truncateDesc(dailyToday!.question.question_description, 80) }}</p>
            <div class="q-actions">
              <button
                v-if="!dailyToday!.question.answered_today"
                class="aly-btn"
                type="button"
                @click="goDailyQuestion(dailyToday!.question!.question_id, dailyToday!.question!.course_id)"
              >去答今天的题</button>
              <template v-else>
                <span class="q-done">
                  <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 6 9 17l-5-5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" /></svg>
                  今日已完成
                </span>
                <button
                  v-if="dailyToday!.question.kg_node_name"
                  class="aly-btn-ghost"
                  type="button"
                  title="从题库再抽一道同知识点的题"
                  @click="practiceWeakNode(dailyToday!.question!.course_id, dailyToday!.question!.kg_node_name!)"
                >再来一道同考点</button>
              </template>
            </div>
          </article>

          <article
            v-for="course in dailyToday!.profile?.courses ?? []"
            :key="course.course_id"
            class="practice-block weak-block"
          >
            <div class="weak-head">
              <span class="weak-course">{{ course.course_name }}</span>
              <span v-if="course.mastery_avg !== null" class="weak-mastery mono">掌握 {{ Math.round(course.mastery_avg * 100) }}%</span>
            </div>
            <p class="weak-line">{{ dailyPracticeLine(course) }}</p>
            <div v-if="course.weak_top.length" class="weak-chips">
              <button
                v-for="w in course.weak_top"
                :key="w.node"
                class="daily-chip"
                type="button"
                :title="`掌握 ${Math.round(w.mastery * 100)}%——点击去练这个知识点`"
                @click="practiceWeakNode(course.course_id, w.node)"
              >
                {{ w.node }}
                <span>{{ Math.round(w.mastery * 100) }}%</span>
              </button>
            </div>
            <p v-else class="weak-empty">暂无薄弱知识点</p>
          </article>
        </div>
      </section>

      <!-- 我的课程：进度摘要 + 推荐练习 / 继续巩固 -->
      <section class="section course-section stagger">
        <div class="section-head">
          <h2 class="section-title">我的课程</h2>
        </div>

        <div class="course-grid">
          <div v-if="subjectsLoading" class="home-panel skeleton-panel" aria-label="正在加载课程数据">
            <div class="aly-skeleton sk-line sk-title" />
            <div class="aly-skeleton sk-line" />
            <div class="aly-skeleton sk-line sk-short" />
          </div>

          <div v-else-if="subjectsError" class="home-panel course-empty">
            <div class="aly-empty">
              <span>学科数据加载失败</span>
              <button class="aly-btn-ghost" type="button" @click="loadSubjects()">重试</button>
            </div>
          </div>

          <div v-else-if="!subjects.length" class="home-panel course-empty">
            <div class="aly-empty">
              <span>还没有课程，先到知识库建立图谱并绑定课程</span>
              <button class="aly-btn-ghost" type="button" @click="navigateTo('/student/library')">去知识库</button>
            </div>
          </div>

          <section v-for="subject in subjects" :key="subject.id" class="home-panel course-card">
            <div class="course-summary">
              <div class="course-head">
                <h3 class="course-name">{{ subject.name }}</h3>
                <button class="course-graph-link" type="button" @click="navigateTo('/student/knowledge', subject.id)">
                  知识图谱
                  <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" /></svg>
                </button>
              </div>
              <div class="course-progress-row">
                <span class="course-progress mono">{{ subject.progress }}<small>%</small></span>
                <span class="course-progress-label">课程进度</span>
              </div>
              <div class="track">
                <div class="track-fill" :style="{ width: subject.progress + '%' }" />
              </div>
            </div>

            <div class="course-actions">
              <div class="action-tile" :title="subject.latestMsg">
                <span class="action-kicker">
                  推荐练习
                  <span class="action-tag">薄弱优先</span>
                </span>
                <p class="action-desc">{{ subject.latestMsg || '暂无未做的新题' }}</p>
                <button
                  class="aly-btn tile-btn"
                  type="button"
                  :disabled="!subject.newQuestionId"
                  title="按掌握度推荐薄弱知识点的新题"
                  @click="navigateToPractice(subject, 'new')"
                >去练习</button>
              </div>
              <div class="action-tile" :title="subject.recordMsg">
                <span class="action-kicker">继续巩固</span>
                <p class="action-desc">{{ subject.recordMsg || '暂无记录' }}</p>
                <button
                  class="aly-btn-ghost tile-btn warm"
                  type="button"
                  :disabled="!subject.recordQuestionId"
                  @click="navigateToPractice(subject, 'record')"
                >做题记录</button>
              </div>
            </div>
          </section>
        </div>
      </section>

      <!-- 快捷入口：替换原三列功能地图，与侧栏去重后保留 8 个高频入口 -->
      <section class="section quick-section stagger">
        <div class="section-head">
          <h2 class="section-title">快捷入口</h2>
        </div>
        <div class="quick-grid">
          <button
            v-for="f in quickLinks"
            :key="f.path"
            class="quick-item"
            type="button"
            @click="router.push(f.path)"
          >
            <span class="quick-icon" aria-hidden="true">
              <svg viewBox="0 0 24 24"><path :d="f.icon" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" /></svg>
            </span>
            <span class="quick-title">{{ f.title }}</span>
          </button>
        </div>
      </section>
    </div>

    <!-- 编辑个人信息（aly 自绘弹窗） -->
    <Teleport to="body">
      <div v-if="editDialogVisible" class="modal-overlay" @click.self="editDialogVisible = false">
        <div class="modal-panel">
          <h3 class="modal-title">编辑个人信息</h3>

          <label class="field">
            <span class="field-label">姓名</span>
            <input v-model="editForm.stu_name" type="text" class="field-input" placeholder="请输入姓名" />
          </label>
          <label class="field">
            <span class="field-label">邮箱</span>
            <input v-model="editForm.stu_email" type="email" class="field-input" placeholder="请输入邮箱" />
          </label>
          <label class="field">
            <span class="field-label">性别</span>
            <select v-model="editForm.stu_gender" class="field-input">
              <option value="">请选择性别</option>
              <option value="男">男</option>
              <option value="女">女</option>
              <option value="保密">保密</option>
            </select>
          </label>
          <label class="field">
            <span class="field-label">新密码</span>
            <input v-model="editForm.stu_pwd" type="password" class="field-input" placeholder="留空则不修改密码" />
          </label>
          <label class="field">
            <span class="field-label">座右铭</span>
            <textarea v-model="editForm.motto" class="field-input" rows="2" maxlength="100" placeholder="请输入您的座右铭" />
          </label>

          <div class="modal-footer">
            <button class="aly-btn-ghost" type="button" @click="editDialogVisible = false">取消</button>
            <button class="aly-btn" type="button" :disabled="saving" @click="handleSaveProfile">{{ saving ? '保存中…' : '保存' }}</button>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<style scoped lang="scss">
/* ========== 页面骨架 ========== */
.home-page {
  padding: 28px 36px 44px;
}

.home-container {
  gap: 20px;
}

.section {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.section-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
}

.section-title {
  margin: 0;
  font-size: 14px;
  font-weight: 700;
  letter-spacing: 0.03em;
  color: var(--text-primary);
}

.home-panel {
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-lg);
  padding: 20px;
}

.panel-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 14px;
}

.panel-heading {
  min-width: 0;
}

.panel-title {
  margin: 0;
  font-size: 15px;
  font-weight: 700;
  letter-spacing: 0.01em;
  color: var(--text-primary);
}

.panel-sub {
  margin: 3px 0 0;
  font-size: 11px;
  color: var(--text-tertiary);
}

/* ========== Hero ========== */
.hero-card {
  --hero-pad: 24px;

  position: relative;
  overflow: hidden;
  padding: var(--hero-pad);
  border: 1px solid var(--bg-divider);
  border-radius: 20px;
  background:
    linear-gradient(135deg, var(--bg-secondary) 0%, color-mix(in srgb, var(--color-primary) 5%, var(--bg-secondary)) 100%);
}

.hero-glow {
  position: absolute;
  top: -110px;
  left: -70px;
  width: 520px;
  height: 300px;
  background: radial-gradient(closest-side, var(--accent-glow), transparent 72%);
  filter: blur(46px);
  pointer-events: none;
}

.hero-top {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: flex-start;
  gap: 18px;
}

.hero-avatar {
  width: 56px;
  height: 56px;
  border-radius: 50%;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  font-size: 23px;
  font-weight: 800;
  color: #fff;
  background: linear-gradient(135deg, var(--color-primary), color-mix(in srgb, var(--color-primary) 58%, #1c1e21));
  border: 2px solid rgba(255, 255, 255, 0.45);
  box-shadow: 0 8px 22px var(--accent-glow);
}

.hero-copy {
  flex: 1;
  min-width: 0;
}

.hero-eyebrow {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 7px;
  font-size: 11px;
  color: var(--text-tertiary);
}

.hero-date {
  color: var(--text-secondary);
  font-weight: 600;
}

.hero-sep {
  opacity: 0.55;
}

.rating-badge {
  margin-left: 2px;
  padding: 1px 9px;
  border: 1px solid;
  border-radius: 999px;
  background: var(--bg-secondary);
  font-size: 10.5px;
  font-weight: 700;
  letter-spacing: 0.02em;
}

.hero-title {
  margin: 6px 0 0;
  font-size: 26px;
  line-height: 1.24;
  letter-spacing: -0.01em;
  font-weight: 700;
  color: var(--text-primary);
}

.hero-motto {
  margin: 7px 0 0;
  font-size: 12.5px;
  line-height: 1.6;
  color: var(--text-secondary);
}

.hero-side {
  display: flex;
  align-items: stretch;
  gap: 10px;
  flex-shrink: 0;
}

.hero-focus {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 238px;
  padding: 10px 13px;
  border: 1px solid var(--bg-divider);
  border-radius: 12px;
  background: color-mix(in srgb, var(--bg-primary) 62%, transparent);
  color: inherit;
  font: inherit;
  text-align: left;
  transition: border-color 0.18s ease, background 0.18s ease;

  &:hover {
    border-color: var(--accent-border);
    background: var(--accent-soft);
  }

  &.is-todo {
    border-color: var(--accent-border);
  }

  .focus-ico {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 32px;
    height: 32px;
    border-radius: 9px;
    flex-shrink: 0;
    color: var(--text-secondary);
    background: var(--bg-content);

    svg {
      width: 17px;
      height: 17px;
    }
  }

  &.is-todo .focus-ico {
    color: var(--color-primary);
    background: var(--accent-soft);
  }

  &.is-done .focus-ico {
    color: var(--green);
  }

  .focus-body {
    display: flex;
    flex-direction: column;
    gap: 1px;
    min-width: 0;
  }

  .focus-label {
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.08em;
    color: var(--text-tertiary);
  }

  .focus-text {
    font-size: 12.5px;
    font-weight: 700;
    color: var(--text-primary);
    white-space: nowrap;
  }

  .focus-cta {
    display: inline-flex;
    align-items: center;
    gap: 3px;
    margin-left: auto;
    padding-left: 8px;
    font-size: 11px;
    font-weight: 700;
    color: var(--color-primary);
    white-space: nowrap;

    svg {
      width: 13px;
      height: 13px;
    }
  }
}

.hero-edit {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 0 14px;
  border: 1px solid var(--bg-divider);
  border-radius: 12px;
  background: transparent;
  color: var(--text-tertiary);
  font-family: var(--font-sans);
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
  transition: all 0.18s ease;

  svg {
    width: 14px;
    height: 14px;
  }

  &:hover {
    border-color: var(--accent-border);
    color: var(--color-primary);
    background: var(--accent-soft);
  }
}

/* 指标条：与 Hero 同卡，避免五张独立统计卡把首屏切碎 */
.hero-metrics {
  position: relative;
  z-index: 1;
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  margin: 22px calc(var(--hero-pad) * -1) calc(var(--hero-pad) * -1);
  border-top: 1px solid var(--bg-divider);
  background: color-mix(in srgb, var(--bg-primary) 26%, transparent);
}

.metric {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
  padding: 14px 18px;
  border: 0;
  border-right: 1px solid var(--bg-divider);
  background: transparent;
  color: inherit;
  font: inherit;
  text-align: left;
  transition: background 0.18s ease;

  &:last-child {
    border-right: none;
  }

  &.clickable:hover {
    background: var(--accent-soft);

    .metric-arrow {
      opacity: 1;
      transform: translateX(0);
      color: var(--color-primary);
    }
  }

  &.nudge .metric-value {
    color: var(--color-primary);
  }

  .metric-ico {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 30px;
    height: 30px;
    border-radius: 9px;
    flex-shrink: 0;
    color: var(--color-primary);
    background: var(--accent-soft);

    svg {
      width: 15px;
      height: 15px;
    }
  }

  .metric-body {
    display: flex;
    flex-direction: column;
    gap: 1px;
    min-width: 0;
  }

  .metric-label {
    font-size: 10.5px;
    font-weight: 600;
    color: var(--text-tertiary);
    white-space: nowrap;
  }

  .metric-value {
    font-size: 20px;
    font-weight: 700;
    line-height: 1.15;
    color: var(--text-primary);
  }

  .metric-arrow {
    width: 14px;
    height: 14px;
    margin-left: auto;
    color: var(--text-tertiary);
    opacity: 0;
    transform: translateX(-4px);
    transition: all 0.18s ease;
  }
}

/* ========== 今日学习 + 学习节奏 ========== */
.home-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.75fr) minmax(320px, 1fr);
  gap: 16px;
  align-items: stretch;

  &:has(> .study-spine:only-child) {
    grid-template-columns: 1fr;
  }
}

.study-spine {
  height: 100%;
}

.spine-entry {
  padding: 4px 7px;
  border-radius: 7px;
  color: var(--text-tertiary);
  font-size: 11px;
  font-weight: 600;
  white-space: nowrap;
  transition: all 0.15s ease;

  &:hover {
    color: var(--color-primary);
    background: var(--accent-soft);
  }
}

.rhythm-panel {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.streak-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 10px;
  border-radius: 999px;
  background: var(--bg-content);
  color: var(--text-tertiary);
  font-size: 10.5px;
  font-weight: 600;
  white-space: nowrap;

  svg {
    width: 12px;
    height: 12px;
  }

  &.active {
    color: var(--color-primary);
    background: var(--accent-soft);
  }
}

.heatmap-wrap {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.heatmap {
  display: flex;
  gap: 3px;
  overflow-x: auto;
  padding: 1px 0 3px;
  scrollbar-width: none;

  &::-webkit-scrollbar {
    display: none;
  }
}

.heat-col {
  display: flex;
  flex-direction: column;
  gap: 3px;
  flex: 0 0 auto;
}

.heat-cell {
  width: 11px;
  height: 11px;
  border-radius: 2.5px;
  background: color-mix(in srgb, var(--bg-content) 72%, var(--bg-secondary));
  border: 1px solid var(--bg-divider);

  &.l1 { background: rgba(244, 114, 182, 0.30); border-color: transparent; }
  &.l2 { background: rgba(244, 114, 182, 0.55); border-color: transparent; }
  &.l3 { background: rgba(244, 114, 182, 0.90); border-color: transparent; }
}

.heat-legend {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 10px;
  color: var(--text-tertiary);

  .heat-cell {
    width: 9px;
    height: 9px;
    border-radius: 2px;
  }
}

.rhythm-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-top: 14px;
}

.week-metrics {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
}

.week-metric {
  display: flex;
  flex-direction: column;
  gap: 1px;
  min-width: 0;
  padding: 10px 12px;
  border-radius: 10px;
  background: var(--bg-container);
}

.wm-label {
  font-size: 10.5px;
  color: var(--text-tertiary);
  white-space: nowrap;
}

.wm-value {
  font-size: 20px;
  line-height: 1.18;
  font-weight: 700;
  color: var(--text-primary);

  small {
    font-size: 11px;
    font-weight: 600;
    color: var(--text-tertiary);
  }
}

.wm-delta {
  font-style: normal;
  font-size: 10.5px;
  font-weight: 600;
  color: var(--text-tertiary);

  &.up { color: var(--green); }
  &.down { color: var(--red); }
}

.rhythm-foot {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 12px;
  font-size: 11px;
  color: var(--text-tertiary);
}

.today-focus {
  b {
    color: var(--text-primary);
    font-weight: 700;
  }
}

.week-more {
  summary {
    color: var(--text-secondary);
    cursor: pointer;
    user-select: none;

    &:hover {
      color: var(--color-primary);
    }
  }
}

.week-more-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 6px;
  margin-top: 9px;
}

.week-more-item {
  display: flex;
  flex-direction: column;
  gap: 1px;
  padding: 7px 9px;
  border-radius: 8px;
  background: var(--bg-content);

  span {
    font-size: 9.5px;
    color: var(--text-tertiary);
    white-space: nowrap;
  }

  strong {
    font-size: 14px;
    color: var(--text-primary);
  }

  em {
    font-style: normal;
    font-size: 9.5px;
    color: var(--text-tertiary);

    &.up { color: var(--green); }
    &.down { color: var(--red); }
  }
}

.info-dot {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 16px;
  height: 16px;
  margin-left: auto;
  border: 1px solid var(--bg-divider);
  border-radius: 50%;
  color: var(--text-tertiary);
  font-family: var(--font-code);
  font-size: 10px;
  font-style: italic;
  cursor: help;
}

/* ========== 今日练习 ========== */
.practice-panel {
  .panel-head {
    margin-bottom: 14px;
  }
}

.practice-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.2fr) minmax(0, 1fr);
  gap: 12px;

  &:has(> .practice-block:only-child) {
    grid-template-columns: 1fr;
  }
}

.practice-block {
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
  padding: 16px;
  border: 1px solid var(--bg-divider);
  border-radius: 12px;
  background: var(--bg-container);
}

.question-block {
  border-color: var(--accent-border);
}

.q-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  font-size: 10.5px;
  color: var(--text-tertiary);
}

.q-badge {
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--color-primary);
  font-weight: 700;
}

.meta-sep {
  opacity: 0.6;
}

.q-desc {
  margin: 0;
  flex: 1;
  font-size: 13px;
  line-height: 1.7;
  color: var(--text-primary);
}

.q-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  margin-top: auto;
}

.q-done {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--green);
  font-size: 12px;
  font-weight: 700;

  svg {
    width: 14px;
    height: 14px;
  }
}

.weak-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}

.weak-course {
  font-size: 13px;
  font-weight: 700;
  color: var(--text-primary);
}

.weak-mastery {
  color: var(--color-primary);
  font-size: 11px;
  font-weight: 700;
  white-space: nowrap;
}

.weak-line {
  margin: 0;
  font-size: 11px;
  color: var(--text-tertiary);
}

.weak-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.daily-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 9px;
  border: 1px solid var(--bg-divider);
  border-radius: 999px;
  background: var(--bg-secondary);
  color: var(--text-secondary);
  font-family: var(--font-sans);
  font-size: 11px;
  transition: all 0.15s ease;

  span {
    color: var(--color-primary);
    font-family: var(--font-code);
    font-size: 10px;
  }

  &:hover {
    border-color: var(--accent-border);
    background: var(--accent-soft);
    color: var(--text-primary);
  }
}

.weak-empty {
  margin: 0;
  font-size: 11px;
  color: var(--text-tertiary);
}

/* ========== 我的课程 ========== */
.course-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(340px, 1fr));
  gap: 14px;
  align-items: stretch;
}

.course-card {
  display: flex;
  gap: 20px;
  align-items: stretch;
  padding: 18px 20px;
}

.course-summary {
  flex: 0 0 192px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
}

.course-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.course-name {
  margin: 0;
  font-size: 14px;
  font-weight: 700;
  color: var(--text-primary);
}

.course-graph-link {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--text-tertiary);
  font-family: var(--font-sans);
  font-size: 10.5px;
  font-weight: 600;
  white-space: nowrap;
  transition: color 0.15s ease;

  svg {
    width: 12px;
    height: 12px;
  }

  &:hover {
    color: var(--color-primary);
  }
}

.course-progress-row {
  display: flex;
  align-items: baseline;
  gap: 8px;
}

.course-progress {
  font-size: 36px;
  font-weight: 800;
  line-height: 1;
  color: var(--color-primary);

  small {
    font-size: 15px;
    font-weight: 700;
    margin-left: 1px;
  }
}

.course-progress-label {
  font-size: 10.5px;
  color: var(--text-tertiary);
}

.track {
  height: 6px;
  margin-top: auto;
  border-radius: 999px;
  background: var(--bg-content);
  overflow: hidden;

  .track-fill {
    height: 100%;
    border-radius: 999px;
    background: var(--color-primary);
    transition: width 0.5s ease;
  }
}

.course-actions {
  flex: 1;
  min-width: 0;
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  padding-left: 20px;
  border-left: 1px solid var(--bg-divider);
}

.action-tile {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
  padding: 12px 14px;
  border: 1px solid var(--bg-divider);
  border-radius: 10px;
  background: var(--bg-container);
}

.action-kicker {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  font-weight: 700;
  color: var(--text-secondary);
}

.action-tag {
  padding: 1px 6px;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--color-primary);
  font-size: 9px;
  font-weight: 600;
}

.action-desc {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  margin: 0;
  flex: 1;
  min-height: 38px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--text-secondary);
}

.tile-btn {
  align-self: flex-start;
  margin-top: 2px;
  padding: 5px 14px;
  font-size: 11.5px;

  &:disabled {
    opacity: 0.45;
    cursor: not-allowed;
  }

  &.warm:hover {
    color: var(--orange);
    border-color: var(--orange);
  }
}

.course-empty {
  padding: 16px;

  .aly-empty {
    padding: 24px 20px;
  }
}

.skeleton-panel {
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 12px;
  min-height: 148px;
}

.sk-line {
  height: 12px;
  width: 46%;
}

.sk-title {
  height: 18px;
  width: 30%;
}

.sk-short {
  width: 22%;
}

/* ========== 快捷入口 ========== */
.quick-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
}

.quick-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 11px 13px;
  border: 1px solid var(--bg-divider);
  border-radius: 12px;
  background: var(--bg-secondary);
  color: inherit;
  font: inherit;
  text-align: left;
  transition: all 0.18s ease;

  &:hover {
    border-color: var(--accent-border);
    background: var(--bg-content);
    transform: translateY(-1px);

    .quick-icon {
      background: var(--accent-soft);
      color: var(--color-primary);
    }
  }
}

.quick-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  border-radius: 9px;
  flex-shrink: 0;
  color: var(--color-primary);
  background: var(--accent-soft);
  transition: all 0.18s ease;

  svg {
    width: 16px;
    height: 16px;
  }
}

.quick-title {
  font-size: 12.5px;
  font-weight: 700;
  color: var(--text-primary);
}

/* ========== 入场动效 ========== */
.stagger {
  animation: aly-slide-up 0.45s ease backwards;
}

/* ========== 响应式 ========== */
@media (max-width: 1120px) {
  .home-grid {
    grid-template-columns: 1fr;
  }

  .study-spine {
    height: auto;
  }
}

/* 单列区间：把热力图和周指标并排，避免整行卡片中热力图偏左留白 */
@media (min-width: 860px) and (max-width: 1120px) {
  .rhythm-panel {
    display: grid;
    grid-template-columns: minmax(0, 1.35fr) minmax(280px, 1fr);
    grid-template-rows: auto 1fr;
    column-gap: 24px;
    row-gap: 12px;
  }

  .rhythm-panel > .panel-head {
    grid-column: 1 / -1;
    margin-bottom: 0;
  }

  .heatmap-wrap {
    grid-column: 1;
    grid-row: 2;
    align-self: center;
  }

  .rhythm-body {
    grid-column: 2;
    grid-row: 2;
    justify-content: center;
    margin-top: 0;
  }
}

@media (max-width: 900px) {
  .home-page {
    padding: 24px 24px 40px;
  }

  .hero-top {
    flex-wrap: wrap;
  }

  .hero-side {
    width: 100%;
  }

  .hero-focus {
    flex: 1 1 260px;
    min-width: 0;
  }

  .practice-grid {
    grid-template-columns: 1fr;
  }

  .course-card {
    flex-direction: column;
    gap: 16px;
  }

  .course-actions {
    padding-left: 0;
    border-left: 0;
  }

  .course-summary {
    flex: none;
  }

  .quick-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 740px) {
  .home-page {
    padding: 16px 16px 32px;
  }

  .hero-card {
    --hero-pad: 18px;
    border-radius: 16px;
  }

  .hero-avatar {
    width: 48px;
    height: 48px;
    font-size: 20px;
  }

  .hero-title {
    font-size: 22px;
  }

  .hero-side {
    flex-wrap: nowrap;
  }

  .hero-focus {
    flex: 1 1 auto;
    width: auto;
    min-width: 0;
  }

  .focus-text {
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .hero-edit {
    width: 38px;
    height: auto;
    flex: 0 0 38px;
    padding: 0;
  }

  .hero-edit span {
    display: none;
  }

  .hero-metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .metric {
    border-right: none;
    border-bottom: 1px solid var(--bg-divider);
    padding: 12px 14px;

    &:nth-child(odd) {
      border-right: 1px solid var(--bg-divider);
    }

    &:nth-last-child(-n + 2) {
      border-bottom: none;
    }
  }

  .week-metrics {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

  .week-metric {
    padding: 9px 10px;
  }

  .wm-value {
    font-size: 18px;
  }

  .week-more-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .panel-head {
    flex-wrap: wrap;
  }
}

@media (max-width: 520px) {
  .course-actions {
    grid-template-columns: 1fr;
  }

  .heatmap,
  .heat-col {
    gap: 2px;
  }

  .heat-cell {
    width: 8px;
    height: 8px;
    border-radius: 2px;
  }

  .heat-legend .heat-cell {
    width: 8px;
    height: 8px;
  }
}

/* ========== 编辑弹窗 ========== */
.modal-overlay {
  position: fixed;
  inset: 0;
  z-index: 2000;
  background: rgba(0, 0, 0, 0.55);
  display: flex;
  align-items: center;
  justify-content: center;
}

.modal-panel {
  width: 440px;
  max-width: calc(100vw - 40px);
  max-height: 86vh;
  overflow-y: auto;
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-lg);
  padding: 22px 24px;
  box-shadow: var(--content-shadow);
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.modal-title {
  margin: 0;
  font-size: 16px;
  font-weight: 700;
  color: var(--text-primary);
}

.field {
  display: flex;
  flex-direction: column;
  gap: 6px;

  .field-label {
    font-size: 12px;
    font-weight: 600;
    color: var(--text-secondary);
  }

  .field-input {
    background: var(--bg-primary);
    border: 1px solid var(--bg-divider);
    border-radius: var(--radius-sm);
    padding: 8px 12px;
    font-size: 13px;
    color: var(--text-primary);
    font-family: var(--font-sans);
    outline: none;
    transition: border-color 0.2s ease;
    resize: vertical;

    &:focus {
      border-color: var(--accent-border);
    }
  }
}

.modal-footer {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  margin-top: 4px;
}
</style>
