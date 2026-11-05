/** 隔离浏览器验收夹具：只绑定回环地址，内存数据；不连接真实后端、数据库或模型。 */
import http from 'node:http'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../dist')
const port = Number(process.env.QA_PORT || 18086)
const uuid = n => `00000000-0000-4000-8000-${String(n).padStart(12, '0')}`
const clone = value => JSON.parse(JSON.stringify(value))
const flags = { failRead: false, failCatalogs: false, failList: false, dropSubmit: false, partialSubmit: false, conflict: false, delayEnter: false }
const audit = []
const commands = new Map()
let sequence = 100
let grading = 0
const policy = { required_distinct_new_trees: 2, require_unassisted: true, completion_description: '两道不同的新题独立验证通过（浏览器接口夹具）' }
const catalog = { course_id: 1, course_name: '数据结构（验收夹具）', catalog_version: 1, scope: 'binary_tree.inorder', scope_label: '中序遍历', completion_policy: policy }
const owner = req => req.headers.authorization?.includes('qa-B') ? 'B' : 'A'
function makeRun(id, goal, status = 'active') {
  return { id: uuid(id), course_id: 1, goal, scope: catalog.scope, minutes: 20, version: 1, status, phase: 'ready', gaps: [],
    created_at: '2026-11-03T10:00:00Z', updated_at: '2026-11-03T10:00:00Z', planning_requests: 1, completion_policy: policy,
    current_activity_id: status === 'active' ? uuid(id + 10) : null, independent_passed: 0,
    proposal: { decision_id: uuid(id + 5), goal_summary: goal, activities: ['学习要点', '练习', '验证一', '验证二'].map((title, i) => ({ title, mode: i === 0 ? 'learn' : i === 1 ? 'practice' : 'independent_check' })) },
    activities: status === 'active' ? activities(id) : [], diagnoses: [] }
}
function activities(id) {
  return ['学习要点', '练习', '验证一', '验证二'].map((title, i) => ({ id: uuid(id + 10 + i), position: i, mode: i === 0 ? 'learn' : i === 1 ? 'practice' : 'independent_check', status: 'pending', title, resource_version: 'fixture-v1', attempt: null }))
}
const accounts = process.env.QA_STATE
  ? JSON.parse(fs.readFileSync(process.env.QA_STATE, 'utf8').replace(/^\uFEFF/, '')).accounts
  : { A: [makeRun(1, '验收目标一：中序遍历'), makeRun(30, '验收目标二：栈顺序')], B: [] }
