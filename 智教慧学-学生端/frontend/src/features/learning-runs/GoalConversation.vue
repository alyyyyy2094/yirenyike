<script setup lang="ts">
import { computed } from 'vue'
import { ArrowRight, RefreshCw, RotateCcw, Sparkles, Target } from 'lucide-vue-next'
import { useLearningWorkspaceContext } from './workspaceContext'
import { masteryScore } from '@/utils/mastery'

const ws = useLearningWorkspaceContext()
const props = defineProps<{ conversation?: boolean }>()
const {
  goal, courseId, courses, catalogs, loading, catalogError,
  sourceLoading, sourceError, sourceReady, source, sourceDraftLabel, returnDraftLabel,
  sourceBlocked, returnDraft, returning, readSource, detachSource,
  goalSession, clarificationAnswer, resolving, clarify, startSession, restoreSession,
  understanding, resolution, targetResolution, goalMessage, goalScope,
  scopeChapterOptions, selectGoalChapter,
  sectionOptions, selectedSectionUid, selectSection, generalTargets, targetActionHint,
  selectedTargetUid, selectedTarget, targetConfirmed, gapText, chapterReasonLabels,
  bigGoal, bigGoalHint, scopeChoices, selectedScope, selectedTopic, confirmedScope,
  canStart, hasGoalChoices, disabled, start, busy,
} = ws

const scopeSectionOptions = computed(() =>
  goalScope.value?.status === 'needs_clarification' && goalScope.value.kind === 'section'
    ? goalScope.value.options : []
)
const examples = [
  '带我复习串这一章',
  '全面学习哈夫曼树',
  '计算哈夫曼树的 WPL',
  '用 BFS 手推第 6 章',
  '我不知道学什么',
]
</script>

