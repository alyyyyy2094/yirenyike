<script setup lang="ts">
/** 今日待清概览：总数、最长逾期与题/知识点/复习卡构成。 */
defineProps<{
  loading: boolean
  dueTotal: number
  overdueMax: number
  dueQuestionCount: number
  dueNodeCount: number
  cardCount: number
}>()
</script>

<template>
  <section class="home-panel overview-panel" :aria-busy="loading">
    <div class="overview-copy">
      <span class="overview-kicker">今日待清</span>
      <div v-if="!loading" class="overview-number">
        <strong :key="dueTotal" class="mono">{{ dueTotal }}</strong>
        <span>项</span>
      </div>
      <p class="overview-note">
        {{ loading ? '正在读取复习队列…' : dueTotal ? (overdueMax > 0 ? `最长逾期 ${overdueMax} 天` : '都在今天到期') : '到期项已清空' }}
      </p>
    </div>
    <div v-if="!loading" class="overview-metrics">
      <div class="overview-metric">
        <span>题目</span>
        <strong class="mono">{{ dueQuestionCount }}</strong>
      </div>
      <div class="overview-metric">
        <span>知识点</span>
        <strong class="mono">{{ dueNodeCount }}</strong>
      </div>
      <div class="overview-metric">
        <span>复习卡</span>
        <strong class="mono">{{ cardCount }}</strong>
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
  flex-direction: column;
  align-items: stretch;
  gap: 13px;
  padding: 17px;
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
  grid-template-columns: repeat(3, minmax(0, 1fr));
  flex-shrink: 0;
}

.overview-metric {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 0 10px;
  border-left: 1px solid var(--bg-divider);

  &:first-child { padding-left: 0; border-left: 0; }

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
.overview-number strong { display: inline-block; animation: rise 260ms var(--out); font-variant-numeric: tabular-nums; }
</style>
