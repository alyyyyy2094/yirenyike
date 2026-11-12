<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { learningRunsApi, type ConfirmedGoalRoute, type ConfirmedGoalStep, type GoalMethod, type GoalSession } from '@/api/learningRuns'
import { MAX_GOAL_SELECTIONS, allGoalOptionsSelected, selectAllGoalOptions, toggleGoalSelection } from './goalSelection'

const props = defineProps<{ session: GoalSession; disabled: boolean }>()
const emit = defineEmits<{
  confirmed: [session: GoalSession]
  start: [step: ConfirmedGoalStep]
}>()
const MAX_SELECTIONS = MAX_GOAL_SELECTIONS
const busy = ref(false)
const route = ref<ConfirmedGoalRoute | null>(null)
const error = ref('')
const option = ref('')
const methodChoice = ref<GoalMethod | ''>('')
const actionChoices = ref<string[]>([])
const methodNames: Record<string, string> = {
  bfs: 'BFS 手推', dfs: 'DFS', floyd: 'Floyd 距离矩阵', dijkstra: 'Dijkstra',
  floyd_each: 'Floyd 逐轮矩阵', preorder: '先序遍历', inorder: '中序遍历',
  postorder: '后序遍历', levelorder: '层次遍历',
  bracket_match: '括号匹配', binary_number: '二叉树编号与结点数',
  quick_partition: '快速排序划分', prim: 'Prim 最小生成树', shell_sort: '希尔排序',
  binary_insert: '折半插入排序', huffman_code: '哈夫曼编码',
  doubly_insert: '双链表插入指针', doubly_delete: '双链表删除指针', doubly_links: '双链表插入和删除指针',
}
const states = { done: '已完成', continue: '可继续', start: '可开始', later: '后续', blocked: '暂不可安排' }
const plan = computed(() => props.session.confirmed?.plan ?? props.session.plan)
const actionOptions = computed(() => plan.value?.action_options ?? [])
const selectedActions = computed(() => actionOptions.value.filter(item => actionChoices.value.includes(item.option_id)))
const selectedMethods = computed(() => selectedActions.value
  .map(item => item.method)
  .filter((value): value is GoalMethod => !!value))
const recommendedAction = computed(() => actionOptions.value.find(item => item.recommended) ?? actionOptions.value[0])
const methodOptions = computed(() => plan.value?.method_options ?? [])
const selectedOption = computed(() => methodOptions.value.find(item => item.method === methodChoice.value))
const selectedMethod = computed(() => {
  if (actionOptions.value.length) {
    return selectedActions.value.length === 1 ? selectedActions.value[0].method : ''
  }
  return plan.value?.method || methodChoice.value
})
const method = computed(() => selectedMethod.value
  ? (methodNames[selectedMethod.value] ?? selectedMethod.value)
  : '')
const partial = computed(() => selectedActions.value.length <= 1
  && (selectedMethod.value === 'dfs' || selectedMethod.value === 'dijkstra'))
const optionalReading = computed(() => selectedActions.value.length <= 1 && selectedMethod.value === 'floyd')
const allSelected = computed(() => allGoalOptionsSelected(
  actionOptions.value.map(item => item.option_id), actionChoices.value,
))
const overlapHint = computed(() => {
  const bySection = new Map<string, { base: boolean; method: boolean }>()
  for (const item of selectedActions.value) {
    const key = item.section_uid || item.section_name || item.option_id
    const entry = bySection.get(key) ?? { base: false, method: false }
    if (item.method) entry.method = true
    else entry.base = true
    bySection.set(key, entry)
  }
  return [...bySection.values()].some(item => item.base && item.method)
})
const selectionSummary = computed(() => selectedActions.value.map(item => item.name).join('、'))
const scopeText = computed(() => {
  if (selectedActions.value.length > 1) {
    const sections = [...new Set(selectedActions.value
      .map(item => item.section_name)
      .filter((value): value is string => !!value))]
    return sections.length === 1 ? sections[0] : `${sections.length} 个小节`
  }
  const single = selectedActions.value[0]
  if (single?.section_name) return single.section_name
  if (selectedOption.value?.section_name) return selectedOption.value.section_name
  const scope = plan.value?.scope
  if (!scope) return ''
  if (scope.kind === 'course') return '整门数据结构课程'
  return scope.section_name ?? scope.chapter_name
    ?? (scope.status === 'resolved' ? scope.options.map(item => item.name).join(plan.value?.ordered ? ' → ' : '、') : '')
})
const canConfirm = computed(() => {
  if (!plan.value || plan.value.blockers.length || props.session.pending) return false
  if (actionOptions.value.length) {
    return actionChoices.value.length > 0 && actionChoices.value.length <= MAX_SELECTIONS
  }
  return (plan.value.scope.status === 'resolved' || !!option.value || !!methodChoice.value)
    && (!methodOptions.value.length || !!methodChoice.value)
})
let epoch = 0
let autoStartAfterConfirm = false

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
    if (started === epoch) {
      route.value = result
      if (autoStartAfterConfirm) {
        autoStartAfterConfirm = false
        if (result.next_step) emit('start', result.next_step)
      }
    }
  } catch (failure) {
    if (started === epoch) error.value = message(failure, '读取确认路线失败，请重试。')
  } finally {
    if (started === epoch) busy.value = false
  }
}

