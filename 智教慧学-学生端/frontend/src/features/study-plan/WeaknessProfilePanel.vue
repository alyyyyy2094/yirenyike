<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { personalizationApi } from '@/api/personalization'
import { studyPlanApi, type WeaknessItem, type WeaknessProfile } from '@/api/studyPlan'

const props = defineProps<{ courseId: number | null }>()
const router = useRouter()

const profile = ref<WeaknessProfile | null>(null)
const contests = ref<Array<{ id: number; weakness_id: string; claim: string; reason: string; status: string; next_probe: string }>>([])
const loading = ref(false)
const error = ref('')

const activeWeaknesses = computed(() =>
  (profile.value?.weaknesses ?? []).filter(item => item.status !== 'resolved').slice(0, 6),
)
const resolvedWeaknesses = computed(() =>
  (profile.value?.weaknesses ?? []).filter(item => item.status === 'resolved').slice(0, 3),
)
const strengths = computed(() => (profile.value?.strengths ?? []).slice(0, 3))
const unknowns = computed(() => (profile.value?.unknowns ?? []).slice(0, 4))
const notes = computed(() => (profile.value?.teaching_notes ?? []).slice(0, 4))

async function load() {
  if (!props.courseId) {
    profile.value = null
    return
  }
  loading.value = true
  error.value = ''
  try {
    const [profileResult, contestResult] = await Promise.allSettled([
      studyPlanApi.weaknessProfile(props.courseId),
      personalizationApi.weaknessContests(props.courseId),
    ])
    if (profileResult.status === 'fulfilled') {
      profile.value = profileResult.value
    } else {
      profile.value = null
      error.value = profileResult.reason instanceof Error
        ? profileResult.reason.message : String(profileResult.reason)
    }
    contests.value = contestResult.status === 'fulfilled' ? contestResult.value.items : []
  } finally {
    loading.value = false
  }
}

watch(() => props.courseId, load, { immediate: true })

function statusLabel(status: string) {
  return { active: '待补', pending: '待验证', resolved: '已解决', insufficient: '证据不足' }[status] ?? status
}

function severityLabel(severity: string) {
  return { high: '高', medium: '中', low: '低' }[severity] ?? severity
}

function confidenceLabel(confidence: string) {
  return { high: '高', medium: '中', low: '低' }[confidence] ?? confidence
}

async function contest(item: WeaknessItem) {
  if (!props.courseId) return
  try {
    const { value } = await ElMessageBox.prompt(
      '写下你不认同的依据或你已掌握的证据；系统只记录争议并安排一次核验，不会直接改画像。',
      '我不认同这条弱点',
      { inputType: 'textarea', inputPlaceholder: '例如：这类题我已经连续做对，愿意用新题验证', confirmButtonText: '提交异议', cancelButtonText: '取消' },
    )
    if (!value?.trim()) return
    await personalizationApi.createWeaknessContest({
      course_id: props.courseId,
      weakness_id: item.weakness_id,
      reason: value.trim(),
    })
    ElMessage.success('已记录异议；完成一次同形式新题核验后再更新画像。')
  } catch (exc: any) {
    if (exc === 'cancel' || exc === 'close') return
    ElMessage.error(exc?.response?.data?.detail || exc?.message || '提交异议失败')
  }
}

function actionLabel(item: WeaknessItem) {
  if (item.status === 'resolved') return '去复习'
  if (item.status === 'pending') return '去验证'
  if (item.method) return '去练'
  return '去学'
}

function goItem(item: WeaknessItem) {
  if (!props.courseId) return
  if (item.status === 'resolved' || !item.section_uid) {
    void router.push('/student/review')
    return
  }
  const query: Record<string, string> = {
    course_id: String(props.courseId),
    section_uid: item.section_uid,
  }
  if (item.method) query.method = item.method
  void router.push({ path: '/student/plan', query })
}
</script>

