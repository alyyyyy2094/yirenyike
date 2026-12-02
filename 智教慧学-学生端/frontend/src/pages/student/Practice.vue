<template>
  <div class="aly-page practice-page">
    <header class="course-heading practice-heading">
      <h1>{{ isFlowMode ? '刷题练习' : '题目练习' }}</h1>
      <RouterLink class="aly-btn-ghost" to="/student/practice">练习首页</RouterLink>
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
            <el-tag size="small" effect="plain" class="q-meta-tag">{{ typeLabel(currentQuestion.question_type) }}</el-tag>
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
            <div class="stem-content" v-html="renderMathText(currentQuestion.question_description)"></div>
            
            <div class="answer-area">
              <div class="flex justify-between items-center mb-3">
                <h4 class="title-red answer-title mb-0">答题区：</h4>
                <div class="answer-head-actions">
                  <el-button v-if="isFlowMode && !isAnswerSubmitted" size="small" text type="info" :disabled="flowLoading || submitting" @click="skipFlowQuestion">暂时跳过</el-button>
                  <el-button v-if="isFlowMode && !isAnswerSubmitted" size="small" text @click="setGuidedMode(true); showKnowledge = true">先看提示</el-button>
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
                  <button class="ocr-btn" :disabled="ocrRunning || isAnswerSubmitted" @click="ocrFileInput?.click()">
                    <svg viewBox="0 0 24 24" class="ocr-ico"><path d="M4 7h3l2-2h6l2 2h3a1 1 0 0 1 1 1v11a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V8a1 1 0 0 1 1-1z" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" /><circle cx="12" cy="13.5" r="3.5" fill="none" stroke="currentColor" stroke-width="1.7" /></svg>
                  拍照上传答案
                  </button>
                  <button class="ocr-btn ocr-btn-ghost" :disabled="ocrRunning || isAnswerSubmitted" @click="triggerOcrPick">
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
              <el-button size="small" @click="router.push({ path: '/student/practice', query: { tab: 'coverage' } })">查看覆盖分析</el-button>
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
        <div class="section-container" :class="isAnswerSubmitted ? 'question-focus' : 'answer-focus'" v-if="currentQuestion">
          <h3 class="title-red">答案与解释</h3>
          <div class="scroll-area">
            <div class="explanation-content" v-if="isAnswerSubmitted">
              <p><strong>正确答案：</strong> <span v-html="renderMathText(currentQuestion.question_answer)"></span></p>
              <p class="mt-2" v-if="lastRecord?.misconception"><strong>可能误区：</strong>{{ lastRecord.misconception }}</p>
              <p class="mt-2" v-if="currentQuestion.question_explanation"><span v-html="renderMathText(currentQuestion.question_explanation)"></span></p>
            </div>
            <div class="unsubmitted-notice" v-else>
              <el-icon class="mr-2"><Warning /></el-icon>
              <span>需要作答后方可查看答案与解析</span>
            </div>
            <div class="spacer"></div>
          </div>
        </div>
      </div>

        <!-- 右侧面板 -->
      <div class="right-panel">
        <!-- 上半部分：AI 分析与解惑 -->
        <div class="glass-card flex-card ask-panel">
          <h3 class="title-red">AI 分析与解惑</h3>
          <div class="scroll-area">
            <!-- 题目问答会话流 -->
            <div class="ask-log" ref="askLogEl" v-if="askMessages.length">
              <div
                v-for="(m, i) in askMessages"
                :key="i"
                class="ask-msg"
                :class="m.role"
              >
                <span class="ask-role">{{ m.role === 'user' ? '我' : 'AI' }}</span>
                <span class="ask-text">
                  <span v-if="m.meta" class="guided-meta-tag">
                    {{ m.meta.strategy_name }} · {{ m.meta.lecture ? '讲解' : `提示 ${m.meta.level ?? '?'}/3` }}
                  </span>
                  <span v-if="m.streaming && !m.content" class="ask-waiting" role="status">正在生成回复…</span>
                  {{ m.content }}<span v-if="m.streaming" class="ask-cursor">▌</span>
                </span>
              </div>
            </div>
            <!-- 加载中 -->
            <div v-if="aiLoading" class="ai-loading">
              <div class="spinner-ring"></div>
              <span>AI 正在深度剖析题目与知识图谱...</span>
            </div>

            <!-- 分析结果 -->
            <div v-else-if="showAiAnalysis && aiAnalysis" class="ai-content">
              <template v-if="aiAnalysis.analysis">
                <!-- 个性化作答剖析（结合学生提交的答案） -->
                <div class="ai-section" v-if="aiAnalysis.analysis.personal">
                  <h4 class="ai-section-title personal-title">个性化作答剖析</h4>
                  <div class="ai-block">
                    <span class="ai-label">你的作答：</span>
                    <span>{{ aiAnalysis.analysis.personal.stu_answer || '（未作答）' }}</span>
                    <span
                      class="verdict-tag"
                      :class="aiAnalysis.analysis.personal.is_correct ? 'correct' : 'wrong'"
                    >
                      {{ aiAnalysis.analysis.personal.is_correct ? '回答正确' : '回答错误' }}
                    </span>
                  </div>
                  <div class="ai-block">
                    <span class="ai-label">判定说明：</span>
                    <span>{{ aiAnalysis.analysis.personal.verdict }}</span>
                  </div>
                  <div class="ai-block" v-if="!aiAnalysis.analysis.personal.is_correct">
                    <span class="ai-label">你的知识误区：</span>
                    <span>{{ aiAnalysis.analysis.personal.personal_misconception }}</span>
                  </div>
                  <div class="ai-block" v-if="!aiAnalysis.analysis.personal.is_correct">
                    <span class="ai-label">针对性纠正：</span>
                    <span>{{ aiAnalysis.analysis.personal.personal_correction }}</span>
                  </div>
                </div>

                <!-- 维度 1：题目与答案深度剖析 -->
                <div class="ai-section">
                  <h4 class="ai-section-title">一、题目与答案深度剖析</h4>
                  <div class="ai-block">
                    <span class="ai-label">核心知识点：</span>
                    <span>{{ aiAnalysis.analysis.aspect1.core_knowledge }}</span>
                  </div>
                  <div class="ai-block">
                    <span class="ai-label">正确选项剖析：</span>
                    <span>{{ aiAnalysis.analysis.aspect1.correct_analysis }}</span>
                  </div>

                  <div class="ai-block" v-if="aiAnalysis.analysis.aspect1.misconceptions && aiAnalysis.analysis.aspect1.misconceptions.length > 0">
                    <span class="ai-label">错误选项误区拆解：</span>
                    <div class="misconception-list">
                      <div
                        v-for="(mis, idx) in aiAnalysis.analysis.aspect1.misconceptions"
                        :key="idx"
                        class="misconception-item"
                      >
                        <div class="mis-option">{{ mis.option }}. {{ mis.content }}</div>
                        <div class="mis-line"><span class="mis-tag wrong">为什么错</span>{{ mis.why_wrong }}</div>
                        <div class="mis-line"><span class="mis-tag trap">知识误区</span>{{ mis.misconception }}</div>
                        <div class="mis-line"><span class="mis-tag fix">如何纠正</span>{{ mis.correction }}</div>
                      </div>
                    </div>
                  </div>

                  <div class="ai-block">
                    <span class="ai-label">总结：</span>
                    <span>{{ aiAnalysis.analysis.aspect1.summary }}</span>
                  </div>
                </div>

                <!-- 维度 2：GraphRAG + 知识图谱局部网络视角 -->
                <div class="ai-section">
                  <h4 class="ai-section-title">二、知识图谱局部网络视角</h4>
                  <div class="ai-block">
                    <span class="ai-label">中心知识点：</span>
                    <span>{{ aiAnalysis.analysis.aspect2.center_node.name }}</span>
                    <span class="ai-type" v-if="aiAnalysis.analysis.aspect2.center_node.type">
                      （{{ aiAnalysis.analysis.aspect2.center_node.type }}）
                    </span>
                  </div>
                  <div class="ai-block" v-if="aiAnalysis.analysis.aspect2.center_node.description">
                    <span class="ai-label">知识点描述：</span>
                    <span>{{ aiAnalysis.analysis.aspect2.center_node.description }}</span>
                  </div>

                  <div class="ai-block" v-if="aiAnalysis.analysis.aspect2.neighbors && aiAnalysis.analysis.aspect2.neighbors.length > 0">
                    <span class="ai-label">1 跳邻居知识点：</span>
                    <div class="neighbor-list">
                      <div
                        v-for="(nb, idx) in aiAnalysis.analysis.aspect2.neighbors"
                        :key="idx"
                        class="neighbor-item"
                      >
                        <span class="neighbor-arrow">{{ nb.direction === 'out' ? '→' : '←' }}</span>
                        <span class="neighbor-name">{{ nb.node_name }}</span>
                        <span class="neighbor-rel">「{{ nb.relationship_name }}」</span>
                      </div>
                    </div>
                  </div>

                  <div class="ai-block">
                    <span class="ai-label">知识网络关联分析：</span>
                    <span>{{ aiAnalysis.analysis.aspect2.knowledge_network_analysis }}</span>
                  </div>
                  <div class="ai-block">
                    <span class="ai-label">学习建议：</span>
                    <span>{{ aiAnalysis.analysis.aspect2.learning_suggestion }}</span>
                  </div>
                </div>
              </template>

              <!-- 分析失败提示 -->
              <div v-else class="ai-error">
                <el-icon class="mr-2"><Warning /></el-icon>
                <span>{{ aiAnalysis.error_message || 'AI 分析暂不可用' }}</span>
              </div>
            </div>

            <!-- 未触发分析 -->
            <div class="flex items-center justify-center h-full" v-else>
              <el-button type="primary" plain @click="triggerAiAnalysis" :disabled="!isAnswerSubmitted || aiLoading">
                {{ isAnswerSubmitted ? '获取 AI 分析' : '请先提交答案' }}
              </el-button>
            </div>
            <div class="spacer"></div>
          </div>

          <!-- 引导模式行：级别提示 + unveil（题目上下文/判分状态/答案注入由服务端判定） -->
          <div class="ask-guided-row">
            <button
              class="guided-toggle"
              :class="{ on: guidedOn }"
              title="引导模式不直接给答案，按提示阶梯引导你自己得出结论"
              @click="setGuidedMode(!guidedOn)"
            >
              {{ guidedOn ? '✓ 引导模式' : '引导模式' }}
            </button>
            <template v-if="guidedOn">
              <template v-if="!isAnswerSubmitted">
                <button
                  v-for="n in 3"
                  :key="n"
                  class="guided-chip"
                  :disabled="askRunning"
                  @click="requestGuided(n)"
                >提示 {{ n }}</button>
                <span class="guided-note">不给直接答案，逐步引导</span>
              </template>
              <template v-else>
                <button class="guided-chip unveil" :disabled="askRunning" @click="requestGuided(0, true)">看讲解</button>
                <span class="guided-note">已判分，进入讲解模式</span>
              </template>
            </template>
          </div>
          <!-- 题目问答输入：固定面板底部（聊天式） -->
          <div class="ask-input-row">
            <input
              v-model="askInput"
              class="ask-input"
              :placeholder="isAnswerSubmitted ? '针对这道题继续追问…' : '哪里没看懂？直接问（不必先作答）'"
              @keyup.enter="sendAsk"
            />
            <button class="ask-send" :disabled="askRunning || !askInput.trim()" @click="sendAsk">
              {{ askRunning ? '…' : '发送' }}
            </button>
          </div>
        </div>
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
import { ref, reactive, onMounted, computed, watch, nextTick } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import katex from 'katex'
import { fetchQuestions, fetchQuestionById, fetchNextQuestion, submitExerciseRecord, skipQuestion, type Question } from '@/api/practice'
import {
  readLearningReceipt, recoverLearningReceipt, readMasteryEvidence, type LearningWriteReceipt,
} from '@/api/learningReliability'
import { fetchQuestionAnalysis, type QuestionAnalysisResult } from '@/api/questionAnalysis'
import { sendQuickMessage, sendGuidedHint, type ChatHistoryItem, type GuidedHintMeta } from '@/api/ai'
import { ocrImageToText } from '@/api/ocr'
import { extractStuckCandidates, fetchPreferences, type StuckCandidate } from '@/api/consolidation'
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
import { parseRound, rememberQuestion, roundKey, type PracticeRound } from '@/utils/practiceRound'
import { useStudyTimer } from '@/composables/useStudyTimer'
import { bumpStreak, isStreakMilestone, crossedMasteryLine } from '@/utils/shaderMilestones'

