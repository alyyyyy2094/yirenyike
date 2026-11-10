<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { learningRunsApi, type ConfirmedGoalRoute, type ConfirmedGoalStep, type GoalMethod, type GoalSession } from '@/api/learningRuns'

const props = defineProps<{ session: GoalSession; disabled: boolean }>()
const emit = defineEmits<{
  confirmed: [session: GoalSession]
  start: [step: ConfirmedGoalStep]
}>()
const busy = ref(false)
const route = ref<ConfirmedGoalRoute | null>(null)
const error = ref('')
const option = ref('')
const methodChoice = ref<GoalMethod | ''>('')
const actionChoice = ref('')
const methodNames: Record<string, string> = {
  bfs: 'BFS 手推', dfs: 'DFS', floyd: 'Floyd 距离矩阵', dijkstra: 'Dijkstra',
  floyd_each: 'Floyd 逐轮矩阵', bracket_match: '括号匹配', binary_number: '二叉树编号与结点数',
  quick_partition: '快速排序划分', prim: 'Prim 最小生成树', shell_sort: '希尔排序',
  binary_insert: '折半插入排序', huffman_code: '哈夫曼编码',
  doubly_insert: '双链表插入指针', doubly_delete: '双链表删除指针', doubly_links: '双链表插入和删除指针',
}
const states = { done: '已完成', continue: '可继续', start: '可开始', later: '后续', blocked: '暂不可安排' }
const plan = computed(() => props.session.confirmed?.plan ?? props.session.plan)
const actionOptions = computed(() => plan.value?.action_options ?? [])
const selectedAction = computed(() => actionOptions.value.find(item => item.option_id === actionChoice.value))
const recommendedAction = computed(() => actionOptions.value.find(item => item.recommended) ?? actionOptions.value[0])
const methodOptions = computed(() => plan.value?.method_options ?? [])
const selectedOption = computed(() => methodOptions.value.find(item => item.method === methodChoice.value))
const selectedMethod = computed(() => plan.value?.method || methodChoice.value)
const method = computed(() => selectedMethod.value
  ? (methodNames[selectedMethod.value] ?? selectedMethod.value)
  : '')
const partial = computed(() => selectedMethod.value === 'dfs' || selectedMethod.value === 'dijkstra')
const optionalReading = computed(() => selectedMethod.value === 'floyd')
const scopeText = computed(() => {
  if (selectedOption.value?.section_name) return selectedOption.value.section_name
  const scope = plan.value?.scope
  if (!scope) return ''
  if (scope.kind === 'course') return '整门数据结构课程'
  return scope.section_name ?? scope.chapter_name
    ?? (scope.status === 'resolved' ? scope.options.map(item => item.name).join(plan.value?.ordered ? ' → ' : '、') : '')
})
const canConfirm = computed(() => !!plan.value && !plan.value.blockers.length && !props.session.pending
  && (actionOptions.value.length
    ? !!actionChoice.value
    : (plan.value.scope.status === 'resolved' || !!option.value || !!methodChoice.value))
  && (!methodOptions.value.length || !!methodChoice.value))
let epoch = 0