<template>
  <section class="aly-panel weakness-panel" aria-label="弱点画像">
    <div class="weakness-head">
      <div>
        <h3>弱点画像</h3>
        <p>只读观察：待补、待验证和已解决都带证据；不写掌握度，不创建任务。</p>
      </div>
      <button class="aly-btn-ghost" type="button" :disabled="loading || !courseId" @click="load">
        {{ loading ? '读取中…' : '刷新画像' }}
      </button>
    </div>

    <p v-if="error" class="weakness-error" role="alert">{{ error }}</p>
    <p v-else-if="loading && !profile" class="weakness-muted">正在读取弱点画像…</p>
    <p v-else-if="profile?.status === 'rejected'" class="weakness-muted">{{ profile.message || '当前课程暂时不能生成画像。' }}</p>
    <p v-else-if="profile && !profile.personalization_enabled" class="weakness-muted">
      个性化已关闭，暂不读取本人学习记录。
    </p>

    <template v-else-if="profile">
      <div class="weakness-metrics">
        <span><strong>{{ profile.summary.active }}</strong> 待补</span>
        <span><strong>{{ profile.summary.pending }}</strong> 待验证</span>
        <span><strong>{{ profile.summary.resolved }}</strong> 已解决</span>
        <span><strong>{{ profile.summary.strengths }}</strong> 已通过</span>
        <span><strong>{{ profile.summary.unknowns }}</strong> 尚无记录</span>
        <span v-if="profile.summary.high_severity"><strong>{{ profile.summary.high_severity }}</strong> 高优先级</span>
      </div>

      <section v-if="activeWeaknesses.length" class="weakness-group">
        <h4>需要优先处理</h4>
        <article v-for="item in activeWeaknesses" :key="item.weakness_id" class="weakness-item">
          <div class="weakness-item-head">
            <span class="weakness-badge" :class="item.status">{{ statusLabel(item.status) }}</span>
            <strong>{{ item.claim }}</strong>
            <span class="weakness-severity">优先级 {{ severityLabel(item.severity) }}</span>
          </div>
          <p>{{ item.basis }}</p>
          <div class="weakness-meta">
            <span>{{ item.section_name }}</span>
            <span v-if="item.method_label">· {{ item.method_label }}</span>
            <span>证据 {{ item.evidence_refs.length }} 条</span>
            <span>置信度 {{ confidenceLabel(item.confidence) }}</span>
            <span>下一步：{{ item.next_probe }}</span>
          </div>
          <div class="weakness-actions">
            <button class="weakness-action" type="button" @click="goItem(item)">{{ actionLabel(item) }}</button>
            <button class="weakness-action muted" type="button" @click="router.push('/student/review')">先去复习</button>
            <button class="weakness-action muted" type="button" @click="contest(item)">我不认同</button>
          </div>
        </article>
      </section>
      <p v-else class="weakness-muted">暂时没有需要优先处理的弱点。</p>

      <section v-if="contests.length" class="weakness-group">
        <h4>已提异议</h4>
        <article v-for="item in contests.slice(0, 3)" :key="item.id" class="weakness-item">
          <div class="weakness-item-head">
            <span class="weakness-badge">{{ item.status }}</span>
            <strong>{{ item.claim || item.weakness_id }}</strong>
          </div>
          <p>{{ item.reason }}</p>
          <div class="weakness-meta"><span>{{ item.next_probe }}</span></div>
        </article>
      </section>

      <section v-if="resolvedWeaknesses.length" class="weakness-group">
        <h4>已解决</h4>
        <article v-for="item in resolvedWeaknesses" :key="item.weakness_id" class="weakness-item resolved">
          <div class="weakness-item-head">
            <span class="weakness-badge resolved">已解决</span>
            <strong>{{ item.claim }}</strong>
          </div>
          <p>{{ item.basis }}</p>
          <div class="weakness-meta">
            <span>{{ item.section_name }}</span>
            <span>依据：{{ item.resolved_by || '独立验证' }}</span>
          </div>
          <div class="weakness-actions">
            <button class="weakness-action" type="button" @click="goItem(item)">{{ actionLabel(item) }}</button>
          </div>
        </article>
      </section>

      <section v-if="strengths.length" class="weakness-group">
        <h4>已独立通过</h4>
        <div class="weakness-chips">
          <span v-for="item in strengths" :key="item.strength_id">{{ item.claim }}</span>
        </div>
      </section>

      <section v-if="unknowns.length" class="weakness-group">
        <h4>尚无记录 / 暂不能验证</h4>
        <div class="weakness-chips muted">
          <span v-for="item in unknowns" :key="`${item.section_uid}:${item.method || ''}`">
            {{ item.section_name }}<template v-if="item.method_label"> · {{ item.method_label }}</template>：{{ item.reason }}
          </span>
        </div>
      </section>

      <section v-if="notes.length" class="weakness-group">
        <h4>教学备注</h4>
        <ul class="weakness-notes">
          <li v-for="note in notes" :key="note.note_id">{{ note.section_name }}：{{ note.note }}</li>
        </ul>
      </section>

      <p class="weakness-note">{{ profile.note }}</p>
    </template>
  </section>
