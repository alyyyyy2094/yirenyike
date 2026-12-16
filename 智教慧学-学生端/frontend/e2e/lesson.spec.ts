import { test, expect, type Page } from '@playwright/test'
import { mockApi } from './mockApi'
import samples from '../../tests/fixtures/teaching_visuals/v1/samples.json' with { type: 'json' }

const runtime = '/learning/workspace/runtime'

async function openSample(page: Page, key: keyof typeof samples) {
  const { message, result } = samples[key] as { message: string; result: { artifacts: unknown[]; [key: string]: unknown } }
  await mockApi(page, {
    [runtime + '/conversations/chat-test']: { id: 'chat-test', title: '演示', revision: 1, course_id: 1 },
    [runtime + '/turns']: [{
      message, revision: 1, snapshot: {
        turn_id: 't1', conversation_id: 'chat-test', revision: 1, status: 'finished',
        artifacts: result.artifacts, result,
      },
    }],
    '/knowledge/graphs': [{ id: 1, status: 'completed', graph_name: 'course' }],
    '/kg/graph/search': { results: [{ id: 'a', name: 'Dijkstra', type: 'Concept' }, { id: 'c', name: 'Dijkstra算法', type: 'Concept' }] },
    '/kg/graph/neighbors': {
      center_id: 'a', total_neighbors: 1,
      nodes: [{ id: 'a', name: 'Dijkstra', type: 'Concept' }, { id: 'b', name: 'next', type: 'Concept' }],
      edges: [{ source: 'b', target: 'a', relationship_name: 'next2' }],
    },
  })
  await page.goto('/student/plan?conversation_id=chat-test')
  const answer = page.locator('.runtime-chat-message.assistant')
  await expect(answer).toHaveCount(1, { timeout: 15000 })
  return answer
}

test('旧历史里的旧确定性教学图退化为纯文字，不再渲染旧组件', async ({ page }) => {
  const answer = await openSample(page, 'partition')
  await expect(answer).toContainText('先取出枢轴 6。')
  await expect(answer.locator('figure')).toHaveCount(0)
  await expect(answer.getByLabel('快排一趟划分')).toHaveCount(0)
  await expect(answer.getByLabel('演示进度')).toHaveCount(0)
  await expect(answer.getByText('确定性演算')).toHaveCount(0)
})

test('知识关联视图在旧图退场后仍可展示', async ({ page }) => {
  const answer = await openSample(page, 'knowledge')
  const graph = answer.getByLabel('课程知识关联')
  await expect(graph).toBeVisible()
  await expect(graph.getByRole('button', { name: /Dijkstra · Concept/ })).toBeVisible()
})

test('正式检查点完成回合用统一结果卡展示，不渲染旧算法画面', async ({ page }) => {
  const artifact = {
    artifact_id: 'cp-1', type: 'simulate_example', version: '1.0.0', status: 'validated',
    source_refs: [], dependency_refs: [],
    data: {
      algorithm: 'quick_partition',
      description: '一趟划分',
      parameters: { values: [6, 3, 8, 2, 7, 1], pivot_index: 0, partition_scheme: 'pit' },
      steps: [
        { text: '从右向左找到 1 < 基准 6，填入左坑 0，数组=[1, 3, 8, 2, 7, 1]' },
        { text: '从左向右找到 8 > 基准 6，填入右坑 5，数组=[1, 3, 8, 2, 7, 8]' },
      ],
      frame_checkpoint: { correct: true, expected: ['8'], parsed: ['8'], field: 'left_value' },
    },
  }
  const result = {
    response_text: '这一步答对了：复算得到 8。下面是完整一趟划分。', text: '这一步答对了：复算得到 8。下面是完整一趟划分。',
    artifacts: [artifact],
    visual_mode: 'generated_only',
    render_hints: { lesson: samples.partition.result.render_hints.lesson },
  }
  await mockApi(page, {
    [runtime + '/conversations/chat-cp']: { id: 'chat-cp', title: '检查点', revision: 1, course_id: 1 },
    [runtime + '/turns']: [{
      message: '让我猜一次', revision: 1, snapshot: {
        turn_id: 'tcp', conversation_id: 'chat-cp', revision: 1, status: 'finished',
        artifacts: [artifact], result,
      },
    }],
  })
  await page.goto('/student/plan?conversation_id=chat-cp')
  const answer = page.locator('.runtime-chat-message.assistant')
  const card = answer.getByLabel('检查点结果')
  await expect(card).toContainText('回答正确')
  await expect(card).toContainText('复算结果为 8')
  await expect(card).toContainText('一趟划分')
  await expect(card.locator('ol li')).toHaveCount(2)
  await expect(answer.locator('figure')).toHaveCount(0)
})

test('正式检查点等待时用统一等待卡出题，不显示旧初态组件', async ({ page }) => {
  const artifact = {
    artifact_id: 'cp-wait', type: 'simulate_example', version: '1.0.0', status: 'validated',
    source_refs: [], dependency_refs: [],
    data: { algorithm: 'quick_partition', initial: { values: [6, 3, 8, 2, 7, 1], pivot: 0 } },
  }
  const prompt = '数组 [6, 3, 8, 2, 7, 1]，枢轴原下标 0。\n\nlow 首次停在哪个大于枢轴的值？如果两指针直接相遇，请写「无」。'
  await mockApi(page, {
    [runtime + '/conversations/chat-wait']: { id: 'chat-wait', title: '等待', revision: 1, course_id: 1 },
    [runtime + '/turns']: [{
      message: '让我猜一次', revision: 1, snapshot: {
        turn_id: 'twait', conversation_id: 'chat-wait', revision: 1, status: 'waiting',
        artifacts: [artifact],
        wait: {
          wait_id: 'w1', kind: 'learner_answer', status: 'open',
          prompt: '先想一想，再点选或填写答案。\n\n' + prompt,
          binding: { capability: 'practice', frame_checkpoint: '先想一想' },
          options: [{ id: '8', label: '8', recommended: false }, { id: '无', label: '无', recommended: false }],
          allow_free_text: true, free_text_label: '输入数值或「无」，也可以点选',
        },
        result: { response_text: prompt, artifacts: [artifact], render_hints: { lesson: { version: 1, after: prompt.length, length: prompt.length, visuals: [{ kind: 'partition', artifact_id: 'cp-wait', frames: [] }] } } },
      },
    }],
  })
  await page.goto('/student/plan?conversation_id=chat-wait')
  await expect(page.locator('.runtime-wait-prompt')).toContainText('low 首次停在哪个大于枢轴的值？')
  await expect(page.getByRole('button', { name: '8', exact: true })).toBeVisible()
  await expect(page.getByLabel('快排待答初态')).toHaveCount(0)
  await expect(page.locator('figure')).toHaveCount(0)
})