<template>
  <section v-if="!props.conversation || sourceLoading || sourceError || sourceReady || goalSession || understanding || resolution || targetResolution || courses.length > 1 || (!catalogs.length && !loading && !catalogError)"
    class="goal-conversation" :class="{ 'ws-card': !conversation }" aria-label="学习目标对话">
    <div v-if="!conversation" class="ws-card-head">
      <div>
        <p class="ws-eyebrow"><Sparkles :size="13" /> 学习目标</p>
        <h2>今天想学什么？</h2>
      </div>
    </div>

    <div v-if="!conversation" class="example-chips" aria-label="示例目标">
      <button v-for="example in examples" :key="example" type="button" :disabled="disabled || resolving" @click="goal = example">
        {{ example }}
      </button>
    </div>

    <template v-if="!conversation">
      <label for="learning-goal" class="field-label"><Target :size="15" /> 学习目标</label>
      <textarea id="learning-goal" v-model="goal" maxlength="1000" rows="3" :disabled="disabled || resolving"
        placeholder="例如：我基础不好，想学会写哈夫曼编码，先讲一个例子。" />
    </template>

    <div v-if="!conversation || courses.length > 1" class="form-row">
      <label>课程
        <select v-model="courseId" :disabled="sourceLoading || resolving">
          <option v-for="catalog in courses" :key="catalog.course_id" :value="catalog.course_id">{{ catalog.course_name }}</option>
        </select>
      </label>
    </div>

    <section v-if="sourceLoading || sourceError || sourceReady" class="ws-note" :aria-label="sourceDraftLabel">
      <p v-if="sourceLoading" role="status">正在读取学习来源…</p>
      <p v-else-if="sourceError" role="alert">{{ sourceError }}</p>
      <p v-else-if="source?.source.kind === 'skill_tree'">已核对技能树来源和课程。本次学习当前站，完成后返回原目标，路径仍按最新掌握度计算。</p>
      <p v-else-if="source?.source.kind === 'review_item'">已核对复习来源和课程。本次学习验证与复习自评分别记录，不会替你评分或删除复习项。</p>
      <p v-else>已核对卡点来源和课程。请确认学习范围；任务会保留原卡点，完成后由你决定是否标记解决。</p>
      <p v-if="source && 'target_name' in source">原目标：{{ source.target_name }} · 当前站：{{ source.node_name }}</p>
      <p v-if="sourceReady && sourceBlocked" class="ws-danger">课程或专题与原来源不一致，请重新核对；也可按普通目标继续。</p>
      <div class="ws-actions">
        <button v-if="sourceError" :disabled="sourceLoading" @click="readSource"><RefreshCw :size="13" />重读来源</button>
        <button :disabled="returning" @click="returnDraft"><RotateCcw :size="13" />{{ returnDraftLabel }}</button>
        <button :disabled="sourceLoading || disabled" @click="detachSource">按普通目标继续</button>
      </div>
    </section>

    <div v-if="goalSession?.pending" class="ws-note" aria-label="正在理解目标">
      <p role="status">目标已提交，正在等待结果。</p>
      <button :disabled="resolving" @click="restoreSession()">读取最新目标</button>
    </div>
    <div v-else-if="goalSession?.status === 'clarify' && !goalSession?.plan" :class="conversation ? 'conversation-reply' : 'ws-note'" aria-label="补充学习目标">
      <p>{{ goalSession.question || '可以补充修改范围、顺序或方法。' }}</p>
      <ul v-if="!conversation && goalSession.turns.some(turn => turn.answer || turn.question)" class="ws-muted">
        <template v-for="turn in goalSession.turns" :key="turn.id">
          <li v-if="turn.answer || turn.question">
            <template v-if="turn.answer">你：{{ turn.answer }}</template>
            <template v-else>追问：{{ turn.question }}</template>
          </li>
        </template>
      </ul>
      <textarea v-if="!conversation" v-model="clarificationAnswer" maxlength="1000" rows="2" placeholder="补充说明你的学习范围、动作或限制" :disabled="resolving" />
      <div class="ws-actions">
        <button v-if="!conversation" class="primary" :disabled="resolving || goalSession.remaining_turns === 0 || !clarificationAnswer.trim()" @click="clarify">
          {{ resolving ? '正在继续理解…' : '补充说明' }}
        </button>
        <span class="ws-muted">
          <template v-if="goalSession.remaining_turns !== null">还可补充 {{ goalSession.remaining_turns }} 轮</template>
          <template v-if="goalSession.daily_limit"> · 今日还可理解 {{ goalSession.remaining_daily }} 次</template>
        </span>
      </div>
    </div>

    <template v-if="!goalSession?.plan && !goalSession?.pending">
      <div v-if="understanding || resolution || targetResolution" class="ws-note">
        <p>{{ goalMessage }}</p>

        <div v-if="scopeChapterOptions.length" class="ws-target-list">
          <p class="ws-muted">选择章节</p>
          <button v-for="option in scopeChapterOptions" :key="option.uid" :disabled="disabled || resolving" @click="selectGoalChapter(option.name)">
            {{ option.name }}
          </button>
        </div>

        <div v-if="scopeSectionOptions.length" class="ws-target-list">
          <p class="ws-muted">选择小节</p>
          <button v-for="option in scopeSectionOptions" :key="option.uid" :disabled="disabled || resolving" @click="selectSection(option.uid)">
            {{ option.name }}
          </button>
        </div>

        <div v-if="!source && sectionOptions.length" class="ws-target-list">
          <p class="ws-muted">选择小节</p>
          <label v-for="section in sectionOptions" :key="section.section_uid" class="ws-choice" :class="{ checked: selectedSectionUid === section.section_uid }">
            <input v-model="selectedSectionUid" type="radio" :value="section.section_uid" :disabled="disabled || resolving" @change="selectSection(section.section_uid)" />
            <span><strong>{{ section.section_name }}</strong></span>
          </label>
          <p v-if="resolving" class="ws-muted">正在解析所选小节…</p>
        </div>

        <div v-if="generalTargets.length" class="ws-target-list">
          <p class="ws-muted">{{ targetActionHint ? '选择本次安排' : '选择知识点' }}</p>
          <label v-for="target in generalTargets" :key="target.node_uid" class="ws-choice" :class="{ checked: selectedTargetUid === target.node_uid }">
            <input v-model="selectedTargetUid" type="radio" :value="target.node_uid" :disabled="disabled || resolving" />
            <span class="ws-choice-body">
              <strong>{{ target.node_name }} · {{ target.section_name }}</strong>
              <small>{{ target.action }}<template v-if="target.method">；方法：{{ target.method }}</template></small>
              <small>可学 {{ target.readiness.can_study ? '是' : '否' }} · 可练 {{ target.readiness.can_practice ? '是' : '否' }} · 独立验证 {{ target.readiness.can_verify ? '是' : '暂未开放' }}<template v-if="target.readiness.gaps.length">；缺口：{{ gapText(target.readiness.gaps) }}</template></small>
              <small v-if="target.learner">
                掌握 {{ masteryScore(target.learner.mastery_degree) }} · 错题 {{ target.learner.wrong_count }} · 卡点 {{ target.learner.open_stuck }} · 复习到期 {{ target.learner.review_due }}
                <template v-if="target.learner.reason"> · {{ chapterReasonLabels[target.learner.reason] ?? target.learner.reason }}</template>
              </small>
            </span>
          </label>
          <label v-if="selectedTarget" class="ws-confirm-check">
            <input v-model="targetConfirmed" type="checkbox" :disabled="disabled || resolving" />
            确认按「{{ selectedTarget.node_name }} · {{ selectedTarget.section_name }}<template v-if="targetActionHint"> · {{ selectedTarget.action }}</template>」安排
          </label>

        </div>

        <label v-if="!bigGoal && !generalTargets.length && !sectionOptions.length && !targetResolution && understanding?.status !== 'reject' && scopeChoices.length" class="field-label">
          选择本次专题
          <select v-model="selectedScope" :disabled="disabled || resolving">
            <option value="">请选择</option>
            <option v-for="item in scopeChoices" :key="item.scope" :value="item.scope">{{ item.scope_label }}</option>
          </select>
        </label>

        <template v-if="!bigGoal && !generalTargets.length && !sectionOptions.length && !targetResolution && selectedTopic">
          <p v-if="understanding?.constraints.length" id="topic-condition-note" class="ws-note-inline">
            条件：{{ understanding.constraints.map(item => item.text).join('、') }}
          </p>
          <label class="ws-confirm-check">
            <input v-model="confirmedScope" type="checkbox" :disabled="disabled || resolving" :aria-describedby="understanding?.constraints.length ? 'topic-condition-note' : undefined" />
            确认本次范围：{{ selectedTopic.scope_label }}
          </label>
        </template>
      </div>

      <div class="primary-row">
        <button v-if="canStart && !sourceBlocked" class="ws-btn primary" :disabled="disabled || sourceLoading || resolving" @click="start">
          {{ busy ? '正在生成安排…' : '生成学习安排' }}<ArrowRight :size="15" />
        </button>
        <p v-else-if="hasGoalChoices" class="ws-muted" role="status">
          {{ sourceBlocked ? '请先处理学习来源。' : '请选择范围并确认。' }}
        </p>
        <button v-else-if="!conversation" class="ws-btn primary" :disabled="disabled || sourceLoading || resolving || !courseId || !goal.trim()" @click="startSession">
          {{ resolving ? '正在理解…' : '理解学习目标' }}<ArrowRight :size="15" />
        </button>
      </div>
      <p v-if="bigGoal" class="ws-muted">{{ bigGoalHint }}</p>
    </template>


    <p v-if="!catalogs.length && !loading && !catalogError" class="ws-note">当前没有已就绪的学习资源，请检查课程图谱与资源准备状态。</p>
  </section>
</template>
