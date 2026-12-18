import { describe, expect, it, vi } from 'vitest'
vi.mock('../RuntimeMarkdown.vue', async () => {
  const { defineComponent, h } = await import('vue')
  return {
    default: defineComponent({
      props: ['text'],
      setup(props) { return () => h('div', { class: 'runtime-markdown' }, props.text) },
    }),
  }
})
import { h } from 'vue'
import { renderToString } from 'vue/server-renderer'
import ExampleVisual from '@/features/learning-runs/ExampleVisual.vue'
import RuntimeTracePanel from '../RuntimeTracePanel.vue'
import { summarizeRuntimeTrace } from '../runtimeActivity'
import { runtimeHttpError, type RuntimeTurnSnapshot } from '@/api/teachingRuntime'
import {
  answerBasisLabel, capabilityLabel,
  extractRuntimeReply, formalCommandForAction, isEchoedAnswer, parseAnswerBasis,
  replySourceLabels, runtimeChatCommand, runtimeStatusLabel, runtimeSubmitAnswer, stripInternalLabels,
} from '../runtimeChat'
import RuntimeLiveReply from '../RuntimeLiveReply.vue'
import RuntimeMessageItem from '../RuntimeMessageItem.vue'
import { createLiveReply } from '../runtimeLive'

function snapshot(overrides: Partial<RuntimeTurnSnapshot> = {}): RuntimeTurnSnapshot {
  return {
    conversation_id: 'course:1:1',
    turn_id: 'turn-1',
    course_id: 1,
    status: 'finished',
    revision: 1,
    generation: 0,
    execution_id: 'exec-1',
    wait: null,
    artifacts: [],
    last_event_seq: 1,
    event_floor: 0,
    error: null,
    result: null,
    cancel_requested: false,
    created_at: null,
    updated_at: null,
    teaching_state_version: 0,
    strategy: null,
    hypotheses: [],
    budget: {},
    expert_calls: [],
    ...overrides,
  }
}

