<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { loadSkillPathSnapshot, readSkillPathGoal, skillPracticeRoute, skillReturnRoute, type SkillPathSnapshot } from '@/utils/skillPath'
import { UNLOCK_BAR } from '@/utils/skillTree'

const props = defineProps<{ revision: number; busy: boolean; canContinue: boolean }>()
defineEmits<{ continue: [] }>()
const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const goal = computed(() => readSkillPathGoal(route.query))
const snapshot = ref<SkillPathSnapshot | null>(null)
const loading = ref(false)
const error = ref('')
let seq = 0
onUnmounted(() => { seq++ })
async function refresh() {
  const context = goal.value
  if (!context) return
  const requestSeq = ++seq, token = auth.token, query = route.fullPath
  loading.value = true
  error.value = ''
  snapshot.value = null
  try {
    const data = await loadSkillPathSnapshot(context, Number(route.query.module), String(route.query.skillNode ?? ''),
      typeof route.query.skillNodeUid === 'string' ? route.query.skillNodeUid : undefined)
    if (requestSeq !== seq || token !== auth.token || query !== route.fullPath) return
    snapshot.value = data
  } catch (e) {
    if (requestSeq !== seq || token !== auth.token || query !== route.fullPath) return
    error.value = e instanceof Error ? e.message : '读取学习进度失败，请重试'
  } finally {
    if (requestSeq === seq) loading.value = false
  }
}
watch(() => [route.fullPath, auth.token, props.revision], refresh, { immediate: true })
const mastered = computed(() => (snapshot.value?.current.mastery ?? 0) >= UNLOCK_BAR)
const message = computed(() => {
  const s = snapshot.value
  if (!s) return ''
  if (!s.next) return '目标及前置知识均已达到 70%，本次路径已完成'
  if (s.next.id === s.current.id) return props.revision ? '本次作答已保存，当前站尚未达到 70%，建议继续巩固' : '先练当前站，达到 70% 后再推荐下一站'
  return mastered.value ? `当前站已达标，下一步练「${s.next.name}」` : `建议先补齐「${s.next.name}」，再继续当前站`
})
function advance() {
  const s = snapshot.value
  if (!goal.value || !s?.next || props.busy) return
  router.replace(skillPracticeRoute(goal.value, Number(route.query.module), s.next))
}
</script>

<template>
  <section v-if="goal" class="skill-practice-progress glass-card" aria-label="目标学习进度">
    <div class="skill-practice-top">
      <div>
        <strong>{{ snapshot ? `目标：${snapshot.target.name}` : '目标学习路径' }}</strong>
        <p v-if="snapshot">当前站：{{ snapshot.current.name }} · 掌握度 {{ snapshot.current.mastery == null ? '未学' : `${Math.round(snapshot.current.mastery * 100)}%` }}
          · 已达标 {{ snapshot.path.total - snapshot.path.totalInClosure }} / {{ snapshot.path.total }} 个知识点</p>
      </div>
      <button class="aly-btn-ghost" :disabled="busy" @click="router.push(skillReturnRoute(goal))">返回技能树</button>
    </div>
    <p v-if="loading" role="status">正在读取最新掌握度…</p>
    <div v-else-if="error" role="alert">{{ error }} <button class="aly-btn-ghost" @click="refresh">重试进度</button></div>
    <template v-else-if="snapshot">
      <div class="skill-practice-track"><span :style="{ width: `${(snapshot.path.total - snapshot.path.totalInClosure) / Math.max(1, snapshot.path.total) * 100}%` }" /></div>
      <div class="skill-practice-bottom">
        <span>{{ message }}</span>
        <button v-if="snapshot.next && snapshot.next.id !== snapshot.current.id" class="aly-btn" :disabled="busy" @click="advance">
          {{ snapshot.next.id === goal.targetId ? '前往目标练习' : '前往下一站' }} →
        </button>
        <button v-else-if="snapshot.next && canContinue" class="aly-btn-ghost" :disabled="busy" @click="$emit('continue')">继续巩固</button>
      </div>
    </template>
  </section>
</template>

<style scoped>
.skill-practice-progress { padding: 16px 20px; margin-bottom: 14px; flex-shrink: 0; }
.skill-practice-top, .skill-practice-bottom { display: flex; gap: 12px; justify-content: space-between; align-items: center; flex-wrap: wrap; }
.skill-practice-progress p { margin: 6px 0; color: var(--text-secondary); font-size: 13px; }
.skill-practice-bottom { font-size: 13px; color: var(--text-secondary); }
.skill-practice-track { height: 4px; background: var(--bg-divider); border-radius: 4px; margin: 10px 0; overflow: hidden; }
.skill-practice-track span { display: block; height: 100%; background: var(--color-primary); transition: width .3s; }
</style>
