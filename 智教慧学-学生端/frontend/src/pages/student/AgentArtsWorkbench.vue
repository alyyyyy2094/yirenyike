<template>
  <div class="agentarts-workbench">
    <header class="competition-bar">
      <div class="competition-title">
        <p class="eyebrow">AgentArts 竞赛版</p>
        <p class="sub">完整学习工作台 + AgentArts 云端对话</p>
      </div>
      <div class="competition-tabs" role="tablist" aria-label="竞赛版页面切换">
        <button
          type="button"
          role="tab"
          :aria-selected="tab === 'workbench'"
          :class="{ active: tab === 'workbench' }"
          @click="tab = 'workbench'"
        >
          教学任务
        </button>
        <button
          type="button"
          role="tab"
          :aria-selected="tab === 'agentarts'"
          :class="{ active: tab === 'agentarts' }"
          @click="tab = 'agentarts'"
        >
          AgentArts 对话
        </button>
      </div>
      <span class="competition-note">教学任务沿用原 P3/P4 运行时；AgentArts 对话可取证/讲解，正式写入仍由 backend 执行</span>
    </header>

    <div class="competition-body">
      <LearningWorkspace v-show="tab === 'workbench'" />
      <AgentArtsChat v-show="tab === 'agentarts'" @open-task="openTask" />
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import LearningWorkspace from '@/features/learning-runs/LearningWorkspace.vue'
import { STUDENT_AGENTARTS_CHAT } from '@/router/paths'
import AgentArtsChat from './AgentArtsChat.vue'

const router = useRouter()
const tab = ref<'workbench' | 'agentarts'>('workbench')

function openTask(runId: string) {
  if (!runId) return
  tab.value = 'workbench'
  void router.push({ path: STUDENT_AGENTARTS_CHAT, query: { task: runId } })
}
</script>

<style scoped lang="scss">
.agentarts-workbench {
  height: 100%;
  min-height: 0;
  display: flex;
  flex-direction: column;
  background: var(--bg-primary);
  color: var(--text-secondary);
}
.competition-bar {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 8px var(--page-gutter);
  border-bottom: 1px solid var(--bg-divider);
  background: var(--bg-primary);
}
.competition-title { min-width: 150px; }
.eyebrow {
  margin: 0;
  color: var(--color-primary);
  font-size: 10px;
  font-weight: 750;
  letter-spacing: .12em;
  text-transform: uppercase;
}
.sub {
  margin: 3px 0 0;
  color: var(--text-tertiary);
  font-size: 11px;
  white-space: nowrap;
}
.competition-tabs {
  display: inline-flex;
  padding: 3px;
  border: 1px solid var(--bg-divider);
  border-radius: 10px;
  background: var(--bg-secondary);
}
.competition-tabs button {
  min-height: 29px;
  padding: 0 13px;
  border: 0;
  border-radius: 7px;
  background: transparent;
  color: var(--text-secondary);
  cursor: pointer;
  font: inherit;
  font-size: 12px;
  font-weight: 650;
}
.competition-tabs button.active {
  background: var(--bg-primary);
  color: var(--color-primary);
  box-shadow: 0 1px 4px rgba(0, 0, 0, .08);
}
.competition-note {
  margin-left: auto;
  color: var(--text-tertiary);
  font-size: 11px;
  text-align: right;
}
.competition-body { flex: 1; min-height: 0; }
.competition-body > * { height: 100%; }
@media (max-width: 850px) {
  .competition-bar { flex-wrap: wrap; gap: 8px; }
  .competition-title { min-width: 0; }
  .competition-note { flex-basis: 100%; margin-left: 0; text-align: left; }
}
</style>
