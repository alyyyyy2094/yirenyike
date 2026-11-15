<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { RefreshCw, Trash2, X } from 'lucide-vue-next'
import type { LearningRun } from '@/api/learningRuns'
import { useLearningWorkspaceContext } from './workspaceContext'

const ws = useLearningWorkspaceContext()
const {
  currentRun, runs, visibleRuns, finished, statusLabel, checkCount, tasks, loading, busy,
  reading, listError, catalogError, closeHistory, runsHasMore, loadingMore, deletingId, deleteError,
} = ws

const menuFor = ref('')
const confirming = ref<LearningRun | null>(null)
const search = ref('')
const notice = ref('')
const cancelButton = ref<HTMLButtonElement | null>(null)
const activeCount = computed(() => runs.value.filter(run => !['completed', 'ended'].includes(run.status)).length)
const finishedCount = computed(() => runs.value.filter(run => ['completed', 'ended'].includes(run.status)).length)
const shownRuns = computed(() => {
  const keyword = search.value.trim().toLowerCase()
  return visibleRuns.value.filter(run => !keyword || run.goal.toLowerCase().includes(keyword))
})
const deletable = (run: LearningRun) => ['completed', 'ended', 'blocked'].includes(run.status)

function timeLabel(value: string) {
  const at = new Date(value)
  if (Number.isNaN(at.getTime())) return ''
  const minutes = Math.max(0, Math.round((Date.now() - at.getTime()) / 60000))
  if (minutes < 1) return '刚刚'
  if (minutes < 60) return `${minutes} 分钟前`
  const sameDay = at.toDateString() === new Date().toDateString()
  if (sameDay) return `今天 ${at.getHours().toString().padStart(2, '0')}:${at.getMinutes().toString().padStart(2, '0')}`
  return `${at.getMonth() + 1}-${at.getDate().toString().padStart(2, '0')}`
}

function statusClass(run: LearningRun) {
  if (run.id === currentRun.value?.id) return 'current'
  if (run.status === 'blocked') return 'blocked'
  if (['completed', 'ended'].includes(run.status)) return 'done'
  return 'active'
}

function closeMenu(event: MouseEvent) {
  if (!(event.target as HTMLElement).closest('.ws-task-menu-wrap')) menuFor.value = ''
}

function openRun(run: LearningRun) {
  menuFor.value = ''
  closeHistory()
  void tasks.open(run)
}

function toggleMenu(run: LearningRun) {
  menuFor.value = menuFor.value === run.id ? '' : run.id
}

async function startDelete(run: LearningRun) {
  menuFor.value = ''
  notice.value = ''
  confirming.value = run
  deleteError.value = ''
  await nextTick()
  cancelButton.value?.focus()
}

async function confirmDelete() {
  const run = confirming.value
  if (!run || deletingId.value) return
  if (await tasks.remove(run)) {
    confirming.value = null
    notice.value = '已彻底删除这次学习记录。'
  }
}

onMounted(() => document.addEventListener('click', closeMenu))
onBeforeUnmount(() => document.removeEventListener('click', closeMenu))
</script>

<template>
  <aside class="ws-drawer" role="dialog" aria-modal="true" aria-label="历史学习任务" tabindex="-1"
    @keydown.esc.stop="confirming ? (confirming = null) : closeHistory()">
    <header class="ws-drawer-head">
      <div>
        <p class="ws-eyebrow">学习记录</p>
        <h2>历史任务</h2>
      </div>
      <button class="ws-icon-btn" aria-label="关闭历史任务" @click="closeHistory"><X :size="18" /></button>
    </header>
    <div class="ws-drawer-body">
      <section v-if="confirming" class="ws-delete-confirm" role="alertdialog" aria-labelledby="delete-title">
        <span class="ws-delete-icon"><Trash2 :size="18" /></span>
        <h3 id="delete-title">彻底删除这次学习？</h3>
        <p>删除后无法恢复。任务、活动、作答、辅导和诊断记录都会移除；已形成的掌握度和复习排期是独立学习数据，不会回滚。</p>
        <p class="ws-muted">任务：{{ confirming.goal }}</p>
        <div class="ws-actions">
          <button ref="cancelButton" class="ws-btn" :disabled="!!deletingId" @click="confirming = null">取消</button>
          <button class="ws-btn danger" :disabled="!!deletingId" @click="confirmDelete">
            {{ deletingId ? '正在删除…' : '彻底删除' }}
          </button>
        </div>
        <p v-if="deleteError" class="ws-note ws-danger" role="alert">{{ deleteError }}</p>
      </section>

      <template v-else>
        <div class="ws-history-filters">
          <div class="segmented">
            <button :class="{ active: !finished }" @click="finished = false">未结束 {{ activeCount }}</button>
            <button :class="{ active: finished }" @click="finished = true">已完成 {{ finishedCount }}</button>
          </div>
          <button class="ws-btn small" :disabled="busy || loading || reading" @click="tasks.load">
            <RefreshCw :size="13" />刷新
          </button>
        </div>
        <input v-model="search" class="ws-search" type="search" maxlength="80"
          placeholder="搜索任务标题…" aria-label="搜索历史任务" />
        <p v-if="notice" class="ws-note" role="status">{{ notice }}</p>
        <p v-if="catalogError" class="ws-note ws-danger">{{ catalogError }}</p>
        <p v-if="listError" class="ws-note ws-danger">{{ listError }}</p>
        <p v-if="!shownRuns.length && !loading" class="ws-muted">
          {{ search.trim() ? '没有匹配的任务。' : finished ? '还没有已完成的任务。' : '这里还没有任务。' }}
        </p>
        <div v-for="run in shownRuns" :key="run.id" class="ws-task-card"
          :class="{ current: run.id === currentRun?.id }">
          <button class="ws-task-main" @click="openRun(run)">
            <span class="ws-task-status" :class="statusClass(run)" aria-hidden="true"></span>
            <span class="ws-task-copy">
              <strong>{{ run.goal }}</strong>
              <small>
                {{ statusLabel(run) }} · {{ timeLabel(run.updated_at) }}
                <template v-if="run.completion_policy.completion_mode === 'learned'"> · 阅读/练习完成</template>
                <template v-else> · 独立验证 {{ run.independent_passed }} / {{ checkCount(run) }}</template>
              </small>
            </span>
          </button>
          <div class="ws-task-menu-wrap">
            <button class="ws-task-menu" :aria-label="'任务操作：' + run.goal" aria-haspopup="menu"
              :aria-expanded="menuFor === run.id" @click.stop="toggleMenu(run)">
              <span aria-hidden="true">⋯</span>
            </button>
            <div v-if="menuFor === run.id" class="ws-task-popover" role="menu">
              <button role="menuitem" @click.stop="openRun(run)">打开任务</button>
              <button v-if="deletable(run)" role="menuitem" class="danger" @click.stop="startDelete(run)">
                彻底删除
              </button>
              <p v-else class="ws-muted">进行中的任务请先结束</p>
            </div>
          </div>
        </div>
        <button v-if="runsHasMore" class="ws-btn small" :disabled="loadingMore" @click="tasks.loadMore">
          {{ loadingMore ? '正在加载…' : '加载更多任务' }}
        </button>
        <router-link class="ws-btn small ws-history-plans" :to="{ path: '/student/plan', query: { view: 'plans' } }"
          @click="closeHistory">查看已有计划</router-link>
      </template>
    </div>
  </aside>
</template>
