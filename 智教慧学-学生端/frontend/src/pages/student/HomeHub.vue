<script setup lang="ts">
/**
 * 主页 —— 工作台枢纽（aly 风格）。已合并原"学习仪表盘"页（2026-10-09）：
 * Hero（首字符头像 + 问候 + 评级 + 座右铭 + 编辑入口）→ 统计卡 →
 * 学习概览（AI 助学建议 + 学科进度与"为你推荐"/巩固跳转）→ 功能地图。
 * 统计卡全部拉真实接口取数（复习队列/卡点本/学习计划均已上线），失败安静降级为 "--"。
 */
import { ref, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { useAuthStore } from '@/stores/auth'
import { fetchDashboardProgress } from '@/api/learning'
import { fetchReviewDue, fetchStuckPoints } from '@/api/consolidation'
import { fetchCurrentPlans } from '@/api/plans'
import { fetchDailyToday, type DailyToday, type DailyCourseSnapshot } from '@/api/daily'
import { fetchLearningCalendar, fetchWeeklyReport, type LearningCalendar, type WeeklyReport } from '@/api/insights'
import { fetchCourses, fetchDashboardNewQuestion, fetchDashboardRecordQuestion, type Course } from '@/api/practice'
import { fetchCurrentUser, updateProfile } from '@/api/auth'
import { fetchStuAnalysis, type StuAnalysisResult } from '@/api/analysis'
import { learningRunsApi } from '@/api/learningRuns'
import { studyPlanApi, type CourseStatus, type StudyPlanRead } from '@/api/studyPlan'
import {
  evidenceCoverageText, formatCapturedAt, formatPercent, masteryScore,
  navigationLocation, planNextStepText, verificationCoverageText,
} from '@/features/study-plan/model'
import ShaderAmbient from '@/components/ShaderAmbient.vue'
import request from '@/utils/request'
import { accountSnapshot, accountStorageKey, isCurrentAccount } from '@/utils/accountSession'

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
const planDone = ref<number | null>(null)
const planTotal = ref<number | null>(null)
// 是否有过任何作答记录（区分提醒横幅"全部完成"与"从未开始"两态；
// 不用 avgProgress 判断——全错作答掌握度为 0，课程进度聚合也覆盖不到树外知识点）
const hasAnswerRecord = ref<boolean | null>(null)

// ========== 每日触达：今日画像 + 每日一题（接口失败安静降级不渲染该卡） ==========
const dailyToday = ref<DailyToday | null>(null)

// ========== 学习日历 + 周报（纵向触达；接口失败安静降级不渲染） ==========
const learningCalendar = ref<LearningCalendar | null>(null)
const weeklyReport = ref<WeeklyReport | null>(null)
const insightVisible = computed(() => learningCalendar.value !== null || weeklyReport.value !== null)

// ========== 课程学情 + 已确认学习路线（首页主入口；旧版分析保留在折叠区） ==========
const studyStatus = ref<CourseStatus | null>(null)
const studyPlan = ref<StudyPlanRead | null>(null)
const studyLoading = ref(false)
const studyError = ref('')
const activeStudyPlan = computed(() => studyPlan.value?.status === 'active' ? studyPlan.value : null)
const studyConclusions = computed(() => (studyStatus.value?.conclusions ?? []).slice(0, 2))
const studyNextStep = computed(() => activeStudyPlan.value?.next_step ?? null)
const studyPlanLabel = computed(() => activeStudyPlan.value
  ? `${activeStudyPlan.value.progress.completed}/${activeStudyPlan.value.progress.total} 步`
  : '尚未生成')

async function loadStudyOverview() {
  studyLoading.value = true
  studyError.value = ''
  try {
    const catalogs = await learningRunsApi.catalogs()
    const course = catalogs[0]
    if (!course) return
    const [statusResult, planResult] = await Promise.all([
      studyPlanApi.courseStatus(course.course_id),
      studyPlanApi.current(course.course_id),
    ])
    studyStatus.value = statusResult
    studyPlan.value = planResult.current
  } catch {
    studyError.value = '课程学情暂不可用，可稍后在课程学情页重试。'
  } finally {
    studyLoading.value = false
  }
}

function goStudyNext() {
  if (activeStudyPlan.value && studyNextStep.value) {
    router.push(navigationLocation(activeStudyPlan.value, studyNextStep.value))
    return
  }
  router.push('/student/study')
}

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
    return `今日 ${course.answered_today} 题 · 答对 ${course.correct_today} · 昨日 ${course.answered_yesterday} 题`
  }
  if (course.answered_yesterday > 0) {
    return `昨日 ${course.answered_yesterday} 题 · 答对 ${course.correct_yesterday}`
  }
  return '今天还没做题——从每日一题开始？'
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

const getRatingColor = (rating: string): string => {
  const key = rating.toUpperCase()
  return ratingColorMap[key] || 'var(--text-tertiary)'
}

// ========== AI 助学建议（原学习仪表盘） ==========
const analysisLoading = ref(false)
const analysisResult = ref<StuAnalysisResult | null>(null)
const analysisError = ref('')

/** 维度标签与可用性 */
const dimensionLabels = computed(() => {
  const detail = analysisResult.value?.dimensions_detail
  return [
    { key: 'level', label: '个人评级', available: !!detail?.level?.available },
    { key: 'mastery', label: '知识图谱', available: !!detail?.mastery?.available },
    { key: 'wrong', label: '错题记录', available: !!detail?.wrong_exercises?.available },
  ]
})