// 学习时长埋点（time-on-task）：页面可见时长近似，卸载/隐藏时安静上报
useStudyTimer('practice')

const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()
const skillGoal = computed(() => readSkillPathGoal(route.query))
const skillRevision = ref(0)
const submitting = ref(false)
const receiptNotice = ref<LearningWriteReceipt | null>(null)
const receiptBusy = ref(false)

const questions = ref<Question[]>([])
const currentIndex = ref(0)
const loading = ref(true)
const loadError = ref(false) // 普通模式拉题失败（区别于空数据，可重试）
const isAnswerSubmitted = ref(false)
const showAiAnalysis = ref(false)

// 切题请求序号：连点上一题/下一题时丢弃过期响应，防慢返回覆盖新题
let loadSeq = 0

// 学生已提交的答案字符串（用于 AI 个性化作答剖析）
const submittedAnswer = ref('')

// 全量 ID 数组缓存（用于仪表盘跳转后的前后切换）
const cachedIdList = ref<number[]>([])
const cachedIndex = ref(0)

// ---- 刷题流（2026-10-08 交互升级）：章节/试卷模块随机未做/错题 + 考点折叠 + 相似题 ----
const isFlowMode = computed(() => route.query.mode === 'flow')
const flowNames = ref<string[]>([])
const flowPaperId = ref<number | undefined>(undefined) // 试卷模块刷题：按来源卷过滤
const flowStats = ref<{ total: number; untouched: number; wrong: number; skipped: number; done_right: number; served_tier: string } | null>(null)
const flowLoading = ref(false)
const flowExhausted = ref(false)
const flowLoadError = ref(false) // 抽题失败（区别于刷完/空范围，可重试）
const flowRound = ref<PracticeRound>({ seen: [], skipped: [] })
let loadedRoundKey = ''
const activeRoundKey = () => roundKey(authStore.user?.id ?? 0, Number(route.query.module), flowNames.value, flowPaperId.value)
function saveRound() {
  try { sessionStorage.setItem(activeRoundKey(), JSON.stringify(flowRound.value)) } catch { /* 当前页面仍保留状态 */ }
}
function restoreRound() {
  const key = activeRoundKey()
  if (key === loadedRoundKey) return
  loadedRoundKey = key
  try { flowRound.value = parseRound(sessionStorage.getItem(key)) } catch { flowRound.value = parseRound(null) }
}
const showKnowledge = ref(false) // 考点折叠：默认收起，提交判分后自动展开

