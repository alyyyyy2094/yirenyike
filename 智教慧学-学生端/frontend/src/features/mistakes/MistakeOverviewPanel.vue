<script setup lang="ts">
/** 错题共性概览：当前错题总量、涉及知识点、重点与共性本条数。 */
defineProps<{
  totalWrong: number
  totalPatterns: number
  highCount: number
  bookCount: number
}>()
</script>

<template>
  <section class="home-panel overview-panel">
    <div class="overview-copy">
      <span class="overview-kicker">当前错题</span>
      <div class="overview-number">
        <strong class="mono">{{ totalWrong }}</strong>
        <span>道</span>
      </div>
      <p class="overview-note">{{ totalPatterns ? '先看集中错题，长尾可搜索' : '当前没有错题' }}</p>
    </div>
    <div class="overview-metrics">
      <div class="overview-metric">
        <span>涉及知识点</span>
        <strong class="mono">{{ totalPatterns }}</strong>
      </div>
      <div class="overview-metric">
        <span>重点</span>
        <strong class="mono">{{ highCount }}</strong>
      </div>
      <div class="overview-metric">
        <span>共性本</span>
        <strong class="mono">{{ bookCount }}</strong>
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
