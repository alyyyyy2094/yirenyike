<script setup lang="ts">
import { computed } from 'vue'
import { ArrowRight, Clock3, RefreshCw, RotateCcw, Sparkles, Target } from 'lucide-vue-next'
import { useLearningWorkspaceContext } from './workspaceContext'

const ws = useLearningWorkspaceContext()
const {
  goal, courseId, minutes, courses, catalogs, loading, catalogError,
  sourceLoading, sourceError, sourceReady, source, sourceDraftLabel, returnDraftLabel,
  sourceBlocked, returnDraft, returning, readSource, detachSource,
  goalSession, clarificationAnswer, resolving, clarify, startSession,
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
const recallTerms = computed(() =>
  understanding.value?.search_terms ?? goalSession.value?.search_terms ?? []
)

const examples = [
  '带我复习串这一章',
  '全面学习哈夫曼树',
  '计算哈夫曼树的 WPL',
  '用 BFS 手推第 6 章',
  '我不知道学什么',
]
function useExample(text: string) {
  goal.value = text
}
</script>

<template>
  <section class="ws-card goal-conversation" aria-label="学习目标对话">
    <div class="ws-card-head">
      <div>
        <p class="ws-eyebrow"><Sparkles :size="13" /> 对话入口</p>
        <h2>今天想学什么？</h2>
      </div>
      <span class="ws-badge">说人话就行</span>
    </div>
    <p class="ws-muted">
      可以写章节、方法、题目或一句模糊的描述。系统先理解，再请你确认范围、方法和完成依据。
    </p>

    <div class="example-chips" aria-label="示例目标">
      <button v-for="example in examples" :key="example" type="button" :disabled="disabled || resolving" @click="useExample(example)">
        {{ example }}
      </button>
    </div>

    <label for="learning-goal" class="field-label"><Target :size="15" /> 学习目标</label>
    <textarea id="learning-goal" v-model="goal" maxlength="1000" rows="3" :disabled="disabled || resolving"
      placeholder="例如：用计数器方案推演循环队列，或计算哈夫曼树的 WPL，也可以写“复习第6章 图”" />

    <div class="form-row">
      <label>课程
        <select v-model="courseId" :disabled="sourceLoading || resolving">
          <option v-for="catalog in courses" :key="catalog.course_id" :value="catalog.course_id">{{ catalog.course_name }}</option>
        </select>
      </label>
      <label v-if="!goalSession?.plan"><Clock3 :size="14" /> 预计时间
        <select v-model="minutes" :disabled="resolving">
          <option v-for="n in [20, 30, 40]" :key="n" :value="n">{{ n }} 分钟</option>
        </select>
      </label>
    </div>

    <section v-if="sourceLoading || sourceError || sourceReady" class="ws-note" :aria-label="sourceDraftLabel">
      <p v-if="sourceLoading" role="status">正在读取学习来源…</p>
      <p v-else-if="sourceError" role="alert">{{ sourceError }}</p>
      <p v-else-if="source?.source.kind === 'skill_tree'">已核对技能树来源和课程。本次学习当前站，完成后返回原目标，路径仍按最新掌握度计算。</p>
      <p v-else-if="source?.source.kind === 'review_item'">已核对复习来源和课程。本次学习验证与复习自评分别记录，不会替你评分或删除复习项。</p>
      <p v-else-if="source?.source.kind === 'plan_item'">已核对计划来源和课程。作答会更新掌握度，达到原计划项的目标后，计划项会按原规则标为完成。</p>
      <p v-else>已核对卡点来源和课程。请确认学习范围；任务会保留原卡点，完成后由你决定是否标记解决。</p>
      <p v-if="source && 'target_name' in source">原目标：{{ source.target_name }} · 当前站：{{ source.node_name }}</p>
      <p v-if="sourceReady && sourceBlocked" class="ws-danger">课程或专题与原来源不一致，请重新核对；也可按普通目标继续。</p>
      <div class="ws-actions">
        <button v-if="sourceError" :disabled="sourceLoading" @click="readSource"><RefreshCw :size="13" />重读来源</button>
        <button :disabled="returning" @click="returnDraft"><RotateCcw :size="13" />{{ returnDraftLabel }}</button>
        <button :disabled="sourceLoading || disabled" @click="detachSource">按普通目标继续</button>
      </div>
    </section>

    <div v-if="goalSession?.status === 'clarify' && !goalSession?.plan" class="ws-note" aria-label="补充学习目标">
      <p>{{ goalSession.question || '可以补充修改范围、顺序或方法。' }}</p>
      <ul v-if="goalSession.turns.some(turn => turn.answer || turn.question)" class="ws-muted">
        <template v-for="turn in goalSession.turns" :key="turn.id">
          <li v-if="turn.answer || turn.question">
            <template v-if="turn.answer">你：{{ turn.answer }}</template>
            <template v-else>追问：{{ turn.question }}</template>
          </li>
        </template>
      </ul>
      <textarea v-model="clarificationAnswer" maxlength="1000" rows="2" placeholder="补充说明你的学习范围、动作或限制" :disabled="resolving" />
      <div class="ws-actions">
        <button class="primary" :disabled="resolving || !goalSession.remaining_turns || !clarificationAnswer.trim()" @click="clarify">
          {{ resolving ? '正在继续理解…' : '补充说明' }}
        </button>
        <span class="ws-muted">还可补充 {{ goalSession.remaining_turns }} 轮</span>
      </div>
    </div>

    <template v-if="!goalSession?.plan">
      <div v-if="understanding || resolution || targetResolution" class="ws-note">
        <p>{{ goalMessage }}</p>
        <p v-if="recallTerms.length && goalScope?.reason === 'expanded_recall'" class="ws-muted">
          已用相近说法扩展召回：{{ recallTerms.join('、') }}；只用于找到候选，不改变原话、条件和排除项。
        </p>

        <div v-if="scopeChapterOptions.length" class="ws-target-list">
          <p class="ws-muted">目标对应多个章节，请选择要查看的章节路线：</p>
          <button v-for="option in scopeChapterOptions" :key="option.uid" :disabled="disabled || resolving" @click="selectGoalChapter(option.name)">
            {{ option.name }}
          </button>
        </div>

        <div v-if="scopeSectionOptions.length" class="ws-target-list">
          <p class="ws-muted">根据相近说法找到这些可能小节，请选择；原话和条件不变：</p>
          <button v-for="option in scopeSectionOptions" :key="option.uid" :disabled="disabled || resolving" @click="selectSection(option.uid)">
            {{ option.name }}
          </button>
        </div>

        <div v-if="!source && sectionOptions.length" class="ws-target-list">
          <p class="ws-muted">该目标对应多个小节，请选择要学习的小节：</p>
          <label v-for="section in sectionOptions" :key="section.section_uid" class="ws-choice" :class="{ checked: selectedSectionUid === section.section_uid }">
            <input v-model="selectedSectionUid" type="radio" :value="section.section_uid" :disabled="disabled || resolving" @change="selectSection(section.section_uid)" />
            <span><strong>{{ section.section_name }}</strong></span>
          </label>
          <p v-if="resolving" class="ws-muted">正在解析所选小节…</p>
        </div>

        <div v-if="generalTargets.length" class="ws-target-list">
          <p class="ws-muted">
            {{ targetActionHint ? '该目标当前只开放以下审核动作/方法；确认后才会生成任务，不会自动扩大范围：' : '选择要学习的具体知识点（解析结果，确认后才生成任务）：' }}
          </p>
          <label v-for="target in generalTargets" :key="target.node_uid" class="ws-choice" :class="{ checked: selectedTargetUid === target.node_uid }">
            <input v-model="selectedTargetUid" type="radio" :value="target.node_uid" :disabled="disabled || resolving" />
            <span class="ws-choice-body">
              <strong>{{ target.node_name }} · {{ target.section_name }}</strong>
              <small>{{ target.action }}<template v-if="target.method">；方法：{{ target.method }}</template></small>
              <small>可学 {{ target.readiness.can_study ? '是' : '否' }} · 可练 {{ target.readiness.can_practice ? '是' : '否' }} · 独立验证 {{ target.readiness.can_verify ? '是' : '暂未开放' }}<template v-if="target.readiness.gaps.length">；缺口：{{ gapText(target.readiness.gaps) }}</template></small>
              <small v-if="target.learner">
                本人证据：掌握 {{ target.learner.mastery_degree }} / 5 · 作答 {{ target.learner.answered }}（对 {{ target.learner.correct }}）· 错题 {{ target.learner.wrong_count }} · 卡点 {{ target.learner.open_stuck }} · 复习到期 {{ target.learner.review_due }} · 计划 {{ target.learner.plan_pending }}
                <template v-if="target.learner.reason">；{{ chapterReasonLabels[target.learner.reason] ?? target.learner.reason }}</template>
              </small>
            </span>
          </label>
          <label v-if="selectedTarget" class="ws-confirm-check">
            <input v-model="targetConfirmed" type="checkbox" :disabled="disabled || resolving" />
            确认按「{{ selectedTarget.node_name }} · {{ selectedTarget.section_name }}<template v-if="targetActionHint"> · {{ selectedTarget.action }}</template>」安排
          </label>
          <p v-if="selectedTarget" class="ws-muted">
            {{ selectedTarget.readiness.can_verify ? '将安排阅读/练习和 2 道独立验证；答错或使用帮助会自动换新变式。' : '独立验证规则尚未接入，本次只完成阅读/练习。' }}
          </p>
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
            已识别的条件：{{ understanding.constraints.map(item => item.text).join('、') }}。当前可按既有专题生成安排，补充说明中的条件不会单独传给规划，请确认是否继续。
          </p>
          <label class="ws-confirm-check">
            <input v-model="confirmedScope" type="checkbox" :disabled="disabled || resolving" :aria-describedby="understanding?.constraints.length ? 'topic-condition-note' : undefined" />
            确认本次范围：{{ selectedTopic.scope_label }}
          </label>
        </template>
        <p v-if="!bigGoal && !generalTargets.length && !sectionOptions.length && !targetResolution && selectedTopic" class="ws-muted">
          {{ selectedTopic.completion_policy?.completion_description }}
        </p>
      </div>

      <div class="primary-row">
        <button v-if="canStart && !sourceBlocked" class="ws-btn primary" :disabled="disabled || sourceLoading || resolving" @click="start">
          {{ busy ? '正在生成安排…' : '生成学习安排' }}<ArrowRight :size="15" />
        </button>
        <p v-else-if="hasGoalChoices" class="ws-muted" role="status">
          {{ sourceBlocked ? '请先处理上方的学习来源。' : '请选择一个学习范围并勾选确认，之后即可生成安排。' }}
        </p>
        <button v-else class="ws-btn primary" :disabled="disabled || sourceLoading || resolving || !courseId || !goal.trim()" @click="startSession">
          {{ resolving ? '正在理解…' : '理解学习目标' }}<ArrowRight :size="15" />
        </button>
      </div>
      <p v-if="bigGoal" class="ws-muted">{{ bigGoalHint }}</p>
    </template>

    <p v-else class="ws-muted">{{ goalSession.confirmed ? '目标已确认。逐节路线与下一步在下方目标卡中。' : '目标安排已生成。请在下方目标卡核对范围、方法和完成依据，确认后才会创建任务。' }}</p>
    <p v-if="!catalogs.length && !loading && !catalogError" class="ws-note">当前没有已就绪的学习资源，请检查课程图谱与资源准备状态。</p>
  </section>
</template>