/** 刷题范围标签（题头统计前展示，防止不知道自己在刷哪个范围） */
const flowScopeLabel = computed(() =>
  flowPaperId.value != null ? '试卷模块' : (flowNames.value.length ? '章节模块' : '全课程')
)

const currentQuestion = computed(() => {
  return questions.value[currentIndex.value] || null
})

const practiceNodeName = computed(() => {
  const value = route.query.kg_node_name ?? route.query.kgNodeName
  return typeof value === 'string' ? value.trim() : ''
})
const emptyQuestionMessage = computed(() => (
  practiceNodeName.value ? `暂无“${practiceNodeName.value}”对应的题目` : '暂无题目'
))

// AI 分析与解惑（双维度：题目答案深度剖析 + 知识图谱局部网络视角）
const aiAnalysis = ref<QuestionAnalysisResult | null>(null)
const aiLoading = ref(false)

const userAnswer = ref('')
const userAnswerArray = ref([])

// ---- 题型 / 难度 / 判定展示 ----
const TYPE_LABEL: Record<string, string> = {
  single_choice: '单选',
  choice: '单选',
  multiple_choice: '多选',
  true_false: '判断',
  fill_blank: '填空',
  Fill_blanks: '填空',
  Q_A: '简答',
}
const typeLabel = (t: string) => TYPE_LABEL[t] ?? t

// 提交返回的判分记录（do_isTrue 客观题对错；do_score 主观题得分）
const lastRecord = ref<{
  do_isTrue?: boolean | null
  do_score?: number | null
  misconception?: string | null
  misconception_id?: string | null
} | null>(null)

/** 普通练习的持久回执：刷新或超时后按请求号恢复已保存的判分与待同步效果。 */
function practiceReceiptScope(): number | null {
  return currentQuestion.value?.question_id ?? null
}

async function restorePracticeReceipt() {
  const question = currentQuestion.value
  if (!question) return
  const requestId = pendingReceiptId('practice', question.question_id)
  if (!requestId) return
  try {
    const saved = await readLearningReceipt<Record<string, unknown>>(requestId)
    if (saved.receipt.kind !== 'practice') {
      forgetPendingReceipt('practice', question.question_id)
      return
    }
    const result = saved.result as { question_id?: number; do_stu_answer?: string } | null
    if (result && result.question_id === question.question_id) {
      lastRecord.value = saved.result as typeof lastRecord.value
      isAnswerSubmitted.value = true
      submittedAnswer.value = result.do_stu_answer ?? submittedAnswer.value
    }
    if (receiptNeedsAttention(saved.receipt)) {
      receiptNotice.value = saved.receipt
    } else {
      receiptNotice.value = null
      forgetPendingReceipt('practice', question.question_id)
    }
  } catch {
    // 404 或本机旧请求号：不再阻止当前作答；同知识点待同步由服务端 409 兜底。
    forgetPendingReceipt('practice', question.question_id)
  }
}

/** 同知识点在另一标签/设备留下待同步回执时，服务端 409 后用证据读口找回原请求号。 */
async function restoreNodePendingReceipt(): Promise<boolean> {
  const question = currentQuestion.value
  if (!question?.kg_node_uid) return false
  try {
    const evidence = await readMasteryEvidence(question.course_id, question.kg_node_uid)
    const pending = evidence.pending_receipts[0]
    if (!pending) return false
    const saved = await readLearningReceipt<Record<string, unknown>>(pending.request_id)
    receiptNotice.value = saved.receipt
    return true
  } catch {
    return false
  }
}

async function recoverPracticeReceipt() {
  const requestId = receiptNotice.value?.request_id
  const scope = practiceReceiptScope()
  if (!requestId || scope === null || receiptBusy.value) return
  receiptBusy.value = true
  try {
    const saved = await recoverLearningReceipt<Record<string, unknown>>(requestId)
    if (receiptNeedsAttention(saved.receipt)) {
      receiptNotice.value = saved.receipt
      ElMessage.warning('仍有记录未同步，可稍后再试')
      return
    }
    receiptNotice.value = null
    forgetPendingReceipt('practice', scope)
    ElMessage.success('未同步的学习记录已恢复')
  } catch (error: any) {
    ElMessage.error(error?.response?.data?.detail || '恢复失败，请稍后重试')
  } finally {
    receiptBusy.value = false
  }
}

