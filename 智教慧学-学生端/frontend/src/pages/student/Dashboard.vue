<script setup lang="ts">
/**
 * 学习仪表盘 —— aly 风格重写版。
 * 功能与旧版一致：个人信息（编辑弹窗）、AI 学习分析、四学科进度与练习跳转。
 * 数据接口：/auth/me、/auth/profile、/ai/analysis/stu_analysis、
 *          /practice/questions（courses）、/learning/dashboard-progress。
 */
import { ref, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { fetchCourses, fetchDashboardNewQuestion, fetchDashboardRecordQuestion, type Course, type Question } from '@/api/practice'
import { fetchCurrentUser, updateProfile } from '@/api/auth'
import { useAuthStore } from '@/stores/auth'
import { fetchStuAnalysis, type StuAnalysisResult } from '@/api/analysis'
import { fetchDashboardProgress } from '@/api/learning'

const router = useRouter()
const authStore = useAuthStore()

// ========== 个人信息（从数据库/Store 获取） ==========
const userName = ref('加载中...')
const userEmail = ref('')
const userGender = ref<string | null>(null)
const stuLevel = ref<string | null>(null)
const userClass = ref<string | null>(null)

// 座右铭仅存前端 localStorage，不从数据库获取
const MOTTO_KEY = 'chuma_user_motto'
const motto = ref(localStorage.getItem(MOTTO_KEY) || '')

// 头像根据性别显示
const genderAvatar = computed(() => {
  if (userGender.value === '女') return '👩‍🎓'
  if (userGender.value === '男') return '👨‍🎓'
  return '🧑'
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

// ========== AI 学习分析 ==========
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
    userName.value = me.name || '未知用户'
    userEmail.value = me.email || ''
    userGender.value = me.gender || null
    stuLevel.value = me.stu_level || null
    userClass.value = me.class_name || null
    // 同步到 Store
    authStore.setUser({
      id: me.id,
      name: me.name,
      email: me.email,
      gender: me.gender,
      stu_level: me.stu_level,
      class_id: me.class_id,
      class_name: me.class_name,
      role: 'student',
    })
  } catch {
    // 接口失败时降级使用 Store 中的已有信息
    if (authStore.user) {
      userName.value = authStore.user.name
      userEmail.value = authStore.user.email || ''
      userGender.value = authStore.user.gender
      stuLevel.value = authStore.user.stu_level || null
      userClass.value = authStore.user.class_name || null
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
    stu_name: userName.value === '加载中...' ? '' : userName.value,
    stu_email: userEmail.value,
    stu_gender: userGender.value || '',
    stu_pwd: '',
    motto: motto.value,
  }
  editDialogVisible.value = true
}

const handleSaveProfile = async () => {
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
    localStorage.setItem(MOTTO_KEY, editForm.value.motto)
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

// ========== 学科卡片数据 ==========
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

// Mock 数据映射：按学科名称匹配消息文案（进度始终取真实 course_process）
const mockSubjectData: Record<string, { progress: number; latestMsg: string; recordMsg: string }> = {
  '数据结构':         { progress: 75, latestMsg: '最新：二叉树非递归遍历', recordMsg: '记录：图的连通性分析' },
  '计算机组成原理':   { progress: 35, latestMsg: '最新：Cache 组相联映射', recordMsg: '记录：浮点数 IEEE754 标准' },
  '操作系统':         { progress: 55, latestMsg: '最新：页面置换算法', recordMsg: '记录：死锁避免与银行家算法' },
  '计算机网络':       { progress: 85, latestMsg: '最新：TCP 拥塞控制状态机', recordMsg: '记录：CIDR 子网划分计算' }
}

/** 截断题目描述，保留前 maxLen 个字符 */
const truncateDesc = (desc: string, maxLen: number = 28): string => {
  if (!desc) return '暂无记录'
  return desc.length > maxLen ? desc.slice(0, maxLen) + '...' : desc
}

onMounted(async () => {
  // 并行加载用户信息和学科列表
  await loadUserInfo()

  try {
    const [courses, progressMap] = await Promise.all([fetchCourses(), fetchDashboardProgress()])
    if (courses && courses.length > 0) {
      // 先构建基础学科列表
      const baseSubjects = courses.map((course: Course) => {
        const mock = mockSubjectData[course.course_name] || { progress: 0, latestMsg: '暂无记录', recordMsg: '暂无记录' }
        // 学科进度取自 student_course_mastery.course_process（0~1），
        // 表中无该学科记录或进度为 0 时，一律默认为 0
        const rawProcess = progressMap[course.course_id]
        const progress = rawProcess != null ? Math.round(rawProcess * 100) : 0
        return {
          id: course.course_id,
          name: course.course_name,
          progress,
          latestMsg: mock.latestMsg,
          recordMsg: mock.recordMsg,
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
            s.latestMsg = '【最新】' + truncateDesc(newRes.question.question_description)
          } else {
            s.latestMsg = '【最新】暂无新题'
          }
          if (recordRes.question) {
            s.recordQuestionId = recordRes.question.question_id
            s.recordRandomIndex = recordRes.random_index
            s.recordIdList = recordRes.id_list
            s.recordMsg = '【巩固】' + truncateDesc(recordRes.question.question_description)
          } else {
            s.recordMsg = '【巩固】暂无记录'
          }
        } catch (e) {
          console.error(`获取学科 ${s.name} 的题目失败:`, e)
        }
      })
      await Promise.all(promises)
    } else {
      // 无数据时回退到静态 Mock
      subjects.value = Object.entries(mockSubjectData).map(([name, data], index) => ({
        id: index + 1,
        name,
        ...data,
        newQuestionId: null,
        recordQuestionId: null,
        newRandomIndex: -1,
        recordRandomIndex: -1,
        newIdList: [],
        recordIdList: [],
      }))
    }
  } catch (error) {
    console.error('获取学科列表失败:', error)
    ElMessage.error('获取学科列表失败，使用本地数据')
    // 接口失败时回退到静态 Mock
    subjects.value = Object.entries(mockSubjectData).map(([name, data], index) => ({
      id: index + 1,
      name,
      ...data,
      newQuestionId: null,
      recordQuestionId: null,
      newRandomIndex: -1,
      recordRandomIndex: -1,
      newIdList: [],
      recordIdList: [],
    }))
  }
})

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
</script>

<template>
  <div class="aly-page dotgrid">
    <div class="aly-container">
      <!-- 页头 -->
      <header class="page-head">
        <div>
          <h1 class="page-title">学习仪表盘</h1>
        </div>
        <button class="aly-btn-ghost" @click="openEditDialog">
          <svg viewBox="0 0 24 24" class="btn-ico"><path d="M17 3a2.83 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" /></svg>
          编辑个人信息
        </button>
      </header>

      <div class="dash-layout">
        <!-- 左列：个人信息 + AI 分析 -->
        <div class="left-col">
          <!-- 个人信息 -->
          <section class="aly-panel">
            <div class="info-row">
              <span class="avatar">{{ genderAvatar }}</span>
              <div class="info-main">
                <div class="info-name">{{ userName }} <span v-if="stuLevel" class="aly-badge" :style="{ color: ratingColor, borderColor: ratingColor }">{{ stuLevel }}</span></div>
                <div class="info-line">{{ userEmail || '—' }}</div>
                <div class="info-line muted">{{ motto || '还没有设置座右铭' }}</div>
                <div v-if="userClass" class="info-line muted">班级：{{ userClass }}</div>
              </div>
            </div>
          </section>

          <!-- AI 助学建议 -->
          <section class="aly-panel ai-panel">
            <div class="aly-section-title">AI 助学建议</div>

            <!-- 未分析 -->
            <div v-if="!analysisResult && !analysisLoading && !analysisError" class="ai-idle">
              <p class="ai-desc">基于你的知识图谱掌握度、错题记录和个人评级，AI 将生成个性化的学习分析报告。</p>
              <button class="aly-btn" @click="triggerAnalysis">开始 AI 分析</button>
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
          </section>
        </div>

        <!-- 右列：学科进度网格 -->
        <div class="right-col">
          <section v-for="subject in subjects" :key="subject.id" class="aly-panel subject-card">
            <div class="subject-head">
              <h3 class="subject-name">{{ subject.name }}</h3>
              <span class="subject-progress mono">{{ subject.progress }}%</span>
            </div>

            <!-- 进度条（aly 语言：细轨 + accent 填充） -->
            <div class="track">
              <div class="track-fill" :style="{ width: subject.progress + '%' }" />
            </div>

            <div class="action-row" :title="subject.latestMsg">
              <span class="action-text">{{ subject.latestMsg }}</span>
              <button class="aly-btn-ghost act" :disabled="!subject.newQuestionId" @click="navigateToPractice(subject, 'new')">跳转练习</button>
            </div>
            <div class="action-row" :title="subject.recordMsg">
              <span class="action-text">{{ subject.recordMsg }}</span>
              <button class="aly-btn-ghost act warm" :disabled="!subject.recordQuestionId" @click="navigateToPractice(subject, 'record')">做题记录</button>
            </div>

            <button class="aly-btn-ghost graph-btn" @click="navigateTo('/student/knowledge', subject.id)">
              {{ subject.name }} 知识图谱
            </button>
          </section>
        </div>
      </div>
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

.dash-layout {
  display: grid;
  grid-template-columns: 360px 1fr;
  gap: 16px;
  align-items: start;
}

.left-col {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

/* 个人信息 */
.info-row {
  display: flex;
  gap: 14px;
  align-items: flex-start;

  .avatar {
    font-size: 34px;
    line-height: 1;
    flex-shrink: 0;
  }

  .info-main {
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 4px;
  }

  .info-name {
    font-size: 15px;
    font-weight: 700;
    color: var(--text-primary);
    display: flex;
    align-items: center;
    gap: 8px;
  }

  .info-line {
    font-size: 12px;
    color: var(--text-secondary);
    word-break: break-all;

    &.muted {
      color: var(--text-tertiary);
    }
  }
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
  display: flex;
  flex-direction: column;
  gap: 10px;
  align-items: flex-start;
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

/* 右列学科网格 */
.right-col {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(320px, 1fr));
  gap: 16px;
}

.subject-card {
  display: flex;
  flex-direction: column;
  gap: 12px;

  .subject-head {
    display: flex;
    align-items: baseline;
    justify-content: space-between;

    .subject-name {
      margin: 0;
      font-size: 14px;
      font-weight: 700;
      color: var(--text-primary);
    }

    .subject-progress {
      font-size: 15px;
      font-weight: 700;
      color: var(--color-primary);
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

.action-row {
  display: flex;
  align-items: center;
  gap: 10px;

  .action-text {
    flex: 1;
    min-width: 0;
    font-size: 11px;
    color: var(--text-tertiary);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .act {
    flex-shrink: 0;
    padding: 4px 12px;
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

.graph-btn {
  width: 100%;
  justify-content: center;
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
  background: var(--bg-modal, #1c1e21);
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
