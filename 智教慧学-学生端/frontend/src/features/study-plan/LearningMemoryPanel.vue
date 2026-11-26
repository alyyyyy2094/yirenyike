<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { studyPlanApi, type LearningMemory } from '@/api/studyPlan'

const props = defineProps<{ courseId: number | null }>()

const memory = ref<LearningMemory | null>(null)
const loading = ref(false)
const error = ref('')

const planNodes = computed(() => (memory.value?.session.plan_nodes ?? []).slice(0, 6))
const executionNodes = computed(() => (memory.value?.session.execution_nodes ?? []).slice(0, 6))
const weakConcepts = computed(() => (memory.value?.profile.weak_concepts ?? []).slice(0, 6))
const notes = computed(() => (memory.value?.profile.teaching_notes ?? []).slice(0, 4))

async function load() {
  if (!props.courseId) {
    memory.value = null
    return
  }
  loading.value = true
  error.value = ''
  try {
    memory.value = await studyPlanApi.learningMemory(props.courseId)
  } catch (exc) {
    memory.value = null
    error.value = exc instanceof Error ? exc.message : String(exc)
  } finally {
    loading.value = false
  }
}

watch(() => props.courseId, load, { immediate: true })
</script>

<template>
  <section class="aly-panel memory-panel" aria-label="学习记忆">
    <div class="memory-head">
      <div>
        <h3>学习记忆</h3>
        <p>只读 L1 会话摘要、L2 计划节点和 L3 执行节点；不返回答案，不写掌握度。</p>
      </div>
      <button class="aly-btn-ghost" type="button" :disabled="loading || !courseId" @click="load">
        {{ loading ? '读取中…' : '刷新记忆' }}
      </button>
    </div>

    <p v-if="error" class="memory-error" role="alert">{{ error }}</p>
    <p v-else-if="loading && !memory" class="memory-muted">正在读取学习记忆…</p>

    <template v-else-if="memory">
      <div class="memory-metrics">
        <span><strong>{{ memory.conversation_count }}</strong> 个独立会话</span>
        <span><strong>{{ memory.session.turn_count }}</strong> 个最近回合</span>
        <span><strong>{{ memory.session.failed_turns }}</strong> 个失败回合</span>
        <span><strong>{{ weakConcepts.length }}</strong> 个薄弱概念</span>
      </div>

      <section v-if="memory.session.recent_goals.length" class="memory-group">
        <h4>最近目标</h4>
        <ul class="memory-list">
          <li v-for="goal in memory.session.recent_goals" :key="goal">{{ goal }}</li>
        </ul>
      </section>

      <section v-if="planNodes.length" class="memory-group">
        <h4>L2 计划节点</h4>
        <article v-for="node in planNodes" :key="`${node.turn_id}:${node.capability}`" class="memory-item">
          <div class="memory-item-head">
            <span class="memory-badge">{{ node.capability }}</span>
            <strong>{{ node.goal }}</strong>
            <span class="memory-meta">{{ node.status }}</span>
          </div>
          <p v-if="node.strategy">策略：{{ node.strategy }}</p>
        </article>
      </section>

      <section v-if="executionNodes.length" class="memory-group">
        <h4>L3 执行节点</h4>
        <article v-for="node in executionNodes" :key="`${node.turn_id}:${node.type}`" class="memory-item">
          <div class="memory-item-head">
            <span class="memory-badge">{{ node.type }}</span>
            <span class="memory-meta">{{ node.status }}</span>
          </div>
          <p v-if="node.summary">{{ node.summary }}</p>
          <div v-if="node.source_refs.length" class="memory-refs">
            <span v-for="ref in node.source_refs" :key="ref">{{ ref }}</span>
          </div>
        </article>
      </section>

      <section v-if="weakConcepts.length" class="memory-group">
        <h4>薄弱概念</h4>
        <div class="memory-chips">
          <span v-for="item in weakConcepts" :key="item">{{ item }}</span>
        </div>
      </section>

      <section v-if="notes.length" class="memory-group">
        <h4>教学备注</h4>
        <ul class="memory-list">
          <li v-for="note in notes" :key="note">{{ note }}</li>
        </ul>
      </section>

      <p class="memory-note">{{ memory.boundary }}</p>
    </template>
  </section>
</template>

<style scoped lang="scss">
.memory-panel { display: flex; flex-direction: column; gap: 14px; }
.memory-head { display: flex; justify-content: space-between; gap: 12px; align-items: flex-start; flex-wrap: wrap; }
.memory-head h3 { margin: 0 0 4px; font-size: 14px; color: var(--text-primary); }
.memory-head p { margin: 0; font-size: 11px; line-height: 1.7; color: var(--text-tertiary); max-width: 720px; }
.memory-metrics { display: flex; flex-wrap: wrap; gap: 8px; }
.memory-metrics span { padding: 5px 9px; border: 1px solid var(--bg-divider); border-radius: 999px; font-size: 11px; color: var(--text-secondary); }
.memory-metrics strong { color: var(--text-primary); }
.memory-group { display: flex; flex-direction: column; gap: 8px; }
.memory-group h4 { margin: 0; font-size: 12px; color: var(--text-primary); }
.memory-item { padding: 9px 11px; border: 1px solid var(--bg-divider); border-radius: var(--radius-sm); background: var(--bg-secondary); }
.memory-item-head { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 12px; }
.memory-item-head strong { color: var(--text-primary); font-weight: 600; }
.memory-item p { margin: 5px 0 0; font-size: 11px; line-height: 1.6; color: var(--text-secondary); }
.memory-badge { padding: 2px 7px; border-radius: 999px; font-size: 10px; background: var(--bg-content); color: var(--text-secondary); }
.memory-meta { font-size: 10px; color: var(--text-tertiary); }
.memory-refs { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 5px; }
.memory-refs span { padding: 2px 6px; border-radius: 4px; background: var(--bg-content); font-size: 10px; color: var(--text-tertiary); }
.memory-list { margin: 0; padding-inline-start: 18px; font-size: 11px; line-height: 1.7; color: var(--text-secondary); }
.memory-chips { display: flex; flex-wrap: wrap; gap: 6px; }
.memory-chips span { padding: 4px 8px; border-radius: 999px; background: var(--bg-secondary); font-size: 11px; color: var(--text-secondary); }
.memory-note, .memory-muted { margin: 0; font-size: 11px; line-height: 1.6; color: var(--text-tertiary); }
.memory-error { margin: 0; font-size: 11px; color: var(--red); }
</style>
