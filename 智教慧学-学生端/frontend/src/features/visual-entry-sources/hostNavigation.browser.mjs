import assert from 'node:assert/strict'
import { appendFileSync, mkdtempSync, realpathSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { createServer as createNetServer } from 'node:net'
import { createServer } from 'vite'
import vue from '@vitejs/plugin-vue'
import { chromium } from 'playwright'
import { clickStable } from '../visual-apps/__tests__/observeActivation.mjs'
import {
  SYNTHETIC,
  STATE_SCHEMA,
  TOKEN_1,
  TOKEN_2,
  createHomeInitScript,
  createHostNavigationFixture,
} from './hostNavigationFixtures.mjs'
import {
  clickStudentNavigation,
  ensureWorkspaceTaskMode,
  navigateDiagnosisExperiment,
  navigateMaterialExperiment,
  navigateWorkspaceExperiment,
  navigateWrongRecordsExperiment,
  openDiagnosisDrawer,
  openMaterialsPage,
  openWrongRecordsPanel,
} from './hostNavigationSteps.mjs'

// W12-C：四入口业务宿主导航回归。真实 Vue 路由、业务页面与宿主组件，
// 所有业务接口由本脚本内存模拟；不读取真实账号、不代理到现有服务、不调用模型。
const cacheDir = mkdtempSync(resolve(tmpdir(), 'gui-v1-w12-host-nav-vite-'))
const evidenceDir = mkdtempSync(resolve(tmpdir(), 'gui-v1-w12-host-nav-evidence-'))
const resultsPath = join(evidenceDir, 'results.jsonl')
const results = []
let server
let browser

function waitFor(check, timeout = 10000, interval = 25) {
  const started = Date.now()
  return (async () => {
    while (Date.now() - started < timeout) {
      if (await check()) return
      await new Promise(done => setTimeout(done, interval))
    }
    throw new Error('等待条件超时')
  })()
}

async function waitForLabel(frame, expected) {
  await waitFor(async () => (await frame.locator('#label').textContent().catch(() => '')) === String(expected))
}

async function waitForAck(frame, expected) {
  await waitFor(async () => (await frame.locator('#ack').textContent().catch(() => '')) === expected)
}

async function waitLabVersion(lab, version) {
  await waitFor(async () => {
    const text = await lab.locator('article strong').first().textContent().catch(() => '')
    return Boolean(text && text.includes(`· v${version}`))
  })
  await waitForFrame(lab)
}

async function waitForFrame(lab) {
  const iframe = lab.locator('iframe').last()
  await iframe.waitFor()
  const frame = lab.frameLocator('iframe').last()
  await frame.locator('#inc').waitFor()
  await frame.locator('#ack[data-ready="1"]').waitFor({ state: 'attached' })
  return frame
}

async function selectTextInElement(container, text) {
  const found = await container.evaluate((root, value) => {
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT)
    const entries = []
    let node = walker.nextNode()
    let full = ''
    while (node) {
      const start = full.length
      const content = node.textContent || ''
      full += content
      entries.push({ node, start, end: full.length })
      node = walker.nextNode()
    }
    const startIndex = full.indexOf(value)
    if (startIndex < 0) return false
    const endIndex = startIndex + value.length
    const startEntry = entries.find(entry => startIndex >= entry.start && startIndex < entry.end)
      || entries.find(entry => startIndex === entry.end)
    const endEntry = entries.find(entry => endIndex > entry.start && endIndex <= entry.end)
    if (!startEntry || !endEntry) return false
    const range = document.createRange()
    range.setStart(startEntry.node, startIndex - startEntry.start)
    range.setEnd(endEntry.node, endIndex - endEntry.start)
    const selection = window.getSelection()
    selection?.removeAllRanges()
    selection?.addRange(range)
    return (selection?.toString() || '').includes(value)
  }, text)
  assert.ok(found, `未找到选区文本：${text}`)
}

async function assertNoNewJobPosts(page, fixture, before, message) {
  await page.waitForTimeout(180)
  assert.equal(fixture.state.jobPosts.length, before, message)
}

function jobPostResponse(page) {
  return page.waitForResponse(response => response.request().method() === 'POST'
    && new URL(response.url()).pathname === '/api/visual-apps/jobs')
}

async function operateOnce(page, fixture, lab, appId, version, expectedCount) {
  const frame = await waitForFrame(lab)
  await waitForLabel(frame, 0)
  const responsePromise = page.waitForResponse(response => response.request().method() === 'PUT'
    && new URL(response.url()).pathname === `/api/visual-apps/${appId}/versions/${version}/state`)
  await clickStable(page, frame.locator('#inc'))
  const response = await responsePromise
  assert.equal(response.status(), 200)
  const sent = response.request().postDataJSON()
  assert.equal(sent.schema, STATE_SCHEMA)
  assert.equal(sent.revision, 0)
  assert.deepEqual(sent.snapshot, { count: expectedCount })
  assert.ok(Number.isInteger(sent.last_seq) && sent.last_seq >= 0, 'last_seq 应为非负整数')
  const ack = await response.json()
  assert.equal(ack.revision, 1)
  assert.equal(ack.last_seq, sent.last_seq)
  assert.deepEqual(ack.snapshot, sent.snapshot)
  const lastPut = fixture.state.statePuts.at(-1)
  assert.equal(lastPut.appId, appId)
  assert.equal(lastPut.version, version)
  assert.deepEqual(lastPut.body, sent)
  await waitForLabel(frame, expectedCount)
  await waitForAck(frame, 'saved:r1')
  return { sent, ack }
}