watch(() => currentQuestion.value?.question_id, () => {
  receiptNotice.value = null
  void restorePracticeReceipt()
})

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
    masteryBefore.value = null
    const q = currentQuestion.value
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

// ---- 题目问答（提交前后均可用；quick 模式流式，上下文自动带题干） ----
interface AskMsg extends ChatHistoryItem {
  streaming?: boolean
  meta?: GuidedHintMeta
}
const askMessages = ref<AskMsg[]>([])
const askInput = ref('')
const askRunning = ref(false)
const askLogEl = ref<HTMLElement | null>(null)

function askContextPrefix(): string {
  const q = currentQuestion.value
  if (!q) return ''
  const opts = ['single_choice', 'choice', 'multiple_choice'].includes(q.question_type)
    && typeof q.question_options === 'object' && q.question_options
    ? Object.entries(q.question_options as Record<string, string>).map(([k, v]) => `${k}. ${v}`).join(' ')
    : ''
  const parts = [`【题目】${q.question_description}`]
  if (opts) parts.push(`【选项】${opts}`)
  if (isAnswerSubmitted.value && lastRecord.value) {
    parts.push(`【我的作答】${submittedAnswer.value || '（空）'}（已提交判分）`)
  }
  return parts.join('\n')
}

async function sendAsk() {
  const text = askInput.value.trim()
  if (!text || askRunning.value || !currentQuestion.value) return
  // 带题目 id 交给后端：本题未提交时加"不剧透"约束（提交后正常直答）
  const questionId = currentQuestion.value.question_id
  askInput.value = ''
  askRunning.value = true
  askMessages.value.push({ role: 'user', content: text })
  const reply = reactive<AskMsg>({ role: 'assistant', content: '', streaming: true })
  askMessages.value.push(reply)
  await nextTick()
  scrollAskLog()
  const message = `${askContextPrefix()}\n【我的问题】${text}`
  const history: ChatHistoryItem[] = askMessages.value
    .filter(m => !m.streaming)
    .slice(-8)
    .map(m => ({ role: m.role, content: m.content }))
  try {
    await sendQuickMessage(
      message,
      history.slice(0, -1),
      (chunk) => {
        reply.content += chunk.content || ''
        scrollAskLog()
      },
      () => {
        reply.streaming = false
        askRunning.value = false
      },
      (err) => {
        reply.streaming = false
        if (!reply.content) reply.content = `（AI 暂时不可用：${err.message}）`
        askRunning.value = false
      },
      { questionId },
    )
  } catch {
    reply.streaming = false
    askRunning.value = false
  }
}

function scrollAskLog() {
  // 实际滚动的是父面板，不是消息列表；渲染后把最新回复滚入可视区。
  void nextTick(() => {
    const log = askLogEl.value
    const panel = log?.parentElement
    const last = log?.lastElementChild
    if (panel && last) {
      panel.scrollTop += last.getBoundingClientRect().bottom - panel.getBoundingClientRect().bottom + 12
    }
  })
}

// ---- 题面数学公式渲染：卷题原文含 LaTeX（$O(\log n)$ 等），纯文本插值会露出标记。
// 只把 $$..$$ / $..$ 段交给 KaTeX，其余文本一律 HTML 转义（题面不做 markdown，防注入） ----
function renderMathText(text: string | null | undefined): string {
  if (!text) return ''
  const escapeHtml = (s: string) =>
    s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
  let out = ''
  let last = 0
  const re = /\$\$([\s\S]+?)\$\$|\$([^\$\n]+?)\$/g
  let m: RegExpExecArray | null
  while ((m = re.exec(text))) {
    out += escapeHtml(text.slice(last, m.index))
    const math = (m[1] ?? m[2]).trim()
    try {
      out += katex.renderToString(math, { displayMode: !!m[1], throwOnError: false })
    } catch {
      out += escapeHtml(m[0])
    }
    last = m.index + m[0].length
  }
  out += escapeHtml(text.slice(last))
  return out
}

// ---- 引导式问答（阶段 4）：开关默认读偏好严格度（socratic=开，direct/未设置=关）；
// 题目上下文/判分状态/答案注入全部由后端服务端判定，前端只带 question_id 与交互参数 ----
const guidedOn = ref(false)
let guidedManuallySet = false
function setGuidedMode(value: boolean) {
  guidedManuallySet = true
  guidedOn.value = value
}
const guidedLevel = ref(0) // 已请求过的最高提示级别（同级再点 = 换角度重述）
const usedLecture = ref(false) // P3：本题是否看过讲解（换题重置）

async function requestGuided(level: number, unveil = false) {
  if (!currentQuestion.value || askRunning.value) return
  const repeat = !unveil && guidedLevel.value >= level
  guidedLevel.value = unveil ? guidedLevel.value : Math.max(guidedLevel.value, level)
  if (unveil) usedLecture.value = true // P3：看过讲解 → 本题 submit 标注 assisted
  askRunning.value = true
  const label = unveil ? '看讲解' : `提示 ${level}/3${repeat ? '（换个角度）' : ''}`
  askMessages.value.push({ role: 'user', content: `【${label}】` })
  const reply = reactive<AskMsg>({ role: 'assistant', content: '', streaming: true })
  askMessages.value.push(reply)
  await nextTick()
  scrollAskLog()
  try {
    await sendGuidedHint(
      currentQuestion.value.question_id,
      { level, unveil, repeat, studentAnswer: submittedAnswer.value || undefined },
      (meta) => { reply.meta = meta },
      (chunk) => {
        reply.content += chunk.content || ''
        scrollAskLog()
      },
      () => {
        reply.streaming = false
        askRunning.value = false
      },
      (err) => {
        reply.streaming = false
        reply.content += `${reply.content ? '\n' : ''}（${err.message}）`
        askRunning.value = false
      },
    )
  } catch {
    reply.streaming = false
    askRunning.value = false
  }
}

// ---- 卡点提炼（确认制，2026-10-08）：换题时对刚结束的问答会话后台提炼候选，
// 用户在候选卡上点「记入」才落库；提炼失败/无困惑安静降级不打扰刷题 ----
const stuckVisible = ref(false)
const stuckCandidates = ref<StuckCandidate[]>([])
const stuckNodeName = ref('')
const stuckKgId = ref<number>()
let stuckSeq = 0

interface AskSnapshot {
  kgId?: number
  nodeName: string
  questionContext: string
  history: { role: 'user' | 'assistant'; content: string }[]
}