describe('runtime chat adapter', () => {
  it('preserves the server explanation for a conversation conflict', () => {
    const error = runtimeHttpError({
      isAxiosError: true,
      response: {
        status: 409,
        data: { detail: { code: 'CONFLICT_STALE_REVISION', message: '请先恢复已归档的对话' } },
      },
    })
    expect(error).toMatchObject({
      status: 409, code: 'CONFLICT_STALE_REVISION', message: '请先恢复已归档的对话',
    })
  })

  it('renders the weighted AOE graph and highlights a critical activity', async () => {
    const reply = extractRuntimeReply(snapshot({
      artifacts: [{
        artifact_id: 'critical-path-drawing', type: 'simulate_example', version: '1.0.0',
        status: 'validated', source_refs: [], dependency_refs: [],
        data: {
          algorithm: 'critical_path', description: '关键路径',
          graph: { nodes: ['A', 'B'], edges: [{ source: 'A', target: 'B', weight: 7 }], directed: true },
          critical_edges: [['A', 'B', 7]], steps: [{ active: 'A', text: 'A：ve=0，vl=0。' }],
        },
      }],
    }))
    expect(reply.tools[0]?.algorithm).toBe('critical_path')
    const html = await renderToString(h(ExampleVisual, {
      algorithm: 'critical_path', data: reply.tools[0]?.raw ?? {},
    }))
    expect(html).toContain('<svg')
    expect(html).toContain('class="arrow"')
    expect(html).toMatch(/<g class="selected"[^>]*><line/)
    expect(html).toMatch(/class="weight"[^>]*>7</)
  })

  it('highlights only the critical weight when two activities share endpoints', async () => {
    const html = await renderToString(h(ExampleVisual, {
      algorithm: 'critical_path',
      title: '关键路径',
      compact: true,
      data: {
        project: 8,
        graph: { nodes: ['A', 'B', 'C'], directed: true, edges: [
          { source: 'A', target: 'B', weight: 2 },
          { source: 'A', target: 'B', weight: 5 },
          { source: 'B', target: 'C', weight: 3 },
        ] },
        critical_edges: [['A', 'B', 5], ['B', 'C', 3]],
      },
    }))
    expect(html).toContain('graph-diagram layered')
    const selected = html.match(/<g class="selected"[^>]*>.*?<\/g>/gs) || []
    expect(selected.map(edge => edge.match(/class="weight"[^>]*>\s*(\d+)/)?.[1])).toEqual(['5', '3'])
    expect(html).toContain('工期 8')
    expect(html).not.toContain('critical_path')
  })

  it('shows one readable activity for a tool call and keeps the learner wait', () => {
    const entries = [
      ['理解', '已理解问题与学习目标', null],
      ['策略', '已选择教学策略', null],
      ['回答', '已整理回复', null],
      ['工具', '开始执行只读工具', 'find_reference'],
      ['工具', '只读工具完成', 'find_reference'],
      ['状态', '教学状态已更新', null],
      ['等待', '等待学生补充', null],
    ] as const
    const steps = summarizeRuntimeTrace(entries.map(([stage, label, tool]) => ({
      stage, label, tool, status: 'done', duration_ms: 500, summary: '内部值', source_count: 0,
    })))
    expect(steps.map(item => item.label)).toEqual(['理解问题', '查找公开资料', '等待你的回答'])
    expect(steps[2].state).toBe('waiting')
  })

  it('shows recorded token totals on the collapsed activity summary', async () => {
    const steps = [{ key: 'wait', label: '等待你的回答', state: 'waiting' as const }]
    const settled = await renderToString(h(RuntimeTracePanel, { steps, tokens: 1234 }))
    expect(settled).toMatch(/<summary\b[^>]*>.*1,234 Tokens.*<\/summary>/)
    expect(settled).not.toMatch(/<details\b[^>]*\sopen(?:[\s=>])/)
    const history = await renderToString(h(RuntimeTracePanel, { steps: [], tokens: 1234 }))
    expect(history).toContain('1,234 Tokens')
    expect(history).not.toContain('<details')
  })

  it('hides unrecorded counts and keeps live activity focused on progress', async () => {
    const steps = [{ key: 'route', label: '理解问题', state: 'running' as const }]
    const renders = await Promise.all([
      renderToString(h(RuntimeTracePanel, { steps })),
      renderToString(h(RuntimeTracePanel, { steps, tokens: 0 })),
      renderToString(h(RuntimeTracePanel, { steps, tokens: 1234, active: true })),
    ])
    for (const html of renders) expect(html).not.toContain('Tokens')
  })

  it('builds note and auto commands', () => {
    expect(runtimeChatCommand('note', 'hi')).toEqual({ kind: 'note', arguments: { text: 'hi' } })
    expect(runtimeChatCommand('auto', 'hi')).toEqual({ kind: 'auto', arguments: {} })
  })

  it('extracts capability, wait options and trace from the unified envelope', () => {
    const reply = extractRuntimeReply(snapshot({
      status: 'waiting',
      capability: 'practice',
      wait: {
        wait_id: 'w1', kind: 'clarification', status: 'open', prompt: '怎么带你练？',
        binding: {}, expires_at: null, consumed_by_turn: null,
        options: [
          { id: 'random_example', label: '随机示例（推荐）', description: '先给题', recommended: true },
          { id: 'demo', label: '先完整演示', description: '看步骤', recommended: false },
        ],
        allow_free_text: true, free_text_label: '以上都不合适，自己说',
      },
      result: {
        capability: 'practice',
        trace: [{ stage: '能力', label: '已选择教学能力', status: 'done', duration_ms: null,
          summary: 'practice', tool: null, source_count: 0 }],
        usage: { model_calls: 0, tool_calls: 1, expert_calls: 0, prompt_tokens: 0,
          completion_tokens: 0, tokens: 0, cost_usd: null, wall_ms: 12 },
      },
    }))
    expect(reply.waiting).toBe(true)
    expect(reply.capability).toBe('practice')
    expect(reply.waitOptions.map(item => item.id)).toEqual(['random_example', 'demo'])
    expect(reply.freeTextLabel).toBe('以上都不合适，自己说')
    expect(reply.trace[0].stage).toBe('能力')
    expect(reply.usage?.tool_calls).toBe(1)
    expect(capabilityLabel('practice')).toBe('出题带练')
  })

  it('prefers response_text from the envelope and ignores expected answers', () => {
    const reply = extractRuntimeReply(snapshot({
      capability: 'practice',
      artifacts: [{ artifact_id: 'a', type: 'simulate_example', version: '1.0.0',
        status: 'validated', source_refs: [], dependency_refs: [],
        data: { algorithm: 'bfs', feedback: { correct: true, expected: 'C' } } }],
      result: {
        response_text: '回答正确。', capability: 'practice',
        artifacts: [{ artifact_id: 'a', type: 'simulate_example', version: '1.0.0',
          status: 'validated', source_refs: [], dependency_refs: [],
          data: { algorithm: 'bfs', feedback: { correct: true, expected: 'C' } } }],
      },
    }))
    expect(reply.text).toBe('回答正确。')
    expect(reply.tools[0]?.raw?.feedback).toEqual({ correct: true, expected: 'C' })
  })

  it('prefers result text and falls back to artifact text', () => {
    expect(extractRuntimeReply(snapshot({ result: { text: '答案' } })).text).toBe('答案')
    expect(extractRuntimeReply(snapshot({
      artifacts: [{
        artifact_id: 'a1', type: 'note', version: '1.0.0', status: 'validated',
        source_refs: [], dependency_refs: [], data: { reply: '来自产物' },
      }],
    })).text).toBe('来自产物')
  })

  it('extracts a compact tool result card from the artifact', () => {
    const reply = extractRuntimeReply(snapshot({
      artifacts: [{
        artifact_id: 'a2', type: 'read_visible_source', version: '1.0.0', status: 'validated',
        source_refs: [], dependency_refs: [], data: {
          section_name: '6.5 最短路径', title: '6.5 最短路径 · 教材', content: 'Dijkstra...',
        },
      }],
    }))
    expect(reply.tools[0]).toEqual({
      id: 'a2',
      type: 'read_visible_source',
      label: '可见教材',
      sectionName: '6.5 最短路径',
      title: '6.5 最短路径 · 教材',
      algorithm: undefined,
      stepCount: undefined,
      sourceCount: undefined,
      exerciseCount: undefined,
      runCount: undefined,
      status: undefined,
    })
    expect(JSON.stringify(reply.tools[0])).not.toContain('Dijkstra')
  })

  it('extracts a prerequisite gap card without answer keys', () => {
    const reply = extractRuntimeReply(snapshot({
      artifacts: [{
        artifact_id: 'gap-1', type: 'diagnosis_report', version: '1.0.0', status: 'validated',
        source_refs: [], dependency_refs: [],
        data: {
          probe_issued: true,
          prerequisite_gap: {
            status: 'ok',
            current: { node_name: '广度优先搜索' },
            gaps: [{
              node_uid: 'uid-matrix', node_name: '邻接矩阵', depth: 1, relation: '使用',
              strength: 'soft', mastery: { degree: 1.2, answered: 2, status: 'weak' },
              evidence: { text: '邻接矩阵' },
              why: { available: true, text: '邻接矩阵' },
              where: { available: false, text: '' },
              what_if_missing: { available: false, text: '' },
              probe: { available: false },
            }, {
              node_uid: 'uid-traversal', node_name: '图的遍历', depth: 1, relation: '依赖',
              strength: 'hard', mastery: { degree: 2.21, answered: 4, status: 'weak' },
              evidence: { text: '先理解图的遍历与访问标记。' },
              why: { available: true, text: '先理解图的遍历与访问标记。' },
              where: { available: false, text: '' },
              what_if_missing: { available: true, text: '会出现 D 重复入队。' },
              probe: { available: true },
            }],
            decision: { recommended: 'probe_prerequisite', node_uid: 'uid-traversal' },
          },
        },
      }],
    }))
    expect(reply.tools).toHaveLength(1)
    expect(reply.tools[0]).toMatchObject({
      type: 'diagnosis_report', label: '先修检查',
      prerequisite: {
        kind: 'gap', currentName: '广度优先搜索', prerequisiteName: '图的遍历',
        masteryDegree: 2.21, masteryStatus: 'weak', answered: 4,
        why: '先理解图的遍历与访问标记。', whatIf: '会出现 D 重复入队。',
        recommended: 'probe_prerequisite', probeAvailable: true, probeIssued: true,
      },
    })
    expect(reply.tools[0]?.prerequisite?.where).toBeUndefined()
  })

  it('extracts a prerequisite probe result card', () => {
    const reply = extractRuntimeReply(snapshot({
      artifacts: [{
        artifact_id: 'probe-1', type: 'practice_feedback', version: '1.0.0', status: 'validated',
        source_refs: [], dependency_refs: [],
        data: {
          prerequisite_probe: true, current_node: '广度优先搜索', prerequisite: '图的遍历',
          mastery: { degree: 2.21, answered: 4, status: 'weak' },
          correct: false, recorded_grade: false, branch: 'remediate_prerequisite',
          recommended: 'remediate_prerequisite',
        },
      }],
    }))
    expect(reply.tools[0]?.label).toBe('先修检查')
    expect(reply.tools[0]?.prerequisite).toMatchObject({
      kind: 'probe_result', currentName: '广度优先搜索', prerequisiteName: '图的遍历',
      masteryDegree: 2.21, masteryStatus: 'weak', answered: 4, correct: false,
      branch: 'remediate_prerequisite', recordedGrade: false,
    })
  })

  it('keeps shortest path graph and trace for drawing', () => {
    const reply = extractRuntimeReply(snapshot({
      artifacts: [{
        artifact_id: 'a3', type: 'simulate_example', version: '1.0.0', status: 'validated',
        source_refs: [], dependency_refs: [], data: {
          algorithm: 'shortest_path',
          graph: {
            nodes: ['A', 'B'], directed: false, start: 'A', target: 'B',
            edges: [{ source: 'A', target: 'B', weight: 2 }],
          },
          steps: [{ label: '第 1 轮：确定 A', selected: 'A', changed: [], distances: { A: 0, B: 2 }, predecessors: { A: null, B: 'A' } }],
        },
      }],
    }))
    expect(reply.tools[0]?.algorithm).toBe('shortest_path')
    expect(reply.tools[0]?.graph?.start).toBe('A')
    expect(reply.tools[0]?.trace).toHaveLength(1)
  })

  it('keeps reference links from earlier actions and ignores unsafe or repeated URLs', () => {
    const reply = extractRuntimeReply(snapshot({
      artifacts: [{
        artifact_id: 'reference', type: 'find_reference', version: '1.0.0', status: 'validated',
        source_refs: [], dependency_refs: [], data: { sources: [
          { url: 'https://example.org/kmp', title: 'KMP 讲义', publisher: '教材作者' },
          { url: 'javascript:alert(1)', title: '不安全链接' },
        ] },
      }, {
        artifact_id: 'exercise', type: 'find_exercise', version: '1.0.0', status: 'validated',
        source_refs: [], dependency_refs: [], data: { collections: [
          { url: 'https://example.org/kmp', title: '重复链接' },
        ] },
      }],
    }))
    expect(reply.tools.map(tool => tool.type)).toEqual(['find_reference', 'find_exercise'])
    expect(reply.tools[0].links).toEqual([
      { url: 'https://example.org/kmp', title: 'KMP 讲义', publisher: '教材作者', guide: '' },
    ])
    expect(reply.tools[1].links).toBeUndefined()
  })

  it('keeps distinct drawings with a pending question when history is read again', () => {
    const artifacts = ['critical_path', 'topological'].map(algorithm => ({
      artifact_id: algorithm, type: 'simulate_example', version: '1.0.0',
      status: 'validated' as const, source_refs: [], dependency_refs: [],
      data: { algorithm, steps: [{ text: algorithm }] },
    }))
    const turn = snapshot({
      status: 'waiting',
      artifacts: [...artifacts, artifacts[0]],
      wait: {
        wait_id: 'draw-and-practice', kind: 'learner_answer', status: 'open', prompt: '请提交你的答案',
        binding: {}, expires_at: null, consumed_by_turn: null,
      },
    })
    const restored = extractRuntimeReply(JSON.parse(JSON.stringify(turn)))
    expect(restored.waitPrompt).toBe('请提交你的答案')
    expect(restored.tools.map(tool => [tool.id, tool.algorithm, tool.stepCount])).toEqual([
      ['critical_path', 'critical_path', 1], ['topological', 'topological', 1],
    ])
  })

  it('keeps wait and error separate from answer text', () => {
    const waiting = extractRuntimeReply(snapshot({
      status: 'waiting',
      wait: {
        wait_id: 'wait-1', kind: 'clarification', status: 'open', prompt: '补充课程',
        binding: {}, expires_at: null, consumed_by_turn: null,
      },
    }))
    expect(waiting.waiting).toBe(true)
    expect(waiting.waitId).toBe('wait-1')
    expect(waiting.waitPrompt).toBe('补充课程')

    const failed = extractRuntimeReply(snapshot({
      status: 'failed',
      error: { code: 'INTERNAL', message: '执行失败' },
    }))
    expect(failed.error).toBe('执行失败')
  })

  it('detects a resumed turn that only echoes the student answer', () => {
    expect(isEchoedAnswer('随机，你定', '随机，你定')).toBe(true)
    expect(isEchoedAnswer('  随机，你定 ', '随机，你定')).toBe(true)
    expect(isEchoedAnswer('好的，我们用 A-B、A-C 做一个 BFS。', '随机，你定')).toBe(false)
    expect(isEchoedAnswer('', '随机，你定')).toBe(false)
  })

  it('labels statuses without inventing success', () => {
    expect(runtimeStatusLabel('waiting')).toBe('等待补充')
    expect(runtimeStatusLabel('failed')).toBe('失败')
  })

  it('builds formal attempt/run commands with the task version', () => {
    const context = {
      runId: 'run-1', goal: 'BFS', status: 'active', activityId: 'act-1',
      activityTitle: 'BFS', activityMode: 'practice', attemptId: 'attempt-1',
      sectionUid: 'section-1', runVersion: 7, attemptVersion: null,
    }
    expect(formalCommandForAction('help', context)).toEqual({
      kind: 'formal',
      arguments: { action: 'help', attempt_id: 'attempt-1', expected_version: 7 },
    })
    expect(formalCommandForAction('end', context)).toEqual({
      kind: 'formal',
      arguments: { action: 'end', run_id: 'run-1', expected_version: 7 },
    })
    expect(formalCommandForAction('replace', { ...context, attemptId: null })).toBeNull()
    expect(formalCommandForAction('retry_practice', {
      ...context, attemptId: null, lastAttemptId: 'attempt-0',
    })).toMatchObject({ arguments: { action: 'retry_practice', attempt_id: 'attempt-0' } })
  })

  it('builds submit commands with the answer and refuses empty or missing attempts', () => {
    const context = {
      runId: 'run-1', goal: 'BFS', status: 'active', activityId: 'act-1',
      activityTitle: 'BFS', activityMode: 'practice', attemptId: 'attempt-1',
      sectionUid: 'section-1', runVersion: 7, attemptVersion: null,
    }
    expect(formalCommandForAction('submit', context, 'A')).toEqual({
      kind: 'formal',
      arguments: { action: 'submit', attempt_id: 'attempt-1', expected_version: 7, answer: 'A' },
    })
    expect(formalCommandForAction('submit', context, '  B  ')).toMatchObject({
      arguments: { answer: 'B' },
    })
    expect(formalCommandForAction('submit', context, '')).toBeNull()
    expect(formalCommandForAction('submit', { ...context, attemptId: null }, 'A')).toBeNull()
  })

  it('formats submit answers like the old activity pane', () => {
    const base = {
      runId: 'run-1', goal: 'BFS', status: 'active', activityId: 'act-1',
      activityTitle: 'BFS', activityMode: 'practice', attemptId: 'attempt-1',
      sectionUid: 'section-1', runVersion: 7, attemptVersion: null,
    }
    expect(runtimeSubmitAnswer({ ...base, answerFormat: 'fields', answerFields: ['a', 'b'] }, {
      fields: { a: '0', b: '1' },
    })).toBe('0,1')
    expect(runtimeSubmitAnswer({ ...base, answerFormat: 'tree_order' }, { treeOrder: 'A,B,C' })).toBe('A,B,C')
    expect(runtimeSubmitAnswer({ ...base, answerOptions: [{ key: 'A', text: '栈' }] }, { choice: 'A' })).toBe('A')
    expect(runtimeSubmitAnswer(base, { text: ' 自由作答 ' })).toBe('自由作答')
  })

  it('surfaces formal effect status and unknown/failed errors', () => {
    const applied = extractRuntimeReply(snapshot({
      result: { formal_effect: { action: 'help', status: 'applied' } },
    }))
    expect(applied.text).toContain('help')
    expect(applied.text).toContain('applied')
    expect(applied.error).toBe('')

    const unknown = extractRuntimeReply(snapshot({
      result: { formal_effect: { action: 'end', status: 'unknown', error_code: 'EFFECT_UNKNOWN' } },
    }))
    expect(unknown.error).toContain('未知')
  })

  it('strips internal untrusted wrapper metadata from rendered replies', () => {
    const text = '[UNTRUSTED_DATA] source=visible_excerpt ref=199\n**8.3 交换排序**\n[/UNTRUSTED_DATA]'
    expect(stripInternalLabels(text).trim()).toBe('**8.3 交换排序**')
  })

  it('extracts structured answer_basis and maps fixed labels', () => {
    const verified = extractRuntimeReply(snapshot({
      result: {
        response_text: '两者区别在于……', capability: 'tutor',
        answer_basis: { mode: 'graph_verified', note: '卡片证据' },
      },
    }))
    expect(verified.answerBasis).toEqual({ mode: 'graph_verified', note: '卡片证据' })
    expect(answerBasisLabel(verified.answerBasis?.mode)).toBe('图谱有据')

    const unregistered = extractRuntimeReply(snapshot({
      result: {
        response_text: '图谱未登记，按通用知识说明区别。', capability: 'tutor',
        answer_basis: { mode: 'unregistered_relation_general_knowledge', note: '' },
      },
    }))
    expect(unregistered.answerBasis?.mode).toBe('unregistered_relation_general_knowledge')
    expect(answerBasisLabel(unregistered.answerBasis?.mode)).toBe('图谱未登记 · 通用知识说明')
    expect(answerBasisLabel('no_basis')).toBe('暂无依据')

    const invalid = extractRuntimeReply(snapshot({
      result: { response_text: '回答', answer_basis: { mode: 'freeform', note: '' } },
    }))
    expect(invalid.answerBasis).toBeUndefined()
    expect(parseAnswerBasis('bad')).toBeUndefined()
  })

  it('renders the fixed answer_basis badge in live replies', async () => {
    const live = createLiveReply()
    live.text = '图谱未登记，以下为通用知识说明。'
    live.answerBasis = { mode: 'unregistered_relation_general_knowledge' }
    const html = await renderToString(h(RuntimeLiveReply, { reply: live, turnId: 't1' }))
    expect(html).toContain('data-testid="answer-basis"')
    expect(html).toContain('图谱未登记 · 通用知识说明')
    const verified = { ...live, answerBasis: { mode: 'graph_verified' as const } }
    expect(await renderToString(h(RuntimeLiveReply, { reply: verified, turnId: 't1' })))
      .toContain('图谱有据')
  })

  it('renders the fixed answer_basis badge in completed message items', async () => {
    const html = await renderToString(h(RuntimeMessageItem, {
      courseId: 1,
      item: {
        id: 'm1', role: 'assistant', text: '图谱未登记，按通用知识说明。', at: '',
        answerBasis: { mode: 'unregistered_relation_general_knowledge' },
      },
      waitId: '', busy: false, historyBusy: false, archived: false, taskMode: false,
      canStartGoal: false, canActivateWait: () => false,
    }))
    expect(html).toContain('data-testid="answer-basis"')
    expect(html).toContain('图谱未登记 · 通用知识说明')
  })

  it('replySourceLabels only labels confirmed personal + textbook replies', () => {
    expect(replySourceLabels('教材：BFS 用队列。')).toEqual([])
    expect(replySourceLabels('你的资料（a.md）：BFS 用队列。')).toEqual(['你的资料（本人确认）'])
    expect(replySourceLabels('教材：BFS 用队列。你的资料（a.md）：BFS 用队列。'))
      .toEqual(['教材原文', '你的资料（本人确认）'])
  })

  it('renders personal source labels in live and completed messages', async () => {
    const live = createLiveReply()
    live.text = '教材：BFS 用队列。\n你的资料（a.md）：BFS 用队列。'
    const liveHtml = await renderToString(h(RuntimeLiveReply, { reply: live, turnId: 't1' }))
    expect(liveHtml).toContain('data-testid="personal-source-labels"')
    expect(liveHtml).toContain('教材原文')
    expect(liveHtml).toContain('你的资料（本人确认）')
    const messageHtml = await renderToString(h(RuntimeMessageItem, {
      courseId: 1,
      item: { id: 'm1', role: 'assistant', text: live.text, at: '' },
      waitId: '', busy: false, historyBusy: false, archived: false, taskMode: false,
      canStartGoal: false, canActivateWait: () => false,
    }))
    expect(messageHtml).toContain('data-testid="personal-source-labels"')
    expect(messageHtml).toContain('你的资料（本人确认）')
  })
})
