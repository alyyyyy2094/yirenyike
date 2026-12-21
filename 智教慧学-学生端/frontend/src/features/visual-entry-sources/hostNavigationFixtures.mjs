/**
 * W12-C 四入口业务宿主导航回归的合成夹具与离线接口模拟。
 *
 * 只使用合成账号、合成页面文本和合成制品；不读取真实学生数据、密钥、
 * 业务库或外部模型。所有接口响应均在内存生成，禁止代理到任何现有服务。
 */

export const TOKEN_1 = 'x.eyJzdWIiOiIxIn0.x'
export const TOKEN_2 = 'y.eyJzdWIiOiIyIn0.y'

export const STATE_SCHEMA = 'host.navigation.v1'

export const ARTIFACT_HTML = `<div>
  <p>实验计数：<span id="label">0</span></p>
  <button id="inc" type="button">加一</button>
  <output id="ack" role="status"></output>
</div>
<script>
  let count = 0
  const label = document.getElementById('label')
  const ack = document.getElementById('ack')
  const render = () => { label.textContent = String(count) }
  document.getElementById('inc').onclick = () => {
    count += 1
    render()
    LearningUI.stateChanged({ count })
  }
  LearningUI.on('restore', snapshot => {
    count = Number(snapshot && snapshot.count) || 0
    render()
  })
  LearningUI.on('saveAck', payload => {
    ack.textContent = 'saved:r' + payload.revision
  })
  render()
  ack.dataset.ready = '1'
</script>`

export const SYNTHETIC = {
  courseId: 1,
  courseName: '数据结构',
  conversationId: 'chat-nav-1',
  conversationTitle: '共享栈导航对话',
  workspace: {
    messageText: '这是双向栈实验。',
    turnId: 'turn-nav-1',
    userMessage: '给我演示一下双向栈。',
    selection: '双向栈',
    targetMessageText: '这是循环队列实验。',
    targetTurnId: 'turn-nav-2',
  },
  wrong: {
    recordId: 101,
    recordStem: '栈的次序列题',
    skippedId: 102,
    skippedStem: '跳过的题',
    secondId: 103,
    secondStem: '队列入队边界题',
    emptyId: 104,
    emptyStem: '空答案题',
  },
  diagnosis: {
    runId: '11111111-1111-4111-8111-111111111111',
    activityId: '22222222-2222-4222-8222-222222222222',
    attemptId: '33333333-3333-4333-8333-333333333333',
    evidenceId: '44444444-4444-4444-8444-444444444444',
    emptyId: '55555555-5555-4555-8555-555555555555',
    failedId: '66666666-6666-4666-8666-666666666666',
    pendingId: '77777777-7777-4777-8777-777777777777',
    runGoal: '共享栈导航任务',
    summary: '入栈边界错误',
    emptyMessage: '这次诊断没有可用于生成实验的有效证据，不会自动发起实验。',
  },
  material: {
    id: 61,
    filename: '栈讲义.md',
    selection: '先进后出',
    sameNameFirstId: 60,
    sameNameSecondId: 62,
    sameName: '同名讲义.md',
    emptyId: 63,
    emptyFile: '空资料.md',
    binaryId: 64,
    binaryFile: '扫描件.pdf',
  },
  editInstruction: '增加一次计数',
  reaskQuestion: '按目前状态，计数是多少？',
}

const NOW = '2026-12-20T00:00:00Z'

const COURSE = {
  course_id: 1,
  course_name: '数据结构',
  kg_id: 1,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
}

const CATALOG = {
  course_id: 1,
  course_name: '数据结构',
  catalog_version: 1,
  scope: 'binary_tree.inorder',
  scope_label: '数据结构',
  completion_policy: { required_distinct_new_variants: 2, require_unassisted: true },
}

const CONVERSATION = {
  id: SYNTHETIC.conversationId,
  course_id: 1,
  title: SYNTHETIC.conversationTitle,
  revision: 10,
  archived_at: null,
  created_at: NOW,
  updated_at: NOW,
}

function snapshotFor(turnId, text) {
  return {
    conversation_id: SYNTHETIC.conversationId,
    turn_id: turnId,
    course_id: 1,
    status: 'finished',
    revision: 1,
    generation: 0,
    execution_id: null,
    wait: null,
    artifacts: [],
    last_event_seq: 0,
    event_floor: 0,
    error: null,
    result: { response_text: text },
    cancel_requested: false,
    created_at: NOW,
    updated_at: NOW,
    teaching_state_version: 0,
    strategy: null,
    hypotheses: [],
    budget: {},
    expert_calls: [],
  }
}

