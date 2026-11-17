import { computed, onScopeDispose, ref, watch, type Ref } from 'vue'
import {
  goalRequestId, learningRunsApi, type GoalResolution, type GoalScope, type GoalSession,
  type GoalUnderstanding, type TargetResolution,
} from '@/api/learningRuns'
import { useAuthStore } from '@/stores/auth'
import { accountStorageKey } from '@/utils/accountSession'

const DEFAULT_GOAL = '独立完成二叉树的中序遍历'

/** 先理解自由目标，再解析通用知识点/旧专题目录；Agent 不可用时逐级降级。 */
export function useLearningGoal(goal: Ref<string>, courseId: Ref<number | null>, error: Ref<string>) {
  const auth = useAuthStore()
  const understanding = ref<GoalUnderstanding | null>(null)
  const goalSession = ref<GoalSession | null>(null)
  const clarificationAnswer = ref('')
  const resolution = ref<GoalResolution | null>(null)
  const targetResolution = ref<TargetResolution | null>(null)
  const selectedScope = ref('')
  const selectedTargetUid = ref('')
  const selectedSectionUid = ref('')
  const resolving = ref(false)
  const confirmedScope = ref(false)
  const targetConfirmed = ref(false)
  const selectedTopic = computed(() => resolution.value?.choices.find(c => c.scope === selectedScope.value))
  const selectedTarget = computed(() => targetResolution.value?.candidates.find(c => c.node_uid === selectedTargetUid.value))
  const sectionOptions = computed(() =>
    targetResolution.value?.status === 'needs_clarification' ? targetResolution.value.section_options : []
  )
  /** 动作/方法需要确认时，后端仍给出唯一审核候选；不能把候选藏掉，否则页面只剩空下拉框。 */
  function candidateTargets(target: TargetResolution | null) {
    if (!target) return []
    if (target.status === 'resolved') return target.candidates
    if (target.status === 'needs_clarification'
        && target.reasons.some(reason => reason === 'action_required' || reason === 'method_required')) {
      return target.candidates
    }
    return []
  }
  const targetCandidates = computed(() => candidateTargets(targetResolution.value))
  const goalScope = computed<GoalScope | null>(() =>
    understanding.value?.scope ?? goalSession.value?.scope ?? null
  )
  let epoch = 0
  let goalWriteLocked = false
  let initialRequest: { key: string | null; text: string; id: string } | null = null
  let clarificationRequest: { sessionId: string; turn: number | undefined; text: string; id: string } | null = null

  function pendingGoalKey() { return accountStorageKey(`goal-start-pending:${courseId.value ?? ''}`) }
  function savedInitial(key: string | null) {
    try {
      const item = key ? JSON.parse(sessionStorage.getItem(key) ?? 'null') : null
      return typeof item?.id === 'string' && typeof item?.text === 'string' ? item as { id: string; text: string } : null
    } catch { return null }
  }
  function clearInitial(key: string | null) {
    initialRequest = null
    try { if (key) sessionStorage.removeItem(key) } catch { /* 存储不可用时仍可重试。 */ }
  }
  function canRetryUnknown(failure: unknown) {
    const status = (failure as { response?: { status?: number } })?.response?.status
    return !status || status >= 500
  }
  onScopeDispose(() => { epoch += 1 })
  /** 提交后清空输入框，但不触发“重新编辑目标”的会话重置。 */
  function clearGoalInput() {
    if (!goal.value) return
    goalWriteLocked = true
    goal.value = ''
  }
  /** 点“修改目标”时回填原话，同样不重置当前会话。 */
  function restoreGoalInput(text: string) {
    if (!text || goal.value === text) return
    goalWriteLocked = true
    goal.value = text
  }
  watch([goal, courseId, () => auth.token], () => {
    if (goalWriteLocked) { goalWriteLocked = false; return }
    initialRequest = null
    clarificationRequest = null
    epoch += 1
    understanding.value = null
    goalSession.value = null
    clarificationAnswer.value = ''
    resolution.value = null
    targetResolution.value = null
    selectedScope.value = ''
    selectedTargetUid.value = ''
    selectedSectionUid.value = ''
    confirmedScope.value = false
    targetConfirmed.value = false
    resolving.value = false
  }, { flush: 'sync' })
  watch(selectedScope, () => { confirmedScope.value = false }, { flush: 'sync' })
  watch(selectedTargetUid, () => { targetConfirmed.value = false }, { flush: 'sync' })
  watch(selectedSectionUid, () => { targetConfirmed.value = false }, { flush: 'sync' })

  function sessionUnderstanding(session: GoalSession): GoalUnderstanding {
    return {
      request_id: session.audit.request_id,
      status: session.status === 'failed' ? 'reject' : session.status,
      object: session.object,
      action: session.action,
      constraints: session.constraints,
      uncovered: session.uncovered,
      question: session.question,
      scope: session.scope ?? null,
      audit: session.audit,
    }
  }

  function rememberSession(session: GoalSession) {
    try {
      const key = accountStorageKey(`goal-session:${courseId.value ?? ''}`)
      if (!key) return
      sessionStorage.setItem(key, JSON.stringify({
        id: session.id, goal: session.original_goal, course_id: courseId.value,
      }))
    } catch { /* 刷新恢复是增强能力，存储不可用不阻断目标理解。 */ }
  }

  async function applyUnderstanding(understood: GoalUnderstanding | null, started: number) {
    understanding.value = understood
    if (understood?.status === 'reject') {
      resolution.value = null
      targetResolution.value = null
      selectedScope.value = ''
      selectedTargetUid.value = ''
      return
    }

    // 章节/整门课目标由页面加载路线，不再落到单个知识点；范围不支持时也不猜测。
    const scope = understood?.scope ?? null
    const routeScope = !!scope && (
      scope.kind === 'chapter' || scope.kind === 'chapters'
      || scope.kind === 'sections' || scope.kind === 'course'
      || scope.status === 'unsupported'
    )
    if (understood?.status === 'intent' && routeScope) {
      resolution.value = null
      targetResolution.value = null
      selectedScope.value = ''
      selectedTargetUid.value = ''
      selectedSectionUid.value = ''
      confirmedScope.value = false
      targetConfirmed.value = false
      return
    }

    // 通用目标解析：已确认对象/动作/限制后落到稳定 UID、小节和能力。
    let target: TargetResolution | null = null
    if (!understood || understood.status === 'intent') {
      try {
        target = await learningRunsApi.resolveTarget({
          course_id: courseId.value!,
          goal: goal.value.trim(),
          object: understood?.object ?? '',
          action: understood?.action ?? '',
          constraints: understood?.constraints.map(item => item.text) ?? [],
        })
      } catch {
        target = null
      }
    }
    if (started !== epoch) return
    targetResolution.value = target

    const query = understood?.status === 'intent'
      ? `${understood.object} ${understood.action}`.trim()
      : goal.value.trim()
    const result = await learningRunsApi.resolve(query, courseId.value!)
    if (started !== epoch) return
    resolution.value = result
    // action_required/method_required 也只差一次确认，仍自动选中候选，由页面要求勾选确认。
    const resolvedTarget = candidateTargets(target)[0]
    if (resolvedTarget) {
      selectedTargetUid.value = resolvedTarget.node_uid
      selectedScope.value = ''
    } else {
      selectedTargetUid.value = ''
      const autoSelect = !understood || understood.status === 'intent'
      selectedScope.value = autoSelect && result.status === 'resolved' ? result.choices[0]?.scope ?? '' : ''
    }
  }

  async function resolve() {
    if (!courseId.value || !goal.value.trim() || resolving.value) return
    const started = ++epoch
    resolving.value = true
    error.value = ''
    selectedSectionUid.value = ''
    try {
      let understood: GoalUnderstanding | null = null
      try {
        understood = await learningRunsApi.understand(goal.value.trim(), courseId.value)
      } catch {
        // 理解服务暂不可用时保留限定目录匹配，不让页面整体失败。
        understood = null
      }
      if (started !== epoch) return
      await applyUnderstanding(understood, started)
    } catch (failure: any) {
      if (started === epoch) error.value = typeof failure.response?.data?.detail === 'string' ? failure.response.data.detail : '目标范围读取失败，请重试。'
    } finally { if (started === epoch) resolving.value = false }
  }

  /** 请求结果未知时沿用原标识；服务端已受理的请求不会重复计额。 */
  async function startSession() {
    if (!courseId.value || !goal.value.trim() || resolving.value) return
    const started = ++epoch
    resolving.value = true
    error.value = ''
    selectedSectionUid.value = ''
    const key = pendingGoalKey()
    const text = goal.value.trim()
    const remembered = initialRequest?.key === key ? initialRequest : savedInitial(key)
    const requestId = remembered?.text === text ? remembered.id : goalRequestId()
    initialRequest = { key, text, id: requestId }
    try { if (key) sessionStorage.setItem(key, JSON.stringify({ text, id: requestId })) } catch { /* 保留内存重试。 */ }
    try {
      const session = await learningRunsApi.startGoalSession({ course_id: courseId.value, goal: text, request_id: requestId })
      if (started !== epoch) return
      clearInitial(key)
      goalSession.value = session
      rememberSession(session)
      if (session.status === 'failed') {
        error.value = '目标理解暂不可用，请重新开始。'
        return
      }
      const understood = sessionUnderstanding(session)
      if (session.status === 'clarify' || session.plan) {
        understanding.value = understood
        resolution.value = null
        targetResolution.value = null
        return
      }
      await applyUnderstanding(understood, started)
    } catch (failure: any) {
      if (started === epoch) {
        if (!canRetryUnknown(failure)) clearInitial(key)
        error.value = !canRetryUnknown(failure) && typeof failure.response?.data?.detail === 'string'
          ? failure.response.data.detail
          : '暂未收到目标理解结果。再次点击将读取或重试同一次提交。'
      }
    } finally {
      if (started === epoch) {
        resolving.value = false
        if (!error.value) clearGoalInput()
      }
    }
  }

  /** 回答当前澄清问题；只有变为 intent 时才进入目标解析。 */
  async function clarify() {
    const session = goalSession.value
    const message = clarificationAnswer.value.trim()
    if (!session || !message || resolving.value || session.pending) return
    const started = ++epoch
    resolving.value = true
    error.value = ''
    try {
      const previous = clarificationRequest
      const requestId = previous?.sessionId === session.id && previous.turn === session.current_turn && previous.text === message
        ? previous.id : goalRequestId()
      clarificationRequest = { sessionId: session.id, turn: session.current_turn, text: message, id: requestId }
      let updated: GoalSession
      try {
        updated = await learningRunsApi.messageGoalSession(session.id, { message, request_id: requestId })
      } catch (failure: any) {
        if (started === epoch) {
          if (!canRetryUnknown(failure)) clarificationRequest = null
          error.value = !canRetryUnknown(failure) && typeof failure.response?.data?.detail === 'string'
            ? failure.response.data.detail
            : '暂未收到补充说明的结果。重试将沿用同一次提交。'
        }
        return
      }
      if (started !== epoch) return
      clarificationRequest = null
      goalSession.value = updated
      rememberSession(updated)
      clarificationAnswer.value = ''
      if (updated.status === 'failed') {
        error.value = '目标理解暂不可用，请重新开始。'
        return
      }
      const understood = sessionUnderstanding(updated)
      if (updated.status === 'clarify' || updated.plan) {
        understanding.value = understood
        resolution.value = null
        targetResolution.value = null
        return
      }
      await applyUnderstanding(understood, started)
    } catch (failure: any) {
      if (started === epoch) {
        error.value = typeof failure.response?.data?.detail === 'string'
          ? failure.response.data.detail
          : '补充说明失败，请重试。'
      }
    } finally { if (started === epoch) resolving.value = false }
  }

  /** 刷新后按本人/课程恢复最近一次目标会话；不改写用户已输入的其他目标。 */
  async function restoreSession(knownId?: string) {
    if (!courseId.value || resolving.value) return
    const pending = savedInitial(pendingGoalKey())
    if (!knownId && pending && !goal.value.trim() && !goalSession.value) {
      restoreGoalInput(pending.text)
      error.value = '上次目标提交的结果尚未确认，再次点击会沿用同一次提交。'
      return
    }
    let saved: { id?: string; goal?: string } | null = null
    if (knownId) saved = { id: knownId }
    else try {
      const key = accountStorageKey(`goal-session:${courseId.value}`)
      if (!key) return
      // 旧版可能用账号 ID 或当前令牌作为键，读取后统一写回账号分区。
      const studentId = key.slice(key.lastIndexOf(':') + 1)
      const raw = sessionStorage.getItem(key)
        ?? sessionStorage.getItem(`goal-session:${studentId}:${courseId.value}`)
        ?? (auth.token ? sessionStorage.getItem(`goal-session:${auth.token}:${courseId.value}`) : null)
      saved = raw ? JSON.parse(raw) : null
    } catch { saved = null }
    if (!saved?.id) return
    const currentGoal = goal.value.trim()
    if (currentGoal && currentGoal !== DEFAULT_GOAL && saved.goal && currentGoal !== saved.goal) return
    const restoreEpoch = epoch
    resolving.value = true
    try {
      const session = await learningRunsApi.readGoalSession(saved.id)
      if (restoreEpoch !== epoch) return
      if (session.status === 'failed') {
        if (goalSession.value?.pending) {
          goalSession.value = null
          restoreGoalInput(session.original_goal)
          error.value = '上次目标理解未完成，可重新提交。'
        }
        return
      }
      if (saved.goal) restoreGoalInput(saved.goal)
      const started = epoch
      goalSession.value = session
      rememberSession(session)
      const understood = sessionUnderstanding(session)
      if (session.status === 'clarify' || session.plan) {
        understanding.value = understood
        clearGoalInput()
        return
      }
      await applyUnderstanding(understood, started)
      if (!error.value) clearGoalInput()
    } catch {
      if (restoreEpoch === epoch && goalSession.value?.pending) error.value = '暂时无法读取目标结果，请稍后重试。'
    } finally {
      if (restoreEpoch === epoch) resolving.value = false
    }
  }

  /** 点“开始新目标”时彻底清掉旧会话，避免旧目标卡在发现页重新出现。 */
  function resetGoal() {
    epoch += 1
    clearInitial(pendingGoalKey())
    clarificationRequest = null
    clearGoalInput()
    goalSession.value = null
    understanding.value = null
    resolution.value = null
    targetResolution.value = null
    selectedScope.value = ''
    selectedTargetUid.value = ''
    selectedSectionUid.value = ''
    confirmedScope.value = false
    targetConfirmed.value = false
    clarificationAnswer.value = ''
    error.value = ''
    try {
      const key = accountStorageKey(`goal-session:${courseId.value ?? ''}`)
      if (key) sessionStorage.removeItem(key)
    } catch { /* 存储不可用时不阻断新目标。 */ }
  }

  /** 点“修改目标”：清掉当前草案并把原话放回输入框，允许重新理解。 */
  function editGoal(text: string) {
    resetGoal()
    if (text) goal.value = text
  }

  function acceptConfirmedSession(session: GoalSession) {
    if (goalSession.value?.id === session.id && goalSession.value.current_turn === session.current_turn) {
      goalSession.value = session
    }
  }

  /** 从课程学情/学习路线进入指定小节：只解析目标身份，不自动建任务。 */
  async function resolveSectionTarget(sectionUid: string, text: string) {
    if (!courseId.value || !sectionUid) return
    const started = ++epoch
    resolving.value = true
    error.value = ''
    targetResolution.value = null
    selectedSectionUid.value = sectionUid
    try {
      const target = await learningRunsApi.resolveTarget({
        course_id: courseId.value, goal: text.trim(), node_uid: sectionUid,
      })
      if (started !== epoch) return
      targetResolution.value = target
      const resolved = candidateTargets(target)[0]
      if (resolved) {
        selectedTargetUid.value = resolved.node_uid
        selectedScope.value = ''
        selectedSectionUid.value = resolved.section_uid || sectionUid
      } else {
        selectedTargetUid.value = ''
        error.value = target.message || '该小节暂不能安排任务。'
      }
    } catch (failure: any) {
      if (started === epoch) {
        error.value = typeof failure.response?.data?.detail === 'string'
          ? failure.response.data.detail
          : '所选小节解析失败，请重试。'
      }
    } finally {
      if (started === epoch) resolving.value = false
    }
  }

  /** 学生在歧义列表里明确选择小节后，用该小节 UID 重新解析。 */
  async function selectSection(sectionUid: string) {
    if (!courseId.value || !sectionUid || resolving.value) return
    selectedSectionUid.value = sectionUid
    const started = ++epoch
    resolving.value = true
    error.value = ''
    try {
      const target = await learningRunsApi.resolveTarget({
        course_id: courseId.value,
        goal: goal.value.trim(),
        node_uid: sectionUid,
      })
      if (started !== epoch) return
      targetResolution.value = target
      const resolved = target.status === 'resolved' ? target.candidates[0] : undefined
      if (resolved) {
        selectedTargetUid.value = resolved.node_uid
        selectedScope.value = ''
      } else {
        selectedTargetUid.value = ''
        error.value = target.message || '该小节暂不能安排任务。'
      }
    } catch (failure: any) {
      if (started === epoch) {
        error.value = typeof failure.response?.data?.detail === 'string'
          ? failure.response.data.detail
          : '所选小节解析失败，请重试。'
      }
    } finally { if (started === epoch) resolving.value = false }
  }

  return {
    understanding, goalSession, clarificationAnswer, resolution, targetResolution, goalScope, acceptConfirmedSession,
    selectedScope, selectedTargetUid, selectedSectionUid,
    selectedTopic, selectedTarget, sectionOptions, targetCandidates,
    confirmedScope, targetConfirmed, resolving, resolve, startSession, clarify, restoreSession,
    selectSection, resolveSectionTarget,
    clearGoalInput, restoreGoalInput, resetGoal, editGoal,
  }
}
