<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import {
  ArrowLeft, ArrowRight, ArrowUpRight, BookOpen, Check, CheckCircle2, ChevronRight,
  Clock3, FlaskConical, GitBranch, Lightbulb, ListChecks, MessageCircle,
  Pause, RotateCcw, Sparkles, Target, X,
} from 'lucide-vue-next'
import PreviewTree from '@/components/learning/PreviewTree.vue'
import { useLearningPreview } from '@/features/learning-preview/useLearningPreview'
import {
  activityTitle, completionRule, progressOf, questionOf, QUESTIONS, resultTitle, REVIEW_CARDS,
  SOURCE_LABELS, stageOf, type PreviewRun, type PreviewSource,
} from '@/features/learning-preview/model'

const preview = useLearningPreview()
const { runs, currentRun, missingTask, storageNotice } = preview
const goal = ref('')
const source = ref<PreviewSource>('free')
const minutes = ref(20)
const goalInput = ref<HTMLTextAreaElement | null>(null)
const workspaceElement = ref<HTMLElement | null>(null)
const filter = ref<'ongoing' | 'finished'>('ongoing')
const selectedChoice = ref<number | null>(null)
const helpLevel = ref(0)
const showExplanation = ref(false)
const flipped = ref(false)
const notice = ref('')
const resetDialog = ref(false)
const endDialog = ref(false)
const endTarget = ref<PreviewRun | null>(null)
const freeDialog = ref(false)
const freeChoice = ref<number | null>(null)
const freeSubmitted = ref(false)

const unfinished = computed(() => runs.value.filter(run => ['active', 'paused'].includes(run.status)))
const finished = computed(() => runs.value.filter(run => ['completed', 'ended'].includes(run.status)))
const visibleRuns = computed(() => filter.value === 'ongoing' ? unfinished.value : finished.value)
const stage = computed(() => currentRun.value ? stageOf(currentRun.value) : null)
const question = computed(() => currentRun.value ? questionOf(currentRun.value) : undefined)
const isFinished = computed(() => currentRun.value && ['completed', 'ended'].includes(currentRun.value.status))
const reviewCard = computed(() => currentRun.value
  ? REVIEW_CARDS.find(card => !currentRun.value!.reviewGrades[card.id]) : undefined)
const weakCards = computed(() => currentRun.value ? REVIEW_CARDS.filter(card => {
  const grade = currentRun.value!.reviewGrades[card.id]
  return grade === 'forgot' || grade === 'hard'
}) : [])
const stageNames = computed(() => currentRun.value?.kind === 'review'
  ? ['访问顺序', '空子树', '遍历区别'] : ['回顾要点', '尝试练习', '独立验证'])
const stageIndex = computed(() => currentRun.value?.status === 'completed' ? 3 : currentRun.value?.kind === 'review'
  ? Object.keys(currentRun.value.reviewGrades).length
  : stage.value === 'concept' ? 0 : stage.value === 'practice' ? 1 : stage.value === 'verify' ? 2 : 0)
const conceptPoints = computed(() => currentRun.value?.kind === 'understand'
  ? [{ title: '最多两个孩子', detail: '可以为零、一个或两个' }, { title: '左右有区别', detail: '子树的位置不能互换' }, { title: '递归的结构', detail: '每棵子树也是二叉树' }]
  : [{ title: '左子树', detail: '先把左边递归走完' }, { title: '根节点', detail: '然后访问当前节点' }, { title: '右子树', detail: '再把右边递归走完' }])
const proposedActivities = computed(() => currentRun.value?.kind === 'understand'
  ? [{ title: '认识二叉树', detail: '阅读核心概念，再自己复述' }, { title: '确认本次理解', detail: '本人确认初步了解，之后可以另开解题目标' }]
  : currentRun.value?.kind === 'review'
    ? REVIEW_CARDS.map(card => ({ title: card.title, detail: '先回忆，再翻卡核对并如实自评' }))
    : [{ title: '回顾递归访问顺序', detail: '每棵子树都重复“左 → 根 → 右”' }, { title: '尝试一道练习', detail: '可以使用提示，提交后再看讲解' }, { title: '用新题独立验证', detail: '两棵不同的新树；用了帮助就另换新题' }])

watch(() => `${currentRun.value?.id}:${currentRun.value?.questionIndex}:${currentRun.value?.pending?.choice}`, () => {
  selectedChoice.value = currentRun.value?.pending?.choice ?? null
  helpLevel.value = 0
  showExplanation.value = false
  flipped.value = false
}, { immediate: true })
watch(() => reviewCard.value?.id, () => { flipped.value = false })
watch(() => `${currentRun.value?.id}:${currentRun.value?.questionIndex}:${currentRun.value?.status}:${currentRun.value?.planConfirmed}`, async () => {
  await nextTick()
  workspaceElement.value?.scrollIntoView({ block: 'start' })
}, { flush: 'post' })

async function fillGoal(text: string, from: PreviewSource = 'free') {
  goal.value = text
  source.value = from
  notice.value = ''
  if (currentRun.value || missingTask.value) await preview.overview()
  await nextTick()
  goalInput.value?.focus()
}
function startGoal() {
  if (!preview.create(goal.value, source.value, minutes.value)) {
    notice.value = runs.value.length >= 20 ? '这次演示最多保留 20 个目标，可以重置演示后重新体验。' : '先写下一个想学的目标。'
    return
  }
  goal.value = ''
  source.value = 'free'
  filter.value = 'ongoing'
  notice.value = ''
}
function returnToOverview() {
  if (isFinished.value) filter.value = 'finished'
  preview.overview()
}
function askForHelp() {
  if (!currentRun.value || !question.value) return
  if (!currentRun.value.pending) preview.help(currentRun.value)
  helpLevel.value = Math.min(2, helpLevel.value + 1)
}
function submitAnswer() {
  if (currentRun.value && selectedChoice.value !== null) preview.submit(currentRun.value, selectedChoice.value)
}
function nextQuestion() {
  if (!currentRun.value) return
  preview.next(currentRun.value)
  selectedChoice.value = null
  helpLevel.value = 0
  showExplanation.value = false
}
function requestEnd(run: PreviewRun) {
  endTarget.value = run
  endDialog.value = true
}
function confirmEnd() {
  if (endTarget.value) preview.end(endTarget.value)
  endDialog.value = false
}
function openFreePractice() {
  freeChoice.value = null
  freeSubmitted.value = false
  freeDialog.value = true
}
function statusText(run: PreviewRun) {
  return { active: '进行中', paused: '已暂停', completed: '已完成', ended: '已结束' }[run.status]
}
function nextButtonText(run: PreviewRun) {
  if (run.pending?.stage === 'practice') return run.pending.correct ? '去独立验证' : '再试一次'
  return run.pending?.correct && !run.pending.assisted ? '继续验证下一棵树' : '换一道新题试试'
}
</script>

