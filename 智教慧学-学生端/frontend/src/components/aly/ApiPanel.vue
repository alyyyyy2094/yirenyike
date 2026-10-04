<script setup lang="ts">
/**
 * 接口清单面板 —— aly 风格组件。
 * 每个功能页面用它把本模块的 API 契约（方法 / 路径 / 说明 / 状态）
 * 直接展示在界面上，作为后续添加与维护的入口。
 * 头部可点击折叠/展开（默认展开）。
 */
import { ref } from 'vue'
import type { EndpointSpec } from '@/api/planned'

defineProps<{
  endpoints: EndpointSpec[]
  title?: string
}>()

const collapsed = ref(false)

const methodColor: Record<string, string> = {
  GET: 'var(--green)',
  POST: 'var(--color-primary)',
  PUT: 'var(--orange)',
  PATCH: 'var(--orange)',
  DELETE: 'var(--red)',
}
</script>

<template>
  <section class="api-panel">
    <header class="api-head" title="点击折叠/展开" @click="collapsed = !collapsed">
      <span class="api-title">{{ title || '接口清单' }}</span>
      <span class="api-head-right">
        <span class="api-meta">
          已接通 {{ endpoints.filter((e) => e.status === 'live').length }} ·
          待接入 {{ endpoints.filter((e) => e.status === 'planned').length }}
        </span>
        <svg viewBox="0 0 24 24" class="api-chevron" :class="{ open: !collapsed }" aria-hidden="true">
          <path d="M6 9l6 6 6-6" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />
        </svg>
      </span>
    </header>
    <ul v-show="!collapsed" class="api-list">
      <li v-for="ep in endpoints" :key="ep.method + ep.path" class="api-row">
        <span class="api-method mono" :style="{ color: methodColor[ep.method] }">{{ ep.method }}</span>
        <code class="api-path mono">{{ ep.path }}</code>
        <span class="api-desc">{{ ep.desc }}</span>
        <span class="aly-badge" :class="ep.status === 'live' ? 'aly-badge-green' : 'aly-badge-orange'">
          {{ ep.status === 'live' ? '已接通' : '待接入' }}
        </span>
      </li>
    </ul>
  </section>
</template>

<style scoped lang="scss">
.api-panel {
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-lg);
  padding: 16px 20px;
}

.api-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  cursor: pointer;
  user-select: none;

  + .api-list {
    margin-top: 12px;
  }
}

.api-head-right {
  display: flex;
  align-items: center;
  gap: 10px;
}

.api-title {
  font-size: 13px;
  font-weight: 700;
  color: var(--text-primary);
}

.api-meta {
  font-size: 11px;
  color: var(--text-tertiary);
}

.api-chevron {
  width: 14px;
  height: 14px;
  color: var(--text-tertiary);
  transition: transform 0.2s ease;

  &.open {
    transform: rotate(180deg);
  }
}

.api-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
}

.api-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 8px 0;
  border-top: 1px solid var(--bg-divider);
  font-size: 12px;

  &:first-child {
    border-top: none;
  }
}

.api-method {
  width: 52px;
  flex-shrink: 0;
  font-weight: 700;
  font-size: 11px;
}

.api-path {
  flex-shrink: 0;
  width: 300px;
  color: var(--text-primary);
  font-size: 12px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.api-desc {
  flex: 1;
  min-width: 0;
  color: var(--text-tertiary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
