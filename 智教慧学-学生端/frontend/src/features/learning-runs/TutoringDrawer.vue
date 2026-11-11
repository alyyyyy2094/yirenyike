<script setup lang="ts">
import { X } from 'lucide-vue-next'
import LearningTutoringHistory from './LearningTutoringHistory.vue'
import { tutoringAvailability } from './tutoringFeedback'
import { useLearningWorkspaceContext } from './workspaceContext'

const ws = useLearningWorkspaceContext()
const {
  currentRun, tutoringActivity, questions, relatedSources, tutorDisabled, askActivity,
  explainAttempt, followup, retryTutoring, tutorsFor, disabled, busy, reading,
  resultLoading, closeTutoringDrawer, modeLabels,
} = ws
</script>

<template>
  <aside class="ws-drawer" role="dialog" aria-modal="true" aria-label="AI 辅导">
    <header class="ws-drawer-head">
      <div>
        <p class="ws-eyebrow">辅导抽屉</p>
        <h2>问 AI · 当前内容</h2>
      </div>
      <button class="ws-icon-btn" aria-label="关闭辅导" @click="closeTutoringDrawer"><X :size="18" /></button>
    </header>

    <div class="ws-drawer-body">
      <template v-if="tutoringActivity && currentRun">
        <div class="ws-card-head">
          <h2>{{ tutoringActivity.title }}</h2>
          <span class="ws-badge">{{ modeLabels[tutoringActivity.mode] }}</span>
        </div>
        <p class="ws-muted" role="status">{{ tutoringAvailability(currentRun, tutoringActivity.id) }}</p>
        <label class="ws-confirm-check">
          <input v-model="relatedSources" type="checkbox" :disabled="disabled" />
          解释时补充相关资料并显示出处；未提交题仍只给提示
        </label>

        <div class="tutor-form">
          <label :for="'tutor-' + tutoringActivity.id">对当前内容的疑问（选填）</label>
          <textarea :id="'tutor-' + tutoringActivity.id" v-model="questions[tutoringActivity.id]" rows="3" maxlength="1000"
            placeholder="描述你卡住的一步，也可以直接使用默认提问" :disabled="disabled" />
          <button class="ws-btn primary" :disabled="tutorDisabled(tutoringActivity.id)" @click="askActivity(tutoringActivity.id)">
            {{ tutoringActivity.attempt ? 'AI 提示' : '解释这段内容' }}
          </button>
        </div>
        <LearningTutoringHistory :records="tutorsFor(tutoringActivity.id)" :disabled="tutorDisabled(tutoringActivity.id)"
          :can-reply="currentRun.status === 'active' && tutoringActivity.id === currentRun.current_activity_id && (!tutoringActivity.attempt || tutoringActivity.attempt.status === 'open')"
          @followup="followup" @retry="retryTutoring" />

        <div v-if="tutoringActivity.attempt?.status === 'synced'" class="tutor-form">
          <label :for="'explain-' + tutoringActivity.id">对这次作答的疑问（选填）</label>
          <textarea :id="'explain-' + tutoringActivity.id" v-model="questions['submitted:' + tutoringActivity.id]" maxlength="1000" rows="3"
            placeholder="例如：我为什么会选错？" :disabled="disabled" />
          <button class="ws-btn primary" :disabled="tutorDisabled(tutoringActivity.id)" @click="explainAttempt(tutoringActivity.id, tutoringActivity.attempt.id)">
            讲解这次作答
          </button>
          <p class="ws-muted">讲解依据这次已提交作答，不修改原判分和验证结果。</p>
        </div>
        <LearningTutoringHistory :records="tutorsFor(tutoringActivity.id, true)" :disabled="tutorDisabled(tutoringActivity.id)"
          :can-reply="['active', 'completed', 'blocked'].includes(currentRun.status) && tutoringActivity.attempt?.status === 'synced'"
          @followup="followup" @retry="retryTutoring" />
        <p v-if="busy || reading || resultLoading" class="ws-muted" role="status">正在处理，请稍候；已在生成中的回答会先保存。</p>
        <p class="ws-muted">模型回答与错题分析仍需核对教材；辅导不代表已经掌握，独立验证仍按 2 道未受助变式。</p>
      </template>
      <p v-else class="ws-muted">请先从任务进度中选择一个活动，再打开辅导。</p>
    </div>
  </aside>
</template>