async function modifyBasedOnState(page, fixture, lab, source, appId, baseVersion, stateRevision, instruction) {
  await lab.getByLabel('实验要求').fill(instruction)
  const responsePromise = jobPostResponse(page)
  await lab.getByRole('button', { name: '结合当前状态修改', exact: true }).click()
  const response = await responsePromise
  assert.equal(response.status(), 202)
  const body = response.request().postDataJSON()
  assert.deepEqual(body.source, source)
  assert.equal(body.mode, 'edit')
  assert.equal(body.app_id, appId)
  assert.equal(body.base_version, baseVersion)
  assert.equal(body.state_revision, stateRevision)
  assert.equal(body.instruction, instruction)
  assert.ok(typeof body.request_id === 'string' && body.request_id.length > 0)
  const app = fixture.state.apps.get(appId)
  const newVersion = baseVersion + 1
  assert.equal(app.head, newVersion)
  assert.equal(app.versions.get(newVersion).instruction, instruction)
  await waitLabVersion(lab, newVersion)
  const frame = await waitForFrame(lab)
  await waitForLabel(frame, 0)
  return { body, newVersion }
}

async function reask(page, fixture, lab, appId, version, revision, count) {
  await lab.getByLabel('当前实验问题').fill(SYNTHETIC.reaskQuestion)
  const responsePromise = page.waitForResponse(response => response.request().method() === 'POST'
    && new URL(response.url()).pathname === `/api/visual-apps/${appId}/versions/${version}/explain`)
  await lab.getByRole('button', { name: '询问当前状态', exact: true }).click()
  const response = await responsePromise
  assert.equal(response.status(), 200)
  const body = response.request().postDataJSON()
  assert.equal(body.question, SYNTHETIC.reaskQuestion)
  assert.equal(body.revision, revision)
  const data = await response.json()
  assert.equal(data.revision, revision)
  assert.equal(data.answer, `当前计数为 ${count}。`)
  await lab.locator('.explanation').filter({ hasText: `当前计数为 ${count}。` }).first().waitFor()
  const lastExplain = fixture.state.explains.at(-1)
  assert.equal(lastExplain.appId, appId)
  assert.equal(lastExplain.version, version)
  assert.equal(lastExplain.body.revision, revision)
}

function findApp(fixture, kind, id) {
  return [...fixture.state.apps.values()].find(app => app.source.kind === kind && app.source.id === id)
}

async function switchAccountAndAssertIsolation(context, page, fixture, origin, kind, oldMarker) {
  const other = await context.newPage()
  await other.goto(`${origin}/src/assets/brand-mark.svg`)
  await other.evaluate(token => localStorage.setItem('token', token), TOKEN_2)
  await other.close()
  await page.waitForURL(url => url.pathname === '/student/home')
  await page.locator('.course-shell').waitFor()
  await waitFor(() => fixture.state.requestLog.some(item => item.path === '/api/auth/me' && item.token === TOKEN_2))
  assert.equal(await page.locator('iframe').count(), 0, '切换账号后不得保留旧实验实例')
  assert.equal(await page.locator('.lab').count(), 0, '切换账号后不得保留旧实验宿主')
  if (oldMarker) {
    assert.equal(await page.getByText(oldMarker, { exact: false }).count(), 0, '切换账号后不得残留旧账号内容')
  }
  // 切号后从可见入口重新访问，等第二账号的真实页面加载空列表。
  const start = fixture.state.requestLog.length
  const path = {
    workspace: '/api/learning/workspace/runtime/conversations',
    diagnosis: '/api/learning/runs',
    wrong: '/api/practice/wrong-records/grouped',
    material: '/api/materials',
  }[kind]
  const response = page.waitForResponse(r => new URL(r.url()).pathname === path &&
    r.request().headers().authorization === 'Bearer ' + TOKEN_2 && r.status() === 200)
  const [loaded] = await Promise.all([response, (async () => {
    await clickStudentNavigation(page, kind === 'material' ? '学习资料' : kind === 'wrong' ? '题目练习' : '学习工作台')
    const name = { workspace: '对话历史', diagnosis: /任务历史/, wrong: '做题记录', material: '我的资料' }[kind]
    await page.getByRole('button', { name, exact: true }).click()
  })()])
  assert.equal(await loaded.finished(), null)
  if (kind === 'diagnosis') {
    await page.getByRole('dialog', { name: '历史学习任务' }).locator('p.ws-muted').first().waitFor()
  } else {
    await page.getByText({ workspace: '这里还没有对话。', wrong: '暂无错题记录', material: '还没有资料' }[kind]).first().waitFor()
  }
  assert.ok(fixture.state.requestLog.slice(start).every(item => item.token === TOKEN_2))
  assert.equal(await page.getByText(oldMarker, { exact: false }).count(), 0)
  assert.equal(await page.locator('.lab, iframe').count(), 0)

}