function toggleAction(optionId: string) {
  error.value = ''
  const next = toggleGoalSelection(actionChoices.value, optionId)
  if (next.length === actionChoices.value.length && !next.includes(optionId)) {
    error.value = `最多同时选择 ${MAX_SELECTIONS} 项安排`
    return
  }
  actionChoices.value = next
}

function toggleAll() {
  error.value = ''
  actionChoices.value = allSelected.value
    ? []
    : selectAllGoalOptions(actionOptions.value.map(item => item.option_id))
}

async function confirm(readingOnly = partial.value) {
  const { id, current_turn } = props.session
  if (!current_turn || !canConfirm.value || busy.value || props.disabled) return
  const started = ++epoch
  busy.value = true
  error.value = ''
  const ids = actionChoices.value
  try {
    const result = await learningRunsApi.confirmGoalSession(id, {
      expected_turn: current_turn,
      ...(option.value ? { option_uid: option.value } : {}),
      ...(ids.length === 1 ? { action_option_id: ids[0] } : {}),
      ...(ids.length > 1 ? { action_option_ids: ids } : {}),
      ...(methodChoice.value ? { method: methodChoice.value } : {}),
      accept_reading_only: readingOnly,
    })
    if (started === epoch) {
      autoStartAfterConfirm = true
      emit('confirmed', result)
    }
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
  actionChoices.value = []
  route.value = null
  busy.value = false
  error.value = ''
  if (props.session.confirmed) void readRoute()
  else {
    autoStartAfterConfirm = false
    if (recommendedAction.value) actionChoices.value = [recommendedAction.value.option_id]
  }
}, { immediate: true })
</script>

