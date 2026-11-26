<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import {
  personalizationApi,
  type ReflectionPhase,
  type ReflectionRecord,
} from '@/api/personalization'

const props = defineProps<{ courseId: number | null; runId?: string | null }>()

const phase = ref<ReflectionPhase>('before')
const response = ref('')
const selfRating = ref<number | null>(null)
const saving = ref(false)
const loading = ref(false)
const error = ref('')
const latest = ref<ReflectionRecord | null>(null)
const records = ref<ReflectionRecord[]>([])

const prompts: Record<ReflectionPhase, string> = {
  before: '开始前：写一句本次目标、打算先做什么、预计几分钟。',
  during: '进行中：先预测下一步，再写你卡在哪里或用了什么提示。',
  after: '结束后：用自己的话复述关键区别，并写一个仍不确定的点。',
}
const phaseLabel: Record<ReflectionPhase, string> = {
  before: '开始前', during: '进行中', after: '结束后',
}
const placeholder = computed(() => prompts[phase.value])

async function load() {
  if (!props.courseId) {
    records.value = []
    return
  }
  loading.value = true
  error.value = ''
  try {
    const result = await personalizationApi.reflections(props.courseId, {
      runId: props.runId || undefined, limit: 10,
    })
    records.value = result.items
  } catch (exc) {
    records.value = []
    error.value = exc instanceof Error ? exc.message : String(exc)
  } finally {
    loading.value = false
  }
}

watch(() => [props.courseId, props.runId], load, { immediate: true })

async function submit() {
  if (!props.courseId || !response.value.trim() || saving.value) return
  saving.value = true
  try {
    const saved = await personalizationApi.createReflection({
      course_id: props.courseId,
      phase: phase.value,
      response: response.value.trim(),
      run_id: props.runId || null,
      self_rating: selfRating.value,
    })
    latest.value = saved
    response.value = ''
    selfRating.value = null
    await load()
    ElMessage.success('反思已记录；反馈只用于调整教学建议，不写掌握度。')
  } catch (exc: any) {
    ElMessage.error(exc?.response?.data?.detail || exc?.message || '保存反思失败')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <section class="srl-panel aly-panel" aria-label="学习反思">
    <div class="srl-head">
      <div>
        <h3>学习反思</h3>
        <p>任务前/中/后各写一句；系统只给可执行反馈，不判断对错、不写掌握度。</p>
      </div>
      <button class="aly-btn-ghost" type="button" :disabled="loading || !courseId" @click="load">
        {{ loading ? '读取中…' : '刷新' }}
      </button>
    </div>

    <p v-if="error" class="srl-error" role="alert">{{ error }}</p>
    <p v-else-if="!courseId" class="srl-muted">先选择课程。</p>

    <template v-else>
      <div class="srl-phases">
        <button
          v-for="item in (['before', 'during', 'after'] as ReflectionPhase[])"
          :key="item"
          class="srl-phase"
          :class="{ on: phase === item }"
          type="button"
          @click="phase = item"
        >{{ phaseLabel[item] }}</button>
      </div>
      <p class="srl-prompt">{{ placeholder }}</p>
      <textarea
        v-model="response"
        class="srl-input"
        maxlength="2000"
        rows="3"
        :placeholder="placeholder"
      />
      <div class="srl-actions">
        <label class="srl-rating">
          自评
          <select v-model="selfRating">
            <option :value="null">不评</option>
            <option v-for="n in 5" :key="n" :value="n">{{ n }}</option>
          </select>
        </label>
        <button class="aly-btn" type="button" :disabled="saving || !response.trim()" @click="submit">
          {{ saving ? '保存中…' : '记录反思' }}
        </button>
      </div>

      <div v-if="latest" class="srl-feedback">
        <div class="srl-feedback-head">
          <strong>本次反馈</strong>
          <span>{{ latest.feedback.score }}/3</span>
        </div>
        <ul>
          <li v-for="item in latest.feedback.checklist" :key="item.item" :class="{ met: item.met }">
            {{ item.met ? '✓' : '○' }} {{ item.item }}
          </li>
        </ul>
        <p>{{ latest.feedback.suggestion }}</p>
        <p class="srl-next">下一步：{{ latest.feedback.next_prompt }}</p>
      </div>

      <div v-if="records.length" class="srl-history">
        <h4>最近记录</h4>
        <article v-for="item in records.slice(0, 3)" :key="item.id" class="srl-record">
          <div class="srl-record-head">
            <span>{{ phaseLabel[item.phase] }}</span>
            <span>{{ item.feedback.score }}/3</span>
          </div>
          <p>{{ item.response }}</p>
        </article>
      </div>
    </template>
  </section>
</template>

<style scoped lang="scss">
.srl-panel { display: flex; flex-direction: column; gap: 9px; }
.srl-head { display: flex; justify-content: space-between; gap: 12px; align-items: flex-start; flex-wrap: wrap; }
.srl-head h3 { margin: 0; font-size: 15px; color: var(--text-primary); }
.srl-head p { margin: 5px 0 0; font-size: 11px; line-height: 1.6; color: var(--text-tertiary); }
.srl-phases { display: flex; gap: 6px; }
.srl-phase { padding: 4px 10px; border: 1px solid var(--bg-divider); border-radius: 999px; background: var(--bg-content); font-size: 11px; color: var(--text-secondary); cursor: pointer; }
.srl-phase.on { border-color: var(--orange); color: var(--text-primary); }
.srl-prompt { margin: 0; font-size: 11px; color: var(--text-secondary); }
.srl-input { width: 100%; box-sizing: border-box; resize: vertical; padding: 8px 10px; border: 1px solid var(--bg-divider); border-radius: var(--radius-sm); background: var(--bg-content); color: var(--text-primary); font: inherit; font-size: 12px; line-height: 1.6; }
.srl-actions { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.srl-rating { display: flex; align-items: center; gap: 6px; font-size: 11px; color: var(--text-tertiary); }
.srl-rating select { padding: 3px 6px; border: 1px solid var(--bg-divider); border-radius: var(--radius-sm); background: var(--bg-content); color: var(--text-primary); }
.srl-feedback { padding: 10px 12px; border: 1px solid var(--bg-divider); border-radius: var(--radius-sm); background: var(--bg-secondary); font-size: 11px; color: var(--text-secondary); }
.srl-feedback-head, .srl-record-head { display: flex; justify-content: space-between; gap: 8px; }
.srl-feedback ul { margin: 6px 0; padding-inline-start: 4px; list-style: none; line-height: 1.7; }
.srl-feedback li { color: var(--text-tertiary); }
.srl-feedback li.met { color: var(--green); }
.srl-feedback p { margin: 4px 0 0; line-height: 1.6; }
.srl-next { color: var(--text-tertiary); }
.srl-history h4 { margin: 4px 0 6px; font-size: 12px; color: var(--text-primary); }
.srl-record { padding: 8px 0; border-top: 1px solid var(--bg-divider); font-size: 11px; color: var(--text-secondary); }
.srl-record p { margin: 4px 0 0; line-height: 1.6; }
.srl-muted, .srl-error { margin: 0; font-size: 11px; color: var(--text-tertiary); }
.srl-error { color: var(--red); }
</style>