async function workspaceScenario({ page, fixture, context, origin }) {
  assert.equal(fixture.state.jobPosts.length, 0)
  const lab = await navigateWorkspaceExperiment(page, {
    conversationTitle: SYNTHETIC.conversationTitle,
    messageText: SYNTHETIC.workspace.messageText,
  })
  await page.waitForTimeout(150)
  assert.equal(fixture.state.jobPosts.length, 0, '仅进入工作台和消息不得提交实验')
  const message = page.locator('.runtime-chat-message.assistant')
    .filter({ hasText: SYNTHETIC.workspace.messageText }).first()
  await message.locator('[data-testid="workspace-target-controls"]').waitFor()

  // 划词触发：先选原文，再由用户点击“画图说明”提交 manual 任务。
  await selectTextInElement(message.locator('.runtime-markdown'), SYNTHETIC.workspace.selection)
  await page.evaluate(() => window.dispatchEvent(new KeyboardEvent('keyup', { key: 'ArrowUp' })))
  const popover = page.locator('.reading-pop')
  await popover.waitFor()
  assert.match(await popover.textContent(), /双向栈/)
  assert.equal(fixture.state.jobPosts.length, 0, '仅选区和弹窗不得提交实验')
  const createResponsePromise = jobPostResponse(page)
  await popover.getByRole('button', { name: '画图说明', exact: true }).click()
  const createResponse = await createResponsePromise
  assert.equal(createResponse.status(), 202)
  const createBody = createResponse.request().postDataJSON()
  assert.deepEqual(createBody.source, { kind: 'workspace', id: SYNTHETIC.workspace.turnId })
  assert.equal(createBody.mode, 'manual')
  assert.equal(createBody.selection, SYNTHETIC.workspace.selection)
  assert.equal(createBody.instruction, '按原始问题设计互动实验')
  assert.ok(typeof createBody.request_id === 'string' && createBody.request_id.length > 0)
  const log = fixture.state.requestLog
  const prefsIndex = log.findIndex(item => item.path === '/api/visual-apps/preferences' && item.method === 'GET')
  const jobsIndex = log.findIndex(item => item.path === '/api/visual-apps/jobs' && item.method === 'POST')
  assert.ok(prefsIndex >= 0 && prefsIndex < jobsIndex, '应先读取实验偏好，再按选区提交任务')

  const app = findApp(fixture, 'workspace', SYNTHETIC.workspace.turnId)
  assert.ok(app, '工作台实验应绑定对应回合来源')
  const appId = app.id
  await waitLabVersion(lab, 1)
  await operateOnce(page, fixture, lab, appId, 1, 1)

  const beforeToggle = fixture.state.jobPosts.length
  await lab.getByRole('button', { name: '收起', exact: true }).click()
  await lab.getByRole('button', { name: '互动实验', exact: true }).click()
  await assertNoNewJobPosts(page, fixture, beforeToggle, '收起再打开工作台实验不得重复提交')

  const edit = await modifyBasedOnState(
    page, fixture, lab, { kind: 'workspace', id: SYNTHETIC.workspace.turnId },
    appId, 1, 1, SYNTHETIC.editInstruction,
  )
  assert.equal(edit.newVersion, 2)
  await operateOnce(page, fixture, lab, appId, 2, 1)

  // 当前修改对象：在消息内选择目标，目标栏显示对应回合与版本。
  await message.getByRole('button', { name: '选择修改目标', exact: true }).click()
  const candidate = message.locator('.runtime-workspace-target-list')
    .getByRole('button')
    .filter({ hasText: `${app.title} · v2（回合 ${SYNTHETIC.workspace.turnId}）` })
  await candidate.waitFor()
  await candidate.click()
  const targetBar = page.locator('[data-testid="workspace-target-bar"]')
  await targetBar.getByText(`当前修改目标：${app.title} · v2（回合 ${SYNTHETIC.workspace.turnId}）`).first().waitFor()
  assert.equal(await lab.locator('article').last().getByRole('button', { name: '✓ 当前修改对象', exact: true }).count(), 1)

  // 刷新恢复：对话、实验版本 2、状态快照与当前修改对象一起恢复，且不重复提交任务。
  const beforeReload = fixture.state.jobPosts.length
  await page.reload()
  await page.locator('.course-shell').waitFor()
  const restoredMessage = page.locator('.runtime-chat-message.assistant')
    .filter({ hasText: SYNTHETIC.workspace.messageText }).first()
  await restoredMessage.waitFor()
  const restoredLab = restoredMessage.locator('.lab')
  await waitLabVersion(restoredLab, 2)
  const restoredFrame = await waitForFrame(restoredLab)
  await waitForLabel(restoredFrame, 1)
  await page.locator('[data-testid="workspace-target-bar"]')
    .getByText(`${app.title} · v2（回合 ${SYNTHETIC.workspace.turnId}）`).first().waitFor()
  await assertNoNewJobPosts(page, fixture, beforeReload, '刷新恢复不得重复提交实验任务')

  await reask(page, fixture, restoredLab, appId, 2, 1, 1)
  await switchAccountAndAssertIsolation(context, page, fixture, origin, 'workspace', SYNTHETIC.workspace.messageText)
}

