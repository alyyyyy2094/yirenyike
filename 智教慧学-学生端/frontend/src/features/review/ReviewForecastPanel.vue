<script setup lang="ts">
/** 未来 7 天复习排期：按当前 SM-2 间隔只读展示。 */
import { forecastBarHeight, type ForecastDay } from './model'

defineProps<{
  loading: boolean
  forecast: ForecastDay[]
  forecastCount: number
  forecastPeak: number
  forecastError: boolean
}>()

const emit = defineEmits<{ retry: [] }>()
</script>

<template>
  <section class="home-panel forecast-panel">
    <header class="panel-head">
      <div class="panel-heading">
        <h2 class="panel-title">未来 7 天</h2>
        <p class="panel-sub">按当前间隔排期</p>
      </div>
    </header>
    <div v-if="loading" class="skel-list">
      <div v-for="i in 2" :key="i" class="aly-skeleton skel-row" :style="{ width: 100 - i * 12 + '%' }" />
    </div>
    <div v-else-if="forecastCount" class="forecast-chart" role="img" aria-label="未来 7 天复习排期">
      <div v-for="day in forecast" :key="day.date" class="forecast-day" :class="{ has: day.count > 0 }">
        <span class="fc-count mono">{{ day.count }}</span>
        <div class="fc-bar-wrap">
          <span class="fc-bar" :style="{ height: forecastBarHeight(day.count, forecastPeak) }" />
        </div>
        <span class="fc-date mono">{{ day.date.slice(5) }}</span>
      </div>
    </div>
    <div v-else-if="forecastError" class="panel-empty">
      <p>暂时无法加载未来排期</p>
      <button class="aly-btn-ghost" type="button" @click="emit('retry')">重试排期</button>
    </div>
    <p v-else class="panel-empty">未来 7 天暂无排期</p>
  </section>
</template>

<style scoped lang="scss">
.home-panel {
  background: var(--bg-secondary);
  border: 1px solid var(--bg-divider);
  border-radius: var(--radius-lg);
  padding: 20px;
}

.panel-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 10px;
}

.panel-heading {
  min-width: 0;
}

.panel-title {
  margin: 0;
  font-size: 15px;
  font-weight: 700;
  color: var(--text-primary);
}

.panel-sub {
  margin: 3px 0 0;
  font-size: 10.5px;
  color: var(--text-tertiary);
}

.skel-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.skel-row {
  height: 46px;
}

/* 未来 7 天：柱形排期，替代整行空格子 */
.forecast-chart {
  display: flex;
  align-items: flex-end;
  gap: 5px;
  padding-top: 2px;
}

.forecast-day {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
}

.fc-count {
  font-size: 10.5px;
  color: var(--text-tertiary);
}

.forecast-day.has .fc-count {
  color: var(--color-primary);
  font-weight: 700;
}

.fc-bar-wrap {
  display: flex;
  align-items: flex-end;
  justify-content: center;
  width: 100%;
  height: 84px;
}

.fc-bar {
  width: 100%;
  max-width: 18px;
  min-height: 4px;
  border-radius: 5px 5px 2px 2px;
  background: var(--bg-content);
  transition: height 0.3s ease;
}

.forecast-day.has .fc-bar {
  background: linear-gradient(180deg, var(--color-primary), color-mix(in srgb, var(--color-primary) 45%, var(--bg-secondary)));
}

.fc-date {
  font-size: 9px;
  color: var(--text-tertiary);
}

.panel-empty {
  margin: 8px 0 0;
  font-size: 11px;
  color: var(--text-tertiary);
}

@media (max-width: 740px) {
  .home-panel {
    padding: 16px;
    border-radius: 14px;
  }
}
.fc-bar { transform-origin: bottom; animation: grow 520ms var(--out); transition: height 360ms var(--out); }
@keyframes grow { from { scale: 1 0; } }
</style>