if (process.env.QA_STATE) sequence = 1000
function send(res, status, value) { res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' }); res.end(JSON.stringify(value)) }
function html(res, content) { res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store' }); res.end(content) }
function advance(run, activity) {
  activity.status = 'completed'
  const next = run.activities.find(a => a.status === 'pending')
  run.current_activity_id = next?.id ?? null
  if (!next && run.independent_passed >= 2) run.status = 'completed'
}
function result(run, attempt) { return { run: clone(run), receipt: clone(attempt), explanation: '夹具解析：按左子树、根、右子树依次访问。' } }
const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, `http://127.0.0.1:${port}`)
  let body = {}
  if (req.method === 'POST') { let raw = ''; for await (const chunk of req) raw += chunk; try { body = JSON.parse(raw || '{}') } catch { return send(res, 400, { detail: '无效JSON' }) } }
  if (url.pathname === '/__qa/start') {
    const account = url.searchParams.get('account') === 'B' ? 'B' : 'A'
    const token = `qa-${account}.${Buffer.from(JSON.stringify({ sub: account === 'A' ? '900001' : '900002' })).toString('base64url')}.fixture`
    return html(res, `<meta charset="utf-8"><script>localStorage.setItem('token',${JSON.stringify(token)});location.replace('/student/plan')</script>`)
  }
  if (url.pathname === '/__qa/flags' && req.method === 'POST') { Object.assign(flags, body); return send(res, 200, flags) }
  if (url.pathname === '/__qa/audit') return send(res, 200, { grading, flags, requests: audit, accounts })
  if (url.pathname.startsWith('/api/')) {
    const who = owner(req), pathname = url.pathname.slice(4), runs = accounts[who]
    audit.push({ method: req.method, path: pathname, who, request_id: body.request_id, expected_version: body.expected_version })
    if (pathname === '/auth/me') return send(res, 200, { id: who === 'A' ? 900001 : 900002, name: `隔离验收${who}`, email: null, gender: null, stu_level: null, user_type: 'student' })
    if (pathname === '/stuck-points' && req.method === 'GET') return send(res, 200, { items: who === 'A' ? [{ id: 12, kg_node_name: '中序遍历', kg_id: 6, description: '根节点应该什么时候访问？（隔离夹具）', evidence: null, status: 'open', source: 'manual', created_at: '2026-11-05T00:00:00Z' }] : [] })
    if (pathname === '/learning/catalogs') {
      if (flags.failCatalogs) { flags.failCatalogs = false; return send(res, 503, { detail: '夹具：专题目录暂时不可用' }) }
      return send(res, 200, [catalog])
    }
    if (pathname === '/learning/goals/resolve') return send(res, 200, { status: 'resolved', choices: [catalog], message: '已识别中序遍历范围（夹具）' })
    if (pathname === '/learning/runs' && req.method === 'GET') {
      if (flags.failList) { flags.failList = false; return send(res, 503, { detail: '夹具：任务列表暂时不可用' }) }
      return send(res, 200, clone(runs))
    }
    const commandKey = body.request_id ? `${who}:${body.request_id}` : null
    if (commandKey && commands.has(commandKey)) return send(res, 200, commands.get(commandKey))
    if (pathname === '/learning/runs' && req.method === 'POST') {
      const run = makeRun(sequence += 100, body.goal, 'awaiting_confirmation'); runs.unshift(run)
      const response = clone(run); commands.set(commandKey, response); return send(res, 200, response)
    }
    if (!pathname.startsWith('/learning/')) {
      // 其它页面的只读/时长请求只记日志，不转发。
      if (req.method === 'POST' && pathname === '/learning/time-log') return send(res, 200, {})
      return send(res, 200, [])
    }
    const parts = pathname.split('/'), id = parts[3], action = parts[4]
    const run = runs.find(r => r.id === id || r.activities.some(a => a.id === id || a.attempt?.id === id))
    if (!run) return send(res, 404, { detail: '任务不存在或不属于当前账号（夹具）' })
    if (req.method === 'GET' && parts[2] === 'runs') {
      if (flags.failRead) { flags.failRead = false; return send(res, 503, { detail: '夹具：读取暂时失败' }) }
      return send(res, 200, clone(run))
    }
    const activity = run.activities.find(a => a.id === id || a.attempt?.id === id)
    if (req.method === 'GET' && action === 'result') return send(res, 200, result(run, activity.attempt))
    if (flags.conflict) { flags.conflict = false; run.version += 1; return send(res, 409, { detail: '夹具：另一个标签页已更新任务，请使用最新版本' }) }
    if (action !== 'recover' && body.expected_version !== run.version) return send(res, 409, { detail: '夹具：版本冲突' })
    run.version += 1
    let response, delay = 0, drop = false
    if (action === 'commands') {
      if (body.action === 'confirm') { run.activities = activities(Number(run.id.slice(-12))); run.current_activity_id = run.activities[0].id; run.status = 'active' }
      if (body.action === 'pause') run.status = 'paused'
      if (body.action === 'resume') run.status = 'active'
      if (body.action === 'end') run.status = 'ended'
      response = clone(run)
    } else if (action === 'enter') {
      activity.status = 'in_progress'
      if (activity.mode !== 'learn' && !activity.attempt) activity.attempt = { id: uuid(sequence += 1), activity_id: activity.id, status: 'open', answer_saved: false, correct: null, assisted: false, effects: {} }
      response = { run: clone(run), content: activity.mode === 'learn' ? { body: '浏览器验收讲解：中序遍历依次访问左子树、根、右子树。' } : { question_description: `${activity.title}：根 A，左孩子 B，右孩子 C，中序序列是？（接口夹具）`, question_options: ['A. B A C', 'B. A B C', 'C. C A B', 'D. C B A'] } }
      if (flags.delayEnter) { flags.delayEnter = false; delay = 9000 }
    } else if (action === 'acknowledge') { advance(run, activity); response = clone(run)
    } else if (action === 'help') { activity.attempt.assisted = true; response = { run: clone(run), hint: '夹具提示：先看左子树。' }
    } else if (action === 'submit') {
      grading += 1
      const attempt = activity.attempt
      attempt.answer_saved = true; attempt.correct = body.answer === 'A'; attempt.status = flags.partialSubmit ? 'graded' : 'synced'
      attempt.effects = Object.fromEntries(['answer_saved', 'grading', 'mastery', 'review', 'plan', 'profile', 'task_progress'].map(effect => [effect, flags.partialSubmit && !['answer_saved', 'grading'].includes(effect) ? 'pending' : 'success']))
      if (activity.mode === 'independent_check' && (!attempt.correct || attempt.assisted)) {
        activity.status = 'replaced'
        run.activities.push({ ...activities(sequence += 100)[3], title: '替换后的新验证题', position: run.activities.length })
        run.current_activity_id = run.activities.find(a => a.status === 'pending')?.id ?? null
      } else if (!flags.partialSubmit) {
        if (activity.mode === 'independent_check') run.independent_passed += 1
        advance(run, activity)
      }
      flags.partialSubmit = false; response = result(run, attempt)
      if (flags.dropSubmit) { flags.dropSubmit = false; drop = true }
    } else if (action === 'recover') {
      activity.attempt.status = 'synced'; for (const effect in activity.attempt.effects) activity.attempt.effects[effect] = 'success'
      if (activity.mode === 'independent_check' && activity.attempt.correct && !activity.attempt.assisted) run.independent_passed += 1
      advance(run, activity); response = result(run, activity.attempt)
    } else return send(res, 400, { detail: '夹具未实现该操作' })
    if (commandKey) commands.set(commandKey, clone(response))
    // 返回503而非直接断开socket：浏览器网络层可能自动重发断开的POST，
    // 503可稳定呈现“已执行但未取得成功回执”的前端手动恢复分支。
    if (drop) return send(res, 503, { detail: '夹具：命令已保存，成功回执暂不可用；请重试同一次请求' })
    if (delay) return setTimeout(() => send(res, 200, response), delay)
    return send(res, 200, response)
  }
  const relative = url.pathname === '/' ? 'index.html' : url.pathname.slice(1)
  let file = path.resolve(root, relative)
  if (!file.startsWith(root + path.sep) && file !== path.join(root, 'index.html')) return send(res, 404, {})
  if (!fs.existsSync(file) || !fs.statSync(file).isFile()) file = path.join(root, 'index.html')
  const types = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css', '.woff2': 'font/woff2', '.woff': 'font/woff', '.svg': 'image/svg+xml', '.png': 'image/png' }
  res.writeHead(200, { 'Content-Type': types[path.extname(file)] || 'application/octet-stream', 'Cache-Control': 'no-store' }); fs.createReadStream(file).pipe(res)
})
server.listen(port, '127.0.0.1', () => console.log(`隔离浏览器验收 http://127.0.0.1:${port}/__qa/start；只用内存接口，不连接业务服务。`))