async function wrongScenario({ page, fixture, context, origin }) {
  const lab = await navigateWrongRecordsExperiment(page, { recordStem: SYNTHETIC.wrong.recordStem })
  await page.getByText('这条记录没有实际作答，无法生成对照纠错实验').first().waitFor()
  assert.equal(await page.locator('.record-item').filter({ hasText: SYNTHETIC.wrong.skippedStem }).locator('.lab').count(), 0)
  assert.equal(await page.locator('.record-item').filter({ hasText: SYNTHETIC.wrong.emptyStem }).locator('.lab').count(), 0)
  assert.equal(fixture.state.jobPosts.length, 0, '空证据错题不得触发实验')

  // 多条有效错题各自拥有独立实验宿主；展开另一条记录不得提交任务或串用状态。
  const secondItem = page.locator('.record-item').filter({ hasText: SYNTHETIC.wrong.secondStem }).first()
  const secondLab = secondItem.locator('.lab')
  assert.equal(await secondLab.count(), 1)
  await secondLab.getByRole('button', { name: '对照纠错', exact: true }).click()
  await secondLab.getByRole('button', { name: '新建实验', exact: true }).waitFor()
  assert.equal(fixture.state.jobPosts.length, 0, '展开其他错题实验不得提交任务')
  await secondLab.getByRole('button', { name: '收起', exact: true }).click()

  await lab.getByRole('button', { name: '对照纠错', exact: true }).click()
  await lab.getByRole('button', { name: '新建实验', exact: true }).waitFor()
  assert.equal(fixture.state.jobPosts.length, 0, '仅展开错题实验不得提交任务')
  const createResponsePromise = jobPostResponse(page)
  await lab.getByRole('button', { name: '新建实验', exact: true }).click()
  const createResponse = await createResponsePromise
  assert.equal(createResponse.status(), 202)
  const createBody = createResponse.request().postDataJSON()
  assert.deepEqual(createBody.source, { kind: 'wrong', id: String(SYNTHETIC.wrong.recordId) })
  assert.equal(createBody.mode, 'explicit')
  assert.equal(createBody.selection, undefined)
  assert.ok(typeof createBody.request_id === 'string' && !createBody.request_id.startsWith('auto:'))

  const app = findApp(fixture, 'wrong', String(SYNTHETIC.wrong.recordId))
  assert.ok(app, '错题实验应绑定记录来源')
  const appId = app.id
  await waitLabVersion(lab, 1)
  await operateOnce(page, fixture, lab, appId, 1, 1)

  const beforeToggle = fixture.state.jobPosts.length
  await lab.getByRole('button', { name: '收起', exact: true }).click()
  await lab.getByRole('button', { name: '对照纠错', exact: true }).click()
  await assertNoNewJobPosts(page, fixture, beforeToggle, '错题实验收起再打开不得重复提交')

  await modifyBasedOnState(
    page, fixture, lab, { kind: 'wrong', id: String(SYNTHETIC.wrong.recordId) },
    appId, 1, 1, SYNTHETIC.editInstruction,
  )
  await operateOnce(page, fixture, lab, appId, 2, 1)

  // 刷新恢复：做题记录标签、版本 2 与状态快照恢复，且不重复提交。
  const beforeReload = fixture.state.jobPosts.length
  await page.reload()
  await page.locator('.course-shell').waitFor()
  const restoredItem = page.locator('.record-item').filter({ hasText: SYNTHETIC.wrong.recordStem }).first()
  await restoredItem.waitFor()
  const restoredLab = restoredItem.locator('.lab')
  await waitLabVersion(restoredLab, 2)
  const restoredFrame = await waitForFrame(restoredLab)
  await waitForLabel(restoredFrame, 1)
  await assertNoNewJobPosts(page, fixture, beforeReload, '错题记录刷新恢复不得重复提交')

  await reask(page, fixture, restoredLab, appId, 2, 1, 1)
  await switchAccountAndAssertIsolation(context, page, fixture, origin, 'wrong', SYNTHETIC.wrong.recordStem)
}

