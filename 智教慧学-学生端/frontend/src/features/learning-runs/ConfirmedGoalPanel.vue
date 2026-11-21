<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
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
  binary_insert: '折半插入排序', heap_sort: '堆排序', huffman_code: '哈夫曼编码',
  expression_eval: '表达式求值', number_base_out: '十进制转其他进制', number_base_in: '其他进制转十进制',
  hash_chain: '链地址法散列', hash_quadratic: '二次探测散列', hash_double: '双重散列',
  hash_rehash: '再散列', inorder_iterative: '非递归中序遍历', preorder_iterative: '非递归先序遍历',
  huffman_decode: '哈夫曼解码', merge_sort_full: '完整二路归并排序', radix_sort_full: '基数排序多趟',
  traversal_space: '遍历算法空间复杂度', sparse_triple: '稀疏矩阵三元组', sparse_cross: '稀疏矩阵十字链表',
  threaded_inorder: '中序线索化', postorder_iterative: '非递归后序遍历', huffman_optimality: '哈夫曼最优性',
  critical_path: '关键路径', avl_rotate: 'AVL 旋转', btree_order: 'B 树阶与关键字',
  bplus_order: 'B+ 树阶与关键字', multiway_merge: '多路归并',
  replacement_selection: '置换—选择', loser_tree: '败者树',
  doubly_insert: '双链表插入指针', doubly_delete: '双链表删除指针', doubly_links: '双链表插入和删除指针',
}
const states = { done: '已完成', continue: '可继续', start: '可开始', later: '后续', blocked: '暂不可安排' }
const plan = computed(() => props.session.confirmed?.plan ?? props.session.plan)
const actionOptions = computed(() => plan.value?.action_options ?? [])
const selectedActions = computed(() => actionChoices.value.flatMap(id => actionOptions.value.filter(item => item.option_id === id)))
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
const partial = computed(() => !!plan.value?.reading_offer || (selectedActions.value.length <= 1
  && (selectedMethod.value === 'dfs' || selectedMethod.value === 'dijkstra')))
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
const selectionKey = computed(() => `learning-goal-selection:${props.session.id}:${props.session.current_turn}`)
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
  if (plan.value.scope.reason === 'focused_target' && plan.value.verification_gap && !plan.value.reading_offer) return false
  if (actionOptions.value.length) {
    return actionChoices.value.length > 0 && actionChoices.value.length <= MAX_SELECTIONS
  }
  return (plan.value.scope.status === 'resolved' || !!option.value || !!methodChoice.value)
    && (!methodOptions.value.length || !!methodChoice.value)
})
let epoch = 0
let autoStartAfterConfirm = false
onBeforeUnmount(() => { epoch++ })

function restoreChoices() {
  try {
    const raw = sessionStorage.getItem(selectionKey.value)
    if (raw !== null) {
      const saved = JSON.parse(raw)
      if (Array.isArray(saved)) {
        const allowed = new Set(actionOptions.value.map(item => item.option_id))
        return [...new Set(saved.filter((id): id is string => typeof id === 'string' && allowed.has(id)))].slice(0, MAX_SELECTIONS)
      }
    }
  } catch { /* 浏览器禁止存储时仍可使用本页选择。 */ }
  return recommendedAction.value ? [recommendedAction.value.option_id] : []
}

function saveChoices() {
  try { sessionStorage.setItem(selectionKey.value, JSON.stringify(actionChoices.value)) } catch { /* 不影响本页确认。 */ }
}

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
  saveChoices()
}

function toggleAll() {
  error.value = ''
  actionChoices.value = allSelected.value
    ? []
    : selectAllGoalOptions(actionOptions.value.map(item => item.option_id))
  saveChoices()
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
      try { sessionStorage.removeItem(selectionKey.value) } catch { /* 已确认范围以服务端为准。 */ }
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
    actionChoices.value = restoreChoices()
  }
}, { immediate: true })

defineExpose({ confirm: () => partial.value ? undefined : confirm(false), ready: computed(() => canConfirm.value && !partial.value) })
</script>