function buildTurns() {
  const rows = [
    {
      turn_id: SYNTHETIC.workspace.turnId,
      message: SYNTHETIC.workspace.userMessage,
      text: SYNTHETIC.workspace.messageText,
    },
    {
      turn_id: SYNTHETIC.workspace.targetTurnId,
      message: '来个循环队列的流程图。',
      text: SYNTHETIC.workspace.targetMessageText,
    },
  ]
  // 接口按最新在前返回，前端恢复消息时会反向展开为时间正序。
  return rows.reverse().map(row => ({
    conversation_id: SYNTHETIC.conversationId,
    turn_id: row.turn_id,
    status: 'finished',
    kind: 'auto',
    message: row.message,
    capability: 'tutor',
    revision: 10,
    created_at: NOW,
    updated_at: NOW,
    last_event_seq: 0,
    wait_id: null,
    snapshot: snapshotFor(row.turn_id, row.text),
  }))
}

function initialRun() {
  return {
    id: SYNTHETIC.diagnosis.runId,
    course_id: 1,
    goal: SYNTHETIC.diagnosis.runGoal,
    scope: 'stack.sequence',
    minutes: 20,
    version: 1,
    status: 'active',
    phase: 'practice',
    gaps: [],
    created_at: NOW,
    updated_at: NOW,
    planning_requests: 1,
    completion_policy: {
      required_distinct_new_variants: 2,
      require_unassisted: true,
      completion_mode: 'verified',
    },
    current_activity_id: SYNTHETIC.diagnosis.activityId,
    independent_passed: 0,
    source: null,
    confirmed_goal: null,
    proposal: null,
    learning_outcome: null,
    verification_checks: null,
    quick_partition_checks: null,
    explanation: null,
    next_activity_mode: 'practice',
    agent_budget: {
      unlimited: false,
      limit: 10,
      reserved: 0,
      remaining: 5,
      roles: { diagnosis: 2, planning: 2, tutor: 4 },
      role_limits: { diagnosis: 4, planning: 4, tutor: 8 },
    },
    tutoring_budget: null,
    activities: [
      {
        id: SYNTHETIC.diagnosis.activityId,
        position: 1,
        mode: 'practice',
        status: 'in_progress',
        title: '栈的次序练习',
        resource_version: 'v1',
        answer_format: null,
        diagnostic_check: null,
        checkpoint_method: null,
        verification_form: null,
        verification_slot: null,
        quick_verification_form: null,
        attempt: {
          id: SYNTHETIC.diagnosis.attemptId,
          activity_id: SYNTHETIC.diagnosis.activityId,
          status: 'synced',
          answer_saved: true,
          correct: false,
          assisted: false,
          effects: { answer_saved: 'success', mastery: 'success' },
        },
      },
    ],
    diagnoses: [
      {
        id: SYNTHETIC.diagnosis.evidenceId,
        attempt_id: SYNTHETIC.diagnosis.attemptId,
        status: 'completed',
        error_code: null,
        created_at: NOW,
        finished_at: NOW,
        result: {
          status: 'completed',
          summary: SYNTHETIC.diagnosis.summary,
          observations: [
            { evidence_id: 'e1', answer: 'B', reference_answer: 'A', correct: false, assisted: false },
          ],
          hypotheses: [],
          verification_needs: [],
          suggestion: '先核对入栈边界',
          model: 'fixture',
        },
      },
      {
        id: SYNTHETIC.diagnosis.emptyId,
        attempt_id: SYNTHETIC.diagnosis.attemptId,
        status: 'completed',
        error_code: null,
        created_at: NOW,
        finished_at: NOW,
        result: {
          summary: '  ',
          observations: [{}],
          hypotheses: {},
          teaching: {},
          verification_needs: [],
          suggestion: '',
        },
      },
      {
        id: SYNTHETIC.diagnosis.failedId,
        attempt_id: SYNTHETIC.diagnosis.attemptId,
        status: 'failed',
        error_code: 'fixture_failed',
        created_at: NOW,
        finished_at: NOW,
        result: null,
      },
    ],
    tutorings: [],
    decisions: [],
  }
}

function initialWrongRecords() {
  return [
    {
      do_id: SYNTHETIC.wrong.recordId,
      question_id: 1,
      question_description: SYNTHETIC.wrong.recordStem,
      do_stu_answer: 'B',
      do_isTrue: false,
      do_score: 2,
      kg_node_name: '栈的次序',
      created_at: NOW,
    },
    {
      do_id: SYNTHETIC.wrong.secondId,
      question_id: 2,
      question_description: SYNTHETIC.wrong.secondStem,
      do_stu_answer: 'C',
      do_isTrue: false,
      do_score: 1,
      kg_node_name: '队列入队',
      created_at: NOW,
    },
    {
      do_id: SYNTHETIC.wrong.skippedId,
      question_id: 3,
      question_description: SYNTHETIC.wrong.skippedStem,
      do_stu_answer: '__skipped__',
      do_isTrue: null,
      do_score: null,
      created_at: NOW,
    },
    {
      do_id: SYNTHETIC.wrong.emptyId,
      question_id: 4,
      question_description: SYNTHETIC.wrong.emptyStem,
      do_stu_answer: '   ',
      do_isTrue: false,
      do_score: 0,
      created_at: NOW,
    },
  ]
}