function captureAskForStuck() {
  const msgs = askMessages.value
  // 会话有效性：至少一条学生提问，且 AI 已回复完（流式中的会话不完整，放弃本次）
  if (!msgs.some(m => m.role === 'user' && m.content.trim())) return
  if (msgs.some(m => m.streaming)) return
  const q = currentQuestion.value
  if (!q) return
  // 快照在 resetAnswer 清空会话/作答状态之前抓取
  const snapshot: AskSnapshot = {
    kgId: q.kg_id ?? undefined,
    nodeName: q.kg_node_name || '',
    questionContext: askContextPrefix(),
    history: msgs.map(m => ({ role: m.role, content: m.content })),
  }
  void requestStuckExtract(snapshot)
}

async function requestStuckExtract(snap: AskSnapshot) {
  const seq = ++stuckSeq
  try {
    const resp = await extractStuckCandidates({
      kg_node_name: snap.nodeName || undefined,
      question_context: snap.questionContext,
      chat_history: snap.history,
    })
    if (seq !== stuckSeq) return // 已发起更新的提炼，丢弃旧候选
    if (resp.stuck_points?.length) {
      stuckCandidates.value = resp.stuck_points
      stuckNodeName.value = snap.nodeName
      stuckKgId.value = snap.kgId
      stuckVisible.value = true
    }
  } catch {
    // 安静降级：提炼失败不出候选
  }
}

const ocrFileInput = ref<HTMLInputElement | null>(null)
const ocrRunning = ref(false)
const ocrError = ref('')

function triggerOcrPick() {
  // 相册选图：同 input 重用（capture 只影响移动端默认行为，桌面均为文件选择）
  ocrFileInput.value?.click()
}

async function onOcrPick(e: Event) {
  const input = e.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file || ocrRunning.value) return
  ocrRunning.value = true
  ocrError.value = ''
  try {
    const text = await ocrImageToText(file)
    if (!text) {
      ocrError.value = '没有识别出文字，试试光线充足的照片'
      return
    }
    userAnswer.value = userAnswer.value ? `${userAnswer.value}\n${text}` : text
    ElMessage.success('识别完成，已填入答题区（可手动修改）')
  } catch (err: any) {
    ocrError.value = err?.message || 'OCR 识别失败'
  } finally {
    ocrRunning.value = false
  }
}
const fillBlankCount = computed(() => {
  const ans = currentQuestion.value?.question_answer ?? ''
  return Math.max(ans.split(',').length, 1)
})
const fillAnswers = ref<string[]>([])
const isFillAnswerReady = computed(() =>
  isFillBlank.value && fillAnswers.value.some(a => (a ?? '').trim() !== '')
)
watch(() => currentQuestion.value?.question_id, () => {
  fillAnswers.value = []
  lastRecord.value = null
})