async function diagnosisScenario({ page, fixture, context, origin }) {
  const lab = await navigateDiagnosisExperiment(page, {
    runGoal: SYNTHETIC.diagnosis.runGoal,
    diagnosisSummary: SYNTHETIC.diagnosis.summary,
  })
  const drawer = page.getByRole('dialog', { name: '作答诊断' })
  await drawer.getByText(SYNTHETIC.diagnosis.emptyMessage).waitFor()
  await waitFor(() => fixture.state.jobPosts.length === 1)
  assert.equal(fixture.state.jobPosts.length, 1, '诊断抽屉只应主动提交一次实验')
  const createBody = fixture.state.jobPosts[0]
  assert.deepEqual(createBody.source, { kind: 'diagnosis', id: SYNTHETIC.diagnosis.evidenceId })
  assert.equal(createBody.mode, 'auto')
  assert.equal(createBody.request_id, `auto:diagnosis:${SYNTHETIC.diagnosis.evidenceId}`)
  assert.equal(createBody.instruction, '根据原始需求判断是否需要互动实验')
  assert.equal(fixture.state.jobPosts.filter(item => item.source.id === SYNTHETIC.diagnosis.emptyId).length, 0)

  const app = findApp(fixture, 'diagnosis', SYNTHETIC.diagnosis.evidenceId)
  assert.ok(app, '诊断实验应绑定有效诊断来源')
  const appId = app.id
  await waitLabVersion(lab, 1)

  // 重新诊断会让抽屉重渲染；既有诊断的主动实验不得再次提交。
  const beforeRediagnose = fixture.state.jobPosts.length
  const mutatePromise = page.waitForResponse(response => response.request().method() === 'POST'
    && new URL(response.url()).pathname === `/api/learning/attempts/${SYNTHETIC.diagnosis.attemptId}/diagnose`)
  await drawer.getByRole('button', { name: '重新诊断', exact: true }).click()
  const mutateResponse = await mutatePromise
  assert.equal(mutateResponse.status(), 200)
  await assertNoNewJobPosts(page, fixture, beforeRediagnose, '诊断抽屉重渲染不得重复提交主动实验')
  assert.equal(fixture.state.jobs.length, 1, '同一诊断记录只应产生一个实验任务')

  await operateOnce(page, fixture, lab, appId, 1, 1)
  await modifyBasedOnState(
    page, fixture, lab, { kind: 'diagnosis', id: SYNTHETIC.diagnosis.evidenceId },
    appId, 1, 1, SYNTHETIC.editInstruction,
  )
  await operateOnce(page, fixture, lab, appId, 2, 1)

  // 重复打开抽屉：关闭后重新打开，应恢复既有打开版本与快照，不重复提交任务。
  const beforeReopen = fixture.state.jobPosts.length
  await drawer.getByRole('button', { name: '关闭诊断', exact: true }).click()
  await page.getByRole('dialog', { name: '作答诊断' }).waitFor({ state: 'detached' })
  await page.getByRole('button', { name: '查看诊断', exact: true }).click()
  const reopenedDrawer = page.getByRole('dialog', { name: '作答诊断' })
  await reopenedDrawer.waitFor()
  const reopenedLab = reopenedDrawer.locator('article.diagnosis-record')
    .filter({ hasText: SYNTHETIC.diagnosis.summary }).first().locator('.lab')
  await waitLabVersion(reopenedLab, 2)
  const reopenedFrame = await waitForFrame(reopenedLab)
  await waitForLabel(reopenedFrame, 1)
  await assertNoNewJobPosts(page, fixture, beforeReopen, '重复打开诊断抽屉不得重复提交主动实验')

  // 刷新恢复：任务深链仍在，打开诊断后恢复版本 2 与状态，不重复提交任务。
  const beforeReload = fixture.state.jobPosts.length
  await page.reload()
  await page.locator('.course-shell').waitFor()
  await ensureWorkspaceTaskMode(page)
  const diagnoseButton = page.getByRole('button', { name: '查看诊断', exact: true })
  await diagnoseButton.waitFor()
  await diagnoseButton.click()
  const restoredDrawer = page.getByRole('dialog', { name: '作答诊断' })
  await restoredDrawer.waitFor()
  const restoredLab = restoredDrawer.locator('article.diagnosis-record')
    .filter({ hasText: SYNTHETIC.diagnosis.summary }).first().locator('.lab')
  await waitLabVersion(restoredLab, 2)
  const restoredFrame = await waitForFrame(restoredLab)
  await waitForLabel(restoredFrame, 1)
  await assertNoNewJobPosts(page, fixture, beforeReload, '诊断抽屉刷新恢复不得重复提交主动实验')

  await reask(page, fixture, restoredLab, appId, 2, 1, 1)
  await switchAccountAndAssertIsolation(context, page, fixture, origin, 'diagnosis', SYNTHETIC.diagnosis.summary)
}

