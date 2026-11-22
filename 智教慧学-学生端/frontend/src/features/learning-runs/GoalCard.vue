<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { PencilLine } from 'lucide-vue-next'
import ConfirmedGoalPanel from './ConfirmedGoalPanel.vue'
import { useLearningWorkspaceContext } from './workspaceContext'

const props = defineProps<{ mode: 'confirm' | 'summary'; conversation?: boolean }>()
const confirmation = ref<InstanceType<typeof ConfirmedGoalPanel> | null>(null)
defineExpose({ confirm: () => confirmation.value?.confirm() })
const ws = useLearningWorkspaceContext()
const {
  goalSession, editGoal, disabled, resolving, acceptConfirmedSession, startConfirmedStep, restoreSession,
  clarificationAnswer, clarify,
  currentRun, statusLabel, checkCount, endConfirm, tasks, end, overview,
} = ws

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
const plan = computed(() => currentRun.value?.confirmed_goal?.plan ?? null)
const scopeText = computed(() => {
  const scope = plan.value?.scope
  if (!scope) return ''
  if (scope.kind === 'course') return '整门数据结构课程'
  if (scope.kind === 'chapter') return scope.chapter_name ?? '本章'
  if (scope.kind === 'chapters') return scope.status === 'resolved' ? scope.options.map(item => item.name).join('、') : '多个章节'
  if (scope.kind === 'sections') return scope.status === 'resolved' ? scope.options.map(item => item.name).join(' → ') : '多个小节'
  return scope.section_name ?? scope.chapter_name ?? (scope.status === 'resolved' ? scope.options.map(item => item.name).join('、') : '')
})
const methodText = computed(() => plan.value?.method ? (methodNames[plan.value.method] ?? plan.value.method) : '')
const stepToClarify = computed(() => {
  const draft = goalSession.value?.plan
  if (draft?.scope.reason !== 'sequence_ambiguous') return 0
  return (draft.clauses?.findIndex(step => step.scope.status !== 'resolved') ?? -1) + 1
})
const stepAnswer = computed({
  get: () => clarificationAnswer.value.replace(/^第\d+步补充/, ''),
  set: (value: string) => { clarificationAnswer.value = value.trim() ? `第${stepToClarify.value}步补充${value}` : '' },
})
const needsDetail = computed(() => goalSession.value?.plan?.scope.reason === 'section_unlocated')
const detailAnswer = computed({
  get: () => stepToClarify.value ? stepAnswer.value : clarificationAnswer.value,
  set: (value: string) => {
    if (stepToClarify.value) stepAnswer.value = value
    else clarificationAnswer.value = value
  },
})
async function modifyGoal() {
  editGoal(goalSession.value?.original_goal || currentRun.value?.goal || '')
  await nextTick()
  const input = document.getElementById('learning-goal')
  if (input instanceof HTMLElement) input.focus()
}
</script>

<template>
  <section v-if="props.mode === 'confirm' && goalSession?.plan" class="ws-card goal-confirm-card" aria-label="确认学习目标">
    <div class="ws-card-head">
      <div>
        <p class="ws-eyebrow">目标卡</p>
        <h2>{{ goalSession.confirmed ? '目标已确认' : '核对后开始学习' }}</h2>
      </div>
      <button class="ws-btn small" :disabled="disabled || resolving" @click="modifyGoal"><PencilLine :size="13" />修改目标</button>
    </div>
    <button v-if="!goalSession.confirmed && !goalSession.pending && confirmation?.ready" class="ws-btn primary small"
      :disabled="disabled || resolving" @click="confirmation?.confirm()">开始学习</button>
    <ConfirmedGoalPanel ref="confirmation" :session="goalSession" :disabled="disabled || resolving"
      @confirmed="acceptConfirmedSession" @start="startConfirmedStep" />
    <form v-if="!conversation && (stepToClarify || needsDetail) && !goalSession.confirmed && !goalSession.pending" class="ws-note" @submit.prevent="clarify">
      <label for="learning-goal-detail">{{ stepToClarify ? `补充第 ${stepToClarify} 步` : '补充学习范围' }}</label>
      <input id="learning-goal-detail" v-model="detailAnswer" maxlength="980"
        placeholder="填写知识点或小节编号" :disabled="disabled || resolving" />
      <button type="submit" class="ws-btn" :disabled="disabled || resolving || !detailAnswer.trim() || goalSession.remaining_turns === 0
        || (!!goalSession.daily_limit && !goalSession.remaining_daily)">{{ stepToClarify ? '保留其余步骤并更新' : '更新目标' }}</button>
    </form>
    <p v-if="conversation && (stepToClarify || needsDetail) && !goalSession.confirmed && !goalSession.pending" class="ws-muted">
      {{ stepToClarify ? '在下方补充第 ' + stepToClarify + ' 步的范围。' : '在下方补充知识点或小节编号。' }}
    </p>
    <button v-if="goalSession.pending" :disabled="resolving" @click="restoreSession()">读取最新目标</button>
  </section>

  <section v-else-if="props.mode === 'summary' && currentRun" class="ws-card goal-card" aria-label="当前学习目标">
    <div class="ws-card-head">
      <div>
        <p class="ws-eyebrow">当前目标</p>
        <h2>{{ currentRun.goal }}</h2>
      </div>
      <span class="ws-badge accent">{{ statusLabel(currentRun) }}</span>
    </div>
    <div class="goal-facts">
      <span v-if="scopeText">范围：{{ scopeText }}</span>
      <span v-if="methodText">方法：{{ methodText }}</span>
      <span v-if="plan?.evidence">完成依据：{{ plan.evidence }}</span>
      <span v-if="currentRun.confirmed_goal?.reading_only">本次只阅读，不计独立通过</span>
      <span v-else-if="checkCount(currentRun) > 0">独立验证 {{ currentRun.independent_passed }} / {{ checkCount(currentRun) }}</span>
    </div>
    <div class="ws-actions">
      <button v-if="currentRun.status === 'active'" :disabled="disabled" @click="tasks.control('pause')">暂停</button>
      <button v-if="currentRun.status === 'paused'" :disabled="disabled" @click="tasks.control('resume')">继续任务</button>
      <button v-if="!['completed', 'ended'].includes(currentRun.status)" :disabled="disabled" @click="endConfirm = true">结束本次任务</button>
      <button v-if="['completed', 'ended'].includes(currentRun.status)" @click="overview">开始新目标</button>
    </div>
    <div v-if="endConfirm" class="ws-note">
      <p>结束后保留已完成的学习与作答，未验证部分仍显示未完成。</p>
      <div class="ws-actions">
        <button class="ws-btn primary" :disabled="disabled" @click="end">确认结束</button>
        <button @click="endConfirm = false">继续学习</button>
      </div>
    </div>
  </section>
</template>