function initialGraphData() {
  return {
    nodes: [
      { id: 'ch1', name: '第一章 线性表', type: 'Chapter', description: '', degree: 2 },
      { id: 'kp1', name: '栈的次序', type: 'KnowledgePoint', description: '', degree: 1 },
      { id: 'kp2', name: '队列入队', type: 'KnowledgePoint', description: '', degree: 1 },
    ],
    edges: [
      { source: 'ch1', target: 'kp1', relationship_name: '包含' },
      { source: 'ch1', target: 'kp2', relationship_name: '包含' },
    ],
    stats: { total_nodes: 3, total_edges: 2, node_types: { Chapter: 1, KnowledgePoint: 2 } },
  }
}

function initialMaterialItems() {
  return [
    { id: 60, kg_graph_id: 1, filename: SYNTHETIC.material.sameName, has_content: true, created_at: NOW, attached_count: 0, pending_attachment_count: 0 },
    { id: SYNTHETIC.material.id, kg_graph_id: 1, filename: SYNTHETIC.material.filename, has_content: true, created_at: NOW, attached_count: 0, pending_attachment_count: 0 },
    { id: 62, kg_graph_id: 1, filename: SYNTHETIC.material.sameName, has_content: true, created_at: NOW, attached_count: 0, pending_attachment_count: 0 },
    { id: SYNTHETIC.material.emptyId, kg_graph_id: 1, filename: SYNTHETIC.material.emptyFile, has_content: true, created_at: NOW, attached_count: 0, pending_attachment_count: 0 },
    { id: SYNTHETIC.material.binaryId, kg_graph_id: 1, filename: SYNTHETIC.material.binaryFile, has_content: false, created_at: NOW, attached_count: 0, pending_attachment_count: 0 },
  ]
}

function initialMaterialDetails() {
  return {
    60: { id: 60, filename: SYNTHETIC.material.sameName, has_content: true, content: '# 同名一\n先进后出。' },
    61: { id: 61, filename: SYNTHETIC.material.filename, has_content: true, content: '# 栈\n先进后出，后进先出。' },
    62: { id: 62, filename: SYNTHETIC.material.sameName, has_content: true, content: '# 同名二\n先进先出。' },
    63: { id: 63, filename: SYNTHETIC.material.emptyFile, has_content: true, content: '   ' },
  }
}

function clone(value) {
  return value === undefined ? undefined : JSON.parse(JSON.stringify(value))
}

function appTitle(kind) {
  return {
    workspace: '共享栈工作台实验',
    wrong: '错题纠错实验',
    diagnosis: '诊断补救实验',
    material: '资料交互实验',
  }[kind] || '交互实验'
}