<template>
  <section v-if="plan" class="goal-confirmation" aria-label="确认学习目标">
    <p v-if="!session.confirmed && actionOptions.length">
      本次学 <strong>{{ selectedActions.length }}/{{ actionOptions.length }} 项</strong><template v-if="selectionSummary">：{{ selectionSummary }}</template>
    </p>
    <p v-else-if="scopeText">{{ scopeText }}<template v-if="method"> · {{ method }}</template><template v-else-if="plan.action"> · {{ plan.action }}</template></p>
    <p v-else>{{ plan.scope.message }}</p>
    <ol v-if="plan.clauses?.length" aria-label="按原顺序识别的步骤">
      <li v-for="(step, index) in plan.clauses" :key="index">
        <strong>{{ step.quote }}</strong>
        <span class="muted"> · {{ step.scope.section_name || step.scope.chapter_name || step.scope.message }}</span>
        <span v-if="step.method"> · {{ methodNames[step.method] }}</span>
        <p v-if="step.scope.options.length && step.scope.status === 'needs_clarification'" class="muted">
          可能是：{{ step.scope.options.map(item => item.name).join('、') }}
        </p>
        <p v-for="blocker in step.blockers" :key="blocker" class="muted">{{ blocker }}</p>
        <p v-if="step.verification_gap && step.verification_gap !== plan.verification_gap" class="muted">{{ step.verification_gap }}</p>
      </li>
    </ol>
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
          <small v-if="!item.can_verify" class="unavailable">独立验证暂未开放</small>
        </span>
      </label>
      <p v-if="selectedActions.length > 1" class="muted">优先安排：{{ selectedActions[0].name }}；已完成或受阻项以路线为准。</p>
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
    <details v-if="!session.confirmed && selectedActions.length > 1">
      <summary>查看各项完成依据</summary>
      <ul><li v-for="item in selectedActions" :key="item.option_id">{{ item.name }}：{{ item.evidence }}</li></ul>
    </details>
    <p v-else-if="session.confirmed || (canConfirm && !plan.verification_gap)">完成依据：{{ !session.confirmed && selectedActions[0]?.evidence || plan.evidence }}</p>
    <p v-if="!session.confirmed && plan.verification_gap" class="muted">{{ plan.verification_gap }}</p>
    <ul v-if="plan.blockers.length"><li v-for="gap in plan.blockers" :key="gap">{{ gap }}</li></ul>
    <p v-if="partial && !session.confirmed" class="muted">可以先读相关教材，本次不计独立通过。</p>
    <div v-if="!session.confirmed && (canConfirm || actionOptions.length || methodOptions.length || plan.scope.options.length
      || (plan.scope.status === 'resolved' && plan.scope.reason !== 'focused_target'))"
      class="goal-confirm-actions">
    <button v-if="!optionalReading || !plan.verification_gap"
      class="ws-btn primary"
      :disabled="disabled || busy || !canConfirm" @click="confirm()">
      {{ plan.reading_offer ? '先学习，暂不验证' : partial ? '只安排阅读' : actionOptions.length ? `开始学习这 ${selectedActions.length} 项` : '确认并开始' }}
    </button>
    <button v-if="optionalReading"
      :disabled="disabled || busy || !canConfirm" @click="confirm(true)">只安排 Floyd 阅读</button>
    </div>
    <p v-if="session.pending || busy" role="status">正在读取路线…</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <button v-if="session.confirmed && error" :disabled="busy" @click="readRoute">重试读取路线</button>
    <div v-if="route" aria-label="按已确认目标安排">
      <ul v-if="route.gaps.length"><li v-for="gap in route.gaps" :key="gap">{{ gap }}</li></ul>
      <p v-if="!route.next_step && !route.gaps.length" class="muted">暂无可安排的下一步。</p>
      <template v-if="route.next_step">
        <p><strong>{{ route.next_step.title }}</strong><span class="muted"> · {{ route.next_step.reason }}</span></p>
        <p v-if="route.next_step.capability?.materials.length && route.next_step.capability.materials.length > 1" class="muted">
          主教材：{{ route.next_step.capability.materials[0]?.section_name }}；
          相关小节：{{ route.next_step.capability.materials.slice(1).map(item => item.section_name).join('、') }}
        </p>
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
.goal-confirmation { display: grid; gap: .7rem; padding: 1rem; border: 1px solid var(--bg-divider); border-radius: 14px; }
h3, h4, p, ul, ol { margin: 0; }
ul, ol { padding-inline-start: 1.4rem; }
button { justify-self: start; }
summary { cursor: pointer; }
.action-options { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: .55rem; }
.action-options-head { grid-column: 1 / -1; display: flex; align-items: flex-start; justify-content: space-between; gap: 10px; }
.action-options-head p { margin: 0; }
.action-option { display: flex; align-items: flex-start; gap: .6rem; min-height: 64px; padding: .7rem .8rem; border: 1px solid var(--border-subtle, var(--bg-divider)); border-radius: 11px; background: var(--bg-primary); cursor: pointer; }
.action-option:first-of-type { grid-column: 1 / -1; }
.action-option.checked { border-color: var(--color-primary); background: var(--accent-soft); }
.action-option input { margin-top: .2rem; flex: none; accent-color: var(--color-primary); }
.action-option span { display: grid; gap: .15rem; min-width: 0; }
.action-option strong { font-size: .9rem; color: var(--text-primary); line-height: 1.45; }
.action-option em { margin-inline-start: .4rem; font-style: normal; font-size: 12px; font-weight: 600; color: var(--color-primary); }
.action-option small { color: var(--text-tertiary); font-size: 12px; line-height: 1.5; }
.action-option small.unavailable { color: var(--orange); }
.confirmed-selections { padding-inline-start: 1.1rem; }
.goal-confirm-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: .2rem;
  padding-top: 10px;
  border-top: 1px solid var(--bg-divider);
}
@media (max-width: 620px) {
  .action-options { grid-template-columns: minmax(0, 1fr); }
  .action-option:first-of-type { grid-column: auto; }
}
</style>
