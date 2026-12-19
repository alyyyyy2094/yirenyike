<template>
  <div class="aly-page practice-page">
    <header class="course-heading practice-heading">
      <h1>{{ isFlowMode ? '刷题练习' : '题目练习' }}</h1>
      <div class="practice-tools">
        <button type="button" class="aly-btn-ghost" aria-controls="practice-help" :aria-expanded="showHelp" @click="showHelp = !showHelp">
          {{ showHelp ? '收起 AI 辅导' : '展开 AI 辅导' }}
        </button>
        <RouterLink class="aly-btn-ghost" :to="STUDENT_PRACTICE">练习首页</RouterLink>
      </div>
    </header>
    <SkillPathProgress :revision="skillRevision" :busy="submitting || flowLoading" :can-continue="isAnswerSubmitted || (flowExhausted && (flowStats?.total ?? 0) > 0)"
      @continue="continueSkillPractice" />
    <div class="practice-layout">
      <!-- 左侧面板：题目与答案 (同一个大框，内部独立滚动；未提交答题区为主，提交后答案区为主) -->
      <div class="left-panel glass-card">
        <!-- 上半部分：题目与答题区 -->
        <!-- 加载骨架 -->
        <div class="section-container" v-if="loading">
          <div class="question-header"><h3 class="title-red">题目</h3></div>
          <div class="aly-empty"><span>正在加载题目…</span></div>
        </div>
        <!-- 普通模式拉题失败 -->
        <div class="section-container" v-else-if="loadError">
          <div class="question-header"><h3 class="title-red">题目加载失败</h3></div>
          <div class="aly-empty">
            <span>获取题目失败——网络或服务异常</span>
            <button class="aly-btn-ghost" style="margin-top: 10px" @click="retryLoad">重试</button>
          </div>
        </div>
        <!-- 刷题流抽题失败 -->
        <div class="section-container" v-else-if="isFlowMode && flowLoadError && !currentQuestion">
          <div class="question-header"><h3 class="title-red">抽题失败</h3></div>
          <div class="aly-empty">
            <span>随机抽题失败——网络或服务异常</span>
            <button class="aly-btn-ghost" style="margin-top: 10px" @click="retryLoad">重试</button>
          </div>
        </div>
        <div class="section-container" :class="isAnswerSubmitted ? 'answer-focus' : 'question-focus'" v-else-if="currentQuestion">
          <div class="question-header">
            <h3 class="title-red">题目<template v-if="!isFlowMode"> ({{ cachedIdList.length > 0 ? cachedIndex + 1 : currentIndex + 1 }} / {{ cachedIdList.length > 0 ? cachedIdList.length : questions.length }})</template>：</h3>
            <!-- 题型与难度徽标（作答前即可见，不影响防剧透——考点才剧透） -->
            <el-tag size="small" effect="plain" class="q-meta-tag">{{ questionTypeLabel(currentQuestion.question_type) }}</el-tag>
            <el-tag size="small" type="info" effect="plain" class="q-meta-tag">难度 {{ currentQuestion.question_difficulty }}/5</el-tag>
            <!-- 刷题流：考点默认折叠（防剧透），提交判分后自动展开 -->
            <template v-if="isFlowMode">
              <el-tag
                size="small"
                :type="showKnowledge ? 'warning' : 'info'"
                effect="plain"
                class="flow-knowledge-tag"
                @click="showKnowledge = !showKnowledge"
              >
                {{ showKnowledge
                  ? `考点：${currentQuestion.kg_node_name || '未挂接知识点'}`
                  : '考点：点击展开' }}
              </el-tag>
              <span v-if="flowStats" class="flow-stats mono">
                〔{{ flowScopeLabel }}〕未做 {{ flowStats.untouched }} · 错题 {{ flowStats.wrong }}<template v-if="flowStats.skipped"> · 跳过 {{ flowStats.skipped }}</template> · 已掌握 {{ flowStats.done_right }} / 共 {{ flowStats.total }}
              </span>
              <div class="question-actions">
                <template v-if="isAnswerSubmitted">
                  <!-- 提交后动作条放题头：始终可见可点（原在解析尾部，长解析要滚很久） -->
                  <el-button size="small" type="primary" :loading="flowLoading" @click="loadFlowQuestion(currentQuestion.question_id)">下一题</el-button>
                  <el-button size="small" type="success" plain @click="flowSimilar">相似题</el-button>
                </template>
                <el-button size="small" type="info" plain @click="goBack">{{ skillGoal ? '返回技能树' : '退出刷题' }}</el-button>
              </div>
            </template>
            <template v-else>
              <el-tag v-if="practiceNodeName" size="small" type="info" effect="plain">
                知识点：{{ practiceNodeName }}
              </el-tag>
              <div class="question-actions">
                <el-button size="small" type="info" plain @click="prevQuestion" :disabled="cachedIdList.length > 0 ? cachedIndex === 0 : currentIndex === 0">上一题</el-button>
                <el-button size="small" type="info" plain @click="nextQuestion" :disabled="cachedIdList.length > 0 ? cachedIndex === cachedIdList.length - 1 : currentIndex === questions.length - 1">下一题</el-button>
                <el-button size="small" type="info" plain @click="goBack">返回上一级</el-button>
              </div>
            </template>
          </div>
          <div class="scroll-area relative-area">
            <div :key="currentQuestion.question_id" class="stem-content" v-html="renderMathText(currentQuestion.question_description)"></div>
            
            <div class="answer-area">
              <div class="flex justify-between items-center mb-3">
                <h4 class="title-red answer-title mb-0">答题区：</h4>
                <div class="answer-head-actions">
                  <el-button v-if="isFlowMode && !isAnswerSubmitted" size="small" text type="info" :disabled="flowLoading || submitting" @click="skipFlowQuestion">暂时跳过</el-button>
                  <el-button v-if="isFlowMode && !isAnswerSubmitted" size="small" text @click="viewHint">先看提示</el-button>
                  <el-button
                    type="primary"
                    size="small"
                    @click="submitAnswer"
                    :loading="submitting"
                    :disabled="submitting || isAnswerSubmitted || (!userAnswer && userAnswerArray.length === 0 && !isFillAnswerReady)"
                  >
                    {{ isAnswerSubmitted ? '已提交' : '提交答案' }}
                  </el-button>
                </div>
              </div>

              <!-- 提交后即时判定横幅：客观题对/错，主观题得分 -->
              <div v-if="isAnswerSubmitted && lastRecord" class="verdict-banner" :class="verdictClass">
                <!-- 高光微光层（WebGPU；连对里程碑扫光 / 破档星芒，平时待命不渲染） -->
                <ShaderAmbient variant="leak" :active="flashLeak" />
                <ShaderAmbient variant="sparkle" :active="flashSparkle" />
                <span class="verdict-icon">{{ verdictClass === 'correct' ? '✓' : verdictClass === 'wrong' ? '✗' : '≈' }}</span>
                <span class="verdict-text">{{ verdictText }}</span>
                <span class="verdict-sub">{{ verdictSub }}</span>
                <transition name="milestone-fade">
                  <span v-if="milestoneNote" class="milestone-note">{{ milestoneNote }}</span>
                </transition>
              </div>

              <LearningReceiptNotice :receipt="receiptNotice" :busy="receiptBusy" @recover="recoverPracticeReceipt" />
              <MisconceptionFeedbackCard
                v-if="misconceptionCandidates.length || matchMessage"
                :candidates="misconceptionCandidates"
                :message="matchMessage"
                :method="misconceptionMethod"
                :course-id="currentQuestion?.course_id ?? null"
                :kg-id="currentQuestion?.kg_id ?? null"
                :kg-node-uid="currentQuestion?.kg_node_uid ?? null"
                :kg-node-name="currentQuestion?.kg_node_name ?? null"
              />
              
              <!-- 单选题 -->
              <div v-if="currentQuestion.question_type === 'single_choice' || currentQuestion.question_type === 'choice'">
                <el-radio-group v-model="userAnswer" class="custom-radio-group" :disabled="isAnswerSubmitted">
                  <el-radio v-for="opt in parsedOptions" :key="opt.label" :value="opt.label">
                    {{ opt.label }}. <span v-html="renderMathText(opt.text)"></span>
                  </el-radio>
                </el-radio-group>
              </div>
              
              <!-- 多选题 -->
              <div v-else-if="currentQuestion.question_type === 'multiple_choice'">
                <el-checkbox-group v-model="userAnswerArray" class="custom-checkbox-group" :disabled="isAnswerSubmitted">
                  <el-checkbox v-for="opt in parsedOptions" :key="opt.label" :value="opt.label">
                    {{ opt.label }}. <span v-html="renderMathText(opt.text)"></span>
                  </el-checkbox>
                </el-checkbox-group>
              </div>
              
              <!-- 判断题 -->
              <div v-else-if="currentQuestion.question_type === 'true_false'">
                <el-radio-group v-model="userAnswer" :disabled="isAnswerSubmitted">
                  <el-radio value="true">正确</el-radio>
                  <el-radio value="false">错误</el-radio>
                </el-radio-group>
              </div>
              
              <!-- 填空题：按空作答（判分口径 = 英文逗号分空，空数以标准答案为准） -->
              <div v-else-if="isFillBlank" class="fill-blank-group">
                <div v-for="i in fillBlankCount" :key="i" class="fill-blank-row">
                  <span class="fill-blank-label mono">第 {{ i }} 空</span>
                  <el-input
                    v-model="fillAnswers[i - 1]"
                    :disabled="isAnswerSubmitted"
                    placeholder="填入答案"
                  />
                </div>
              </div>

              <!-- 简答题：手写作答拍照 OCR 转文字 + 手动输入 -->
              <div v-else-if="isQa">
                <div class="ocr-row">
                  <input ref="ocrFileInput" type="file" accept="image/*" capture="environment" hidden @change="onOcrPick" />
                  <button class="ocr-btn" :disabled="ocrRunning || submitting || isAnswerSubmitted" @click="ocrFileInput?.click()">
                    <svg viewBox="0 0 24 24" class="ocr-ico"><path d="M4 7h3l2-2h6l2 2h3a1 1 0 0 1 1 1v11a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V8a1 1 0 0 1 1-1z" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" /><circle cx="12" cy="13.5" r="3.5" fill="none" stroke="currentColor" stroke-width="1.7" /></svg>
                  拍照上传答案
                  </button>
                  <button class="ocr-btn ocr-btn-ghost" :disabled="ocrRunning || submitting || isAnswerSubmitted" @click="triggerOcrPick">
                    从相册选图
                  </button>
                  <span v-if="ocrRunning" class="ocr-status">OCR 识别中…</span>
                  <span v-else-if="ocrError" class="ocr-status ocr-error">{{ ocrError }}</span>
                </div>
                <el-input
                  v-model="userAnswer"
                  type="textarea"
                  :rows="4"
                  placeholder="在此输入你的答案，或拍照上传手写作答…"
                  resize="none"
                  :disabled="isAnswerSubmitted"
                />
              </div>

              <!-- 兜底：其他题型 -->
              <div v-else>
                <el-input
                  v-model="userAnswer"
                  type="textarea"
                  :rows="4"
                  placeholder="请在此输入你的答案..."
                  resize="none"
                  :disabled="isAnswerSubmitted"
                />
              </div>
            </div>
            <!-- 占位，确保底部不被遮挡 -->
            <div class="spacer"></div>
          </div>
        </div>
        
        <!-- 暂无题目 -->
        <div class="section-container" v-else>
           <div class="question-header">
            <h3 class="title-red">{{ skillGoal && flowExhausted ? '当前站暂无可抽题，尚不代表掌握度达标' : flowExhausted ? '本模块已刷完' : emptyQuestionMessage }}</h3>
            <div class="question-actions">
              <el-button size="small" type="info" plain @click="goBack">{{ skillGoal ? '返回技能树' : '返回上一级' }}</el-button>
            </div>
          </div>
          <div v-if="isFlowMode && flowStats" class="flow-exhausted">
            <p v-if="skillGoal && flowStats.total === 0" class="flow-done-tip">
              当前站尚无对应题目，可以先查看覆盖分析补题；补题后返回本页重试，目标会保留。
              <el-button size="small" @click="router.push({ path: STUDENT_PRACTICE, query: { tab: 'coverage' } })">查看覆盖分析</el-button>
            </p>
            <p class="flow-done-line">
              本范围共 <b>{{ flowStats.total }}</b> 题：已掌握 <b>{{ flowStats.done_right }}</b> ·
              错题 <b>{{ flowStats.wrong }}</b> · 未做 <b>{{ flowStats.untouched }}</b>
            </p>
            <p v-if="!skillGoal || flowStats.total > 0" class="flow-done-tip">
              {{ flowStats.wrong + flowStats.untouched > 0
                ? `本轮可抽题已看完，尚有未完成题目；本轮跳过 ${flowRound.skipped.length} 题。`
                : '本范围未做/错题已清空，可换其他范围或到分类题库主动重练。' }}
            </p>
            <el-button v-if="flowRound.skipped.length" @click="resumeSkipped">回看跳过题</el-button>
            <el-button v-if="flowStats.wrong + flowStats.untouched > 0" @click="restartRound">重新开始本轮</el-button>
          </div>
        </div>

        <!-- 红色分割线 -->
        <div class="divider" v-if="currentQuestion"></div>

        <!-- 下半部分：答案与解释 -->
        <div class="section-container solution" :class="isAnswerSubmitted ? 'question-focus' : 'answer-focus'" v-if="currentQuestion">
          <h3 class="title-red">答案与解释</h3>
          <div class="scroll-area">
            <div class="explanation-content" v-if="isAnswerSubmitted">
              <p><strong>正确答案：</strong> <span v-html="renderMathText(currentQuestion.question_answer)"></span></p>
              <p class="mt-2" v-if="lastRecord?.misconception"><strong>可能误区：</strong>{{ lastRecord.misconception }}</p>
              <p class="mt-2" v-if="currentQuestion.question_explanation"><span v-html="renderMathText(currentQuestion.question_explanation)"></span></p>
            </div>
            <div class="unsubmitted-notice" v-else>
              <AlertTriangle :size="14" />
              <span>需要作答后方可查看答案与解析</span>
            </div>
            <div class="spacer"></div>
          </div>
        </div>
      </div>

        <!-- 右侧面板 -->
      <div v-show="showHelp" id="practice-help" class="right-panel">
        <!-- 上半部分：AI 分析与解惑 -->
        <PracticeAskPanel
          ref="askPanel"
          :question="currentQuestion"
          :submitted="isAnswerSubmitted"
          :has-record="!!lastRecord"
          :submitted-answer="submittedAnswer"
        />
      </div>
    </div>
    <StuckCandidateCard
      v-if="stuckVisible"
      :candidates="stuckCandidates"
      :node-name="stuckNodeName"
      :kg-id="stuckKgId"
      @close="stuckVisible = false"
    />
  </div>
