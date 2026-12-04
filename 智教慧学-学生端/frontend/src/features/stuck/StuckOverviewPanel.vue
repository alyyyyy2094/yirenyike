<script setup lang="ts">
/** 卡点本概览：待解决、涉及知识点、已解决与总记录。 */
defineProps<{
  openCount: number
  resolvedCount: number
  nodeCount: number
  total: number
}>()
</script>

<template>
  <section class="home-panel overview-panel">
    <div class="overview-copy">
      <span class="overview-kicker">待解决</span>
      <div class="overview-number">
        <strong class="mono">{{ openCount }}</strong>
        <span>条</span>
      </div>
      <p class="overview-note">{{ resolvedCount ? `已解决 ${resolvedCount} 条` : '先从最容易复述的一条开始' }}</p>
    </div>
    <div class="overview-metrics">
      <div class="overview-metric">
        <span>涉及知识点</span>
        <strong class="mono">{{ nodeCount }}</strong>
      </div>
      <div class="overview-metric">
        <span>已解决</span>
        <strong class="mono">{{ resolvedCount }}</strong>
      </div>
      <div class="overview-metric">
        <span>总记录</span>
        <strong class="mono">{{ total }}</strong>
      </div>
    </div>
  </section>
</template>

<style scoped lang="scss">
.home-panel {
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-lg);
  padding: 20px;
}

.overview-panel {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 24px;
  padding: 18px 24px;
  background: var(--bg-secondary);
}

.overview-copy {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.overview-kicker {
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.1em;
  color: var(--text-tertiary);
}

.overview-number {
  display: flex;
  align-items: baseline;
  gap: 6px;
  margin-top: 2px;

  strong {
    font-size: 34px;
    line-height: 1.05;
    font-weight: 800;
    color: var(--color-primary);
  }

  span {
    font-size: 12px;
    font-weight: 600;
    color: var(--text-tertiary);
  }
}

.overview-note {
  margin: 4px 0 0;
  font-size: 11px;
  color: var(--text-tertiary);
}

.overview-metrics {
  display: grid;
  grid-template-columns: repeat(3, minmax(86px, 1fr));
  flex-shrink: 0;
}

.overview-metric {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 0 22px;
  border-left: 1px solid var(--bg-divider);

  span {
    font-size: 10.5px;
    color: var(--text-tertiary);
    white-space: nowrap;
  }

  strong {
    font-size: 20px;
    line-height: 1.1;
    font-weight: 700;
    color: var(--text-primary);
  }
}

@media (max-width: 900px) {
  .overview-panel {
    align-items: flex-start;
    flex-direction: column;
    gap: 16px;
  }

  .overview-metrics {
    width: 100%;
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

  .overview-metric {
    padding: 0 14px;

    &:first-child {
      padding-left: 0;
      border-left: 0;
    }
  }
}

@media (max-width: 740px) {
  .home-panel {
    padding: 16px;
    border-radius: 14px;
  }
}
</style>