async function materialScenario({ page, fixture, context, origin }) {
  await openMaterialsPage(page)

  const emptyRow = page.locator('.preview-row').filter({ hasText: SYNTHETIC.material.emptyFile })
  await emptyRow.getByRole('button', { name: '查看原文', exact: true }).click()
  await page.getByText('该资料原文为空或尚未解析完成，暂不能生成实验').first().waitFor()
  assert.equal(await page.locator('.md-card').count(), 0)
  assert.equal(await page.locator('.lab').count(), 0)

  const binaryRow = page.locator('.preview-row').filter({ hasText: SYNTHETIC.material.binaryFile })
  await binaryRow.getByRole('button', { name: '查看原文', exact: true }).click()
  await page.getByText(/暂不支持在线预览原版/).first().waitFor()
  assert.equal(await page.locator('.lab').count(), 0)

  // 同名资料按出现位置分别打开，切换对象后只保留当前原文与实验宿主。
  const sameNameRows = page.locator('.preview-row').filter({ hasText: SYNTHETIC.material.sameName })
  assert.equal(await sameNameRows.count(), 2)
  await sameNameRows.nth(0).getByRole('button', { name: '查看原文', exact: true }).click()
  await page.locator('.md-card').getByText('同名一', { exact: false }).first().waitFor()
  await page.getByRole('button', { name: '收起预览', exact: true }).click()
  await page.locator('.md-card').waitFor({ state: 'detached' })
  await sameNameRows.nth(1).getByRole('button', { name: '查看原文', exact: true }).click()
  await page.locator('.md-card').getByText('同名二', { exact: false }).first().waitFor()
  assert.equal(await page.locator('.md-card').getByText('同名一', { exact: false }).count(), 0)
  assert.equal(await page.locator('.lab').count(), 1)
  await page.getByRole('button', { name: '收起预览', exact: true }).click()
  await page.locator('.md-card').waitFor({ state: 'detached' })
  assert.equal(fixture.state.jobPosts.length, 0, '空证据、二进制与切换预览均不得提交实验')

  const lab = await navigateMaterialExperiment(page, { filename: SYNTHETIC.material.filename })
  await lab.getByRole('button', { name: '资料实验', exact: true }).click()
  const captureButton = lab.getByRole('button', { name: '引用所选原文', exact: true })
  await captureButton.waitFor()
  await selectTextInElement(page.locator('.md-card'), SYNTHETIC.material.selection)
  await captureButton.click()
  await lab.getByRole('button', { name: new RegExp(SYNTHETIC.material.selection) }).waitFor()
  const createResponsePromise = jobPostResponse(page)
  await lab.getByRole('button', { name: '新建实验', exact: true }).click()
  const createResponse = await createResponsePromise
  assert.equal(createResponse.status(), 202)
  const createBody = createResponse.request().postDataJSON()
  assert.deepEqual(createBody.source, { kind: 'material', id: String(SYNTHETIC.material.id) })
  assert.equal(createBody.mode, 'manual')
  assert.equal(createBody.selection, SYNTHETIC.material.selection)
  assert.equal(createBody.instruction, '提取资料结构，关联例题并制作可探索实验')

  const app = findApp(fixture, 'material', String(SYNTHETIC.material.id))
  assert.ok(app, '资料实验应绑定资料来源')
  const appId = app.id
  await waitLabVersion(lab, 1)
  await operateOnce(page, fixture, lab, appId, 1, 1)
  await modifyBasedOnState(
    page, fixture, lab, { kind: 'material', id: String(SYNTHETIC.material.id) },
    appId, 1, 1, SYNTHETIC.editInstruction,
  )
  await operateOnce(page, fixture, lab, appId, 2, 1)

  // 重复打开：收起原文预览再打开同一份资料，恢复已打开版本与状态，不重复提交任务。
  const beforeReopen = fixture.state.jobPosts.length
  await page.getByRole('button', { name: '收起预览', exact: true }).click()
  await page.locator('.md-card').waitFor({ state: 'detached' })
  const row = page.locator('.preview-row')
    .filter({ hasText: SYNTHETIC.material.filename })
    .filter({ has: page.getByRole('button', { name: '查看原文', exact: true }) })
    .first()
  await row.getByRole('button', { name: '查看原文', exact: true }).click()
  const section = page.locator('section.section').filter({ has: page.locator('.md-card') }).first()
  await section.locator('.md-card').waitFor()
  const reopenedLab = section.locator('.lab')
  await waitLabVersion(reopenedLab, 2)
  const reopenedFrame = await waitForFrame(reopenedLab)
  await waitForLabel(reopenedFrame, 1)
  await assertNoNewJobPosts(page, fixture, beforeReopen, '重复打开资料实验不得重复提交任务')

  // 刷新恢复：重新进入学习资料页并打开同一资料，恢复版本 2 与状态。
  const beforeReload = fixture.state.jobPosts.length
  await page.reload()
  await page.locator('.course-shell').waitFor()
  const reloadedRow = page.locator('.preview-row')
    .filter({ hasText: SYNTHETIC.material.filename })
    .filter({ has: page.getByRole('button', { name: '查看原文', exact: true }) })
    .first()
  await reloadedRow.waitFor()
  await reloadedRow.getByRole('button', { name: '查看原文', exact: true }).click()
  const reloadedSection = page.locator('section.section').filter({ has: page.locator('.md-card') }).first()
  await reloadedSection.locator('.md-card').waitFor()
  const restoredLab = reloadedSection.locator('.lab')
  await waitLabVersion(restoredLab, 2)
  const restoredFrame = await waitForFrame(restoredLab)
  await waitForLabel(restoredFrame, 1)
  await assertNoNewJobPosts(page, fixture, beforeReload, '资料页刷新恢复不得重复提交任务')

  await reask(page, fixture, restoredLab, appId, 2, 1, 1)
  await switchAccountAndAssertIsolation(context, page, fixture, origin, 'material', SYNTHETIC.material.filename)
}

