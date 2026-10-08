<script setup lang="ts">
/**
 * 期末急救 —— 试卷解析与复习路径（M1+M2）。
 * 以练代学：上传往年卷 → 按知识点归类（挂接基准图，不建图）→
 * 多卷聚合出 ROI 复习路径（考频×分值×薄弱）。三个面板 KeepAlive 保活轮询。
 */
import { ref, shallowRef, type Component } from 'vue'
import { useRoute } from 'vue-router'
import UploadPanel from '@/components/exam/UploadPanel.vue'
import PaperListPanel from '@/components/exam/PaperListPanel.vue'
import RescuePathPanel from '@/components/exam/RescuePathPanel.vue'

interface RescueTab {
  key: string
  label: string
  comp: Component
}

const tabs: RescueTab[] = [
  { key: 'upload', label: '① 上传试卷', comp: UploadPanel },
  { key: 'papers', label: '② 确认挂接', comp: PaperListPanel },
  { key: 'path', label: '③ 复习路径', comp: RescuePathPanel },
]

// 支持 ?tab= 深链直达（upload/papers/path）
const route = useRoute()
const initialTab = tabs.find(t => t.key === route.query.tab) ?? tabs[0]

const activeKey = ref(initialTab.key)
const activeComp = shallowRef<Component>(initialTab.comp)

function switchTab(t: RescueTab) {
  activeKey.value = t.key
  activeComp.value = t.comp
}

function goPapers() {
  switchTab(tabs[1])
}

function goUpload() {
  switchTab(tabs[0])
}

function goPath() {
  switchTab(tabs[2])
}
</script>

<template>
  <div class="aly-page dotgrid">
    <div class="aly-container narrow">
      <header class="page-head">
        <h1 class="page-title">期末急救</h1>
        <p class="page-sub">上传往年卷 → 考点归类 → 按考频×分值×薄弱排出复习路径，把时间花在最提分的地方</p>
      </header>

      <div class="tab-row">
        <button
          v-for="t in tabs"
          :key="t.key"
          class="tab-pill"
          :class="{ active: activeKey === t.key }"
          @click="switchTab(t)"
        >
          {{ t.label }}
        </button>
        <span class="tab-flow-hint">上传解析 → 逐题确认挂接 → 按考频×分值×薄弱刷题</span>
      </div>

      <KeepAlive>
        <component :is="activeComp" @go-papers="goPapers" @go-upload="goUpload" @go-path="goPath" />
      </KeepAlive>
    </div>
  </div>
</template>

<style scoped lang="scss">
.narrow {
  max-width: 860px;
}

.page-head {
  .page-title {
    font-size: 20px;
    font-weight: 700;
    color: var(--text-primary);
  }

  .page-sub {
    margin-top: 4px;
    font-size: 12px;
    color: var(--text-tertiary);
  }
}

.tab-row {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  align-items: center;
}

.tab-flow-hint {
  font-size: 11px;
  color: var(--text-tertiary);
  margin-left: 4px;
}

.tab-pill {
  padding: 7px 16px;
  border-radius: 999px;
  font-size: 13px;
  font-weight: 600;
  color: var(--text-tertiary);
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  transition: all 0.2s ease;

  &:hover {
    color: var(--text-primary);
  }

  &.active {
    color: var(--color-primary);
    background: var(--accent-soft);
    border-color: var(--accent-border);
  }
}
</style>
