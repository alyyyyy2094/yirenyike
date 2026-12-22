/**
 * 四入口业务宿主页面导航步骤。
 *
 * 本模块只做用户可见的页面导航、弹窗选择和实验根定位，不注册网络模拟、
 * 不注入应用状态，也不依赖固定账号。主控接入真实服务时可直接复用这些函数：
 * 传入 Playwright page 与界面上的合成定位文本，返回对应实验的 .lab 根定位器。
 */

function escapeRegExp(value) {
  return String(value).replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

/** 点击学生端可见导航（桌面侧栏或移动端抽屉）。 */
export async function clickStudentNavigation(page, label) {
  const menuButton = page.getByRole('button', { name: '打开导航', exact: true })
  if (await menuButton.isVisible().catch(() => false)) {
    await menuButton.click()
    const dialog = page.locator('#student-nav-dialog')
    await dialog.getByRole('link', { name: label, exact: true }).click()
    return
  }
  const rail = page.locator('.desktop-rail')
  await rail.getByRole('link', { name: label, exact: true }).click()
}

/**
 * 进入学习工作台，并通过“对话历史”选择指定标题的对话。
 * 返回对话日志区域定位器，供后续定位具体消息。
 */
export async function openWorkspaceConversation(page, params = {}) {
  const { conversationTitle, conversationIndex = 0 } = params
  if (!conversationTitle) throw new Error('缺少 conversationTitle 定位参数')
  await clickStudentNavigation(page, '学习工作台')
  await page.getByRole('button', { name: '对话历史', exact: true }).click()
  const dialog = page.getByRole('dialog', { name: '对话历史' })
  await dialog.waitFor()
  const row = dialog.locator('button.chat-history-select')
    .filter({ hasText: conversationTitle })
    .nth(conversationIndex)
  await row.waitFor()
  await row.click()
  await dialog.waitFor({ state: 'hidden' })
  const log = page.locator('.runtime-chat-log')
  await log.waitFor()
  return log
}

/**
 * 进入工作台并定位指定助手消息内的实验根。
 * params: { conversationTitle, messageText, messageIndex? }
 */
export async function navigateWorkspaceExperiment(page, params = {}) {
  const { messageText, messageIndex = 0 } = params
  if (!messageText) throw new Error('缺少 messageText 定位参数')
  await openWorkspaceConversation(page, params)
  const message = page.locator('.runtime-chat-message.assistant')
    .filter({ hasText: messageText })
    .nth(messageIndex)
  await message.waitFor()
  const lab = message.locator('.lab')
  await lab.waitFor()
  return lab
}

/** 进入题目练习并切到“做题记录”标签页，返回记录面板定位器。 */
export async function openWrongRecordsPanel(page) {
  await clickStudentNavigation(page, '题目练习')
  await page.getByRole('button', { name: '做题记录', exact: true }).click()
  const panel = page.locator('.right-col')
  await panel.waitFor()
  await panel.locator('.record-item').first().waitFor()
  return panel
}

/**
 * 进入题目练习 → 做题记录，定位指定题干记录里的实验根。
 * params: { recordStem, recordIndex? }
 */
export async function navigateWrongRecordsExperiment(page, params = {}) {
  const { recordStem, recordIndex = 0 } = params
  if (!recordStem) throw new Error('缺少 recordStem 定位参数')
  const panel = await openWrongRecordsPanel(page)
  const item = panel.locator('.record-item')
    .filter({ hasText: recordStem })
    .nth(recordIndex)
  await item.waitFor()
  const lab = item.locator('.lab')
  await lab.waitFor()
  return lab
}

/** 进入学习资料 → 我的资料，返回资料列表页容器。 */
export async function openMaterialsPage(page) {
  await clickStudentNavigation(page, '学习资料')
  await page.getByRole('button', { name: '我的资料', exact: true }).click()
  const row = page.locator('.preview-row')
    .filter({ has: page.getByRole('button', { name: '查看原文', exact: true }) })
    .first()
  await row.waitFor()
  return page.locator('.panel-body').filter({ has: page.locator('.preview-row') }).first()
}

/**
 * 进入我的资料，打开指定文件名（可按出现序号消歧）的原文预览，
 * 返回预览区域内的实验根。params: { filename, occurrence? }
 */
export async function navigateMaterialExperiment(page, params = {}) {
  const { filename, occurrence = 0 } = params
  if (!filename) throw new Error('缺少 filename 定位参数')
  await openMaterialsPage(page)
  const row = page.locator('.preview-row')
    .filter({ hasText: filename })
    .filter({ has: page.getByRole('button', { name: '查看原文', exact: true }) })
    .nth(occurrence)
  await row.waitFor()
  await row.getByRole('button', { name: '查看原文', exact: true }).click()
  const section = page.locator('section.section').filter({ has: page.locator('.md-card') }).first()
  await section.locator('.md-card').waitFor()
  const lab = section.locator('.lab')
  await lab.waitFor()
  return lab
}

/**
 * 若工作台当前处于普通模式而顶部提示可切回任务模式，则点击可见按钮切回。
 * 重载或刚打开历史任务时模式按钮可能稍后才渲染，先短等待再判定，避免误判已处于任务模式。
 */
export async function ensureWorkspaceTaskMode(page) {
  const normalMode = page.getByRole('button', { name: '普通模式', exact: true })
  const taskMode = page.getByRole('button', { name: '任务模式', exact: true })
  const deadline = Date.now() + 6000
  while (Date.now() < deadline) {
    if (await taskMode.isVisible().catch(() => false)) return
    if (await normalMode.isVisible().catch(() => false)) {
      await normalMode.click()
      await taskMode.waitFor({ state: 'visible', timeout: 5000 }).catch(() => {})
      return
    }
    await page.waitForTimeout(100)
  }
}

/**
 * 进入学习工作台 → 任务历史 → 打开指定目标的任务 → 查看作答诊断，
 * 返回诊断抽屉定位器。params: { runGoal }
 */
export async function openDiagnosisDrawer(page, params = {}) {
  const { runGoal } = params
  if (!runGoal) throw new Error('缺少 runGoal 定位参数')
  await clickStudentNavigation(page, '学习工作台')
  await page.getByRole('button', { name: /任务历史/ }).click()
  const history = page.getByRole('dialog', { name: '历史学习任务' })
  await history.waitFor()
  const taskButton = history.locator('button.ws-task-main').filter({ hasText: runGoal }).first()
  await taskButton.waitFor()
  await taskButton.click()
  await history.waitFor({ state: 'hidden' })
  await ensureWorkspaceTaskMode(page)
  const diagnoseButton = page.getByRole('button', { name: '查看诊断', exact: true }).first()
  await diagnoseButton.waitFor()
  await diagnoseButton.click()
  const drawer = page.getByRole('dialog', { name: '作答诊断' })
  await drawer.waitFor()
  return drawer
}

/**
 * 进入工作台诊断抽屉并定位指定诊断记录内的实验根。
 * params: { runGoal, diagnosisSummary?, diagnosisIndex? }
 */
export async function navigateDiagnosisExperiment(page, params = {}) {
  const { diagnosisSummary, diagnosisIndex = 0 } = params
  const drawer = await openDiagnosisDrawer(page, params)
  const article = diagnosisSummary
    ? drawer.locator('article.diagnosis-record').filter({ hasText: diagnosisSummary }).nth(diagnosisIndex)
    : drawer.locator('article.diagnosis-record').filter({ has: page.locator('.lab') }).nth(diagnosisIndex)
  await article.waitFor()
  const lab = article.locator('.lab')
  await lab.waitFor()
  return lab
}

export { escapeRegExp }