async function workspaceLateResponseScenario({ page, fixture, context, origin }) {
  await navigateWorkspaceExperiment(page, {
    conversationTitle: SYNTHETIC.conversationTitle,
    messageText: SYNTHETIC.workspace.messageText,
  })
  const message1 = page.locator('.runtime-chat-message.assistant')
    .filter({ hasText: SYNTHETIC.workspace.messageText }).first()
  const message2 = page.locator('.runtime-chat-message.assistant')
    .filter({ hasText: SYNTHETIC.workspace.targetMessageText }).first()
  await message2.waitFor()
  await message1.getByRole('button', { name: '选择修改目标', exact: true }).click()
  const candidate1 = message1.locator('.runtime-workspace-target-list')
    .getByRole('button')
    .filter({ hasText: `双栈应用 · v2（回合 ${SYNTHETIC.workspace.turnId}）` })
  await candidate1.waitFor()
  const detailHold = fixture.holdNextDetail('app-w1', 2)
  try {
    await candidate1.click()
    let timer
    try {
      await Promise.race([detailHold.arrived, new Promise((_, reject) => {
        timer = setTimeout(() => reject(new Error('旧目标详情请求未到达')), 12000)
      })])
    } finally {
      clearTimeout(timer)
    }

    await message2.getByRole('button', { name: '选择修改目标', exact: true }).click()
    const candidate2 = message2.locator('.runtime-workspace-target-list')
      .getByRole('button')
      .filter({ hasText: `循环队列应用 · v2（回合 ${SYNTHETIC.workspace.targetTurnId}）` })
    await candidate2.waitFor()
    await candidate2.click()
    const targetBar = page.locator('[data-testid="workspace-target-bar"]')
    await targetBar.getByText(`当前修改目标：循环队列应用 · v2（回合 ${SYNTHETIC.workspace.targetTurnId}）`).first().waitFor()

    const late = page.waitForResponse(r => new URL(r.url()).pathname === '/api/visual-apps/app-w1/versions/2')
    detailHold.release()
    const response = await late
    assert.equal(response.status(), 200)
    assert.equal(await response.finished(), null)
    await page.evaluate(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done()))))
    await targetBar.getByText(`当前修改目标：循环队列应用 · v2（回合 ${SYNTHETIC.workspace.targetTurnId}）`).first().waitFor()
    assert.equal(await message1.locator(`[data-testid="workspace-target-turn-${SYNTHETIC.workspace.turnId}"]`).count(), 0)
    assert.equal(await message2.locator(`[data-testid="workspace-target-turn-${SYNTHETIC.workspace.targetTurnId}"]`).count(), 1)
    assert.equal(fixture.state.jobPosts.length, 0, '切换修改目标不得自动提交实验任务')
  } finally {
    detailHold.release()
  }
  await switchAccountAndAssertIsolation(context, page, fixture, origin, 'workspace', SYNTHETIC.workspace.targetMessageText)
}