<template>
  <div class="learning-preview">
    <div ref="workspaceElement" class="workspace">
      <div class="preview-bar">
        <span class="preview-label"><FlaskConical :size="14" />交互预览</span>
        <span>演示内容 · 不写入真实学习记录</span>
        <button class="text-button reset-link" @click="resetDialog = true"><RotateCcw :size="13" />重置演示</button>
      </div>
      <p v-if="storageNotice" class="inline-notice" role="alert">{{ storageNotice }}</p>

      <template v-if="!currentRun">
        <header class="workspace-heading">
          <div>
            <div class="eyebrow"><span class="eyebrow-dot" />数据结构 · 持续学习</div>
            <h1>每个目标，都有下一步<span>。</span></h1>
            <p>想了解一个概念，还是独立解决一道题？从你的目标开始。</p>
          </div>
          <div class="heading-note"><Target :size="21" /><span>按自己的节奏<br><strong>开始，也可以继续</strong></span></div>
        </header>

        <section class="goal-composer" aria-labelledby="goal-label">
          <label id="goal-label" for="learning-goal"><Sparkles :size="17" />这次，想学会什么？</label>
          <div class="goal-input-wrap">
            <textarea id="learning-goal" ref="goalInput" v-model="goal" maxlength="400" rows="2"
              placeholder="比如：我想独立完成二叉树的中序遍历，今天先学 20 分钟。"
              aria-describedby="goal-hint" @keydown.ctrl.enter.prevent="startGoal" />
            <span v-if="source !== 'free'" class="source-chip">来自{{ SOURCE_LABELS[source] }}<button aria-label="改为自由目标" @click="source = 'free'"><X :size="11" /></button></span>
          </div>
          <div class="composer-tools">
            <div class="time-picker" role="group" aria-label="本次预计学习时间">
              <Clock3 :size="14" /><span>先学</span>
              <button v-for="value in [10, 20, 30]" :key="value" :class="{ selected: minutes === value }"
                :aria-pressed="minutes === value" @click="minutes = value">{{ value }} 分钟</button>
            </div>
            <button class="primary-button" :disabled="!goal.trim()" @click="startGoal">安排这次学习<ArrowRight :size="16" /></button>
          </div>
          <div id="goal-hint" class="goal-examples">
            <span>试试</span>
            <button @click="fillGoal('了解二叉树的基本概念')">了解二叉树<ArrowUpRight :size="12" /></button>
            <button @click="fillGoal('独立完成二叉树的中序遍历')">独立做遍历题<ArrowUpRight :size="12" /></button>
            <button @click="fillGoal('处理今天选定的 3 项复习', 'review')">处理今天的复习<ArrowUpRight :size="12" /></button>
          </div>
        </section>

        <div class="source-entries" aria-label="从已有内容开始一个目标">
          <button @click="fillGoal('独立完成二叉树的中序遍历', 'skill')"><span class="entry-icon"><GitBranch :size="18" /></span><span><strong>从技能树出发</strong><small>选一个知识点，接着学</small></span><ChevronRight :size="15" /></button>
          <button @click="fillGoal('处理今天选定的 3 项复习', 'review')"><span class="entry-icon"><ListChecks :size="18" /></span><span><strong>处理今日复习</strong><small>围绕这次选定的内容</small></span><ChevronRight :size="15" /></button>
          <button @click="fillGoal('弄清左右子树的中序遍历顺序', 'stuck')"><span class="entry-icon"><Lightbulb :size="18" /></span><span><strong>解决一个卡点</strong><small>把具体困难，一步步拆开</small></span><ChevronRight :size="15" /></button>
        </div>

        <p v-if="notice || missingTask" class="inline-notice" role="status">{{ notice || '这个演示任务不在当前标签页或当前账号中。你可以继续下面的目标，或创建一个新的。' }}</p>

        <div class="overview-grid">
          <section class="task-section" aria-labelledby="tasks-heading">
            <div class="section-heading"><h2 id="tasks-heading">你的学习目标<span>{{ unfinished.length }} 个待继续</span></h2><span class="quiet-label">进度随时保留</span></div>
            <div class="task-tabs" role="tablist" aria-label="目标状态">
              <button role="tab" :aria-selected="filter === 'ongoing'" :class="{ active: filter === 'ongoing' }" @click="filter = 'ongoing'">待继续<span>{{ unfinished.length }}</span></button>
              <button role="tab" :aria-selected="filter === 'finished'" :class="{ active: filter === 'finished' }" @click="filter = 'finished'">已结束<span>{{ finished.length }}</span></button>
            </div>
            <div v-if="!visibleRuns.length" class="empty-state"><Target :size="28" /><h3>{{ filter === 'ongoing' ? '从一个小目标开始' : '还没有结束的目标' }}</h3><p>{{ filter === 'ongoing' ? '写下想学的内容，不必一次安排整个学期。' : '完成或主动结束的目标，会保留在这里。' }}</p></div>
            <article v-for="run in visibleRuns" :key="run.id" class="task-card" :class="{ 'is-paused': run.status === 'paused' }">
              <div class="task-topline"><span class="task-source"><component :is="run.kind === 'review' ? ListChecks : GitBranch" :size="13" />{{ SOURCE_LABELS[run.source] }}</span><span class="status-pill" :class="run.status"><span />{{ statusText(run) }}</span></div>
              <h3>{{ run.goal }}</h3>
              <p class="task-current"><span v-if="run.status === 'active'" class="live-dot" />{{ activityTitle(run) }}</p>
              <div class="task-progress" :aria-label="`${progressOf(run).done}/${progressOf(run).total} 项活动已处理`"><span v-for="index in progressOf(run).total" :key="index" :class="{ done: index <= progressOf(run).done }" /></div>
              <div class="task-bottom"><span><Clock3 :size="12" />约 {{ run.minutes }} 分钟<span class="meta-divider">·</span>{{ progressOf(run).done }}/{{ progressOf(run).total }} 项活动已处理</span><div><button v-if="run.status === 'active'" class="icon-button" aria-label="暂停这个目标" @click="preview.pause(run)"><Pause :size="15" /></button><button class="continue-button" @click="preview.open(run)">{{ ['completed', 'ended'].includes(run.status) ? '查看回顾' : '继续学习' }}<ArrowRight :size="14" /></button></div></div>
            </article>
            <div class="independent-practice"><span>只是想随手做几道？也可以。</span><button class="text-button" @click="openFreePractice">去自由练习<ArrowUpRight :size="13" /></button></div>
          </section>

          <aside class="overview-aside">
            <section class="how-card"><div class="eyebrow">让每次学习接得上</div><h3>有目标，<br>也有清楚的下一步。</h3><div class="how-step"><span><Target :size="15" /></span><div><strong>先说想做到什么</strong><p>目标可大可小，安排跟着你走。</p></div></div><div class="how-step"><span><BookOpen :size="15" /></span><div><strong>一次专注一个活动</strong><p>需要帮助时，留在当前题里解决。</p></div></div><div class="how-step"><span><CheckCircle2 :size="15" /></span><div><strong>用合适的证据确认</strong><p>看懂了、练过了、独立做对了，分别记录。</p></div></div><div class="how-footer"><RotateCcw :size="14" />离开一会儿，也能从这里继续。</div></section>
            <div class="preview-footnote"><FlaskConical :size="15" /><p>这版可体验目标创建、切换、辅导与恢复。演示进度只保留在当前浏览器标签页。</p></div>
          </aside>
        </div>
      </template>

      <template v-else>
        <header class="session-heading">
          <button class="back-link" @click="returnToOverview"><ArrowLeft :size="15" />所有目标</button>
          <div class="session-title-row"><div><div class="session-meta"><span>{{ SOURCE_LABELS[currentRun.source] }}</span><span>数据结构</span><span><Clock3 :size="12" />约 {{ currentRun.minutes }} 分钟</span></div><h1>{{ currentRun.goal }}</h1></div><div v-if="!isFinished" class="session-actions"><button class="secondary-button" @click="openFreePractice">暂时自由练习<ArrowUpRight :size="14" /></button><button class="icon-button" aria-label="暂停当前目标" title="暂停当前目标" @click="preview.pause(currentRun)"><Pause :size="16" /></button><button class="icon-button" aria-label="结束当前目标" title="结束当前目标" @click="requestEnd(currentRun)"><X :size="17" /></button></div></div>
        </header>

        <div class="session-grid">
          <div class="learning-main">
            <div v-if="currentRun.kind !== 'custom' && currentRun.kind !== 'understand' && stage !== 'plan'" class="activity-steps" aria-label="本次活动安排"><div v-for="(name, index) in stageNames" :key="name" :class="{ current: index === stageIndex, done: index < stageIndex }"><span><Check v-if="index < stageIndex" :size="12" /><template v-else>{{ index + 1 }}</template></span>{{ name }}<ChevronRight v-if="index < 2" :size="13" class="step-arrow" /></div></div>

            <section v-if="isFinished" class="learning-card result-card">
              <div class="result-icon" :class="{ ended: currentRun.status === 'ended' }"><CheckCircle2 v-if="currentRun.status === 'completed'" :size="33" /><Pause v-else :size="30" /></div>
              <div class="eyebrow">这一次的学习回顾</div><h2>{{ resultTitle(currentRun) }}</h2>
              <p v-if="currentRun.status === 'ended'">已保留本次 {{ progressOf(currentRun).done }} 项活动的进度。未达到的要求仍会列在回顾中。</p>
              <p v-else-if="currentRun.kind === 'traversal'">你在两棵不同的新树上完成了独立验证。这个小目标，有了清楚的完成依据。</p>
              <p v-else-if="currentRun.kind === 'understand'">你已确认初步了解二叉树。这里记录的是本次理解，不等同于独立解题验证。</p>
              <p v-else>本次选定的复习内容已处理。回忆困难的部分，可以留给下一次巩固。</p>
              <div class="evidence-grid"><div><span>本次完成依据</span><strong v-if="currentRun.kind === 'traversal'">{{ currentRun.independentIds.length }}/2 棵新树独立通过</strong><strong v-else-if="currentRun.kind === 'review'">{{ Object.keys(currentRun.reviewGrades).length }}/3 项有效自评</strong><strong v-else>{{ currentRun.conceptDone ? '本人确认初步了解' : '尚未确认' }}</strong></div><div><span>{{ currentRun.kind === 'review' ? '仍可巩固' : '学习过程' }}</span><strong v-if="currentRun.kind === 'review'">{{ weakCards.length }} 项回忆仍有困难</strong><strong v-else>{{ currentRun.attempts.length }} 次尝试 · {{ currentRun.attempts.filter(a => a.assisted).length }} 次使用帮助</strong></div></div>
              <ul v-if="weakCards.length" class="weak-list"><li v-for="card in weakCards" :key="card.id"><Lightbulb :size="14" />{{ card.title }}</li></ul>
              <p class="result-note">{{ currentRun.status === 'ended' ? '主动结束不等于目标达成，已发生的进度仍然保留。' : currentRun.kind === 'traversal' ? '这是本次范围的验证结果，之后仍可以通过复习保持熟练。' : '过程完成与能力验证分别记录，按你的目标来判断。' }}</p>
              <button class="primary-button" @click="returnToOverview">返回目标列表<ArrowRight :size="16" /></button>
            </section>

            <section v-else-if="stage === 'missing'" class="learning-card resource-gap"><Target :size="35" /><h2>目标已经保留，内容还需要匹配</h2><p>这个交互预览提供二叉树与复习示例。你输入的目标会按原文保留，暂时不会用不相关的题目替代。</p><div class="scope-note"><span>你的目标</span><strong>{{ currentRun.goal }}</strong></div><button class="primary-button" @click="fillGoal('独立完成二叉树的中序遍历')">用遍历示例体验完整流程<ArrowRight :size="15" /></button><button class="text-button" @click="returnToOverview">先保留这个目标</button></section>

            <section v-else-if="stage === 'plan'" class="learning-card arrangement-card">
              <span class="content-kicker"><ListChecks :size="14" />开始前，先看清安排</span>
              <h2>这次，我们这样学。</h2>
              <p>先确认范围和完成依据，合适就开始。也可以先保留安排，稍后再继续。</p>
              <ol class="proposed-activities"><li v-for="(activity, index) in proposedActivities" :key="activity.title"><span>{{ index + 1 }}</span><div><strong>{{ activity.title }}</strong><p>{{ activity.detail }}</p></div></li></ol>
              <div class="memory-note"><Target :size="17" /><p><strong>本次完成依据</strong><br>{{ completionRule(currentRun) }}</p></div>
              <p class="quiet-note">这是固定内容的交互示例。所选 {{ currentRun.minutes }} 分钟作为本次时间偏好，不代表已做个性化排程。</p>
              <div class="card-actions"><button class="text-button" @click="returnToOverview">先保留安排</button><button class="primary-button" @click="preview.confirm(currentRun)">按这个安排开始<ArrowRight :size="15" /></button></div>
            </section>

            <section v-else-if="stage === 'concept'" class="learning-card concept-card"><span class="content-kicker"><BookOpen :size="14" />先回顾一个要点</span><h2>{{ currentRun.kind === 'understand' ? '先认识二叉树' : '每到一个节点，都重复同一个顺序。' }}</h2><p v-if="currentRun.kind === 'understand'">二叉树中，每个节点最多有两个子节点，分别叫左孩子和右孩子。左右子树的位置有区别，不能随意交换。</p><p v-else>中序遍历并不是只看一遍“左、根、右”。每一棵子树，都要按这个顺序走完。</p><div class="concept-illustration"><PreviewTree :nodes="QUESTIONS[0]!.nodes" /></div><div class="order-cards"><template v-for="(point, index) in conceptPoints" :key="point.title"><ChevronRight v-if="index" :size="15" /><div><span>0{{ index + 1 }}</span><strong>{{ point.title }}</strong><small>{{ point.detail }}</small></div></template></div><div class="memory-note"><Lightbulb :size="16" /><p>{{ currentRun.kind === 'understand' ? '空树也是二叉树；没有孩子的节点叫叶节点。接下来可以自己复述一下。' : '每到一个节点，先问自己：“它的左子树走完了吗？”空子树直接返回，不输出节点。' }}</p></div><div class="card-actions"><span>{{ currentRun.kind === 'understand' ? '由你确认这次是否初步了解' : '接下来试做一道，提示随时可用' }}</span><button class="primary-button" @click="preview.acknowledge(currentRun)">{{ currentRun.kind === 'understand' ? '我已初步了解' : '开始试一道' }}<ArrowRight :size="15" /></button></div></section>

            <section v-else-if="stage === 'review' && reviewCard" class="learning-card review-card"><span class="content-kicker"><ListChecks :size="14" />选定范围 · {{ Object.keys(currentRun.reviewGrades).length + 1 }}/3</span><h2>{{ reviewCard.title }}</h2><p>先回忆，再翻卡核对。按这一次的真实感受选择就好。</p><button class="flash-card" :class="{ flipped }" :aria-pressed="flipped" @click="flipped = !flipped"><span class="flash-label">{{ flipped ? '参考内容' : '想一想' }}</span><strong>{{ flipped ? reviewCard.answer : reviewCard.prompt }}</strong><span class="flip-prompt"><RotateCcw :size="13" />{{ flipped ? '点击回到问题' : '点击翻卡核对' }}</span></button><div class="review-grades"><button :disabled="!flipped" @click="preview.grade(currentRun, reviewCard.id, 'forgot')"><span>忘了</span><small>这次没回忆起来</small></button><button :disabled="!flipped" @click="preview.grade(currentRun, reviewCard.id, 'hard')"><span>有些费劲</span><small>需要一点帮助</small></button><button :disabled="!flipped" @click="preview.grade(currentRun, reviewCard.id, 'good')"><span>回忆顺利</span><small>能自己说清楚</small></button></div><p class="quiet-note">处理复习项与独立解题验证是两种证据。这次选择不会更新真实复习排期。</p></section>

            <section v-else-if="question" class="learning-card question-card">
              <div class="question-topline"><span class="content-kicker"><span class="question-type">单选</span>{{ stage === 'verify' ? `独立验证 · ${currentRun.independentIds.length}/2` : '尝试练习' }}</span><span class="quiet-label">演示题</span></div>
              <h2>这棵树的中序遍历序列是？</h2><p>先在心里走一遍，再选择你认为正确的序列。</p>
              <div class="question-tree"><PreviewTree :nodes="question.nodes" /></div>
              <fieldset class="answer-options"><legend class="sr-only">选择中序遍历序列</legend><label v-for="(choice, index) in question.choices" :key="`${question.id}-${index}`" class="answer-option" :class="{ selected: selectedChoice === index, wrong: currentRun.pending?.choice === index && !currentRun.pending.correct, right: showExplanation && question.correct === index }"><input v-model="selectedChoice" type="radio" :name="question.id" :value="index" :disabled="!!currentRun.pending" /><span class="option-letter">{{ String.fromCharCode(65 + index) }}</span><span class="option-sequence">{{ choice }}</span><Check v-if="showExplanation && question.correct === index" :size="15" /></label></fieldset>
              <div v-if="!currentRun.pending && currentRun.helpedIds.includes(question.id)" class="assisted-note"><Lightbulb :size="14" />本题使用了帮助，会记为辅助练习；接下来换一道新题独立验证。</div>
              <div v-if="currentRun.pending" class="answer-feedback" :class="{ correct: currentRun.pending.correct }" role="status"><CheckCircle2 v-if="currentRun.pending.correct" :size="19" /><Lightbulb v-else :size="19" /><div><strong>{{ !currentRun.pending.correct ? '这次还没走对，可以换个角度再想想。' : stage === 'verify' && currentRun.pending.assisted ? '辅助练习完成，独立验证还需要新题。' : stage === 'verify' ? '这一棵树，已独立通过。' : '答对了，接下来试试独立完成。' }}</strong><p>{{ !currentRun.pending.correct ? '你可以先看讲解，弄清每一步访问的时机。' : currentRun.pending.assisted ? '已保留使用帮助的记录，不把它计作独立验证。' : '结果已保留在这次演示任务中。' }}</p></div></div>
              <div class="card-actions"><button class="text-button" @click="currentRun.pending ? showExplanation = !showExplanation : askForHelp()"><component :is="currentRun.pending ? BookOpen : MessageCircle" :size="15" />{{ currentRun.pending ? '看看讲解' : '给我一点提示' }}</button><button v-if="!currentRun.pending" class="primary-button" :disabled="selectedChoice === null" @click="submitAnswer">提交答案<ArrowRight :size="15" /></button><button v-else class="primary-button" @click="nextQuestion">{{ nextButtonText(currentRun) }}<ArrowRight :size="15" /></button></div>
            </section>

            <section v-else class="learning-card resource-gap"><BookOpen :size="32" /><h2>这组演示题已经用完</h2><p>独立验证还未满足，已保留真实的演示进度。可以返回目标列表，或重置演示重新体验。</p><button class="secondary-button" @click="returnToOverview">保留目标，稍后继续</button></section>
            <p v-if="!isFinished" class="session-bottom-note"><RotateCcw :size="13" />返回列表或离开页面，目标仍然保留。只有主动暂停或结束，才会改变状态。</p>
          </div>

          <aside class="session-aside">
            <section class="contract-card"><div class="contract-icon"><Target :size="19" /></div><h3>这次，怎样算完成？</h3><p>{{ completionRule(currentRun) }}</p><div class="contract-progress"><span>活动进度</span><strong>{{ progressOf(currentRun).done }}<small> / {{ progressOf(currentRun).total }}</small></strong></div><div class="single-progress"><span :style="{ width: `${progressOf(currentRun).done / progressOf(currentRun).total * 100}%` }" /></div><div class="contract-footer">{{ currentRun.kind === 'review' ? '处理范围，不等于全部掌握' : currentRun.kind === 'understand' ? '初步理解，由你确认' : currentRun.kind === 'custom' ? '先匹配内容，再安排活动' : '辅助完成与独立验证分别记录' }}</div></section>
            <section v-if="question && !isFinished && ['practice', 'verify'].includes(stage || '')" class="help-card"><div class="help-heading"><MessageCircle :size="17" /><h3>卡住了，也没关系</h3></div><p class="help-intro">先给一点方向，解题过程留给你。</p><div class="help-tabs"><button :class="{ active: !showExplanation }" @click="showExplanation = false">提示</button><button :disabled="!currentRun.pending" :class="{ active: showExplanation }" :title="!currentRun.pending ? '提交后可以查看讲解' : '查看本题讲解'" @click="showExplanation = true">讲解</button></div><template v-if="showExplanation && currentRun.pending"><div class="tutor-message"><span class="tutor-label"><BookOpen :size="12" />本题讲解</span><p>{{ question.explanation }}</p></div></template><template v-else-if="helpLevel"><div class="tutor-message"><span class="tutor-label"><Sparkles :size="12" />提示 {{ helpLevel }}</span><p>{{ helpLevel === 1 ? '先把整棵树分成左子树、根、右子树。只看左子树，你会从哪里开始？' : '遇到一个节点时，先递归处理它的左边。直到左边没有节点了，才访问当前节点，然后处理它的右边。' }}</p></div><button v-if="helpLevel < 2 && !currentRun.pending" class="secondary-button help-next" @click="askForHelp">再给一点方向<ChevronRight :size="13" /></button></template><template v-else><div class="help-empty"><Lightbulb :size="24" /><p>不确定从哪里开始？<br>可以先想清一个小步骤。</p></div><button class="secondary-button help-next" @click="askForHelp">{{ currentRun.pending ? '回顾解题思路' : '给我一点提示' }}<ChevronRight :size="13" /></button></template><p class="help-footnote">{{ stage === 'verify' && !currentRun.pending ? '这里也可以求助；使用帮助后，会另换新题验证。' : '讲解只在提交之后开放。' }}</p></section>
            <div v-else class="session-reminder"><BookOpen :size="17" /><p>{{ isFinished ? '完成依据和学习过程分别保留，下一次可以从新的目标出发。' : '先完成眼前这个小活动，不用急着学完整章。' }}</p></div>
          </aside>
        </div>
      </template>
    </div>

    <el-dialog v-model="resetDialog" title="重新体验这版交互？" width="420px" align-center><p class="dialog-copy">将清空当前标签页内的演示目标，并恢复两个初始示例。真实学习记录不受影响。</p><template #footer><button class="secondary-button" @click="resetDialog = false">继续当前演示</button><button class="primary-button" @click="preview.reset(); resetDialog = false; filter = 'ongoing'">重置演示</button></template></el-dialog>
    <el-dialog v-model="endDialog" title="结束这次学习" width="440px" align-center><p class="dialog-copy">“{{ endTarget?.goal }}” 的已有进度会保留。尚未达到的要求会显示为未完成，不会因为结束就算作学会。</p><template #footer><button class="secondary-button" @click="endDialog = false">继续学习</button><button class="primary-button" @click="confirmEnd">结束并保留进度</button></template></el-dialog>
    <el-dialog v-model="freeDialog" title="自由练习" width="min(640px, 92vw)" align-center><div class="free-practice"><div class="free-note"><ArrowUpRight :size="15" />这是独立的演示练习，不附着到任何持续目标。</div><h3>这棵树的中序遍历序列是？</h3><PreviewTree :nodes="QUESTIONS[0]!.nodes" /><fieldset class="answer-options"><legend class="sr-only">选择自由练习的答案</legend><label v-for="(choice, index) in QUESTIONS[0]!.choices" :key="index" class="answer-option" :class="{ selected: freeChoice === index }"><input v-model="freeChoice" type="radio" name="free-practice" :value="index" :disabled="freeSubmitted" /><span class="option-letter">{{ String.fromCharCode(65 + index) }}</span><span class="option-sequence">{{ choice }}</span></label></fieldset><p v-if="freeSubmitted" class="free-result" role="status">{{ freeChoice === QUESTIONS[0]!.correct ? '答对了。' : '再回顾一下：先左子树，再根节点，再右子树。' }}这次独立练习已结束，原目标的进度保持不变。</p></div><template #footer><button class="secondary-button" @click="freeDialog = false">{{ currentRun ? '返回原目标' : '返回目标列表' }}</button><button v-if="!freeSubmitted" class="primary-button" :disabled="freeChoice === null" @click="freeSubmitted = true">提交演示答案</button></template></el-dialog>
  </div>