</template>

<script setup lang="ts">
import { STUDENT_PRACTICE } from '@/router/paths'
import { ref, onMounted, computed, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { AlertTriangle } from 'lucide-vue-next'
import { fetchQuestions, fetchQuestionById, submitExerciseRecord, type Question } from '@/api/practice'
import { questionTypeLabel } from '@/constants/questionTypes'
import { fetchMasteryBatch } from '@/api/learning'
import { fetchCurrentUser } from '@/api/auth'
import { readSkillPathGoal, skillReturnRoute } from '@/utils/skillPath'
import SkillPathProgress from '@/components/practice/SkillPathProgress.vue'
import StuckCandidateCard from '@/components/practice/StuckCandidateCard.vue'
import ShaderAmbient from '@/components/ShaderAmbient.vue'
import LearningReceiptNotice from '@/features/learning-runs/LearningReceiptNotice.vue'
import {
  forgetPendingReceipt, newReceiptRequestId, pendingReceiptId, receiptNeedsAttention,
  rememberPendingReceipt,
} from '@/features/learning-runs/learningReceipt'
import { useAuthStore } from '@/stores/auth'
import { useStudyTimer } from '@/composables/useStudyTimer'
import {
  emitProcessEvent, matchMisconception,
  type ProcessEventType, type MisconceptionCandidate,
} from '@/api/learningProcess'
import MisconceptionFeedbackCard from '@/features/practice/MisconceptionFeedbackCard.vue'
import { bumpStreak, isStreakMilestone, crossedMasteryLine } from '@/utils/shaderMilestones'
import PracticeAskPanel from './PracticeAskPanel.vue'
import { usePracticeFlow } from './usePracticeFlow'
import { usePracticeStuck } from './usePracticeStuck'
import { usePracticeOcr } from './usePracticeOcr'
import { usePracticeQuestionNav } from './usePracticeQuestionNav'
import { usePracticeReceipt } from './usePracticeReceipt'
import { renderMathText } from './practiceMath'

// 学习时长埋点（time-on-task）：页面可见时长近似，卸载/隐藏时安静上报
// 题目级有效计时在 currentQuestion 定义后挂载（见下方 useStudyTimer 调用）

const showHelp = ref(true)
const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()
const skillGoal = computed(() => readSkillPathGoal(route.query))
const skillRevision = ref(0)
const submitting = ref(false)

const questions = ref<Question[]>([])
const currentIndex = ref(0)
const loading = ref(true)
const loadError = ref(false) // 普通模式拉题失败（区别于空数据，可重试）
const isAnswerSubmitted = ref(false)

// 切题请求序号：连点上一题/下一题时丢弃过期响应，防慢返回覆盖新题
// 学生已提交的答案字符串（用于 AI 个性化作答剖析）
const submittedAnswer = ref('')

// 全量 ID 数组缓存（用于仪表盘跳转后的前后切换）
const currentQuestion = computed(() => {
  return questions.value[currentIndex.value] || null
})

const studyTimer = useStudyTimer('practice', {
  questionId: () => currentQuestion.value?.question_id ?? null,
})
let answerChangeCount = 0
let answerQuestionId: number | null = null

function emitPracticeEvent(eventType: ProcessEventType, payload: Record<string, unknown>, q?: Question | null) {
  const question = q ?? currentQuestion.value
  if (!question) return
  emitProcessEvent({
    event_type: eventType,
    source_type: 'practice',
    source_id: question.question_id,
    course_id: question.course_id ?? null,
    kg_id: question.kg_id ?? null,
    kg_node_uid: question.kg_node_uid ?? null,
    kg_node_name: question.kg_node_name ?? null,
    payload,
  })
}

const askPanel = ref<InstanceType<typeof PracticeAskPanel>>()

const practiceNodeName = computed(() => {
  const value = route.query.kg_node_name ?? route.query.kgNodeName
  return typeof value === 'string' ? value.trim() : ''
})
const hasQuestionSelection = computed(() => Boolean(
  route.query.module || route.query.questionId || route.query.idList,
))
const emptyQuestionMessage = computed(() => (
  !hasQuestionSelection.value
    ? '未选择题目，请从练习首页进入'
    : practiceNodeName.value ? `暂无“${practiceNodeName.value}”对应的题目` : '暂无题目'
))

const userAnswer = ref('')
const userAnswerArray = ref([])

// ---- 题型 / 难度 / 判定展示 ----
// 题型中文统一走 constants/questionTypes；页面不再维护第二份映射。

// 提交返回的判分记录（do_isTrue 客观题对错；do_score 主观题得分）
const lastRecord = ref<{
  do_isTrue?: boolean | null
  do_score?: number | null
  misconception?: string | null
  misconception_id?: string | null
} | null>(null)

const {
  receiptNotice,
  receiptBusy,
  restorePracticeReceipt,
  restoreNodePendingReceipt,
  recoverPracticeReceipt,
  clearReceipt,
} = usePracticeReceipt({
  currentQuestion: () => currentQuestion.value,
  isAnswerSubmitted,
  submittedAnswer,
  lastRecord,
})

const matchedCandidates = ref<MisconceptionCandidate[]>([])
const matchMessage = ref('')
let matchRequestSeq = 0

const optionCandidates = computed<MisconceptionCandidate[]>(() => {
  const record = lastRecord.value
  const question = currentQuestion.value
  if (!record?.misconception || !question) return []
  return [{
    rule_id: record.misconception_id || `option:${question.question_id}`,
    method: '',
    kg_node_uid: question.kg_node_uid ?? null,
    kg_node_name: question.kg_node_name ?? null,
    title: '选项可能误区',
    kind: 'misconception',
    guess: `我猜你可能是这么想的：${record.misconception}`,
    wrong_behavior: record.misconception,
    observable: '本题选项对应的可能误区',
    support: '来自题目选项的误区映射',
    refutation: '请确认是否确实这样想',
    probe: '',
    source: 'question.option_misconceptions',
  }]
})

const misconceptionCandidates = computed<MisconceptionCandidate[]>(() => {
  const merged = [...matchedCandidates.value]
  for (const item of optionCandidates.value) {
    if (merged.length >= 3) break
    if (!merged.some(existing => existing.rule_id === item.rule_id)) merged.push(item)
  }
  return merged.slice(0, 3)
})

const misconceptionMethod = computed(() => {
  const method = matchedCandidates.value[0]?.method || optionCandidates.value[0]?.method || ''
  return method || null
})

function clearMisconceptionState() {
  matchRequestSeq += 1
  matchedCandidates.value = []
  matchMessage.value = ''
}

async function requestMisconceptionMatch(
  question: Question,
  answer: string,
  record: { misconception?: string | null } | null,
) {
  const seq = ++matchRequestSeq
  matchedCandidates.value = []
  matchMessage.value = ''
  if (!question.kg_node_uid && !question.kg_node_name) return
  try {
    const result = await matchMisconception({
      kg_node_uid: question.kg_node_uid ?? null,
      kg_node_name: question.kg_node_name ?? null,
      observation: {
        question_id: question.question_id,
        answer,
        student_answer: answer,
        wrong_behavior: record?.misconception ?? '',
        text: record?.misconception ?? '',
        result: { answer, correct: false },
      },
    })
    if (seq !== matchRequestSeq || currentQuestion.value?.question_id !== question.question_id) return
    matchMessage.value = result.message || ''
    matchedCandidates.value = Array.isArray(result.candidates) ? result.candidates.slice(0, 3) : []
  } catch {
    /* 候选匹配失败安静丢弃，不影响判分与反馈 */
  }
}

const verdictClass = computed(() => {
  if (!lastRecord.value) return ''
  if (lastRecord.value.do_isTrue === true) return 'correct'
  if (lastRecord.value.do_isTrue === false) return 'wrong'
  const score = lastRecord.value.do_score ?? 0
  return score >= 6 ? 'correct' : score > 0 ? 'partial' : 'wrong'
})
const verdictText = computed(() => {
  if (!lastRecord.value) return ''
  if (lastRecord.value.do_isTrue === true) return '回答正确'
  if (lastRecord.value.do_isTrue === false) return '回答错误'
  return isFillBlank.value ? '填空判分完成' : 'AI 评分完成'
})
const verdictSub = computed(() => {
  if (!lastRecord.value) return ''
  if (lastRecord.value.do_isTrue != null) return ''
  return `得分 ${lastRecord.value.do_score ?? 0} / 10`
})

// ---- 高光时刻（shader 微光反馈：只给里程碑，平时答题只有文本横幅） ----
// 连对里程碑：答对累计、答错清零，每满 5 题判定横幅扫光一次
const correctStreak = ref(0)
const flashLeak = ref(false)
// 掌握度突破：提交前记录该知识点掌握度，判对后对比是否向上跨越 0.7 已掌握线
const masteryBefore = ref<number | null>(null)
const flashSparkle = ref(false)
const milestoneNote = ref('')
let flashTimer: number | null = null

/** 点亮一次微光：时长由调用处给定，期间防重入 */
function fireMilestone(kind: 'leak' | 'sparkle', note: string, durationMs: number) {
  milestoneNote.value = note
  if (kind === 'leak') flashLeak.value = true
  else flashSparkle.value = true
  if (flashTimer !== null) window.clearTimeout(flashTimer)
  flashTimer = window.setTimeout(() => {
    flashLeak.value = false
    flashSparkle.value = false
    milestoneNote.value = ''
    flashTimer = null
  }, durationMs)
}

/** 题目切换时记录当前知识点掌握度（判对后对比是否破 0.7）；查询失败安静放弃该次高光 */
watch(
  () => currentQuestion.value?.question_id,
  (qid) => {
    clearMisconceptionState()
    studyTimer.setQuestion(qid ?? null)
    answerChangeCount = 0
    answerQuestionId = qid ?? null
    masteryBefore.value = null
    const q = currentQuestion.value
    if (qid && q) {
      emitPracticeEvent('question_opened', {
        question_id: qid,
        view: route.query.randomIndex ? 'flow' : 'practice',
      }, q)
    }
    if (!qid || !q?.kg_node_name || !q.course_id) return
    const nodeName = q.kg_node_name
    fetchMasteryBatch(q.course_id, [nodeName])
      .then((res) => {
        // 竞态防御：响应回来时已换题则丢弃
        if (currentQuestion.value?.question_id !== qid) return
        masteryBefore.value = res.masteries?.[nodeName] ?? null
      })
      .catch(() => {
        /* 掌握度对照缺失只是少了破档高光，不影响做题 */
      })
  },
  { immediate: true },
)

// ---- 填空题按空作答 ----
const isFillBlank = computed(() =>
  ['fill_blank', 'Fill_blanks', 'fill_Blanks', 'fill_blanks'].includes(currentQuestion.value?.question_type ?? '')
)

// ---- 简答题拍照 OCR ----
const isQa = computed(() => currentQuestion.value?.question_type === 'Q_A')

const {
  stuckVisible,
  stuckCandidates,
  stuckNodeName,
  stuckKgId,
  requestStuckExtract,
} = usePracticeStuck()

function captureAskForStuck() {
  const snapshot = askPanel.value?.captureAskSnapshot()
  if (snapshot) void requestStuckExtract(snapshot)
}

const { ocrFileInput, ocrRunning, ocrError, triggerOcrPick, onOcrPick } = usePracticeOcr(
  userAnswer, () => isQa.value && !submitting.value && !isAnswerSubmitted.value
    ? currentQuestion.value?.question_id : undefined,
)

const fillBlankCount = computed(() => {
  const ans = currentQuestion.value?.question_answer ?? ''
  return Math.max(ans.split(',').length, 1)
})
const fillAnswers = ref<string[]>([])
const isFillAnswerReady = computed(() =>
  isFillBlank.value && fillAnswers.value.some(a => (a ?? '').trim() !== '')
)
const answerSignature = computed(() => {
  if (!currentQuestion.value || isAnswerSubmitted.value) return ''
  if (isFillBlank.value) return fillAnswers.value.map(v => (v ?? '').trim()).join('|')
  if (userAnswerArray.value.length > 0) return [...userAnswerArray.value].sort().join(',')
  return userAnswer.value
})
watch(answerSignature, (value) => {
  const q = currentQuestion.value
  if (!q || isAnswerSubmitted.value || !value || q.question_id !== answerQuestionId) return
  answerChangeCount += 1
  emitPracticeEvent('answer_changed', { change_count: answerChangeCount }, q)
})
watch(() => currentQuestion.value?.question_id, () => {
  fillAnswers.value = []
  lastRecord.value = null
  clearMisconceptionState()
})

onMounted(() => {
  // 刷题流范围参数解析放 loadAll 内，保证重试路径口径一致
  loadAll()
})

/** 失败重试入口：清错误态后按当前路由参数重新加载 */
const retryLoad = () => {
  loadError.value = false
  flowLoadError.value = false
  questions.value = []
  loadAll()
}

// 拉题主体（onMounted 与失败重试共用；路由参数不变）
async function loadAll() {
  // 刷新只恢复 token 时先恢复账号，重试也执行，避免把本轮写到匿名 0 的范围。
  if (skillGoal.value && !authStore.user) {
    try {
      const token = authStore.token
      const user = await fetchCurrentUser()
      if (token !== authStore.token) return
      authStore.setUser({ ...user, role: 'student' })
    } catch {
      loadError.value = true
      loading.value = false
      return
    }
  }
  const courseIdStr = route.query.module as string
  const questionIdStr = route.query.questionId as string
  const idListStr = route.query.idList as string
  const randomIndexStr = route.query.randomIndex as string
  const courseId = courseIdStr ? parseInt(courseIdStr, 10) : undefined
  const kgNodeName = practiceNodeName.value || undefined
  const questionId = questionIdStr ? parseInt(questionIdStr, 10) : undefined

  // 刷题流：章节/试卷模块随机未做/错题，逐题抽放（2026-10-08 交互升级）
  if (isFlowMode.value) {
    // flow 有独立的 flowLoading 骨架；通用 loading 骨架初始为 true 且 flow 路径
    // 不走普通拉题段，必须在此放行，否则永远卡在"正在加载题目…"（巡检 P1 回归）
    loading.value = false
    setFlowScope()
    await loadFlowQuestion()
    // flow 分支由 flowLoading 管加载态，但外层骨架 v-if="loading" 初始 true——
    // 全新挂载直达 flow（主页"再来一道同考点"等首次进入）必须关掉，否则永远卡骨架
    loading.value = false
    return
  }

  if (!courseId && !questionId) {
    // 未选择范围时由页面空态说明入口，不再弹重复 toast。
    loading.value = false
    return
  }

  loading.value = true
  try {
    if (idListStr) {
      // 从仪表盘跳转：携带了全量 ID 列表和随机索引（全量 ID 数组缓存法）
      const idList = idListStr.split(',').map(Number).filter(id => !isNaN(id))
      const randomIndex = randomIndexStr ? parseInt(randomIndexStr, 10) : 0

      if (idList.length === 0) {
        ElMessage.error('题目列表参数无效')
        loading.value = false
        return
      }

      // 只加载当前索引对应的题目（按需加载，而非全量加载）
      const targetId = idList[randomIndex]
      if (!targetId) {
        ElMessage.error('目标题目索引无效')
        loading.value = false
        return
      }

      const question = await fetchQuestionById(targetId)
      if (question) {
        questions.value = [question]
        currentIndex.value = 0
        // 保存 ID 列表和当前索引到组件状态，供前后切换使用
        cachedIdList.value = idList
        cachedIndex.value = randomIndex
      } else {
        ElMessage.error('未找到该题目')
      }
    } else if (questionId) {
      // 通过 questionId 加载指定题目（从做题记录跳转）
      const question = await fetchQuestionById(questionId)
      if (question) {
        questions.value = [question]
        currentIndex.value = 0
      } else {
        ElMessage.error('未找到该题目')
      }
    } else if (courseId) {
      // 通过 courseId 加载该学科下所有题目（正常进入练习）
      const data = await fetchQuestions(courseId, kgNodeName)
      questions.value = data || []
    }
  } catch (error) {
    console.error('Failed to fetch questions:', error)
    ElMessage.error('获取题目失败')
    questions.value = []
    loadError.value = true
  } finally {
    loading.value = false
  }
}

const submitAnswer = async () => {
  if (!currentQuestion.value || submitting.value) return
  submitting.value = true

  // 构造学生答案字符串（填空 = 按空逗号拼接，与判分口径一致）
  const answerStr = isFillBlank.value
    ? Array.from({ length: fillBlankCount.value }, (_, i) => (fillAnswers.value[i] ?? '').trim()).join(',')
    : userAnswerArray.value.length > 0
      ? userAnswerArray.value.sort().join(',')
      : userAnswer.value

  // 保存学生答案，供 AI 个性化作答剖析使用
  submittedAnswer.value = answerStr
  const guidedSignals = askPanel.value?.getGuidedSignals()

  const question = currentQuestion.value
  const requestId = pendingReceiptId('practice', question.question_id) ?? newReceiptRequestId()
  // 先落本机再提交：响应丢失或刷新后用同一请求号恢复，不重复判分。
  rememberPendingReceipt('practice', question.question_id, requestId)

  try {
    const record = await submitExerciseRecord({
      question_id: question.question_id,
      course_id: question.course_id,
      kg_node_name: question.kg_node_name || undefined,
      question_type: question.question_type,
      question_difficulty: question.question_difficulty,
      do_stu_answer: answerStr,
      // P3 过程信号：本题用过的最高提示级别 / 是否看过讲解（仅标注，不进掌握度）
      hint_level: guidedSignals?.level ?? 0,
      used_lecture: guidedSignals?.usedLecture ?? false,
    }, requestId)
    isAnswerSubmitted.value = true
    lastRecord.value = record ?? null
    studyTimer.pauseQuestion()
    emitPracticeEvent('explanation_viewed', { kind: 'submission_explanation' }, question)
    if (record && (record.do_isTrue === false || (record.do_isTrue == null && (record.do_score ?? 0) < 6))) {
      void requestMisconceptionMatch(question, answerStr, record)
    }
    if (record?.receipt && receiptNeedsAttention(record.receipt)) {
      receiptNotice.value = record.receipt
    } else {
      receiptNotice.value = null
      forgetPendingReceipt('practice', question.question_id)
    }
    skillRevision.value++
    // 判定结论由常驻横幅展示（verdict-banner），不再叠加重复 toast
    // 高光时刻：连对里程碑扫光 / 掌握度破 0.7 星芒（判对才可能向上破档）
    const isCorrect = verdictClass.value === 'correct'
    correctStreak.value = bumpStreak(correctStreak.value, isCorrect)
    if (isCorrect) {
      if (isStreakMilestone(correctStreak.value)) {
        fireMilestone('leak', `连对 ${correctStreak.value} 题，状态在线 🔥`, 1600)
      }
      const q = currentQuestion.value
      if (q?.kg_node_name && q.course_id) {
        const nodeName = q.kg_node_name
        fetchMasteryBatch(q.course_id, [nodeName])
          .then((res) => {
            const after = res.masteries?.[nodeName] ?? null
            if (crossedMasteryLine(masteryBefore.value, after)) {
              fireMilestone('sparkle', `「${nodeName}」掌握度突破 70%，已掌握 ✓`, 2200)
            }
          })
          .catch(() => {
            /* 对照查询失败安静放弃，不影响做题 */
          })
      }
    }
    // 刷题流：判分后自动展开考点（不再有剧透问题），并刷新三态统计
    if (isFlowMode.value) {
      showKnowledge.value = true
      await refreshFlowStats()
    }
  } catch (error: any) {
    console.error('提交答案失败:', error)
    // 503 = 简答题 AI 评分不可用（失败=未提交，答案保留在输入框可直接重试）
    if (error?.response?.status === 503) {
      ElMessage.error(error?.response?.data?.detail || 'AI 评分暂不可用，本次提交未保存，请稍后重试')
    } else if (error?.response?.status === 409) {
      ElMessage.error(error?.response?.data?.detail || '该知识点已有待同步作答，正在读取原结果')
      if (!(await restoreNodePendingReceipt())) await restorePracticeReceipt()
    } else {
      // 4xx 明确未落库（除 409 待核对），换号重试；网络超时保留原号以便幂等恢复。
      if ([400, 401, 403, 404, 422, 503].includes(error?.response?.status)) {
        forgetPendingReceipt('practice', question.question_id)
      }
      ElMessage.error('提交答案失败，请重试')
    }
  } finally {
    submitting.value = false
  }
}

/** 换题时清空作答与题目问答会话。
 *  ⚠ 调用方必须在**改写 currentQuestion 之前**先 `captureAskForStuck()`——
 *  本函数会清空 askMessages（会话），漏抓即丢失该题问答的卡点提炼
 *  （2026-10-17 修复刷题流漏抓：loadFlowQuestion / flowSimilar 换题未提炼）。 */
const resetAnswer = () => {
  userAnswer.value = ''
  userAnswerArray.value = []
  fillAnswers.value = []
  lastRecord.value = null
  isAnswerSubmitted.value = false
  clearMisconceptionState()
  clearReceipt()
  submittedAnswer.value = ''
  askPanel.value?.resetAsk()
}

const {
  isFlowMode,
  flowNames,
  flowPaperId,
  flowStats,
  flowLoading,
  flowExhausted,
  flowLoadError,
  flowRound,
  showKnowledge,
  flowScopeLabel,
  setFlowScope,
  loadFlowQuestion,
  skipFlowQuestion,
  restartRound,
  resumeSkipped,
  flowSimilar,
  refreshFlowStats,
} = usePracticeFlow({
  route,
  userId: () => authStore.user?.id ?? 0,
  skillGoal: () => Boolean(skillGoal.value),
  questions,
  currentIndex,
  currentQuestion: () => currentQuestion.value,
  submitting,
  captureAskForStuck,
  resetAnswer,
})

const { cachedIdList, cachedIndex, prevQuestion, nextQuestion } = usePracticeQuestionNav({
  questions,
  currentIndex,
  submitting,
  captureAskForStuck,
  resetAnswer,
})

function viewHint() {
  askPanel.value?.setGuidedMode(true)
  showKnowledge.value = true
  const q = currentQuestion.value
  if (q) emitPracticeEvent('hint_viewed', { level: 1 }, q)
}

const goBack = () => {
  if (skillGoal.value) router.push(skillReturnRoute(skillGoal.value))
  else router.back()
}

const continueSkillPractice = () => {
  if (submitting.value || flowLoading.value) return
  if (flowExhausted.value) restartRound()
  else if (isAnswerSubmitted.value) loadFlowQuestion(currentQuestion.value?.question_id)
}

// 解析选项
const parsedOptions = computed(() => {
  if (!currentQuestion.value || !currentQuestion.value.question_options) return []
  const opts = currentQuestion.value.question_options
  // 假设后端返回的 json 是 { "A": "选项A内容", "B": "选项B内容" } 或者数组
  if (Array.isArray(opts)) {
    if (opts.length > 0 && typeof opts[0] === 'string') {
      const labels = ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H']
      return opts.map((text, index) => ({
        label: labels[index] || String(index),
        text: text
      }))
    }
    return opts
  } else if (typeof opts === 'object') {
    return Object.entries(opts).map(([key, value]) => ({ label: key, text: value }))
  }
  return []
})
</script>

<style scoped lang="scss" src="./practice.scss"></style>