/** 触发 AI 分析 */
const triggerAnalysis = async () => {
  const userId = authStore.user?.id
  if (!userId) {
    ElMessage.warning('无法获取用户信息，请重新登录')
    return
  }

  analysisLoading.value = true
  analysisResult.value = null
  analysisError.value = ''

  try {
    const result = await fetchStuAnalysis(userId)
    if (result.error) {
      analysisError.value = result.error
    } else {
      analysisResult.value = result
      // 分析完成后刷新个人信息，同步展示最新评级（stu_level 已写回数据库）
      await loadUserInfo()
    }
  } catch (err: any) {
    console.error('AI 分析失败:', err)
    let msg = 'AI 分析请求失败，请稍后重试'
    const detail = err?.response?.data?.detail
    if (typeof detail === 'string') {
      msg = detail
    } else if (err?.message) {
      msg = err.message
    }
    analysisError.value = msg
  } finally {
    analysisLoading.value = false
  }
}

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
  const [graphs, progress, due, stuck, plans, answerRecords, daily, calendar, weekly] = await Promise.allSettled([
    request.get<GraphInfo[]>('/knowledge/graphs'),
    fetchDashboardProgress(),
    fetchReviewDue(),
    fetchStuckPoints(),
    fetchCurrentPlans(),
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
  if (plans.status === 'fulfilled' && Array.isArray(plans.value?.plans) && plans.value.plans.length > 0) {
    const totals = plans.value.plans.reduce(
      (acc: { done: number; total: number }, p: any) => ({
        done: acc.done + (p?.progress?.done ?? 0),
        total: acc.total + (p?.progress?.total ?? 0),
      }),
      { done: 0, total: 0 },
    )
    if (totals.total > 0) {
      planDone.value = totals.done
      planTotal.value = totals.total
      planDoneText.value = `${totals.done}/${totals.total}`
    }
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
  void loadStudyOverview()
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

const dateText = new Intl.DateTimeFormat('zh-CN', { month: 'long', day: 'numeric', weekday: 'long' }).format(new Date())

interface StatCard {
  label: string
  value: string
  icon: string
  to?: string
  nudge?: boolean
}

const stats = computed<StatCard[]>(() => [
  { label: '知识图谱', value: graphCount.value === null ? '--' : String(graphCount.value), icon: 'M5 9a2 2 0 1 0 0-4 2 2 0 0 0 0 4zm14 10a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM5 22a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM19 4a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM7 8l10 8M7 18.5 17 6' },
  { label: '学科平均进度', value: avgProgress.value === null ? '--' : `${Math.round(avgProgress.value * 100)}%`, icon: 'M3 3v18h18M7 15l4-6 3 3 5-8' },
  { label: '今日待复习', value: dueCount.value === null ? '--' : String(dueCount.value), icon: 'M21 12a9 9 0 1 1-2.64-6.36M21 3v6h-6', to: '/student/review', nudge: (dueCount.value ?? 0) > 0 },
  { label: '未解决卡点', value: openStuckCount.value === null ? '--' : String(openStuckCount.value), icon: 'M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z', to: '/student/stuck', nudge: (openStuckCount.value ?? 0) > 0 },
  { label: '学习路线', value: studyPlanLabel.value, icon: 'M8 2v4M16 2v4M3 8h18M5 4h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z', to: '/student/route', nudge: Boolean(studyNextStep.value) || ((planTotal.value ?? 0) > 0 && (planDone.value ?? 0) < (planTotal.value ?? 0)) },
  { label: '今日专注', value: todayFocusMinutes.value === null ? '--' : `${todayFocusMinutes.value} 分`, icon: 'M12 8v4l3 3M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0z' },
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
  if (activeStudyPlan.value?.next_step) {
    tasks.push({ text: `学习路线下一步：${activeStudyPlan.value.next_step.section_name}`, to: '/student/route', action: '看路线' })
  } else if ((planTotal.value ?? 0) > 0 && (planDone.value ?? 0) < (planTotal.value ?? 0)) {
    tasks.push({ text: `旧版学习计划已核销 ${planDone.value}/${planTotal.value}`, to: '/student/plan?view=plans', action: '看旧计划' })
  }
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

interface FeatureCard {
  path: string
  title: string
  icon: string
}

const featureGroups: { group: string; items: FeatureCard[] }[] = [
  {
    group: '学习主线',
    items: [
      { path: '/student/practice', title: '题目练习', icon: 'M17 3a2.83 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z' },
      { path: '/student/review', title: '今日复习', icon: 'M21 12a9 9 0 1 1-2.64-6.36M21 3v6h-6' },
      { path: '/student/study', title: '课程学情', icon: 'M3 3v18h18M7 15l4-6 3 3 5-8' },
      { path: '/student/route', title: '学习路线', icon: 'M8 2v4M16 2v4M3 8h18M5 4h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z' },
      { path: '/student/plan', title: '对话学习', icon: 'M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8z' },
      { path: '/student/plan?view=plans', title: '已有计划', icon: 'M8 2v4M16 2v4M3 8h18M5 4h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z' },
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
      <!-- Hero：头像 + 问候 + 评级 + 座右铭 + 编辑入口 -->
      <section class="hero">
        <div class="hero-glow" aria-hidden="true" />
        <!-- shader 氛围层（WebGPU；不支持/reduced-motion 时安静降级为纯 CSS hero-glow） -->
        <ShaderAmbient variant="mesh" />
        <div class="hero-row">
          <span class="hero-avatar mono">{{ avatarInitial }}</span>
          <div class="hero-main">
            <div class="hero-title-line">
              <h1 class="hero-title">{{ greeting }}，{{ userName }}</h1>
              <span v-if="stuLevel" class="rating-badge" :style="{ color: ratingColor, borderColor: ratingColor }">{{ stuLevel }}</span>
            </div>
            <p class="hero-date mono">{{ dateText }}</p>
            <p v-if="motto" class="hero-motto">"{{ motto }}"</p>
          </div>
          <button class="aly-btn-ghost hero-edit" @click="openEditDialog">
            <svg viewBox="0 0 24 24" class="btn-ico"><path d="M17 3a2.83 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" /></svg>
            编辑个人信息
          </button>
        </div>
      </section>

      <!-- 今日提醒：SM-2 到期 / 卡点 / 计划核销聚合（每日触达） -->
      <section v-if="nudgeVisible" class="daily-nudge stagger" :class="`is-${nudgeState}`">
        <div class="nudge-main">
          <span class="nudge-ico">
            <svg v-if="nudgeState === 'todo'" viewBox="0 0 24 24"><path d="M12 8v4l2.5 2.5M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" /></svg>
            <svg v-else-if="nudgeState === 'done'" viewBox="0 0 24 24"><path d="M20 6 9 17l-5-5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" /></svg>
            <svg v-else viewBox="0 0 24 24"><path d="M13 2 3 14h7l-1 8 10-12h-7l1-8z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" /></svg>
          </span>
          <span class="nudge-text">
            <template v-if="nudgeState === 'todo'">
              今日任务：{{ nudgeTasks.map((t) => t.text).join('，') }}
            </template>
            <template v-else-if="nudgeState === 'done'">今日到期任务已全部完成，保持节奏 ✓</template>
            <template v-else>今天从一道题开始吧——做完第一题，掌握度与复习计划就动起来了</template>
          </span>
        </div>
        <button class="aly-btn-ghost nudge-action" @click="router.push(nudgeState === 'guide' ? '/student/practice' : nudgeTasks[0].to)">
          {{ nudgeState === 'todo' ? nudgeTasks[0].action : nudgeState === 'done' ? '继续刷题' : '开始练习' }}
        </button>
      </section>

      <!-- 统计卡 -->
      <section class="stat-grid">
        <component
          :is="s.to ? 'button' : 'div'"
          v-for="(s, i) in stats"
          :key="s.label"
          class="stat-card stagger"
          :class="{ clickable: !!s.to, nudge: s.nudge }"
          :style="{ animationDelay: i * 0.05 + 's' }"
          @click="goStat(s)"
        >
          <div class="stat-top">
            <span class="stat-ico">
              <svg viewBox="0 0 24 24"><path :d="s.icon" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" /></svg>
            </span>
            <span class="stat-label">
              <span v-if="s.nudge" class="nudge-dot" aria-hidden="true" />
              {{ s.label }}
            </span>
          </div>
          <span class="stat-value mono">{{ s.value }}</span>
        </component>
      </section>

      <!-- 学习日历 + 周报（纵向触达；接口失败安静降级不渲染） -->
      <section v-if="insightVisible" class="section insight-section stagger">
        <div class="insight-grid">
          <div v-if="learningCalendar" class="aly-panel insight-card">
            <div class="insight-head">
              <h3 class="insight-title">学习日历</h3>
              <span class="insight-streak" :class="{ active: (learningCalendar.streak ?? 0) > 0 }">
                🔥 连续 {{ learningCalendar.streak }} 天
              </span>
            </div>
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
            <div class="heat-legend">
              <span>少</span>
              <span class="heat-cell l0" /><span class="heat-cell l1" /><span class="heat-cell l2" /><span class="heat-cell l3" />
              <span>多</span>
            </div>
          </div>
          <div v-if="weeklyReport" class="aly-panel insight-card">
            <div class="insight-head">
              <h3 class="insight-title">本周 vs 上周</h3>
              <span class="insight-week mono">自 {{ weeklyReport.week_start.slice(5) }}</span>
            </div>
            <ul class="week-rows">
              <li class="week-row">
                <span class="wr-label">做题</span>
                <span class="wr-value mono">{{ weeklyReport.this_week.answered }}</span>
                <span class="wr-last">上周 {{ weeklyReport.last_week.answered }}</span>
              </li>
              <li class="week-row">
                <span class="wr-label">正确率</span>
                <span class="wr-value mono">{{ correctRate(weeklyReport.this_week) }}</span>
                <span class="wr-last">上周 {{ correctRate(weeklyReport.last_week) }}</span>
              </li>
              <li class="week-row">
                <span class="wr-label">新掌握知识点</span>
                <span class="wr-value mono">{{ weeklyReport.this_week.mastered_nodes }}</span>
                <span class="wr-last">上周 {{ weeklyReport.last_week.mastered_nodes }}</span>
              </li>
              <li class="week-row">
                <span class="wr-label">卡点解决</span>
                <span class="wr-value mono">{{ weeklyReport.this_week.stuck_resolved }}</span>
                <span class="wr-last">上周 {{ weeklyReport.last_week.stuck_resolved }}</span>
              </li>
              <li class="week-row">
                <span class="wr-label">复习完成</span>
                <span class="wr-value mono">{{ weeklyReport.this_week.review_done }}</span>
                <span class="wr-last">上周 {{ weeklyReport.last_week.review_done }}</span>
              </li>
              <li class="week-row">
                <span class="wr-label">学习时长</span>
                <span class="wr-value mono">{{ weeklyReport.this_week.minutes }} 分</span>
                <span class="wr-last">上周 {{ weeklyReport.last_week.minutes }} 分</span>
              </li>
            </ul>
            <p class="insight-note">"新掌握"为练过且当前已掌握的近似口径；复习完成自流水上线起统计；时长为页面可见时长近似</p>
          </div>
        </div>
      </section>

      <!-- 今日画像 + 每日一题（每日触达定时任务；数据缺失/接口失败安静降级不渲染） -->
      <section v-if="dailyVisible" class="section">
        <div class="aly-section-title">今日画像</div>
        <div class="daily-grid">
          <div v-for="course in dailyToday!.profile?.courses ?? []" :key="course.course_id" class="aly-panel daily-card">
            <div class="daily-head">
              <h3 class="daily-course">{{ course.course_name }}</h3>
              <span v-if="course.mastery_avg !== null" class="daily-mastery mono">掌握 {{ Math.round(course.mastery_avg * 100) }}%</span>
            </div>
            <p class="daily-yesterday">{{ dailyPracticeLine(course) }}</p>
            <div v-if="course.weak_top.length" class="daily-weak">
              <span class="daily-weak-label">薄弱知识点</span>
              <div class="daily-chips">
                <button
                  v-for="w in course.weak_top"
                  :key="w.node"
                  class="daily-chip"
                  :title="`掌握 ${Math.round(w.mastery * 100)}%——点击去练这个知识点`"
                  @click="practiceWeakNode(course.course_id, w.node)"
                >{{ w.node }} · {{ Math.round(w.mastery * 100) }}%</button>
              </div>
            </div>
          </div>

          <!-- 每日一题（当日固定一题，答完显示已完成态） -->
          <div v-if="dailyToday!.question" class="aly-panel daily-card daily-qcard">
            <div class="daily-head">
              <h3 class="daily-course">每日一题</h3>
              <span class="daily-qtag">{{ dailyToday!.question.question_type }} · 难度 {{ dailyToday!.question.question_difficulty }}</span>
            </div>
            <p class="daily-qdesc">{{ truncateDesc(dailyToday!.question.question_description, 64) }}</p>
            <div class="daily-qactions">
              <button
                v-if="!dailyToday!.question.answered_today"
                class="aly-btn daily-qbtn"
                @click="goDailyQuestion(dailyToday!.question!.question_id, dailyToday!.question!.course_id)"
              >去答今天的题</button>
              <template v-else>
                <span class="daily-done">今日已完成 ✓</span>
                <button
                  v-if="dailyToday!.question.kg_node_name"
                  class="aly-btn-ghost daily-qbtn"
                  title="从题库再抽一道同知识点的题"
                  @click="practiceWeakNode(dailyToday!.question!.course_id, dailyToday!.question!.kg_node_name!)"
                >再来一道同考点</button>
              </template>
            </div>
          </div>
        </div>
      </section>

      <!-- 学习概览（原学习仪表盘）：学科进度为主内容，AI 助学建议收为右侧栏 -->
      <section class="section">
        <div class="aly-section-title">学习概览</div>
        <div class="dash-layout">
          <!-- 主列：学科进度网格 -->
          <div class="main-col">
            <!-- 加载中 -->
            <section v-if="subjectsLoading" class="aly-panel subject-card">
              <div class="aly-empty"><span>正在加载学科数据…</span></div>
            </section>
            <!-- 加载失败 -->
            <section v-else-if="subjectsError" class="aly-panel subject-card">
              <div class="aly-empty">
                <span>学科数据加载失败</span>
                <button class="aly-btn-ghost" style="margin-top: 10px" @click="loadSubjects()">重试</button>
              </div>
            </section>
            <!-- 冷启动空态：无课程 -->
            <section v-else-if="!subjects.length" class="aly-panel subject-card">
              <div class="aly-empty">
                <span>还没有学科课程——先在知识库建立基准图谱并绑定课程</span>
                <button class="aly-btn-ghost" style="margin-top: 10px" @click="navigateTo('/student/library')">去知识库</button>
              </div>
            </section>
            <section v-for="subject in subjects" :key="subject.id" class="aly-panel subject-card">
              <!-- 左：课程与进度摘要（大号进度数字做视觉锚点） -->
              <div class="subject-summary">
                <div class="subject-head">
                  <h3 class="subject-name">{{ subject.name }}</h3>
                  <button class="aly-btn-ghost graph-link" @click="navigateTo('/student/knowledge', subject.id)">知识图谱</button>
                </div>
                <div class="progress-row">
                  <span class="subject-progress mono">{{ subject.progress }}<small>%</small></span>
                  <span class="progress-label">课程进度</span>
                </div>
                <div class="track">
                  <div class="track-fill" :style="{ width: subject.progress + '%' }" />
                </div>
              </div>

              <!-- 右：为你推荐 / 巩固磁贴 -->
              <div class="subject-actions">
                <div class="action-tile" :title="subject.latestMsg">
                  <span class="action-label">为你推荐 · 薄弱优先</span>
                  <span class="action-desc">{{ subject.latestMsg || '暂无未做的新题' }}</span>
                  <button class="aly-btn tile-btn" :disabled="!subject.newQuestionId" title="按你的掌握度推荐——薄弱知识点的题优先（未做过的新题）" @click="navigateToPractice(subject, 'new')">去练习</button>
                </div>
                <div class="action-tile" :title="subject.recordMsg">
                  <span class="action-label">巩固</span>
                  <span class="action-desc">{{ subject.recordMsg || '暂无记录' }}</span>
                  <button class="aly-btn-ghost tile-btn warm" :disabled="!subject.recordQuestionId" @click="navigateToPractice(subject, 'record')">做题记录</button>
                </div>
              </div>
            </section>
          </div>

          <!-- 侧栏：课程学情 + 已确认路线；旧版 AI 分析折叠保留 -->
          <div class="side-col">
            <section class="aly-panel study-overview-panel">
              <div class="study-overview-head">
                <div>
                  <div class="aly-section-title">课程学情</div>
                  <p v-if="studyStatus" class="study-overview-sub mono">
                    采集于 {{ formatCapturedAt(studyStatus.captured_at) }} · {{ studyStatus.window_days }} 天窗口
                  </p>
                </div>
                <button class="aly-btn-ghost" @click="router.push('/student/study')">完整学情</button>
              </div>

              <div v-if="studyLoading && !studyStatus" class="study-overview-state">正在读取课程学情…</div>
              <div v-else-if="studyError" class="study-overview-state" role="alert">{{ studyError }}</div>
              <template v-else-if="studyStatus">
                <ul class="study-conclusion-list">
                  <li v-for="(item, index) in studyConclusions" :key="index">{{ item }}</li>
                  <li v-if="!studyConclusions.length">{{ studyStatus.message }}</li>
                </ul>
                <div v-if="studyStatus.learner" class="study-metric-row">
                  <span>{{ evidenceCoverageText(studyStatus.learner) }}</span>
                  <span>{{ verificationCoverageText(studyStatus.learner) }}</span>
                  <span>掌握度 {{ masteryScore(studyStatus.learner.average_mastery) }}</span>
                  <span>近期正确率 {{ formatPercent(studyStatus.learner.recent_accuracy) }}</span>
                </div>
                <button class="aly-btn study-detail-btn" @click="router.push('/student/study')">查看完整学情</button>
              </template>
            </section>

            <section class="aly-panel study-route-panel">
              <div class="study-overview-head">
                <div>
                  <div class="aly-section-title">学习路线</div>
                  <p class="study-overview-sub">只负责先学什么、每周怎么排</p>
                </div>
                <button class="aly-btn-ghost" @click="router.push('/student/route')">完整路线</button>
              </div>
              <template v-if="activeStudyPlan">
                <div class="study-route-head">
                  <span>本周路线</span>
                  <span class="mono">{{ studyPlanLabel }}</span>
                </div>
                <p class="study-route-next">{{ planNextStepText(activeStudyPlan) }}</p>
                <div class="study-route-actions">
                  <button class="aly-btn" @click="goStudyNext">
                    {{ studyNextStep ? '继续路线下一步' : '查看学习路线' }}
                  </button>
                  <button class="aly-btn-ghost" @click="router.push('/student/route')">看完整路线</button>
                </div>
              </template>
              <template v-else>
                <p class="study-route-next">还没有确认学习路线。先看学情，再生成一条可确认的导航。</p>
                <button class="aly-btn" @click="router.push('/student/route')">生成学习路线</button>
              </template>
            </section>

              <details class="legacy-analysis">
                <summary>旧版 AI 分析（历史，仅供参考）</summary>
                <div class="ai-panel legacy-ai">
                  <div class="aly-section-title">AI 助学建议</div>

                  <!-- 未分析：维度预览 + 通栏按钮（撑起面板，不留大片空白） -->
                  <div v-if="!analysisResult && !analysisLoading && !analysisError" class="ai-idle">
                    <p class="ai-desc">综合以下三个维度，生成你的专属学习分析报告：</p>
                    <div class="dim-preview">
                      <span class="aly-badge">个人评级</span>
                      <span class="aly-badge">知识图谱掌握</span>
                      <span class="aly-badge">错题记录</span>
                    </div>
                    <button class="aly-btn ai-cta" @click="triggerAnalysis">开始 AI 分析</button>
                  </div>

                  <!-- 加载中 -->
                  <div v-if="analysisLoading" class="ai-loading">
                    <span class="spinner" />
                    <p class="ai-desc">AI 正在分析你的学习数据...</p>
                    <p class="ai-sub">正在综合评估知识图谱、错题记录与个人评级</p>
                  </div>

                  <!-- 出错 -->
                  <div v-if="analysisError && !analysisLoading" class="ai-error">
                    <p class="ai-err-text">{{ analysisError }}</p>
                    <button class="aly-btn-ghost" @click="triggerAnalysis">重试</button>
                  </div>

                  <!-- 结果 -->
                  <div v-if="analysisResult && !analysisLoading" class="ai-result">
                    <div class="rating-row">
                      <span class="rating-label">综合评级</span>
                      <span class="rating-value" :style="{ color: getRatingColor(analysisResult.analysis?.comprehensive_rating || '') }">
                        {{ analysisResult.analysis?.comprehensive_rating || 'N/A' }}
                      </span>
                      <button class="aly-btn-ghost re-run" @click="triggerAnalysis">重新分析</button>
                    </div>

                    <div class="dim-row">
                      <span
                        v-for="dim in dimensionLabels"
                        :key="dim.key"
                        class="aly-badge"
                        :class="dim.available ? 'aly-badge-green' : 'aly-badge-orange'"
                      >
                        {{ dim.label }}
                      </span>
                    </div>

                    <div v-if="analysisResult.analysis" class="ai-sections">
                      <div class="ai-section">
                        <h4 class="ai-sec-title">总体概述</h4>
                        <p class="ai-sec-text">{{ analysisResult.analysis.summary }}</p>
                      </div>
                      <div class="ai-section">
                        <h4 class="ai-sec-title">薄弱环节</h4>
                        <p class="ai-sec-text">{{ analysisResult.analysis.weakness_analysis }}</p>
                      </div>
                      <div class="ai-section">
                        <h4 class="ai-sec-title">改进建议</h4>
                        <p class="ai-sec-text">{{ analysisResult.analysis.improvement_suggestions }}</p>
                      </div>
                      <div v-if="analysisResult.analysis.priority_focus?.length" class="ai-section">
                        <h4 class="ai-sec-title">优先攻克知识点</h4>
                        <div class="chip-list">
                          <span v-for="(item, idx) in analysisResult.analysis.priority_focus" :key="idx" class="aly-badge aly-badge-accent chip">
                            {{ idx + 1 }}. {{ item }}
                          </span>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              </details>
          </div>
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
            <button class="aly-btn-ghost" @click="editDialogVisible = false">取消</button>
            <button class="aly-btn" :disabled="saving" @click="handleSaveProfile">{{ saving ? '保存中…' : '保存' }}</button>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<style scoped lang="scss">
.btn-ico {
  width: 14px;
  height: 14px;
}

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

  .hero-row {
    position: relative;
    display: flex;
    align-items: center;
    gap: 16px;
  }

  /* 姓名首字符圆徽（替换原 emoji 头像）：品牌粉渐变底 + 白字 */
  .hero-avatar {
    width: 58px;
    height: 58px;
    border-radius: 50%;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    font-size: 25px;
    font-weight: 800;
    color: #fff;
    background: linear-gradient(135deg, var(--color-primary), color-mix(in srgb, var(--color-primary) 58%, #1c1e21));
    border: 2px solid rgba(255, 255, 255, 0.55);
    box-shadow: 0 6px 18px var(--accent-glow);
    flex-shrink: 0;
  }

  .hero-main {
    min-width: 0;
    flex: 1;
  }

  .hero-title-line {
    display: flex;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
  }

  .hero-title {
    position: relative;
    margin: 0;
    font-size: 24px;
    font-weight: 700;
    color: var(--text-primary);
  }

  .rating-badge {
    font-size: 12px;
    font-weight: 700;
    border: 1px solid;
    border-radius: 999px;
    padding: 1px 10px;
    background: var(--bg-secondary);
  }

  .hero-date {
    position: relative;
    margin: 6px 0 0;
    font-size: 12px;
    color: var(--text-tertiary);
  }

  .hero-motto {
    position: relative;
    margin: 4px 0 0;
    font-size: 12px;
    color: var(--text-secondary);
  }

  .hero-edit {
    flex-shrink: 0;
  }
}

/* 统计卡 */
.stat-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
  gap: 14px;
  margin-top: 18px;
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

  &.clickable {
    cursor: pointer;
    text-align: left;
    font: inherit;
    color: inherit;
  }

  // 提醒态：有到期任务时品牌粉描边常驻 + 标签旁粉点（每日触达）
  &.nudge {
    border-color: var(--accent-border);

    .stat-value {
      color: var(--color-primary);
    }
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

.nudge-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--color-primary);
  flex-shrink: 0;
}

// ── 学习日历 + 周报（纵向触达） ──
.insight-grid {
  display: grid;
  grid-template-columns: minmax(0, 2fr) minmax(0, 1fr);
  gap: 16px;

  @media (max-width: 900px) {
    grid-template-columns: 1fr;
  }
}

.insight-card {
  padding: 18px 20px;
  display: flex;
  flex-direction: column;
  gap: 12px;
  /* 两卡等高拉伸（dash-layout 同纪律）：日历卡内容不足时垂直居中不留底部的空白 */
  justify-content: center;
}

.insight-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
}

.insight-title {
  margin: 0;
  font-size: 14px;
  font-weight: 700;
  color: var(--text-primary);
}

.insight-streak {
  font-size: 11px;
  color: var(--text-tertiary);

  &.active {
    color: var(--color-primary);
    font-weight: 700;
  }
}

.insight-week {
  font-size: 11px;
  color: var(--text-tertiary);
}

.heatmap {
  display: flex;
  gap: 4px;
  flex: 1;
  align-content: center;
}

/* 列均分卡片宽度，格子按列宽取正方形——26 周铺满整卡不留右侧空白 */
.heat-col {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.heat-cell {
  width: 11px;
  height: 11px;
  border-radius: 3px;
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  flex-shrink: 0;

  &.l1 { background: rgba(244, 114, 182, 0.30); border-color: transparent; }
  &.l2 { background: rgba(244, 114, 182, 0.55); border-color: transparent; }
  &.l3 { background: rgba(244, 114, 182, 0.90); border-color: transparent; }
}

/* 热力图内的格子放大为弹性格（图例的格子保持 11px 基准） */
.heatmap .heat-cell {
  width: 100%;
  height: auto;
  aspect-ratio: 1 / 1;
}

.heat-legend {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 10px;
  color: var(--text-tertiary);
}

.week-rows {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  flex: 1;
}

.week-row {
  display: flex;
  align-items: baseline;
  gap: 10px;
  padding: 8px 0;
  border-bottom: 1px dashed var(--bg-divider);
  font-size: 12px;

  &:last-child { border-bottom: none; }

  .wr-label { color: var(--text-secondary); flex: 1; }
  .wr-value { font-size: 15px; font-weight: 700; color: var(--text-primary); }
  .wr-last { font-size: 10px; color: var(--text-tertiary); }
}

.insight-note {
  margin: 0;
  font-size: 10px;
  color: var(--text-tertiary);
  line-height: 1.6;
}

// 今日提醒横幅：todo 品牌粉强调 / done 绿色安静 / guide 中性引导
.daily-nudge {
  margin-top: 18px;
  padding: 14px 18px;
  border-radius: var(--radius-md);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  border: 1px solid var(--border-color);
  background: var(--bg-secondary);

  .nudge-main {
    display: flex;
    align-items: center;
    gap: 12px;
    min-width: 0;
  }

  .nudge-ico {
    width: 34px;
    height: 34px;
    border-radius: var(--radius-sm);
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;

    svg {
      width: 18px;
      height: 18px;
    }
  }

  .nudge-text {
    font-size: 14px;
    font-weight: 600;
    color: var(--text-primary);
  }

  .nudge-action {
    flex-shrink: 0;
  }

  &.is-todo {
    border-color: var(--accent-border);
    background: var(--accent-soft);

    .nudge-ico {
      color: var(--color-primary);
      background: var(--bg-secondary);
    }

    .nudge-action {
      border-color: var(--accent-border);
      color: var(--color-primary);
    }
  }

  &.is-done {
    .nudge-ico {
      color: var(--el-color-success);
      background: var(--bg-content);
    }

    .nudge-text {
      color: var(--text-secondary);
      font-weight: 500;
    }
  }

  &.is-guide {
    .nudge-ico {
      color: var(--text-secondary);
      background: var(--bg-content);
    }

    .nudge-text {
      color: var(--text-secondary);
      font-weight: 500;
    }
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

/* 今日画像 + 每日一题（每日触达）：课程画像卡与一题卡同排，窄屏堆叠 */
.daily-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
  gap: 14px;
}

.daily-card {
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.daily-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
}

.daily-course {
  font-size: 14px;
  font-weight: 700;
  color: var(--text-primary);
}

.daily-mastery {
  font-size: 12px;
  color: var(--accent, var(--color-primary));
}

.daily-yesterday {
  font-size: 12px;
  color: var(--text-tertiary);
}

.daily-weak {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.daily-weak-label {
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.06em;
  color: var(--text-tertiary);
}

.daily-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.daily-chip {
  font-size: 12px;
  padding: 4px 10px;
  border-radius: 999px;
  border: 1px solid var(--bg-divider);
  background: var(--bg-secondary);
  color: var(--text-secondary);
  cursor: pointer;
  transition: all 0.15s ease;
}

.daily-chip:hover {
  background: var(--accent-soft);
  border-color: var(--accent, var(--color-primary));
  color: var(--text-primary);
}

.daily-qcard {
  border-color: var(--accent, var(--color-primary));
}

.daily-qtag {
  font-size: 11px;
  color: var(--text-tertiary);
  white-space: nowrap;
}

.daily-qdesc {
  font-size: 13px;
  color: var(--text-secondary);
  line-height: 1.6;
  flex: 1;
}

.daily-qbtn {
  align-self: flex-start;
}

.daily-qactions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.daily-done {
  font-size: 13px;
  color: var(--green, #45d09e);
  font-weight: 600;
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

/* 学习概览（原学习仪表盘）：学科进度为主内容列，AI 建议收为右侧栏；窄屏收单列。
   不设 align-items:start——两栏面板等高（拉伸对齐）更整齐 */
.dash-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 420px;
  gap: 16px;
  margin-top: 14px;
}

@media (max-width: 1100px) {
  .dash-layout {
    grid-template-columns: 1fr;
  }
}

.main-col {
  /* auto-fit：空轨道折叠——单课程时卡片占满整行（auto-fill 会预留空轨道造成大片留白） */
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
  gap: 16px;
  align-items: stretch;
}

/* AI 助学建议 */
.ai-panel {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.ai-idle,
.ai-loading,
.ai-error {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 10px;
  align-items: flex-start;
  justify-content: center;
}

/* 未分析态：维度预览 + 通栏按钮（按钮贴面板底部，内容垂直居中不留头重脚轻空白） */
.dim-preview {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}

.ai-cta {
  width: 100%;
  justify-content: center;
  margin-top: auto;
}

.ai-desc {
  font-size: 12px;
  color: var(--text-secondary);
  line-height: 1.7;
  margin: 0;
}

.ai-sub {
  font-size: 11px;
  color: var(--text-tertiary);
  margin: 0;
}

.spinner {
  width: 22px;
  height: 22px;
  border-radius: 50%;
  border: 2px solid var(--bg-divider);
  border-top-color: var(--color-primary);
  animation: spin 0.9s linear infinite;
}

@keyframes spin {
  to { transform: rotate(360deg); }
}

.ai-error .ai-err-text {
  font-size: 12px;
  color: var(--orange);
  margin: 0;
}

.ai-result {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.rating-row {
  display: flex;
  align-items: center;
  gap: 10px;

  .rating-label {
    font-size: 12px;
    color: var(--text-tertiary);
  }

  .rating-value {
    font-size: 18px;
    font-weight: 700;
  }

  .re-run {
    margin-left: auto;
    padding: 4px 12px;
    font-size: 11px;
  }
}

.dim-row {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}

.ai-sections {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.ai-section {
  .ai-sec-title {
    margin: 0 0 4px;
    font-size: 12px;
    font-weight: 700;
    color: var(--text-primary);
  }

  .ai-sec-text {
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

/* 侧栏 AI 建议（面板拉伸到与主列等高） */
.side-col {
  display: flex;
  flex-direction: column;
  gap: 16px;

  .ai-panel {
    flex: 1;
  }
}

/* 课程学情 + 学习路线：首页主入口 */
.study-overview-panel {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.study-overview-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
}

.study-overview-sub {
  margin: 4px 0 0;
  font-size: 10px;
  color: var(--text-tertiary);
}

.study-overview-state {
  font-size: 12px;
  color: var(--text-secondary);
  line-height: 1.7;
}

.study-conclusion-list {
  margin: 0;
  padding-left: 16px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.study-conclusion-list li {
  font-size: 11px;
  line-height: 1.65;
  color: var(--text-secondary);
}

.study-metric-row {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  font-size: 10px;
  color: var(--text-tertiary);
}

.study-metric-row span {
  padding: 2px 7px;
  border-radius: 999px;
  background: var(--bg-content);
  border: 1px solid var(--bg-divider);
}

.study-detail-btn {
  align-self: flex-start;
}

.study-route-panel {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.study-route-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  font-size: 11px;
  font-weight: 700;
  color: var(--text-primary);
}

.study-route-next {
  margin: 0;
  font-size: 12px;
  line-height: 1.6;
  color: var(--text-secondary);
}

.study-route-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

@media (max-width: 520px) {
  .study-overview-head {
    flex-direction: column;
    align-items: stretch;
  }

  .study-detail-btn,
  .study-route-actions .aly-btn,
  .study-route-actions .aly-btn-ghost {
    width: 100%;
  }

  .study-metric-row span {
    flex: 1 1 100%;
  }
}

.legacy-analysis {
  border-top: 1px dashed var(--bg-divider);
  padding-top: 10px;

  summary {
    cursor: pointer;
    font-size: 11px;
    color: var(--text-tertiary);
  }

  .legacy-ai {
    margin-top: 10px;
  }
}

/* 学科卡：横向 dashboard 条——左摘要（大号进度数字做锚点）+ 右双磁贴，宽度被内容填满 */
.subject-card {
  display: flex;
  gap: 18px;
  align-items: stretch;

  .subject-summary {
    flex: 0 0 230px;
    display: flex;
    flex-direction: column;
    gap: 10px;
  }

  .subject-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;

    .subject-name {
      margin: 0;
      font-size: 14px;
      font-weight: 700;
      color: var(--text-primary);
    }

    .graph-link {
      padding: 3px 12px;
      font-size: 11px;
    }
  }

  .progress-row {
    display: flex;
    align-items: baseline;
    gap: 8px;
    margin-top: 2px;

    .subject-progress {
      font-size: 34px;
      font-weight: 800;
      line-height: 1;
      color: var(--color-primary);

      small {
        font-size: 15px;
        font-weight: 700;
        margin-left: 1px;
      }
    }

    .progress-label {
      font-size: 11px;
      color: var(--text-tertiary);
    }
  }

  .track {
    margin-top: auto; // 进度条贴摘要块底部
  }

  .subject-actions {
    flex: 1;
    min-width: 0;
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 12px;
    border-left: 1px solid var(--bg-divider);
    padding-left: 18px;
  }
}

@media (max-width: 760px) {
  .subject-card {
    flex-direction: column;

    .subject-actions {
      border-left: none;
      padding-left: 0;
    }
  }
}

.track {
  height: 6px;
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

/* 双磁贴：为你推荐 / 巩固（宽卡下填充横向空间，窄卡自动换行） */
.subject-actions {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: 10px;
}

.action-tile {
  display: flex;
  flex-direction: column;
  gap: 6px;
  background: var(--bg-content);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-sm);
  padding: 12px 14px;
  min-width: 0;

  .action-label {
    font-size: 11px;
    font-weight: 700;
    color: var(--color-primary);
  }

  .action-desc {
    font-size: 12px;
    color: var(--text-secondary);
    line-height: 1.6;
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
    min-height: 38px;
  }

  .tile-btn {
    align-self: flex-start;
    margin-top: 2px;
    padding: 4px 14px;
    font-size: 11px;

    &:disabled {
      opacity: 0.45;
      cursor: not-allowed;
    }

    &.warm:hover {
      color: var(--orange);
      border-color: var(--orange);
    }
  }
}

/* 编辑弹窗（aly 自绘） */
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