</template>

<style scoped lang="scss">
/* 工作台主区固定高度且裁切溢出，页面自身必须承接滚动。 */
.learning-preview { height: 100%; overflow-y: auto; color: var(--text-primary); background: var(--bg-primary); }
.workspace { max-width: 1216px; margin: 0 auto; padding: 26px 42px 60px; }
button, textarea { font: inherit; }
button { cursor: pointer; }
button:disabled { cursor: not-allowed; opacity: .42; }
button:focus-visible, textarea:focus-visible, .answer-option:has(input:focus-visible) { outline: 2px solid var(--color-primary); outline-offset: 4px; }
button { -webkit-tap-highlight-color: transparent; }
.preview-bar { display: flex; align-items: center; gap: 12px; padding-bottom: 19px; border-bottom: 1px solid var(--bg-divider); color: var(--text-tertiary); font-size: 11px; }
.preview-label { display: inline-flex; align-items: center; gap: 5px; font-weight: 600; color: var(--text-secondary); }
.reset-link { margin-left: auto; }
.text-button { display: inline-flex; justify-content: center; align-items: center; gap: 6px; border: 0; background: transparent; color: var(--text-secondary); padding: 4px 0; font-size: 12px; }
.text-button:hover, .back-link:hover { color: var(--color-primary); }
.workspace-heading { display: flex; justify-content: space-between; gap: 24px; align-items: center; padding: 34px 0 25px; }
.eyebrow { display: flex; align-items: center; gap: 7px; font-size: 10px; font-weight: 600; letter-spacing: 1.6px; color: var(--text-tertiary); }
.eyebrow-dot { width: 5px; height: 5px; border-radius: 50%; background: var(--color-primary); }
.workspace-heading h1 { margin: 12px 0 10px; font-size: clamp(23px, 2.6vw, 32px); line-height: 1.4; font-weight: 650; letter-spacing: -.8px; }
.workspace-heading h1 > span { color: var(--color-primary); }
.workspace-heading p { margin: 0; color: var(--text-secondary); font-size: 12px; line-height: 1.8; }
.heading-note { display: flex; gap: 12px; align-items: center; color: var(--text-tertiary); font-size: 11px; line-height: 1.9; }
.heading-note > svg { color: var(--color-primary); }
.heading-note strong { color: var(--text-secondary); font-weight: 500; }
.goal-composer { border: 1px solid var(--accent-border); border-radius: 17px; background: var(--bg-secondary); overflow: hidden; box-shadow: 0 6px 28px color-mix(in srgb, var(--accent-soft) 35%, transparent); }
.goal-composer > label { display: flex; gap: 8px; align-items: center; padding: 22px 25px 0; font-size: 13px; font-weight: 600; }
.goal-composer > label svg { color: var(--color-primary); }
.goal-input-wrap { padding: 13px 25px 0; }
textarea { resize: vertical; width: 100%; min-height: 70px; max-height: 180px; color: var(--text-primary); font-size: 15px; line-height: 1.8; background: transparent; border: none; padding: 0; outline: none; }
textarea::placeholder { color: var(--text-tertiary); opacity: .8; }
.source-chip { display: inline-flex; align-items: center; gap: 6px; font-size: 10px; padding: 3px 7px; border-radius: 4px; background: var(--accent-soft); color: var(--color-primary); }
.source-chip button { display: flex; padding: 1px; background: none; color: inherit; border: 0; }
.composer-tools { display: flex; align-items: center; justify-content: space-between; gap: 15px; padding: 10px 24px 18px; }
.time-picker { display: flex; align-items: center; gap: 6px; color: var(--text-tertiary); font-size: 11px; }
.time-picker > span { margin: 0 5px 0 0; }
.time-picker button { border: 1px solid transparent; background: transparent; color: var(--text-secondary); border-radius: 6px; padding: 5px 9px; font-size: 10px; white-space: nowrap; }
.time-picker button.selected { border-color: var(--accent-border); background: var(--accent-soft); color: var(--color-primary); }
.primary-button, .secondary-button { display: inline-flex; align-items: center; justify-content: center; gap: 8px; border-radius: 8px; font-size: 12px; padding: 10px 15px; white-space: nowrap; line-height: 1.5; transition: background .15s, transform .15s; }
.primary-button { border: 1px solid var(--color-primary); background: var(--color-primary); color: #fff; font-weight: 600; }
:global(html[data-theme='dark']) .primary-button { color: #24151e; }
.primary-button:not(:disabled):hover { filter: brightness(1.08); transform: translateY(-1px); }
.secondary-button { background: var(--bg-secondary); color: var(--text-secondary); border: 1px solid var(--bg-divider); }
.secondary-button:not(:disabled):hover { background: var(--bg-container); border-color: var(--accent-border); }
.goal-examples { display: flex; gap: 8px; align-items: center; padding: 12px 24px; border-top: 1px solid var(--bg-divider); background: color-mix(in srgb, var(--bg-container) 55%, var(--bg-secondary)); font-size: 10px; }
.goal-examples > span { color: var(--text-tertiary); margin-right: 4px; }
.goal-examples button { display: flex; align-items: center; gap: 9px; font-size: 10px; background: var(--bg-secondary); border: 1px solid var(--bg-divider); border-radius: 5px; padding: 5px 8px; color: var(--text-secondary); }
.goal-examples button:hover { border-color: var(--accent-border); color: var(--color-primary); }
.source-entries { display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; margin: 16px 0 31px; }
.source-entries > button { display: flex; align-items: center; text-align: left; gap: 11px; padding: 16px; border: 1px solid var(--bg-divider); border-radius: 10px; background: var(--bg-secondary); color: var(--text-primary); transition: border-color .15s; }
.source-entries > button:hover { border-color: var(--accent-border); }
.entry-icon { display: flex; align-items: center; justify-content: center; width: 34px; height: 34px; flex-shrink: 0; border-radius: 9px; color: var(--text-secondary); background: var(--bg-container); }
.source-entries strong { display: block; font-size: 11px; font-weight: 600; }
.source-entries small { display: block; font-size: 10px; color: var(--text-tertiary); margin-top: 5px; }
.source-entries > button > svg { margin-left: auto; color: var(--text-tertiary); flex-shrink: 0; }
.overview-grid, .session-grid { display: grid; grid-template-columns: minmax(0, 1fr) 278px; gap: 24px; align-items: start; }
.section-heading { display: flex; justify-content: space-between; align-items: center; gap: 10px; margin-bottom: 14px; }
.section-heading h2 { font-size: 14px; font-weight: 600; margin: 0; }
.section-heading h2 > span { font-size: 10px; font-weight: 400; color: var(--text-tertiary); margin-left: 10px; }
.quiet-label { font-size: 10px; color: var(--text-tertiary); }
.task-tabs { display: flex; gap: 21px; border-bottom: 1px solid var(--bg-divider); margin-bottom: 16px; }
.task-tabs button { display: flex; align-items: center; gap: 6px; padding: 0 0 11px; border: none; border-bottom: 2px solid transparent; color: var(--text-tertiary); font-size: 11px; background: none; }
.task-tabs button.active { color: var(--text-primary); border-bottom-color: var(--color-primary); }
.task-tabs button > span { font-size: 9px; background: var(--bg-container); padding: 1px 5px; border-radius: 4px; }
.task-card { background: var(--bg-secondary); border: 1px solid var(--bg-divider); border-radius: 12px; padding: 19px 20px 15px; margin-bottom: 12px; transition: border-color .15s; }
.task-card:hover { border-color: var(--accent-border); }
.task-topline, .task-bottom { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.task-source { display: inline-flex; align-items: center; gap: 6px; color: var(--text-tertiary); font-size: 10px; }
.status-pill { display: inline-flex; align-items: center; gap: 4px; padding: 3px 6px; border-radius: 4px; font-size: 9px; color: var(--text-tertiary); background: var(--bg-container); }
.status-pill > span { width: 4px; height: 4px; border-radius: 50%; background: currentColor; }
.status-pill.active { color: var(--color-primary); background: var(--accent-soft); }
.status-pill.completed { color: var(--soft-right); background: var(--soft-right-bg); }
.task-card h3 { font-size: 14px; font-weight: 600; margin: 12px 0 9px; line-height: 1.6; }
.task-current { display: flex; align-items: center; gap: 7px; margin: 0; font-size: 11px; color: var(--text-secondary); }
.live-dot { width: 5px; height: 5px; background: var(--color-primary); border-radius: 50%; }
.task-progress { display: flex; gap: 5px; margin: 16px 0 13px; }
.task-progress > span { height: 3px; background: var(--bg-divider); border-radius: 3px; flex: 1; }
.task-progress > span.done { background: var(--color-primary); opacity: .8; }
.is-paused .task-progress > span.done { background: var(--text-tertiary); }
.task-bottom > span { display: flex; align-items: center; gap: 5px; color: var(--text-tertiary); font-size: 9px; }
.meta-divider { margin: 0 3px; }
.task-bottom > div { display: flex; align-items: center; gap: 9px; }
.icon-button { display: inline-flex; justify-content: center; align-items: center; width: 31px; height: 31px; border: 1px solid var(--bg-divider); border-radius: 7px; background: var(--bg-secondary); color: var(--text-tertiary); flex-shrink: 0; }
.icon-button:hover { color: var(--color-primary); border-color: var(--accent-border); }
.continue-button { display: flex; align-items: center; justify-content: center; gap: 9px; color: var(--color-primary); border: none; border-radius: 6px; padding: 7px 9px; background: var(--accent-soft); font-size: 10px; }
.independent-practice { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-top: 17px; padding: 0 2px; color: var(--text-tertiary); font-size: 10px; }
.independent-practice .text-button { font-size: 10px; }
.how-card { padding: 23px 21px 0; background: var(--bg-secondary); border: 1px solid var(--bg-divider); border-radius: 12px; }
.how-card h3 { font-size: 19px; font-weight: 500; line-height: 1.7; letter-spacing: -.4px; margin: 11px 0 23px; }
.how-step { display: flex; gap: 10px; margin-bottom: 23px; }
.how-step > span { display: flex; align-items: center; justify-content: center; width: 28px; height: 28px; border-radius: 50%; color: var(--text-secondary); border: 1px solid var(--bg-divider); flex-shrink: 0; }
.how-step strong { display: block; margin: 3px 0 5px; font-size: 11px; font-weight: 600; }
.how-step p { margin: 0; color: var(--text-tertiary); font-size: 10px; line-height: 1.8; }
.how-footer { display: flex; align-items: center; gap: 6px; border-top: 1px solid var(--bg-divider); padding: 15px 0; font-size: 10px; color: var(--text-secondary); }
.preview-footnote { display: flex; align-items: flex-start; gap: 8px; color: var(--text-tertiary); padding: 17px 5px; }
.preview-footnote svg { flex-shrink: 0; margin-top: 2px; }
.preview-footnote p { margin: 0; font-size: 10px; line-height: 1.9; }
.empty-state { padding: 42px 16px; text-align: center; background: var(--bg-secondary); border: 1px dashed var(--bg-divider); border-radius: 12px; }
.empty-state > svg { color: var(--text-tertiary); }
.empty-state h3 { font-size: 13px; margin: 14px 0 8px; }
.empty-state p { font-size: 11px; color: var(--text-tertiary); margin: 0; }
.inline-notice { font-size: 12px; line-height: 1.7; color: var(--orange); padding: 10px 14px; border: 1px solid var(--bg-divider); border-radius: 8px; }
.session-heading { padding: 23px 0 24px; }
.back-link { display: flex; gap: 6px; align-items: center; border: none; background: none; padding: 0; color: var(--text-tertiary); font-size: 11px; margin-bottom: 19px; }
.session-title-row { display: flex; align-items: center; justify-content: space-between; gap: 15px; }
.session-title-row h1 { font-size: 24px; line-height: 1.5; margin: 10px 0 0; font-weight: 600; letter-spacing: -.5px; overflow-wrap: anywhere; }
.session-meta { display: flex; align-items: center; gap: 10px; font-size: 10px; color: var(--text-tertiary); }
.session-meta > span { display: flex; align-items: center; gap: 5px; }
.session-meta > span:first-child { color: var(--color-primary); }
.session-actions { display: flex; align-items: center; gap: 7px; flex-shrink: 0; }
.session-actions .secondary-button { font-size: 10px; padding: 7px 9px; }
.learning-main { min-width: 0; }
.activity-steps { display: flex; align-items: center; gap: 7px; padding: 14px 17px; margin-bottom: 14px; border: 1px solid var(--bg-divider); border-radius: 9px; background: var(--bg-secondary); }
.activity-steps > div { display: flex; align-items: center; gap: 6px; flex: 1; color: var(--text-tertiary); font-size: 10px; }
.activity-steps > div > span { display: flex; align-items: center; justify-content: center; width: 21px; height: 21px; background: var(--bg-container); border: 1px solid var(--bg-divider); font-family: var(--font-code); border-radius: 50%; font-size: 10px; flex-shrink: 0; }
.activity-steps > div.current { color: var(--color-primary); }
.activity-steps > div.current > span { background: var(--accent-soft); border-color: var(--accent-border); }
.activity-steps > div.done { color: var(--soft-right); }
.step-arrow { margin: 0 7px 0 auto; opacity: .6; }
.learning-card { border: 1px solid var(--bg-divider); border-radius: 12px; background: var(--bg-secondary); padding: 25px; }
.content-kicker { display: inline-flex; align-items: center; gap: 7px; color: var(--text-tertiary); font-size: 10px; }
.learning-card h2 { font-size: 19px; font-weight: 600; line-height: 1.65; margin: 16px 0 9px; }
.learning-card > p { font-size: 12px; color: var(--text-secondary); line-height: 1.9; margin: 0; }
.question-topline { display: flex; justify-content: space-between; align-items: center; }
.question-type { border-radius: 4px; background: var(--bg-container); padding: 3px 6px; font-size: 9px; }
.question-tree, .concept-illustration { padding: 17px 14px; background: var(--bg-container); border: 1px solid var(--bg-divider); border-radius: 10px; margin: 21px 0; }
.answer-options { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; padding: 0; border: 0; margin: 17px 0 0; }
.answer-option { display: flex; align-items: center; gap: 10px; border: 1px solid var(--bg-divider); border-radius: 8px; padding: 13px 12px; cursor: pointer; background: var(--bg-secondary); transition: border-color .15s, background .15s; }
.answer-option:hover { border-color: var(--accent-border); }
.answer-option input { position: absolute; opacity: 0; width: 1px; height: 1px; }
.answer-option.selected { background: var(--accent-soft); border-color: var(--accent-border); }
.option-letter { display: flex; align-items: center; justify-content: center; width: 24px; height: 24px; border: 1px solid var(--bg-divider); border-radius: 6px; flex-shrink: 0; font-size: 11px; font-family: var(--font-code); color: var(--text-tertiary); }
.answer-option.selected .option-letter { color: var(--color-primary); border-color: var(--accent-border); }
.option-sequence { font: 13px var(--font-code); letter-spacing: 1px; color: var(--text-primary); }
.answer-option.wrong { border-color: var(--soft-wrong); }
.answer-option.right { border-color: var(--soft-right); color: var(--soft-right); }
.answer-option.right .option-sequence { color: var(--soft-right); }
.card-actions { display: flex; align-items: center; justify-content: space-between; gap: 15px; border-top: 1px solid var(--bg-divider); padding-top: 20px; margin-top: 23px; }
.card-actions > span { color: var(--text-tertiary); font-size: 10px; }
.assisted-note { display: flex; align-items: flex-start; gap: 7px; margin-top: 14px; padding: 10px 12px; border-radius: 6px; font-size: 10px; line-height: 1.7; color: var(--orange); background: var(--bg-container); }
.assisted-note svg { flex-shrink: 0; margin-top: 2px; }
.answer-feedback { display: flex; align-items: flex-start; gap: 9px; margin-top: 17px; padding: 13px; border: 1px solid var(--bg-divider); border-radius: 8px; background: var(--bg-container); color: var(--soft-wrong); }
.answer-feedback.correct { color: var(--soft-right); background: var(--soft-right-bg); }
.answer-feedback > svg { flex-shrink: 0; margin-top: 1px; }
.answer-feedback strong { display: block; font-size: 11px; line-height: 1.7; }
.answer-feedback p { color: var(--text-secondary); font-size: 10px; line-height: 1.8; margin: 4px 0 0; }
.session-aside { display: flex; flex-direction: column; gap: 16px; }
.contract-card, .help-card { border: 1px solid var(--bg-divider); border-radius: 12px; background: var(--bg-secondary); padding: 20px; }
.contract-icon { color: var(--color-primary); display: flex; align-items: center; justify-content: center; width: 35px; height: 35px; background: var(--accent-soft); border-radius: 9px; margin-bottom: 14px; }
.contract-card h3, .help-card h3 { font-size: 12px; font-weight: 600; margin: 0 0 10px; }
.contract-card > p { font-size: 11px; line-height: 1.9; color: var(--text-secondary); margin: 0 0 21px; }
.contract-progress { display: flex; align-items: center; justify-content: space-between; font-size: 10px; color: var(--text-tertiary); }
.contract-progress strong { color: var(--text-primary); font: 600 17px var(--font-code); }
.contract-progress small { font-size: 12px; color: var(--text-tertiary); }
.single-progress { height: 4px; background: var(--bg-divider); overflow: hidden; border-radius: 4px; margin-top: 8px; }
.single-progress > span { display: block; height: 100%; background: var(--color-primary); border-radius: inherit; transition: width .2s; }
.contract-footer { font-size: 9px; color: var(--text-tertiary); border-top: 1px solid var(--bg-divider); margin-top: 18px; padding-top: 13px; }
.help-heading { display: flex; align-items: center; gap: 7px; }
.help-heading > svg { color: var(--text-secondary); }
.help-heading h3 { margin: 0; }
.help-intro { font-size: 10px; color: var(--text-tertiary); margin: 10px 0 16px; }
.help-tabs { display: flex; align-items: center; gap: 16px; border-bottom: 1px solid var(--bg-divider); }
.help-tabs button { padding: 0 0 8px; border: none; border-bottom: 2px solid transparent; color: var(--text-tertiary); background: none; font-size: 10px; }
.help-tabs button.active { color: var(--color-primary); border-bottom-color: var(--color-primary); }
.help-empty { text-align: center; padding: 24px 0 15px; color: var(--text-tertiary); }
.help-empty > p { font-size: 10px; line-height: 1.9; margin: 9px 0 0; }
.help-next { width: 100%; font-size: 10px; padding: 8px; }
.tutor-message { background: var(--bg-container); border-radius: 7px; margin: 15px 0 11px; padding: 12px; }
.tutor-label { display: inline-flex; align-items: center; gap: 5px; font-size: 9px; color: var(--color-primary); }
.tutor-message p { color: var(--text-secondary); font-size: 11px; line-height: 1.9; margin: 8px 0 0; }
.help-footnote { color: var(--text-tertiary); font-size: 9px; line-height: 1.8; margin: 13px 0 0; }
.session-reminder, .session-bottom-note { display: flex; gap: 7px; color: var(--text-tertiary); font-size: 10px; line-height: 1.9; }
.session-reminder { padding: 2px 5px; }
.session-reminder svg { flex-shrink: 0; margin-top: 3px; }
.session-reminder p { margin: 0; }
.session-bottom-note { padding: 0 4px; margin-top: 13px; align-items: flex-start; }
.session-bottom-note svg { flex-shrink: 0; margin-top: 3px; }
.order-cards { display: flex; align-items: center; justify-content: space-between; gap: 9px; margin-top: 24px; }
.order-cards > div { flex: 1; padding: 12px; background: var(--bg-container); border-radius: 8px; }
.order-cards > svg { color: var(--text-tertiary); flex-shrink: 0; }
.order-cards span { font: 11px var(--font-code); color: var(--color-primary); }
.order-cards strong { display: block; font-size: 12px; margin: 8px 0 5px; }
.order-cards small { font-size: 9px; line-height: 1.7; color: var(--text-tertiary); }
.memory-note { display: flex; align-items: flex-start; gap: 9px; margin: 18px 0 0; background: var(--accent-soft); padding: 12px; border-radius: 8px; }
.memory-note svg { flex-shrink: 0; color: var(--color-primary); margin-top: 2px; }
.memory-note p { font-size: 10px; line-height: 1.9; color: var(--text-secondary); margin: 0; }
.flash-card { display: flex; flex-direction: column; align-items: center; justify-content: center; min-height: 225px; width: 100%; margin: 24px 0; padding: 25px; color: var(--text-primary); background: var(--bg-container); border: 1px solid var(--bg-divider); border-radius: 12px; }
.flash-card.flipped { background: var(--accent-soft); border-color: var(--accent-border); }
.flash-label { font-size: 10px; color: var(--text-tertiary); margin-bottom: 17px; }
.flash-card strong { max-width: 460px; font-size: 16px; font-weight: 500; line-height: 2; text-align: center; }
.flip-prompt { display: flex; align-items: center; gap: 5px; font-size: 9px; color: var(--text-tertiary); margin-top: 24px; }
.review-grades { display: grid; grid-template-columns: repeat(3, 1fr); gap: 9px; }
.review-grades button { background: var(--bg-secondary); border: 1px solid var(--bg-divider); border-radius: 8px; padding: 13px 7px; color: var(--text-primary); }
.review-grades button:hover:not(:disabled) { border-color: var(--accent-border); background: var(--accent-soft); }
.review-grades span { display: block; font-size: 12px; }
.review-grades small { display: block; margin-top: 6px; font-size: 9px; color: var(--text-tertiary); }
.learning-card > p.quiet-note { font-size: 10px; color: var(--text-tertiary); margin-top: 20px; }
.result-card { text-align: center; padding: 37px 28px 29px; }
.result-icon { width: 64px; height: 64px; display: flex; align-items: center; justify-content: center; border-radius: 50%; color: var(--soft-right); background: var(--soft-right-bg); margin: 0 auto 20px; }
.result-icon.ended { color: var(--text-tertiary); background: var(--bg-container); }
.result-card .eyebrow { justify-content: center; }
.result-card h2 { font-size: 24px; }
.result-card > p { max-width: 460px; margin: 0 auto; }
.evidence-grid { display: grid; grid-template-columns: 1fr 1fr; text-align: left; margin: 26px 0 20px; border: 1px solid var(--bg-divider); border-radius: 10px; }
.evidence-grid > div { padding: 17px; }
.evidence-grid > div + div { border-left: 1px solid var(--bg-divider); }
.evidence-grid span { display: block; font-size: 10px; color: var(--text-tertiary); margin-bottom: 9px; }
.evidence-grid strong { font-size: 12px; font-weight: 500; line-height: 1.8; }
.result-card > p.result-note { font-size: 10px; color: var(--text-tertiary); margin-bottom: 25px; }
.weak-list { padding: 0; margin: 0 0 20px; list-style: none; text-align: left; }
.weak-list li { display: flex; align-items: center; gap: 7px; color: var(--orange); font-size: 11px; padding: 5px 0; }
.resource-gap { padding: 42px 28px; text-align: center; }
.resource-gap > svg { color: var(--color-primary); }
.resource-gap > p { max-width: 440px; margin: 10px auto 23px; }
.resource-gap > .text-button { display: flex; margin: 15px auto 0; }
.scope-note { text-align: left; padding: 15px; background: var(--bg-container); border-radius: 8px; margin: 20px 0; }
.scope-note span { display: block; font-size: 10px; color: var(--text-tertiary); margin-bottom: 7px; }
.scope-note strong { font-size: 13px; font-weight: 500; overflow-wrap: anywhere; }
.proposed-activities { list-style: none; padding: 0; margin: 26px 0; }
.proposed-activities li { display: flex; align-items: flex-start; gap: 14px; padding: 16px 0; }
.proposed-activities li + li { border-top: 1px solid var(--bg-divider); }
.proposed-activities li > span { width: 28px; height: 28px; display: flex; align-items: center; justify-content: center; flex-shrink: 0; background: var(--accent-soft); color: var(--color-primary); border: 1px solid var(--accent-border); border-radius: 8px; font-size: 12px; }
.proposed-activities strong { font-size: 14px; font-weight: 600; }
.proposed-activities p { margin: 6px 0 0; font-size: 12px; color: var(--text-secondary); line-height: 1.7; }
.task-card h3 { overflow-wrap: anywhere; }
.dialog-copy { color: var(--text-secondary); font-size: 13px; line-height: 1.9; }
:deep(.el-dialog__footer) { display: flex; justify-content: flex-end; gap: 9px; }
.free-note { display: flex; gap: 7px; align-items: center; font-size: 11px; padding: 12px; border-radius: 8px; background: var(--accent-soft); color: var(--text-secondary); }
.free-practice h3 { font-size: 16px; font-weight: 500; margin: 22px 0; }
.free-result { font-size: 12px; color: var(--text-secondary); line-height: 1.8; margin-top: 18px; }
.sr-only { position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px; overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; border: 0; }
@media (max-width: 1120px) {
  .workspace { padding: 22px 27px 45px; }
  .overview-grid, .session-grid { grid-template-columns: minmax(0, 1fr) 248px; gap: 17px; }
  .heading-note { display: none; }
  .task-bottom > span { font-size: 8px; }
  .source-entries > button { padding: 13px 11px; gap: 8px; }
  .source-entries small { font-size: 9px; }
  .learning-card { padding: 20px; }
  .option-sequence { letter-spacing: .4px; font-size: 12px; }
}
@media (max-width: 900px) {
  .overview-grid, .session-grid { grid-template-columns: minmax(0, 1fr); }
  .overview-aside { display: none; }
  .session-aside { display: grid; grid-template-columns: 1fr 1fr; }
  .session-title-row { align-items: flex-start; }
  .session-title-row h1 { font-size: 20px; }
  .answer-options { gap: 8px; }
  .source-entries { gap: 8px; }
}
@media (max-width: 620px) {
  .workspace { padding: 17px 15px 35px; }
  .preview-bar { font-size: 9px; gap: 8px; flex-wrap: wrap; }
  .preview-bar > span:nth-child(2) { font-size: 9px; }
  .workspace-heading { padding: 25px 0 20px; }
  .workspace-heading h1 { font-size: 23px; }
  .workspace-heading p { font-size: 11px; }
  .goal-composer > label { padding: 18px 17px 0; }
  .goal-input-wrap { padding: 12px 17px 0; }
  textarea { font-size: 13px; min-height: 90px; }
  .composer-tools { padding: 10px 15px 16px; flex-wrap: wrap; }
  .composer-tools .primary-button { width: 100%; }
  .goal-examples { flex-wrap: wrap; padding: 11px 15px; gap: 6px; }
  .goal-examples button { font-size: 9px; }
  .source-entries { grid-template-columns: 1fr; margin-bottom: 25px; }
  .source-entries > button { padding: 12px 14px; }
  .source-entries > button > span:nth-child(2) { display: flex; align-items: center; gap: 12px; }
  .source-entries small { margin: 0; }
  .section-heading .quiet-label { display: none; }
  .task-card { padding: 16px; }
  .task-bottom { align-items: flex-end; }
  .task-bottom > span { flex-wrap: wrap; line-height: 1.8; }
  .session-title-row { flex-direction: column; }
  .session-actions { width: 100%; justify-content: flex-end; margin-top: 8px; }
  .session-aside { display: flex; }
  .answer-options { grid-template-columns: 1fr; }
  .learning-card { padding: 18px; }
  .learning-card h2 { font-size: 17px; }
  .activity-steps { gap: 5px; padding: 12px; }
  .activity-steps > div { font-size: 9px; gap: 5px; }
  .step-arrow { margin-right: 3px; }
  .order-cards { gap: 5px; }
  .order-cards > div { padding: 10px 8px; }
  .order-cards > svg { width: 10px; }
  .card-actions { flex-wrap: wrap; }
  .card-actions > .primary-button { margin-left: auto; }
  .evidence-grid { grid-template-columns: 1fr; }
  .evidence-grid > div + div { border-left: none; border-top: 1px solid var(--bg-divider); }
  .result-card h2 { font-size: 21px; }
}
@media (prefers-reduced-motion: reduce) { *, *::before, *::after { transition: none !important; animation: none !important; } }
</style>