async function runCase({ width, entry, seed, fn }) {
  const label = `${entry}@${width}`
  const record = {
    width,
    entry,
    status: 'pass',
    error: null,
    externalBlocked: 0,
    externalInjected: 0,
    externalUnexpected: 0,
    unexpectedRequests: 0,
    pageErrors: 0,
    consoleErrors: 0,
  }
  const context = await browser.newContext({
    viewport: { width, height: 860 },
    serviceWorkers: 'block',
  })
  const fixture = createHostNavigationFixture()
  if (seed) seed(fixture)
  const pageErrors = []
  const consoleErrors = []
  let page
  try {
    await context.addInitScript(createHomeInitScript(), { token: TOKEN_1 })
    await fixture.attach(context, serverOrigin)
    page = await context.newPage()
    page.setDefaultTimeout(12000)
    page.on('dialog', dialog => dialog.accept())
    page.on('pageerror', error => {
      pageErrors.push(error.message)
      console.error(`[${label}] pageerror:`, error.message)
    })
    page.on('console', message => {
      if (message.type() !== 'error') return
      const text = message.text()
      if (text.includes('net::ERR_FAILED') || text.includes('net::ERR_ABORTED')) return
      if (/Failed to load resource: the server responded with a status of 40[49]/.test(text)) return
      consoleErrors.push(text.slice(0, 300))
    })
    await page.goto(`${serverOrigin}/student/home`)
    await page.locator('.course-shell').waitFor()
    await fn({ page, fixture, context, origin: serverOrigin, width })
    assert.deepEqual(pageErrors, [], '页面运行时异常')
    assert.deepEqual(consoleErrors, [], '控制台错误')
    assert.deepEqual(fixture.state.unexpected, [], '存在未模拟接口或模拟异常')
    const counts = fixture.externalCounts()
    assert.equal(counts.unexpected, 0, '存在非预期外部请求')
    record.externalBlocked = counts.total
    record.externalInjected = counts.injected
    record.externalUnexpected = counts.unexpected
    record.unexpectedRequests = fixture.state.unexpected.length
    record.pageErrors = pageErrors.length
    record.consoleErrors = consoleErrors.length
    console.log(`PASS ${label} externalBlocked=${counts.total} externalInjected=${counts.injected} unexpected=${fixture.state.unexpected.length}`)
  } catch (error) {
    record.status = 'fail'
    record.error = error?.stack || String(error)
    const counts = fixture.externalCounts()
    record.externalBlocked = counts.total
    record.externalInjected = counts.injected
    record.externalUnexpected = counts.unexpected
    record.unexpectedRequests = fixture.state.unexpected.length
    record.pageErrors = pageErrors.length
    record.consoleErrors = consoleErrors.length
    if (fixture.state.unexpected.length) record.unexpectedSample = fixture.state.unexpected.slice(0, 5)
    if (consoleErrors.length) record.consoleErrorSample = consoleErrors.slice(0, 5)
    if (page && !page.isClosed()) {
      await page.screenshot({
        path: join(evidenceDir, `${label.replace(/@/g, '-')}-fail.png`),
        fullPage: true,
      }).catch(() => {})
    }
    console.error(`FAIL ${label}:`, error?.stack || error)
  } finally {
    await context.close().catch(() => {})
  }
  results.push(record)
  appendFileSync(resultsPath, `${JSON.stringify(record)}\n`)
  return record
}

async function freePort() {
  return await new Promise((done, fail) => {
    const probe = createNetServer()
    probe.once('error', fail)
    probe.listen(0, '127.0.0.1', () => {
      const address = probe.address()
      const port = typeof address === 'object' && address ? address.port : 0
      probe.close(error => error ? fail(error) : done(port))
    })
  })
}

let serverOrigin = ''
try {
  const port = await freePort()
  assert.ok(port > 0, '获取随机本机端口')
  server = await createServer({
    configFile: false, envFile: false,
    cacheDir,
    resolve: { alias: { '@': resolve('src') } },
    server: {
      host: '127.0.0.1', port, strictPort: true,
      // 共享依赖位于工作树外，仅额外允许项目实际使用的字体目录。
      fs: { strict: true, allow: [resolve('.'), cacheDir, realpathSync('node_modules/@fontsource/inconsolata/files')] },
    },
    plugins: [vue()],
  })
  await server.listen()
  serverOrigin = server.resolvedUrls.local[0].replace(/\/$/, '')
  const resolved = new URL(serverOrigin)
  assert.equal(resolved.hostname, '127.0.0.1', '只使用回环地址')
  assert.equal(resolved.port, String(port), '使用随机回环端口')
  console.log('origin:', serverOrigin)
  console.log('evidence:', evidenceDir)
  browser = await chromium.launch({
    channel: 'chrome',
    chromiumSandbox: true,
    args: ['--disable-extensions', '--disable-component-extensions-with-background-pages'],
  })

  const scenarios = [
    { entry: 'workspace', fn: workspaceScenario },
    { entry: 'wrong', fn: wrongScenario },
    { entry: 'diagnosis', fn: diagnosisScenario },
    { entry: 'material', fn: materialScenario },
    {
      entry: 'workspace-late',
      seed: fixture => {
        fixture.seedWorkspaceApp('app-w1', SYNTHETIC.workspace.turnId, '双栈应用', 2)
        fixture.seedWorkspaceApp('app-w2', SYNTHETIC.workspace.targetTurnId, '循环队列应用', 2)
      },
      fn: workspaceLateResponseScenario,
    },
  ]

  for (const width of [390, 768, 1366]) {
    for (const scenario of scenarios) {
      await runCase({ width, entry: scenario.entry, seed: scenario.seed, fn: scenario.fn })
    }
  }

  const failures = results.filter(item => item.status !== 'pass')
  const summary = {
    total: results.length,
    passed: results.length - failures.length,
    failed: failures.length,
    resultsPath,
    failures: failures.map(item => ({ width: item.width, entry: item.entry, error: item.error?.split('\n')[0] })),
  }
  console.log('SUMMARY', JSON.stringify(summary, null, 2))
  if (failures.length) {
    throw new Error(`四入口宿主回归失败 ${failures.length} 项：${summary.failures.map(item => `${item.entry}@${item.width}`).join('、')}`)
  }
} finally {
  await browser?.close().catch(() => {})
  await server?.close().catch(() => {})
  rmSync(cacheDir, { recursive: true, force: true })
}