export function createHostNavigationFixture(options = {}) {
  const token1 = options.token1 ?? TOKEN_1
  const token2 = options.token2 ?? TOKEN_2
  const state = {
    externalRequests: [],
    requestLog: [],
    unexpected: [],
    jobPosts: [],
    jobs: [],
    jobsByRequest: new Map(),
    statePuts: [],
    explains: [],
    favorites: [],
    restores: [],
    apps: new Map(),
    materialItems: initialMaterialItems(),
    materialDetails: initialMaterialDetails(),
    deletedMaterials: new Set(),
    prefs: { trigger: 'smart', complexity: 'standard', layout: 'inline', code: 'auto', motion: 'normal' },
    run: initialRun(),
    conversations: [clone(CONVERSATION)],
    turnRows: buildTurns(),
    wrongRecords: initialWrongRecords(),
    graphData: initialGraphData(),
    holds: { detail: [], jobPost: [], material: [] },
    seq: { app: 0, job: 0 },
  }

  function createHold(extra) {
    let arrivedResolve
    let releaseResolve
    const arrived = new Promise(resolve => { arrivedResolve = resolve })
    const gate = new Promise(resolve => { releaseResolve = resolve })
    return {
      ...extra,
      arrived,
      gate,
      arrivedResolve,
      release: () => releaseResolve(),
    }
  }

  function holdNextDetail(appId, version) {
    const hold = createHold({ appId, version })
    state.holds.detail.push(hold)
    return { arrived: hold.arrived, release: hold.release }
  }

  function holdNextJobPost(match) {
    const hold = createHold({ match })
    state.holds.jobPost.push(hold)
    return { arrived: hold.arrived, release: hold.release }
  }

  function holdNextMaterial(materialId) {
    const hold = createHold({ materialId })
    state.holds.material.push(hold)
    return { arrived: hold.arrived, release: hold.release }
  }

  function addApp(appId, source, title, versionSpecs) {
    const versions = new Map()
    let head = 0
    for (const spec of versionSpecs) {
      const version = spec.version
      head = Math.max(head, version)
      versions.set(version, {
        version,
        parent: spec.parent ?? (version > 1 ? version - 1 : null),
        title: spec.title ?? title,
        instruction: spec.instruction ?? '',
        favorite: false,
        created: spec.created ?? version,
        artifact: {
          runtime_version: '2',
          state_schema: STATE_SCHEMA,
          html: ARTIFACT_HTML,
        },
        verification: { tested: ['操作计数与恢复'], checks: [], data_policy: 'illustrative' },
        state: spec.state ? clone(spec.state) : null,
      })
    }
    const app = {
      id: appId,
      source: clone(source),
      title,
      head,
      favorite: null,
      versions,
    }
    state.apps.set(appId, app)
    return app
  }

  function seedWorkspaceApp(appId, sourceTurn, title, version = 2) {
    const specs = []
    for (let index = 1; index <= version; index += 1) {
      specs.push({
        version: index,
        state: index === version ? { schema: STATE_SCHEMA, revision: 1, last_seq: 0, snapshot: { count: 0 } } : null,
      })
    }
    return addApp(appId, { kind: 'workspace', id: sourceTurn }, title, specs)
  }

  function appDetail(app, version) {
    const record = app?.versions.get(version)
    if (!app || !record) return null
    return {
      app_id: app.id,
      version: record.version,
      head_version: app.head,
      parent: record.parent ?? null,
      source: clone(app.source),
      title: record.title,
      instruction: record.instruction || '',
      favorite: app.favorite === record.version,
      verification: clone(record.verification),
      created: record.created,
      artifact: clone(record.artifact),
      state: record.state ? clone(record.state) : null,
    }
  }

  function appSummary(app, version) {
    const detail = appDetail(app, version)
    if (!detail) return null
    delete detail.artifact
    delete detail.state
    return detail
  }

  function publishJob(body) {
    const existing = state.jobsByRequest.get(body.request_id)
    if (existing) {
      if (JSON.stringify(existing.body) !== JSON.stringify(body)) {
        return { error: 409, detail: '请求编号已被使用' }
      }
      return { job: existing, duplicate: true }
    }
    let slot
    if (body.mode === 'edit') {
      const app = state.apps.get(body.app_id)
      if (!app) return { error: 404, detail: '应用不可用' }
      if (app.source.kind !== body.source.kind || app.source.id !== body.source.id) {
        return { error: 409, detail: '来源或版本冲突' }
      }
      if (body.base_version !== app.head) return { error: 409, detail: '来源或版本冲突' }
      const base = app.versions.get(body.base_version)
      if (!base) return { error: 409, detail: '版本不可用' }
      const revision = base.state?.revision ?? 0
      if (body.state_revision !== revision) return { error: 409, detail: '状态冲突' }
      const version = app.head + 1
      app.versions.set(version, {
        version,
        parent: base.version,
        title: base.title,
        instruction: body.instruction || '',
        favorite: false,
        created: version,
        artifact: clone(base.artifact),
        verification: clone(base.verification),
        state: null,
      })
      app.head = version
      slot = { slot_id: `slot-${app.id}-${version}`, status: 'ready', app_id: app.id, version }
    } else {
      const id = `app-${++state.seq.app}`
      const title = appTitle(body.source.kind)
      const app = addApp(id, body.source, title, [{
        version: 1,
        state: null,
        instruction: body.instruction || '',
      }])
      slot = { slot_id: `slot-${app.id}-1`, status: 'ready', app_id: app.id, version: 1 }
    }
    const jobId = `job-${++state.seq.job}`
    const snapshot = {
      job_id: jobId,
      status: 'ready',
      slots: [slot],
      cursor: 1,
      sequence: 1,
      code: null,
      clarification: null,
    }
    const job = { id: jobId, body: clone(body), snapshot }
    state.jobs.push(job)
    state.jobsByRequest.set(body.request_id, job)
    return { job, snapshot }
  }

  async function waitHold(queue, predicate) {
    const index = queue.findIndex(predicate)
    if (index < 0) return
    const hold = queue.splice(index, 1)[0]
    hold.arrivedResolve()
    await hold.gate
  }

  async function handleApi(route, url, req, body, token) {
    const path = url.pathname
    const method = req.method()
    const json = (data, status = 200) => route.fulfill({ status, json: data })
    if (token !== token1 && token !== token2) {
      state.unexpected.push({ method, path, reason: '缺少有效合成身份' })
      return json({ detail: '未登录' }, 401)
    }
    const primary = token === token1

    // 基础壳与登录态接口
    if (path === '/api/preferences' && method === 'GET') {
      return json({ process_recording_enabled: true })
    }
    if (path === '/api/ocr/limits' && method === 'GET') {
      return json({ max_file_mb: 10, max_files: 5, max_total_mb: 50, pdf_batch_pages: 20 })
    }
    if (path === '/api/auth/me' && method === 'GET') {
      return json(primary
        ? { id: 1, user_type: 'student', name: '合成学生一', email: null, gender: null, stu_level: null }
        : { id: 2, user_type: 'student', name: '合成学生二', email: null, gender: null, stu_level: null })
    }
    if (path === '/api/learning/time-log' && method === 'POST') {
      return json({ recorded: Array.isArray(body?.logs) ? body.logs.length : 0 })
    }
    if (path === '/api/learning/process-events' && method === 'POST') {
      return json({ recorded: 1 })
    }

    if (!primary) {
      // 切号后的第二账号：只返回本账号的空壳，不返回旧账号任何来源或实验数据。
      if (method === 'GET') {
        if (path === '/api/practice/courses') return json([COURSE])
        if (path === '/api/practice/question-status') return json({ status: {} })
        if (path === '/api/operation/status') return json({ total: 0, right: 0, wrong: 0, untouched: 0, per_question: {} })
        if (path === '/api/practice/wrong-records/grouped') return json({})
        if (path === '/api/knowledge/graphs') return json([])
        if (path === '/api/materials') return json({ total: 0, items: [] })
        if (path === '/api/learning/workspace/runtime/rollout') return json({ formal_command_version: 'p3', drain_enabled: false })
        if (path === '/api/learning/workspace/runtime/conversations' || path === '/api/learning/workspace/runtime/turns') return json([])
      }
      if (path === '/api/learning/calendar' && method === 'GET') {
        return json({ start_date: '2026-01-01', today: '2026-01-02', days: [], streak: 0 })
      }
      if (path === '/api/learning/weekly' && method === 'GET') {
        return json({
          week_start: '2026-01-01',
          this_week: { answered: 0, correct: 0, mastered_nodes: 0, stuck_resolved: 0, review_done: 0, minutes: 0 },
          last_week: { answered: 0, correct: 0, mastered_nodes: 0, stuck_resolved: 0, review_done: 0, minutes: 0 },
        })
      }
      if (path === '/api/learning/catalogs' && method === 'GET') return json([CATALOG])
      if (path === '/api/learning/runs' && method === 'GET') return json([])
      if (path === '/api/learning/study-plans/current' && method === 'GET') {
        return json({ status: 'none', message: '', current: null, draft: null })
      }
      if (path === '/api/learning/learning-spine' && method === 'GET') {
        return json({
          status: 'rejected', message: '合成账号二', course_id: 1, course_name: SYNTHETIC.courseName,
          captured_at: NOW, evidence_version: 'v1', goal: {}, plan: {}, task: {}, primary_action: null,
          review_due: 0, next: null, why: [], note: '',
          metacognition: { before: '', during: '', after: '', question_quality: '' },
        })
      }
      if (path === '/api/learning/courses/status' && method === 'POST') {
        return json({
          status: 'rejected', message: '合成账号二', course_id: 1, course_name: SYNTHETIC.courseName,
          captured_at: NOW, evidence_version: 'v1', window_days: 30,
          learner: {}, sources: [], chapters: [], conclusions: [], suggestions: [], next_step: null,
          route_version: 'v1',
        })
      }
      if (path.startsWith('/api/visual-apps') || path.startsWith('/api/materials') || path.startsWith('/api/learning/')) {
        return json({ detail: '无权访问' }, 404)
      }
      state.unexpected.push({ method, path, reason: '第二账号未模拟接口' })
      return json({ detail: '未模拟' }, 404)
    }

    // 首页与课程壳
    if (path === '/api/practice/courses' && method === 'GET') return json([COURSE])
    if (path === '/api/practice/question-status' && method === 'GET') return json({ status: {} })
    if (path === '/api/operation/status' && method === 'GET') {
      return json({ total: 0, right: 0, wrong: 0, untouched: 0, per_question: {} })
    }
    if (path === '/api/learning/catalogs' && method === 'GET') return json([CATALOG])
    if (path === '/api/learning/courses/status' && method === 'POST') {
      return json({
        status: 'rejected', message: '合成首页', course_id: 1, course_name: SYNTHETIC.courseName,
        captured_at: NOW, evidence_version: 'v1', window_days: 30,
        learner: {}, sources: [], chapters: [], conclusions: [], suggestions: [], next_step: null,
        route_version: 'v1',
      })
    }
    if (path === '/api/learning/study-plans/current' && method === 'GET') {
      return json({ status: 'none', message: '', current: null, draft: null })
    }
    if (path === '/api/learning/learning-spine' && method === 'GET') {
      return json({
        status: 'rejected', message: '合成首页', course_id: 1, course_name: SYNTHETIC.courseName,
        captured_at: NOW, evidence_version: 'v1', goal: {}, plan: {}, task: {}, primary_action: null,
        review_due: 0, next: null, why: [], note: '',
        metacognition: { before: '', during: '', after: '', question_quality: '' },
      })
    }
    if (path === '/api/learning/calendar' && method === 'GET') {
      return json({ start_date: '2026-01-01', today: '2026-01-02', days: [], streak: 0 })
    }
    if (path === '/api/learning/weekly' && method === 'GET') {
      return json({
        week_start: '2026-01-01',
        this_week: { answered: 0, correct: 0, mastered_nodes: 0, stuck_resolved: 0, review_done: 0, minutes: 0 },
        last_week: { answered: 0, correct: 0, mastered_nodes: 0, stuck_resolved: 0, review_done: 0, minutes: 0 },
      })
    }
    if (path === '/api/learning/evidence/snapshot' && method === 'GET') {
      return json({ facts: [], hypotheses: [], unknowns: [], counts: {} })
    }
    if (path === '/api/learning/reflections' && method === 'GET') {
      return json({ course_id: 1, items: [], total: 0 })
    }

    // 学习任务与诊断
    if (path === '/api/learning/runs' && method === 'GET') {
      if (url.searchParams.get('resumable') === 'true') return json([])
      return json([clone(state.run)])
    }
    if (path === `/api/learning/runs/${SYNTHETIC.diagnosis.runId}` && method === 'GET') {
      return json(clone(state.run))
    }
    if (path === `/api/learning/attempts/${SYNTHETIC.diagnosis.attemptId}/diagnose` && method === 'POST') {
      state.run = {
        ...clone(state.run),
        version: state.run.version + 1,
        updated_at: new Date().toISOString(),
      }
      if (!state.run.diagnoses.some(item => item.id === SYNTHETIC.diagnosis.pendingId)) {
        state.run.diagnoses.push({
          id: SYNTHETIC.diagnosis.pendingId,
          attempt_id: SYNTHETIC.diagnosis.attemptId,
          status: 'pending',
          error_code: null,
          created_at: new Date().toISOString(),
          finished_at: null,
          result: null,
        })
      }
      return json(clone(state.run))
    }

    // 工作台对话与回合
    if (path === '/api/learning/workspace/runtime/rollout' && method === 'GET') {
      return json({ formal_command_version: 'p3', drain_enabled: false })
    }
    if (path === '/api/learning/workspace/runtime/conversations' && method === 'GET') {
      return json(clone(state.conversations))
    }
    const conversationMatch = path.match(/^\/api\/learning\/workspace\/runtime\/conversations\/([^/]+)$/)
    if (conversationMatch && method === 'GET') {
      const id = decodeURIComponent(conversationMatch[1])
      const row = state.conversations.find(item => item.id === id)
      return row ? json(clone(row)) : json({ detail: '对话不存在' }, 404)
    }
    if (path === '/api/learning/workspace/runtime/turns' && method === 'GET') {
      return json(clone(state.turnRows))
    }
    const turnMatch = path.match(/^\/api\/learning\/workspace\/runtime\/turns\/([^/]+)$/)
    if (turnMatch && method === 'GET') {
      const id = decodeURIComponent(turnMatch[1])
      const row = state.turnRows.find(item => item.turn_id === id)
      return row ? json(clone(row.snapshot)) : json({ detail: '回合不可用' }, 404)
    }

    // 错题记录与图谱章节
    if (path === '/api/practice/wrong-records/grouped' && method === 'GET') {
      return json({ 1: { course_name: SYNTHETIC.courseName, records: clone(state.wrongRecords) } })
    }
    if (path === '/api/knowledge/graphs' && method === 'GET') {
      return json([{
        id: 1,
        graph_name: 'data_structures_nav',
        original_filename: 'datastructures.md',
        course_id: 1,
        node_count: 3,
        edge_count: 2,
        chunk_count: 0,
        status: 'completed',
        scope: 'base',
        is_public: true,
        quality_report: null,
        created_at: NOW,
      }])
    }
    if (path === '/api/kg/graph/data' && method === 'GET') {
      return json(clone(state.graphData))
    }

    // 我的资料
    if (path === '/api/materials' && method === 'GET') {
      return json({ total: state.materialItems.length, items: clone(state.materialItems) })
    }
    if (path === '/api/materials/attachments' && method === 'GET') {
      return json({ total: 0, items: [] })
    }
    const materialMatch = path.match(/^\/api\/materials\/(\d+)$/)
    if (materialMatch && method === 'GET') {
      const id = Number(materialMatch[1])
      await waitHold(state.holds.material, hold => hold.materialId === id)
      const detail = state.materialDetails[id]
      if (!detail || state.deletedMaterials.has(id)) return json({ detail: '资料不存在或无权访问' }, 404)
      return json(clone(detail))
    }
    if (materialMatch && method === 'DELETE') {
      const id = Number(materialMatch[1])
      state.deletedMaterials.add(id)
      state.materialItems = state.materialItems.filter(item => item.id !== id)
      return json({ id, deleted_chunks: 1, note: '合成删除' })
    }

    // 实验偏好与任务
    if (path === '/api/visual-apps/preferences' && method === 'GET') return json(clone(state.prefs))
    if (path === '/api/visual-apps/preferences' && method === 'PUT') {
      state.prefs = { ...state.prefs, ...(body || {}) }
      return json(clone(state.prefs))
    }
    if (path === '/api/visual-apps/jobs' && method === 'POST') {
      state.jobPosts.push(clone(body))
      await waitHold(state.holds.jobPost, hold => !hold.match || hold.match(clone(body)))
      const result = publishJob(clone(body))
      if (result.error) return json({ detail: result.detail }, result.error)
      return json({ job_id: result.job.id }, 202)
    }
    const jobMatch = path.match(/^\/api\/visual-apps\/jobs\/([^/]+)$/)
    if (jobMatch && method === 'GET') {
      const id = decodeURIComponent(jobMatch[1])
      const job = state.jobs.find(item => item.id === id)
      if (!job) return json({ detail: '任务不可用' }, 404)
      return json(clone(job.snapshot))
    }
    const cancelMatch = path.match(/^\/api\/visual-apps\/jobs\/([^/]+)\/cancel$/)
    if (cancelMatch && method === 'POST') {
      return json({ detail: '取消未模拟' }, 404)
    }
    if (path === '/api/visual-apps' && method === 'GET') {
      const favorite = url.searchParams.get('favorite') === 'true'
      const kind = url.searchParams.get('kind') || ''
      const sourceId = url.searchParams.get('source_id') || ''
      let apps = [...state.apps.values()]
      if (favorite) apps = apps.filter(app => app.favorite !== null)
      else if (kind || sourceId) {
        apps = apps.filter(app => (!kind || app.source.kind === kind) && (!sourceId || app.source.id === sourceId))
      }
      const items = apps.map(app => appSummary(app, favorite ? app.favorite : app.head)).filter(Boolean)
      return json({ items, cursor: null })
    }
    const versionsMatch = path.match(/^\/api\/visual-apps\/([^/]+)\/versions$/)
    if (versionsMatch && method === 'GET') {
      const app = state.apps.get(decodeURIComponent(versionsMatch[1]))
      if (!app) return json({ detail: '版本不可用' }, 404)
      const items = [...app.versions.keys()].sort((a, b) => b - a)
        .map(version => appSummary(app, version)).filter(Boolean)
      return json({ items, cursor: null })
    }
    const versionMatch = path.match(/^\/api\/visual-apps\/([^/]+)\/versions\/(\d+)$/)
    if (versionMatch && method === 'GET') {
      const appId = decodeURIComponent(versionMatch[1])
      const version = Number(versionMatch[2])
      await waitHold(state.holds.detail, hold => hold.appId === appId && hold.version === version)
      const app = state.apps.get(appId)
      const detail = appDetail(app, version)
      return detail ? json(detail) : json({ detail: '版本不可用' }, 404)
    }
    const stateMatch = path.match(/^\/api\/visual-apps\/([^/]+)\/versions\/(\d+)\/state$/)
    if (stateMatch && method === 'PUT') {
      const appId = decodeURIComponent(stateMatch[1])
      const version = Number(stateMatch[2])
      state.statePuts.push({ appId, version, body: clone(body) })
      const app = state.apps.get(appId)
      const record = app?.versions.get(version)
      if (!app || !record) return json({ detail: '版本不可用' }, 404)
      const current = record.state
      if (!body || body.schema !== record.artifact.state_schema
        || body.revision !== (current?.revision ?? 0)
        || !Number.isFinite(body.last_seq)
        || body.last_seq <= (current?.last_seq ?? -1)) {
        return json({ detail: '请重新加载最新状态' }, 409)
      }
      const saved = {
        schema: body.schema,
        revision: body.revision + 1,
        last_seq: body.last_seq,
        snapshot: clone(body.snapshot),
      }
      record.state = saved
      return json(clone(saved))
    }
    const explainMatch = path.match(/^\/api\/visual-apps\/([^/]+)\/versions\/(\d+)\/explain$/)
    if (explainMatch && method === 'POST') {
      const appId = decodeURIComponent(explainMatch[1])
      const version = Number(explainMatch[2])
      const app = state.apps.get(appId)
      const record = app?.versions.get(version)
      if (!app || !record) return json({ detail: '版本不可用' }, 404)
      state.explains.push({ appId, version, body: clone(body) })
      if (!body || body.revision !== (record.state?.revision ?? 0)) {
        return json({ detail: '实验状态已更新，请重新提问' }, 409)
      }
      const count = record.state?.snapshot?.count ?? 0
      return json({ answer: `当前计数为 ${count}。`, revision: body.revision })
    }
    const favoriteMatch = path.match(/^\/api\/visual-apps\/([^/]+)\/favorite$/)
    if (favoriteMatch && method === 'PUT') {
      const appId = decodeURIComponent(favoriteMatch[1])
      const app = state.apps.get(appId)
      if (!app) return json({ detail: '应用不可用' }, 404)
      state.favorites.push({ appId, body: clone(body) })
      app.favorite = body?.favorite ? body.version : (app.favorite === body?.version ? null : app.favorite)
      return json({ version: body?.version, favorite: !!body?.favorite })
    }
    const restoreMatch = path.match(/^\/api\/visual-apps\/([^/]+)\/restore$/)
    if (restoreMatch && method === 'POST') {
      const appId = decodeURIComponent(restoreMatch[1])
      const app = state.apps.get(appId)
      if (!app) return json({ detail: '应用不可用' }, 404)
      state.restores.push({ appId, body: clone(body) })
      const target = app.versions.get(body?.target_version)
      if (!target || app.head !== body?.expected_head) {
        return json({ detail: '版本已变化' }, 409)
      }
      const version = app.head + 1
      app.versions.set(version, {
        parent: body.target_version,
        version,
        title: target.title,
        instruction: target.instruction,
        favorite: false,
        created: version,
        artifact: clone(target.artifact),
        verification: clone(target.verification),
        state: target.state ? clone(target.state) : null,
      })
      app.head = version
      return json(appDetail(app, version))
    }
    const appDetailMatch = path.match(/^\/api\/visual-apps\/([^/]+)$/)
    if (appDetailMatch && method === 'GET') {
      const app = state.apps.get(decodeURIComponent(appDetailMatch[1]))
      const detail = app ? appDetail(app, app.head) : null
      return detail ? json(detail) : json({ detail: '应用不可用' }, 404)
    }

    state.unexpected.push({ method, path })
    return json({ detail: '未模拟的接口' }, 404)
  }

  async function attach(context, origin) {
    const originUrl = new URL(origin).origin
    await context.route('**/*', async route => {
      const req = route.request()
      const url = new URL(req.url())
      if (url.origin !== originUrl) {
        state.externalRequests.push(url.href)
        return route.abort()
      }
      if (!url.pathname.startsWith('/api/')) return route.continue()
      let body
      const raw = req.postData()
      if (raw) {
        try {
          body = JSON.parse(raw)
        } catch {
          body = raw
        }
      }
      const auth = req.headers()['authorization'] || ''
      const token = /^Bearer\s+/i.test(auth) ? auth.replace(/^Bearer\s+/i, '') : ''
      state.requestLog.push({
        method: req.method(),
        path: url.pathname,
        query: Object.fromEntries(url.searchParams),
        body: clone(body),
        token,
        at: Date.now(),
      })
      try {
        await handleApi(route, url, req, body, token)
      } catch (error) {
        // 请求被页面关闭或切页中断时不吞断言；接口模拟异常写入意外列表。
        if (!route.request().failure()) {
          state.unexpected.push({
            method: req.method(),
            path: url.pathname,
            error: error instanceof Error ? error.message : String(error),
          })
        }
        await route.fulfill({ status: 500, json: { detail: '模拟接口异常' } }).catch(() => {})
      }
    })
  }

  return {
    state,
    attach,
    holdNextDetail,
    holdNextJobPost,
    holdNextMaterial,
    seedWorkspaceApp,
    appDetail: (appId, version) => {
      const app = state.apps.get(appId)
      return app ? appDetail(app, version) : null
    },
    externalCounts() {
      const injected = state.externalRequests.filter(url => {
        const host = new URL(url).hostname
        return host === 'kaspersky-labs.com' || host.endsWith('.kaspersky-labs.com')
      })

      return { total: state.externalRequests.length, injected: injected.length, unexpected: state.externalRequests.length - injected.length }
    },
  }
}

export function createHomeInitScript(token = TOKEN_1) {
  return ({ token: value }) => {
    try {
      if (!localStorage.getItem('token')) localStorage.setItem('token', value)
    } catch {
      // 初始化脚本失败时让页面按未登录进入，由断言显式暴露。
    }
  }
}
