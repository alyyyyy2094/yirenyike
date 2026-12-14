<script setup lang="ts">
import { computed } from 'vue'
import type { CalendarDay, LearningCalendar, WeeklyReport } from '@/api/insights'

const props = defineProps<{ calendar: LearningCalendar | null; report: WeeklyReport | null; loading: boolean }>()
defineEmits<{ retry: [] }>()

// 按接口的 UTC 日期定位星期。缺失和未来的日期留白，避免误记为零作答。
const weeks = computed(() => {
  const result: Array<{ key: string; month: number; days: CalendarDay[] }> = []
  for (const day of props.calendar?.days ?? []) {
    const date = new Date(day.date + 'T00:00:00Z')
    const weekday = (date.getUTCDay() + 6) % 7
    date.setUTCDate(date.getUTCDate() - weekday)
    const monday = date.toISOString().slice(0, 10)
    let week = result[result.length - 1]
    if (week?.key !== monday) {
      week = { key: monday, month: Number(day.date.slice(5, 7)), days: [] }
      result.push(week)
    }
    week.days[weekday] = day
  }
  return result.slice(-26)
})
const stats = computed(() => props.report?.this_week)
const levels = ['0', '1–2', '3–5', '6+']
function level(count: number) {
  if (count >= 6) return 3
  if (count >= 3) return 2
  return count > 0 ? 1 : 0
}
</script>

<template>
  <section class="footprint" aria-label="学习足迹">
    <header><h2>学习足迹</h2><span v-if="calendar" class="streak">连续作答 <b>{{ calendar.streak }}</b> 天</span></header>
    <p class="caption">近 <span class="wide">26</span><span class="compact">13</span> 周 · 每日作答题数</p>
    <template v-if="weeks.length">
      <div class="calendar" role="img" aria-label="每天的作答量，空心格表示零题，实心格分为 1 至 2 题、3 至 5 题、6 题及以上">
        <div class="week days" aria-hidden="true"><span></span><i>一</i><i></i><i>三</i><i></i><i>五</i><i></i><i>日</i></div>
        <div v-for="(week, index) in weeks" :key="week.key" class="week" :class="{ older: index < weeks.length - 13 }">
          <span class="month">
            <template v-if="!index || weeks[index - 1].month !== week.month">{{ week.month }}月</template>
            <template v-else-if="index === weeks.length - 13"><span class="compact">{{ week.month }}月</span></template>
          </span>
          <template v-for="n in 7" :key="n">
            <i v-if="week.days[n - 1]" class="cell" :class="['level-' + level(week.days[n - 1].answered), { today: week.days[n - 1].date === calendar?.today }]"
              :title="week.days[n - 1].date + ' · 作答 ' + week.days[n - 1].answered + ' 题 · 答对 ' + week.days[n - 1].correct + ' 题'" />
            <i v-else aria-hidden="true"></i>
          </template>
        </div>
      </div>
      <div class="legend" aria-label="热力图图例">
        <span v-for="(label,index) in levels" :key="label"><i class="cell" :class="'level-' + index"></i>{{ label }}</span> 题
      </div>
    </template>
    <p v-else class="note" role="status">{{ loading ? '正在读取学习日历…' : calendar ? '暂无每日作答记录。' : '学习日历暂不可用。' }}</p>
    <dl v-if="stats" class="stats">
      <div><dt>本周作答</dt><dd>{{ stats.answered }}<small>题</small></dd></div>
      <div><dt>本周正确率</dt><dd>{{ stats.answered ? Math.round(stats.correct / stats.answered * 100) : '—' }}<small v-if="stats.answered">%</small></dd></div>
      <div><dt>本周学习</dt><dd>{{ stats.minutes }}<small>分钟</small></dd></div>
    </dl>
    <p v-else-if="!loading" class="note" role="status">本周摘要暂不可用。</p>
    <button v-if="!loading && (!calendar || !report)" type="button" class="retry" @click="$emit('retry')">重新读取学习记录</button>
  </section>
</template>

<style scoped>
.footprint { min-width: 0; --cell-height: clamp(11px,1.15vw,17px); }
header,.legend,.legend span { display: flex; align-items: center; }
header { justify-content: space-between; gap: 8px; }
h2 { font: 600 23px/1.35 var(--desk-serif); color: var(--text-primary); }
.streak,.retry { color: var(--color-primary); font-size: 13px; }
.streak b { font: 17px Georgia,serif; }
.caption,.stats dt,.note,.stats small { color: var(--text-tertiary); font-size: 13px; }
.caption { margin: 3px 0 12px; }
.calendar { display: grid; grid-template-columns: 18px repeat(26,minmax(0,1fr)); gap: clamp(2px,.28vw,4px); }
/* 月份可以跨过相邻空标签，但不能撑宽这一周的日期格。 */
.week { min-width: 0; display: grid; grid-template-columns: minmax(0, 1fr); grid-template-rows: 16px repeat(7,var(--cell-height)); gap: 3px; }
.month,.days { font-size: 10px; line-height: 1.25; color: var(--text-tertiary); white-space: nowrap; }
.week:last-child .month { justify-self: end; }
.days i { align-self: center; font-style: normal; }
.cell { min-width: 0; box-sizing: border-box; border-radius: 3px; }
.level-0 { border: 1px solid var(--border-strong); }
.level-1 { background: var(--activity-light, #e7b9ce); }
.level-2 { background: var(--activity-medium, #b86890); }
.level-3 { background: var(--activity-high, #842647); }
:global(html[data-theme='dark']) .footprint {
  --activity-light: #765269;
  --activity-medium: #ba749a;
  --activity-high: #f5b5d1;
}
.today { outline: 1px solid var(--color-primary); outline-offset: 1px; }
.legend { justify-content: flex-end; gap: 8px; margin-top: 7px; font-size: 11px; color: var(--text-tertiary); }
.legend span { gap: 4px; }
.legend i { width: 10px; height: 10px; }
.stats { display: grid; grid-template-columns: repeat(3,1fr); margin-top: 12px; padding-top: 10px; border-top: 1px solid var(--bg-divider); }
.stats dd { font: 29px/1.25 Georgia,serif; color: var(--text-primary); margin: 0; }
.stats small { margin-left: 4px; font: 12px var(--font-sans); }
.retry { margin-top: 8px; }
.compact { display: none; }
@media (max-width: 720px) {
  .calendar { grid-template-columns: 18px repeat(13,minmax(0,1fr)); gap: 3px; }
  .older,.wide { display: none; }
  .compact { display: inline; }
  .footprint { --cell-height: 12px; }
  h2 { font-size: 21px; }
  .stats dd { font-size: 25px; }
}
</style>