onMounted(() => {
  // 引导开关默认态：偏好严格度 socratic 时开启（direct/未设置安静保持关闭，冷启动纪律）
  const preferenceToken = authStore.token
  fetchPreferences()
    .then(pref => {
      if (!guidedManuallySet && preferenceToken === authStore.token) {
        guidedOn.value = pref.personalization && pref.strictness === 'socratic'
      }
    })
    .catch(() => { /* 读取失败保留普通初值或学生手动选择 */ })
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
    flowNames.value = (route.query.names as string || '').split(',').map(s => s.trim()).filter(Boolean)
    const paperStr = route.query.paper as string | undefined
    flowPaperId.value = paperStr ? parseInt(paperStr, 10) : undefined
    flowLoadError.value = false
    await loadFlowQuestion()
    // flow 分支由 flowLoading 管加载态，但外层骨架 v-if="loading" 初始 true——
    // 全新挂载直达 flow（主页"再来一道同考点"等首次进入）必须关掉，否则永远卡骨架
    loading.value = false
    return
  }

  if (!courseId && !questionId) {
    ElMessage.warning('未选择学科或题目')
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

// 题目切换逻辑
const prevQuestion = async () => {
  if (submitting.value) return
  captureAskForStuck()
  if (cachedIdList.value.length > 0) {
    // 全量 ID 缓存模式：通过索引切换
    if (cachedIndex.value > 0) {
      cachedIndex.value--
      await loadQuestionByCachedIndex()
    } else {
      ElMessage.warning('已经是第一题了')
    }
  } else if (currentIndex.value > 0) {
    currentIndex.value--
    resetAnswer()
    ElMessage.success('已切换至上一题')
  } else {
    ElMessage.warning('已经是第一题了')
  }
}

const nextQuestion = async () => {
  if (submitting.value) return
  captureAskForStuck()
  if (cachedIdList.value.length > 0) {
    // 全量 ID 缓存模式：通过索引切换
    if (cachedIndex.value < cachedIdList.value.length - 1) {
      cachedIndex.value++
      await loadQuestionByCachedIndex()
    } else {
      ElMessage.warning('已经是最后一题了')
    }
  } else if (currentIndex.value < questions.value.length - 1) {
    currentIndex.value++
    resetAnswer()
    ElMessage.success('已切换至下一题')
  } else {
    ElMessage.warning('已经是最后一题了')
  }
}

/** 根据 cachedIndex 从 cachedIdList 中加载对应题目（序号守卫：连点时丢弃过期响应） */
const loadQuestionByCachedIndex = async () => {
  const targetId = cachedIdList.value[cachedIndex.value]
  if (!targetId) return
  const seq = ++loadSeq
  try {
    const question = await fetchQuestionById(targetId)
    if (seq !== loadSeq) return // 已有更新的切题请求，丢弃本次结果
    if (question) {
      questions.value = [question]
      currentIndex.value = 0
      resetAnswer()
      ElMessage.success(`已切换至第 ${cachedIndex.value + 1} 题`)
    }
  } catch (error) {
    if (seq !== loadSeq) return
    console.error('切换题目失败:', error)
    ElMessage.error('切换题目失败')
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
      hint_level: guidedLevel.value,
      used_lecture: usedLecture.value,
    }, requestId)
    isAnswerSubmitted.value = true
    lastRecord.value = record ?? null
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

/** 刷题流：跳过当前题（跳过沉底立项：落痕"已见未做"沉底 + 直接抽下一题；不算作答） */
const skipFlowQuestion = async () => {
  if (!currentQuestion.value || flowLoading.value || submitting.value) return
  flowRound.value = rememberQuestion(flowRound.value, currentQuestion.value.question_id, true)
  saveRound()
  const skipId = currentQuestion.value.question_id
  try {
    await skipQuestion(skipId)
  } catch (e) {
    console.error('跳过落痕失败（不影响换题）:', e)
  }
  await loadFlowQuestion(skipId)
}

const restartRound = async () => {
  if (flowLoading.value) return
  flowRound.value = { seen: [], skipped: [] }
  saveRound()
  await loadFlowQuestion()
}
const resumeSkipped = async () => {
  if (flowLoading.value) return
  flowRound.value = { seen: flowRound.value.seen.filter(id => !flowRound.value.skipped.includes(id)), skipped: [] }
  saveRound()
  await loadFlowQuestion()
}

/** 刷题流：抽下一题（四档 未做→错题→跳过 + 本轮已见排除，排除当前题）；范围抽完显示汇总 */
const loadFlowQuestion = async (excludeId?: number) => {
  if (flowLoading.value || submitting.value) return
  const courseId = Number(route.query.module)
  if (!courseId) return
  restoreRound()
  const requestRoundKey = activeRoundKey()
  flowLoading.value = true
  try {
    if (flowRound.value.seen.length >= 1000) {
      questions.value = []
      flowExhausted.value = true
      ElMessage.info('本轮已达到1000题，可主动重新开始本轮')
      return
    }
    const resp = await fetchNextQuestion(courseId, flowNames.value, excludeId, flowPaperId.value, flowRound.value.seen, Boolean(skillGoal.value))
    if (requestRoundKey !== activeRoundKey()) return
    flowStats.value = resp.stats
    if (!resp.question) {
      flowExhausted.value = true
      flowLoadError.value = false
      questions.value = []
      ElMessage.info(resp.reason_code === 'session_exhausted' ? '本轮题目已看完，跳过题可稍后回看' : '本范围没有可抽题')
      return
    }
    flowExhausted.value = false
    flowLoadError.value = false
    // 换题前提炼卡点候选：刷题流的"下一题"走本函数而非 nextQuestion，且必须
    // 在改写 currentQuestion 之前抓快照——快照用当前题的身份与题干（旧题），
    // 会话归旧题、resetAnswer 随后清空；顺序错了会"旧会话配新题身份"
    captureAskForStuck()
    questions.value = [resp.question]
    flowRound.value = rememberQuestion(flowRound.value, resp.question.question_id)
    saveRound()
    currentIndex.value = 0
    resetAnswer()
    showKnowledge.value = false
    // 落档明牌（跳过沉底立项：重复是池子大小的诚实结果，不无声发生）
    if (resp.stats.served_tier === 'wrong' && resp.stats.untouched === 0) {
      ElMessage.info('新题已抽完，正在重现错题——重做答对即退出错题池')
    } else if (resp.stats.served_tier === 'skipped') {
      ElMessage.info('新题与错题已抽完，本题是你之前跳过的')
    }
  } catch (e) {
    console.error('抽题失败:', e)
    if (requestRoundKey !== activeRoundKey()) return
    ElMessage.error('抽题失败，请重试')
    questions.value = []
    flowLoadError.value = true
  } finally {
    flowLoading.value = false
  }
}

/** 刷题流：找同知识点的相似题（排除当前题；没有则提示） */
const flowSimilar = async () => {
  if (flowLoading.value || submitting.value) return
  const node = currentQuestion.value?.kg_node_name
  if (!node) {
    ElMessage.warning('该题未挂接知识点，无法找相似题')
    return
  }
  const requestRoundKey = activeRoundKey()
  try {
    flowLoading.value = true
    const resp = await fetchNextQuestion(Number(route.query.module), [node], currentQuestion.value?.question_id,
      flowPaperId.value, flowRound.value.seen, Boolean(skillGoal.value))
    if (requestRoundKey !== activeRoundKey()) return
    if (!resp.question) {
      ElMessage.info(`「${node}」暂无本轮未看过的待做题`)
      return
    }
    // 相似题也是换题：先按旧题身份抓卡点快照，再改写当前题
    captureAskForStuck()
    questions.value = [resp.question]
    flowRound.value = rememberQuestion(flowRound.value, resp.question.question_id)
    saveRound()
    currentIndex.value = 0
    resetAnswer()
    showKnowledge.value = true // 相似题场景用户已在看考点，直接展开
    ElMessage.success(`已切换至「${node}」的另一道题`)
  } catch (e) {
    console.error('找相似题失败:', e)
    if (requestRoundKey !== activeRoundKey()) return
    ElMessage.error('找相似题失败')
  } finally {
    flowLoading.value = false
  }
}

/** 刷题流：只刷新三态统计（不换题） */
const refreshFlowStats = async () => {
  const courseId = Number(route.query.module)
  if (!courseId) return
  try {
    const resp = await fetchNextQuestion(courseId, flowNames.value, currentQuestion.value?.question_id, flowPaperId.value)
    flowStats.value = resp.stats
  } catch {
    // 统计刷新失败不影响做题
  }
}

const triggerAiAnalysis = async () => {
  if (!currentQuestion.value) return
  if (aiLoading.value) return

  aiLoading.value = true
  showAiAnalysis.value = true
  aiAnalysis.value = null
  try {
    const stuId = authStore.user?.id
    const result = await fetchQuestionAnalysis(
      currentQuestion.value.question_id,
      submittedAnswer.value || undefined,
      stuId,
    )
    aiAnalysis.value = result
    if (result.status === 'db_error') {
      ElMessage.error(result.error_message || 'AI 分析服务异常，请稍后重试')
    } else if (result.status === 'no_data') {
      ElMessage.warning(result.error_message || '题目数据不存在，无法分析')
    }
  } catch (error) {
    console.error('获取 AI 分析失败:', error)
    aiAnalysis.value = null
    ElMessage.error('获取 AI 分析失败，请稍后重试')
  } finally {
    aiLoading.value = false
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
  receiptNotice.value = null
  showAiAnalysis.value = false
  aiAnalysis.value = null
  aiLoading.value = false
  submittedAnswer.value = ''
  // 换题清空题目问答（每个题一段独立会话）
  askMessages.value = []
  askInput.value = ''
  askRunning.value = false
  guidedLevel.value = 0
  usedLecture.value = false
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

<style scoped lang="scss">
.practice-page {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.practice-heading { display: flex; align-items: center; justify-content: space-between; }

/* --- 题头题型/难度徽标 --- */
.q-meta-tag {
  flex-shrink: 0;
}

/* --- 提交后即时判定横幅 --- */
.verdict-banner {
  position: relative;
  overflow: hidden;
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 12px;
  padding: 10px 14px;
  border-radius: var(--radius-sm);
  font-size: 13px;
  font-weight: 700;

  /* 高光文案（连对/破档里程碑；微光层 z-index:0，文字需在其上） */
  .milestone-note {
    position: relative;
    z-index: 1;
    margin-left: auto;
    font-size: 12px;
    font-weight: 600;
    color: var(--color-primary);
    white-space: nowrap;
  }

  .verdict-icon,
  .verdict-text,
  .verdict-sub {
    position: relative;
    z-index: 1;
  }

  .verdict-icon {
    width: 22px;
    height: 22px;
    border-radius: 50%;
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 13px;
    flex-shrink: 0;
  }

  .verdict-sub {
    margin-left: auto;
    font-size: 11px;
    font-weight: 400;
    opacity: 0.85;
  }

  &.correct {
    color: var(--green);
    background: color-mix(in srgb, var(--green) 10%, transparent);
    border: 1px solid color-mix(in srgb, var(--green) 40%, transparent);

    .verdict-icon {
      background: color-mix(in srgb, var(--green) 18%, transparent);
    }
  }

  &.wrong {
    color: var(--red);
    background: color-mix(in srgb, var(--red) 10%, transparent);
    border: 1px solid color-mix(in srgb, var(--red) 40%, transparent);

    .verdict-icon {
      background: color-mix(in srgb, var(--red) 18%, transparent);
    }
  }

  &.partial {
    color: var(--orange);
    background: color-mix(in srgb, var(--orange) 10%, transparent);
    border: 1px solid color-mix(in srgb, var(--orange) 40%, transparent);

    .verdict-icon {
      background: color-mix(in srgb, var(--orange) 18%, transparent);
    }
  }
}

.milestone-fade-enter-active,
.milestone-fade-leave-active {
  transition: opacity 0.4s ease;
}
.milestone-fade-enter-from,
.milestone-fade-leave-to {
  opacity: 0;
}

/* --- 题目问答（提交前后均可用；输入固定面板底部，聊天式） --- */
.ask-panel {
  .ask-log {
    display: flex;
    flex-direction: column;
    gap: 8px;
    padding: 8px 10px;
    margin-bottom: 8px;
    background: var(--bg-primary);
    border: 1px solid var(--bg-divider);
    border-radius: var(--radius-sm);
  }

  .ask-msg {
    display: flex;
    gap: 8px;
    font-size: 12px;
    line-height: 1.6;

    .ask-role {
      flex-shrink: 0;
      font-size: 10px;
      font-weight: 700;
      padding: 1px 8px;
      border-radius: 999px;
      height: fit-content;
      margin-top: 2px;
    }

    .ask-text {
      flex: 1;
      min-width: 0;
      white-space: pre-wrap;
      word-break: break-word;
    }

    .ask-cursor {
      color: var(--color-primary);
      animation: blink 1s step-start infinite;
    }

    &.user .ask-role {
      background: var(--accent-soft);
      color: var(--color-primary);
    }

    &.user .ask-text {
      color: var(--text-secondary);
    }

    &.assistant .ask-role {
      background: color-mix(in srgb, var(--green) 15%, transparent);
      color: var(--green);
    }

    &.assistant .ask-text {
      color: var(--text-primary);
    }
  }

  .ask-guided-row {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 6px;
    padding-bottom: 2px;

    .guided-toggle {
      padding: 4px 10px;
      border-radius: 999px;
      border: 1px solid var(--bg-divider);
      background: transparent;
      color: var(--text-tertiary);
      font-size: 11px;
      font-weight: 600;
      cursor: pointer;
      transition: all 0.18s ease;

      &:hover {
        color: var(--text-primary);
        border-color: var(--accent-border);
      }

      &.on {
        background: var(--accent-soft);
        border-color: var(--accent-border);
        color: var(--color-primary);
      }
    }

    .guided-chip {
      padding: 4px 10px;
      border-radius: 999px;
      border: 1px solid var(--accent-border);
      background: transparent;
      color: var(--color-primary);
      font-size: 11px;
      font-weight: 600;
      cursor: pointer;
      transition: all 0.18s ease;

      &:hover:not(:disabled) {
        background: var(--accent-soft);
      }

      &.unveil {
        border-style: dashed;
        color: var(--text-secondary);
        border-color: var(--bg-divider);

        &:hover:not(:disabled) {
          color: var(--color-primary);
          border-color: var(--accent-border);
        }
      }

      &:disabled {
        opacity: 0.5;
        cursor: not-allowed;
      }
    }

    .guided-note {
      font-size: 11px;
      color: var(--text-tertiary);
    }
  }

  .guided-meta-tag {
    display: inline-block;
    margin-right: 6px;
    padding: 1px 8px;
    border-radius: 999px;
    border: 1px solid var(--accent-border);
    background: var(--accent-soft);
    color: var(--color-primary);
    font-size: 10px;
    font-weight: 600;
    white-space: nowrap;
  }

  .ask-input-row {
    display: flex;
    gap: 8px;

    .ask-input {
      flex: 1;
      min-width: 0;
      background: var(--bg-primary);
      border: 1px solid var(--bg-divider);
      border-radius: 999px;
      padding: 8px 14px;
      font-size: 12px;
      color: var(--text-primary);
      outline: none;
      transition: border-color 0.2s ease;

      &:focus {
        border-color: var(--accent-border);
      }

      &::placeholder {
        color: var(--text-tertiary);
      }
    }

    .ask-send {
      flex-shrink: 0;
      padding: 7px 16px;
      border-radius: 999px;
      border: 1px solid var(--accent-border);
      background: var(--accent-soft);
      color: var(--color-primary);
      font-size: 12px;
      font-weight: 600;
      cursor: pointer;

      &:disabled {
        opacity: 0.5;
        cursor: not-allowed;
      }
    }
  }
}

@keyframes blink {
  50% { opacity: 0; }
}

/* --- 简答题拍照 OCR --- */
.ocr-row {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 10px;

  .ocr-btn {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 6px 14px;
    border-radius: 999px;
    border: 1px solid var(--accent-border);
    background: var(--accent-soft);
    color: var(--color-primary);
    font-size: 12px;
    font-weight: 600;
    cursor: pointer;
    transition: all 0.2s ease;

    .ocr-ico {
      width: 14px;
      height: 14px;
      flex-shrink: 0;
    }

    &:hover:not(:disabled) {
      filter: brightness(1.1);
    }

    &:disabled {
      opacity: 0.55;
      cursor: not-allowed;
    }
  }

  .ocr-btn-ghost {
    background: transparent;
    border-color: var(--bg-divider);
    color: var(--text-secondary);
  }

  .ocr-status {
    font-size: 11px;
    color: var(--text-tertiary);
  }

  .ocr-error {
    color: var(--red);
  }
}

/* --- 填空题按空作答 --- */
.fill-blank-group {
  display: flex;
  flex-direction: column;
  gap: 10px;

  .fill-blank-row {
    display: flex;
    align-items: center;
    gap: 10px;

    .fill-blank-label {
      width: 52px;
      font-size: 12px;
      color: var(--text-tertiary);
      flex-shrink: 0;
    }
  }
}

/* --- 刷题流 --- */
.flow-knowledge-tag {
  cursor: pointer;
}

.flow-stats {
  font-size: 11px;
  color: var(--text-tertiary);
  white-space: nowrap;
}

.flow-exhausted {
  padding: 8px 2px 16px;

  .flow-done-line {
    font-size: 13px;
    color: var(--text-secondary);

    b {
      color: var(--color-primary);
    }
  }

  .flow-done-tip {
    margin-top: 6px;
    font-size: 12px;
    color: var(--text-tertiary);
  }
}

.practice-layout {
  display: flex;
  gap: 16px;
  flex: 1;
  min-height: 0;
}

/* --- 面板（原 glass-card → aly 面板语言） --- */
.glass-card {
  background: var(--bg-secondary);
  border-radius: var(--radius-lg);
  border: 1px solid var(--bg-divider);
  color: var(--text-secondary);
}

/* --- 左侧面板 --- */
.left-panel {
  flex: 3;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.section-container {
  flex: 1;
  /* 动态占比：question-focus=答题为主（7:3），answer-focus=答案为主（35:65） */
  &.question-focus {
    flex: 7;
  }

  &.answer-focus {
    flex: 3;
  }
  display: flex;
  flex-direction: column;
  overflow: hidden;
  padding: 20px;
}

.divider {
  height: 1px;
  background: var(--bg-divider);
  margin: 0 20px;
  flex-shrink: 0;
}

/* --- 右侧面板 --- */
.right-panel {
  flex: 2;
  display: flex;
  flex-direction: column;
  gap: 16px;
  overflow: hidden;
}

.flex-card {
  flex: 1;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  padding: 20px;
}

/* --- 区块标题 --- */
h3 {
  margin: 0 0 12px;
  font-size: 14px;
  font-weight: 700;
  color: var(--text-primary);
  flex-shrink: 0;
}

.title-red {
  color: var(--text-primary);
  margin: 0;
}

.question-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 12px;
  flex-shrink: 0;

  .question-actions {
    display: flex;
    gap: 8px;
  }
}

.stem-content {
  font-size: 14px;
  line-height: 1.8;
  color: var(--text-primary);
  white-space: pre-wrap;
}

.answer-area {
  margin-top: 16px;
}

.answer-title {
  color: var(--text-primary);
  font-size: 13px;
}

.scroll-area {
  flex: 1;
  overflow-y: auto;
  min-height: 0;
  padding-right: 6px;
}

.relative-area {
  position: relative;
}

.explanation-content {
  font-size: 13px;
  line-height: 1.8;
  color: var(--text-secondary);

  p {
    margin: 6px 0;

    strong {
      color: var(--text-primary);
    }
  }
}

.unsubmitted-notice {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--text-tertiary);
  font-size: 12px;
  padding: 16px;
  border: 1px dashed var(--bg-divider);
  border-radius: var(--radius-sm);
}

.spacer {
  height: 12px;
  flex-shrink: 0;
}

/* --- 选项组（EP 暗色渲染） --- */
.custom-radio-group,
.custom-checkbox-group {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 4px 0;
}

:deep(.el-radio),
:deep(.el-checkbox) {
  align-items: flex-start;
  height: auto;
  padding: 8px 12px;
  border-radius: var(--radius-sm);
  background: var(--bg-primary);
  border: 1px solid var(--bg-divider);
  transition: border-color 0.2s ease;

  &:hover {
    border-color: var(--accent-border);
  }
}

:deep(.el-radio__label),
:deep(.el-checkbox__label) {
  white-space: normal;
  line-height: 1.6;
  font-size: 13px;
  color: var(--text-secondary);
}

/* --- AI 分析 --- */
.ai-loading {
  display: flex;
  align-items: center;
  gap: 10px;
  color: var(--text-tertiary);
  font-size: 12px;
  padding: 12px 0;
}

.spinner-ring {
  width: 18px;
  height: 18px;
  border-radius: 50%;
  border: 2px solid var(--bg-divider);
  border-top-color: var(--color-primary);
  animation: spin 0.9s linear infinite;
  flex-shrink: 0;
}

@keyframes spin {
  to { transform: rotate(360deg); }
}

.ai-section {
  margin-bottom: 18px;
}

.ai-section-title {
  margin: 0 0 8px;
  font-size: 12px;
  font-weight: 700;
  color: var(--color-primary);
}

.personal-title {
  color: var(--color-primary);
}

.ai-block {
  font-size: 12px;
  line-height: 1.7;
  color: var(--text-secondary);
  margin-bottom: 8px;

  .ai-label {
    color: var(--text-tertiary);
    font-weight: 600;
  }
}

.verdict-tag {
  margin-left: 8px;
  font-size: 11px;
  font-weight: 700;

  &.correct {
    color: var(--green);
  }

  &.wrong {
    color: var(--red);
  }
}

.misconception-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 6px;
}

.misconception-item {
  background: var(--bg-primary);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-sm);
  padding: 10px 12px;

  .mis-option {
    font-size: 12px;
    font-weight: 600;
    color: var(--text-primary);
    margin-bottom: 6px;
  }

  .mis-line {
    font-size: 11px;
    color: var(--text-secondary);
    line-height: 1.6;
    margin-bottom: 3px;
  }

  .mis-tag {
    display: inline-block;
    font-size: 10px;
    font-weight: 700;
    border-radius: 999px;
    padding: 1px 8px;
    margin-right: 8px;

    &.wrong {
      color: var(--red);
      border: 1px solid var(--red);
    }

    &.trap {
      color: var(--orange);
      border: 1px solid var(--orange);
    }

    &.fix {
      color: var(--green);
      border: 1px solid var(--green);
    }
  }
}

.neighbor-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin-top: 6px;
}

.neighbor-item {
  font-size: 12px;
  color: var(--text-secondary);

  .neighbor-arrow {
    color: var(--color-primary);
    margin-right: 6px;
  }

  .neighbor-name {
    color: var(--text-primary);
    font-weight: 600;
  }

  .neighbor-rel {
    color: var(--text-tertiary);
  }
}

.ai-error {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--orange);
  font-size: 12px;
}
</style>