</template>

<style scoped lang="scss">
.weakness-panel { display: flex; flex-direction: column; gap: 14px; }
.weakness-head { display: flex; justify-content: space-between; gap: 12px; align-items: flex-start; flex-wrap: wrap; }
.weakness-head h3 { margin: 0 0 4px; font-size: 14px; color: var(--text-primary); }
.weakness-head p { margin: 0; font-size: 11px; line-height: 1.7; color: var(--text-tertiary); max-width: 720px; }
.weakness-metrics { display: flex; flex-wrap: wrap; gap: 8px; }
.weakness-metrics span { padding: 5px 9px; border: 1px solid var(--bg-divider); border-radius: 999px; font-size: 11px; color: var(--text-secondary); }
.weakness-metrics strong { color: var(--text-primary); }
.weakness-group { display: flex; flex-direction: column; gap: 8px; }
.weakness-group h4 { margin: 0; font-size: 12px; color: var(--text-primary); }
.weakness-item { padding: 9px 11px; border: 1px solid var(--bg-divider); border-radius: var(--radius-sm); background: var(--bg-secondary); }
.weakness-item.resolved { opacity: .78; }
.weakness-item-head { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 12px; }
.weakness-item-head strong { color: var(--text-primary); font-weight: 600; }
.weakness-item p { margin: 5px 0 0; font-size: 11px; line-height: 1.6; color: var(--text-secondary); }
.weakness-badge { padding: 2px 7px; border-radius: 999px; font-size: 10px; background: var(--bg-content); color: var(--text-secondary); }
.weakness-badge.active { color: var(--red); }
.weakness-badge.pending { color: var(--orange); }
.weakness-badge.resolved { color: var(--green); }
.weakness-severity { font-size: 10px; color: var(--text-tertiary); }
.weakness-meta { display: flex; flex-wrap: wrap; gap: 6px 10px; margin-top: 5px; font-size: 10px; color: var(--text-tertiary); }
.weakness-actions { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
.weakness-action { padding: 4px 9px; border: 1px solid var(--bg-divider); border-radius: 999px; background: var(--bg-content); font-size: 10px; color: var(--text-primary); cursor: pointer; }
.weakness-action.muted { color: var(--text-tertiary); }
.weakness-chips { display: flex; flex-wrap: wrap; gap: 6px; }
.weakness-chips span { padding: 4px 8px; border-radius: 999px; background: var(--bg-secondary); font-size: 11px; color: var(--text-secondary); }
.weakness-chips.muted span { color: var(--text-tertiary); }
.weakness-notes { margin: 0; padding-inline-start: 18px; font-size: 11px; line-height: 1.7; color: var(--text-secondary); }
.weakness-note, .weakness-muted { margin: 0; font-size: 11px; line-height: 1.6; color: var(--text-tertiary); }
.weakness-error { margin: 0; font-size: 11px; color: var(--red); }
</style>