<template>
  <section v-if="plan" class="goal-confirmation" aria-label="确认学习目标">
    <h3>{{ session.confirmed ? '已确认' : '确认目标' }}</h3>
    <p v-if="selectedActions.length > 1">{{ selectedActions.length }} 项：{{ selectionSummary }}</p>
    <p v-else-if="scopeText">{{ scopeText }}<template v-if="method"> · {{ method }}</template><template v-else-if="plan.action"> · {{ plan.action }}</template></p>
    <p v-else>{{ plan.scope.message }}</p>
    <ul v-if="session.confirmed?.selections?.length" class="confirmed-selections">
      <li v-for="selection in session.confirmed.selections" :key="selection.action_option_id">
        {{ selection.section_name }} · {{ methodNames[selection.method] ?? selection.name }}
      </li>
    </ul>
    <div v-if="!session.confirmed && actionOptions.length" class="action-options" aria-label="可审核安排">
      <div class="action-options-head">
        <p v-if="actionOptions.length > 1">选择本次安排</p>
        <button v-if="actionOptions.length > 1" type="button" class="ws-btn small" :disabled="disabled || busy" @click="toggleAll">
          {{ allSelected ? '取消全选' : actionOptions.length > MAX_SELECTIONS ? `选择前 ${MAX_SELECTIONS} 项` : '全选本节' }}
        </button>
      </div>
      <label v-for="item in actionOptions" :key="item.option_id" class="action-option" :class="{ checked: actionChoices.includes(item.option_id) }">
        <input type="checkbox" :checked="actionChoices.includes(item.option_id)" :disabled="disabled || busy" @change="toggleAction(item.option_id)" />
        <span>
          <strong>{{ item.name }}</strong><em v-if="item.recommended">推荐</em>
          <small v-if="item.method && methodNames[item.method] !== item.name">方法：{{ methodNames[item.method] ?? item.method }}</small>
          <small>独立验证 {{ item.can_verify ? '可用' : '暂未开放' }}</small>
        </span>
      </label>
      <p v-if="overlapHint" class="muted">同一小节同时选整节和方法时会分别记录。</p>
    </div>
    <label v-if="!session.confirmed && !actionOptions.length && plan.scope.status === 'needs_clarification' && plan.scope.options.length">
      选择范围
      <select v-model="option" :disabled="disabled || busy">
        <option value="">请选择</option>
        <option v-for="item in plan.scope.options" :key="item.uid" :value="item.uid">{{ item.name }}</option>
      </select>
    </label>
    <label v-if="!session.confirmed && plan.method_options?.length">
      选择算法
      <select v-model="methodChoice" :disabled="disabled || busy">
        <option value="">请选择</option>
        <option v-for="item in (plan.method_options ?? [])" :key="item.method" :value="item.method">{{ item.name }}</option>
      </select>
    </label>
    <p v-if="!session.confirmed && plan.method_question" class="muted">{{ plan.method_question }}</p>
    <p v-if="plan.excluded.length">排除：{{ plan.excluded.map(item => item.name).join('、') }}</p>
    <p v-if="plan.excluded_methods.length">排除方法：{{ plan.excluded_methods.map(item => item.toUpperCase()).join('、') }}</p>
    <details v-if="plan.quotes.length">
      <summary>原目标</summary>
      <ol><li v-for="(quote, index) in plan.quotes" :key="index">{{ quote }}</li></ol>
    </details>
    <p v-if="plan.preferences.length">偏好：{{ plan.preferences.join('；') }}</p>
    <p>{{ selectedActions.length > 1 ? '完成依据：每个安排分别完成阅读和独立验证。' : `完成依据：${plan.evidence}` }}</p>
    <p v-if="!session.confirmed && plan.verification_gap" class="muted">{{ plan.verification_gap }}</p>
    <ul v-if="plan.blockers.length"><li v-for="gap in plan.blockers" :key="gap">{{ gap }}</li></ul>
    <p v-if="partial && !session.confirmed" class="muted">此方法暂无练习和独立验证，可只安排阅读。</p>
    <button v-if="!session.confirmed && (!optionalReading || !plan.verification_gap)"
      class="ws-btn primary"
      :disabled="disabled || busy || !canConfirm" @click="confirm()">
      {{ partial ? '只安排阅读' : '确认并开始' }}
    </button>
    <button v-if="!session.confirmed && optionalReading"
      :disabled="disabled || busy || !canConfirm" @click="confirm(true)">只安排 Floyd 阅读</button>
    <p v-if="session.pending || busy" role="status">正在读取路线…</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <button v-if="session.confirmed && error" :disabled="busy" @click="readRoute">重试</button>
    <div v-if="route" aria-label="按已确认目标安排">
      <ul v-if="route.gaps.length"><li v-for="gap in route.gaps" :key="gap">{{ gap }}</li></ul>
      <p v-if="!route.next_step && !route.gaps.length" class="muted">暂无可安排的下一步。</p>
      <template v-if="route.next_step">
        <p><strong>{{ route.next_step.title }}</strong><span class="muted"> · {{ route.next_step.reason }}</span></p>
        <button class="ws-btn primary" :disabled="disabled || busy" @click="emit('start', route.next_step)">
          {{ route.next_step.run_id ? '继续学习' : '开始学习' }}
        </button>
      </template>
      <details v-if="route.steps.length">
        <summary>查看路线（{{ route.steps.length }} 步）</summary>
        <ol>
          <li v-for="step in route.steps" :key="`${step.section_uid}:${step.action_option_id ?? ''}:${step.method}`">
            {{ step.title }} · {{ states[step.state] }}
          </li>
        </ol>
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
.action-options-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 10px; }
.action-options-head p { margin: 0; }
.action-option { display: flex; align-items: flex-start; gap: .6rem; padding: .7rem .8rem; border: 1px solid var(--color-border, #414558); border-radius: 10px; cursor: pointer; }
.action-option.checked { border-color: var(--color-primary, #ec4899); }
.action-option input { margin-top: .2rem; flex: none; }
.action-option span { display: grid; gap: .15rem; }
.action-option strong { font-size: .9rem; }
.action-option em { margin-inline-start: .4rem; font-style: normal; font-size: .72rem; color: var(--color-primary, #ec4899); }
.action-option small { color: var(--text-tertiary, #9ca3af); line-height: 1.5; }
.confirmed-selections { padding-inline-start: 1.1rem; }
</style>