function message(failure: unknown, fallback: string) {
  const detail = (failure as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail
  return typeof detail === 'string' ? detail : fallback
}

async function readRoute() {
  const { id, confirmed } = props.session
  if (!confirmed) return
  const started = ++epoch
  busy.value = true
  route.value = null
  error.value = ''
  try {
    const result = await learningRunsApi.confirmedGoalRoute(id, confirmed.version)
    if (started === epoch) route.value = result
  } catch (failure) {
    if (started === epoch) error.value = message(failure, '读取确认路线失败，请重试。')
  } finally {
    if (started === epoch) busy.value = false
  }
}

async function confirm(readingOnly = partial.value) {
  const { id, current_turn } = props.session
  if (!current_turn || !canConfirm.value || busy.value || props.disabled) return
  const started = ++epoch
  busy.value = true
  error.value = ''
  try {
    const result = await learningRunsApi.confirmGoalSession(id, {
      expected_turn: current_turn,
      ...(option.value ? { option_uid: option.value } : {}),
      ...(actionChoice.value ? { action_option_id: actionChoice.value } : {}),
      ...(methodChoice.value ? { method: methodChoice.value } : {}),
      accept_reading_only: readingOnly,
    })
    if (started === epoch) emit('confirmed', result)
  } catch (failure) {
    if (started === epoch) error.value = message(failure, '确认目标失败，请重试。')
  } finally {
    if (started === epoch) busy.value = false
  }
}

watch(() => [props.session.id, props.session.current_turn, props.session.confirmed?.version, props.session.pending], () => {
  ++epoch
  option.value = ''
  methodChoice.value = ''
  actionChoice.value = ''
  route.value = null
  busy.value = false
  error.value = ''
  if (props.session.confirmed) void readRoute()
  else actionChoice.value = recommendedAction.value?.option_id ?? ''
}, { immediate: true })
</script>

<template>
  <section v-if="plan" class="goal-confirmation" aria-label="确认学习目标">
    <h3>{{ session.confirmed ? '已确认的学习目标' : '核对本次目标' }}</h3>
    <p v-if="scopeText">{{ scopeText }}<template v-if="method"> · {{ method }}</template><template v-else-if="plan.action"> · {{ plan.action }}</template></p>
    <p v-else>{{ plan.scope.message }}</p>
    <div v-if="!session.confirmed && actionOptions.length" class="action-options" aria-label="可审核安排">
      <p>{{ plan.action_question || '请选择本次目标，确认后才会生成任务。' }}</p>
      <label v-for="item in actionOptions" :key="item.option_id" class="action-option" :class="{ checked: actionChoice === item.option_id }">
        <input v-model="actionChoice" type="radio" :value="item.option_id" :disabled="disabled || busy" />
        <span>
          <strong>{{ item.name }}</strong><em v-if="item.recommended">推荐</em>
          <small v-if="item.action !== item.name">{{ item.action }}</small>
          <small v-if="item.method && methodNames[item.method] !== item.name">方法：{{ methodNames[item.method] ?? item.method }}</small>
          <small>{{ item.reason }}</small>
          <small>独立验证 {{ item.can_verify ? '可用' : '暂未开放' }}<template v-if="item.evidence"> · {{ item.evidence }}</template></small>
        </span>
      </label>
    </div>
    <p v-if="!session.confirmed && actionOptions.length" class="muted">如果以上都不合适，可以修改上方学习目标后重新理解。</p>
    <label v-if="!session.confirmed && !actionOptions.length && plan.scope.status === 'needs_clarification' && plan.scope.options.length">
      请选择一个范围
      <select v-model="option" :disabled="disabled || busy">
        <option value="">请选择</option>
        <option v-for="item in plan.scope.options" :key="item.uid" :value="item.uid">{{ item.name }}</option>
      </select>
    </label>
    <label v-if="!session.confirmed && plan.method_options?.length">
      请选择本次使用的算法
      <select v-model="methodChoice" :disabled="disabled || busy">
        <option value="">请选择</option>
        <option v-for="item in (plan.method_options ?? [])" :key="item.method" :value="item.method">{{ item.name }}</option>
      </select>
    </label>
    <p v-if="!session.confirmed && plan.method_question" class="muted">{{ plan.method_question }}</p>
    <p v-if="plan.excluded.length">排除：{{ plan.excluded.map(item => item.name).join('、') }}</p>
    <p v-if="plan.excluded_methods.length">排除方法：{{ plan.excluded_methods.map(item => item.toUpperCase()).join('、') }}</p>
    <details v-if="plan.quotes.length">
      <summary>查看原目标和补充说明</summary>
      <ol><li v-for="(quote, index) in plan.quotes" :key="index">{{ quote }}</li></ol>
    </details>
    <p v-if="plan.preferences.length">偏好：{{ plan.preferences.join('；') }}</p>
    <p>完成依据：{{ plan.evidence }}</p>
    <p v-if="!session.confirmed && plan.verification_gap">{{ plan.verification_gap }}</p>
    <ul v-if="plan.blockers.length"><li v-for="gap in plan.blockers" :key="gap">{{ gap }}</li></ul>
    <p v-if="session.confirmed">目标版本 {{ session.confirmed.version }} · 可以暂停，之后从进度继续。</p>
    <p v-if="partial && !session.confirmed">此方法暂无匹配练习和独立验证。你可以只安排匹配阅读，也可以补充修改目标。</p>
    <button v-if="!session.confirmed && (!optionalReading || !plan.verification_gap)"
      :disabled="disabled || busy || !canConfirm" @click="confirm()">
      {{ partial ? '确认只安排阅读' : '确认目标并查看路线' }}
    </button>
    <button v-if="!session.confirmed && optionalReading"
      :disabled="disabled || busy || !canConfirm" @click="confirm(true)">只安排 Floyd 阅读</button>
    <p v-if="session.pending || busy" role="status">正在核对目标或读取路线…</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <button v-if="session.confirmed && error" :disabled="busy" @click="readRoute">重试读取路线</button>
    <div v-if="route" aria-label="按已确认目标安排">
      <h4>学习路线</h4>
      <ul v-if="route.gaps.length"><li v-for="gap in route.gaps" :key="gap">{{ gap }}</li></ul>
      <p v-if="!route.next_step && !route.gaps.length">此目标没有待推进的小节。</p>
      <p v-if="route.next_step">下一步：{{ route.next_step.title }}。{{ route.next_step.reason }}。</p>
      <button v-if="route.next_step" :disabled="disabled || busy" @click="emit('start', route.next_step)">
        {{ route.next_step.run_id ? '继续本次任务' : '开始路线下一步' }}
      </button>
      <details v-if="route.steps.length">
        <summary>查看路线步骤（{{ route.steps.length }}）</summary>
        <ol><li v-for="step in route.steps" :key="step.section_uid">{{ step.title }} · {{ states[step.state] }} · {{ step.reason }}</li></ol>
      </details>
    </div>
  </section>
</template>

<style scoped>
.goal-confirmation { display: grid; gap: .65rem; padding: 1rem; border: 1px solid var(--color-border, #414558); border-radius: 12px; }
h3, h4, p, ul, ol { margin: 0; }
ul, ol { padding-inline-start: 1.4rem; }
button { justify-self: start; }
summary { cursor: pointer; }
.action-options { display: grid; gap: .5rem; }
.action-option { display: flex; align-items: flex-start; gap: .6rem; padding: .7rem .8rem; border: 1px solid var(--color-border, #414558); border-radius: 10px; cursor: pointer; }
.action-option.checked { border-color: var(--color-primary, #ec4899); }
.action-option input { margin-top: .2rem; flex: none; }
.action-option span { display: grid; gap: .15rem; }
.action-option strong { font-size: .9rem; }
.action-option em { margin-inline-start: .4rem; font-style: normal; font-size: .72rem; color: var(--color-primary, #ec4899); }
.action-option small { color: var(--text-tertiary, #9ca3af); line-height: 1.5; }
</style>
