/**
 * 接口注册表 —— 全部功能模块的 API 契约清单（单一事实来源）。
 * 账号契约：除登录/注册及健康检查，业务请求须带JWT；私人资源/任务仅本人可读写，
 * 共享教材与公共题库只读。图谱返回is_public；猜他人ID/无归属旧任务返回404，
 * 分析接口指定其他学生返回403；检索、统计和课程回退均限制本人或公共内容。
 * 当前会话401清理认证后保留本站学生页地址供登录回程；登录接口故障在表单内反馈。
 *
 * status 含义：
 *   live    已接通：前端已实现调用，后端接口存在
 *   planned 待接入：前端未调用；后端是否可用见该项说明；
 *           实现时在对应 api/*.ts 补充请求函数，并把此处的 status 改为 live
 *
 * 每个功能页面通过 <ApiPanel :endpoints="..."> 把清单展示在界面上，
 * 便于后续添加与维护；新增接口时先在这里登记，再写调用。
 *
 * /student/plan 保留学习目标及对话工作台，?view=conversation 可预览同一任务。
 * ?from_stuck经服务端来源口核对本人卡点及课程；创建保留来源版本，完成后明确确认解决。
 * ?from_review/?from_operation只带来源 id；课程、专题、稳定 UID 和版本由服务端核对，前端不传完成结论。
 * /preview/learning 继续使用独立演示数据；真实进度只从后端读取。
 */

export type HttpMethod = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'

export interface EndpointSpec {
  method: HttpMethod
  /** 后端路径（不含 /api 前缀，与 frontend/src/api/request 的 baseURL 一致） */
  path: string
  desc: string
  status: 'live' | 'planned'
}

/* ---------------- 新学习 Agent 准备（后端已实现，正式前端尚未接线） ---------------- */

export const AGENT_PREPARATION_ENDPOINTS: EndpointSpec[] = [
  { method: 'GET', path: '/learning/agent-facts', desc: '后端已实现：JWT 本人及共享范围的课程事实，course_id 必填；只读且 adoption_ready=false，缺业务版本和资源准入，不生成或采纳任务；前端待接入', status: 'planned' },
]

export const LEARNING_ASSISTANT_ENDPOINTS: EndpointSpec[] = [
  { method: 'POST', path: '/learning/assistant/turns', desc: '已并入对话工作台：本人课程小节的有界工具建议；预算收尾保留复核动作并返回close_reason/gaps；同号恢复，不代替任务判分', status: 'live' },
  { method: 'GET', path: '/learning/assistant/turns/{request_id}', desc: '只读恢复已保存建议与工具轨迹，不重调模型', status: 'live' },
  { method: 'POST', path: '/learning/assistant/turns/{request_id}/adopt', desc: '核验已保存动作与图/任务版本，返回原工作台入口', status: 'live' },
  { method: 'POST', path: '/learning/assistant/turns/{request_id}/probe', desc: '本人提交不计分检查，保存规则判分回执，不改掌握度', status: 'live' },
  { method: 'POST', path: '/learning/assistant/delegation', desc: '后端已实现五分钟课程/小节只读委托；云接入待配置', status: 'planned' },
  { method: 'POST', path: '/learning/assistant/mcp', desc: '后端已实现：限时 scope 的 MCP，不能用作业务登录；云应用尚未发布', status: 'planned' },
]

export const LEARNING_RUN_ENDPOINTS: EndpointSpec[] = [
  { method: 'GET', path: '/learning/receipts/{request_id}', desc: '本人普通练习/操作题/自评的持久回执；练习、操作和复习页已接稳定请求号与刷新恢复', status: 'live' },
  { method: 'POST', path: '/learning/receipts/{request_id}/recover', desc: '只重试未同步效果，不重判；题源变化返回 blocked；练习、操作和复习页已接恢复提示', status: 'live' },
  { method: 'GET', path: '/learning/mastery/evidence', desc: '本人课程图谱节点的原账本与有界证据，只读；学情页知识点卡已接“看依据”', status: 'live' },
  { method: 'GET', path: '/learning/catalogs/{course_id}/readiness', desc: '审核专题题源数量及本人未曝光题预检；前端待接入', status: 'planned' },
  { method: 'GET', path: '/learning/sources/operation-records/{record_id}', desc: '本人操作记录及稳定身份快照核验；操作练习结算面板已接“用本题发起学习任务”', status: 'live' },
  { method: 'GET', path: '/review/{item_id}/study', desc: '先回忆再揭示参考内容；复习页已接“先回忆→再核对→自评”，专门复测仍走 recall', status: 'live' },
  { method: 'POST', path: '/learning/goals/resolve', desc: '本人课程内有限目录的目标范围识别/澄清；只读，不调用模型', status: 'live' },
  { method: 'POST', path: '/learning/goals/understand', desc: '自由目标理解：越权守卫、清单/摘要两段 Agent、缺失条件/排除项强制进 constraints 并返回审计；前端已接入理解入口，未接入专题只展示理解结果并允许手动选可用专题', status: 'live' },
  { method: 'POST', path: '/learning/goals/sessions', desc: '目标澄清会话：保存原话、问答及目标草案，顺序目标用 plan.clauses 保留每步；最多 6 轮/会话、12 轮/24h；需确认后才能按该会话建任务', status: 'live' },
  { method: 'POST', path: '/learning/goals/sessions/{session_id}/messages', desc: '补充或修订本人目标；新版本需重新确认，旧建议不可采纳；同 request_id 幂等，失败也计额', status: 'live' },
  { method: 'GET', path: '/learning/goals/sessions/{session_id}', desc: '只读恢复本人会话、草案、确认版本和剩余轮次；不调用模型、不占额度', status: 'live' },
  { method: 'POST', path: '/learning/goals/sessions/{session_id}/confirmation', desc: '确认本人目标版本及方法，保存能力、教材和验证规则快照；仅阅读须明确接受，同版本重复确认幂等', status: 'live' },
  { method: 'GET', path: '/learning/goals/sessions/{session_id}/route', desc: '按本人确认版本读取路线和唯一下一步；每步使用已确认能力、可见教材和未见题预检，历史完成仅按相同能力证据复用', status: 'live' },
  { method: 'POST', path: '/learning/targets/resolve', desc: '通用目标只读解析：课程图稳定 UID、小节、审核能力、可见资源就绪与目标卡本人证据 learner；近邻动作/方法拒绝；前端已接入目标选择、就绪与证据展示', status: 'live' },
  { method: 'POST', path: '/learning/chapters/summary', desc: '章节只读汇总与单节任务序列：小节就绪、本人证据、完成/进行中/未开始与推荐顺序；新增 route 阶段/时间估算/里程碑，每步仍是一个 node:<小节UID> 任务', status: 'live' },
  { method: 'POST', path: '/learning/courses/route', desc: '课程只读路线：批量聚合全章或 chapter_uids 所选章、个人证据摘要、总分钟/预计次数与全局下一步；接口保留，当前工作台在确认目标后使用已确认路线，每步仍是单节任务', status: 'live' },
  { method: 'POST', path: '/learning/courses/status', desc: '整课学情：按本人掌握度/错题/卡点/错题共性/到期复习/任务状态分类为已验证、进行中、观察到困难、待验证、尚无记录；补充掌握度分档、近期/前一时段正确率与趋势、证据强度、知识点级掌握、错题/卡点摘要和整课/章节/小节结论；零模型、不写账本', status: 'live' },
  { method: 'POST', path: '/learning/courses/status/explain', desc: '让模型只解释已聚合的学情证据：提交结论/指标/章节小节摘要，返回只读解释；不写评级、掌握度或计划；模型失败 503，规则结论保留', status: 'live' },
  { method: 'POST', path: '/learning/navigation/resolve', desc: '学习路线导航：章级选择小节，节级核对小节及方法身份；按同方法返回续学任务或目标确认入口', status: 'live' },
  { method: 'POST', path: '/learning/study-plans/draft', desc: '按课程学情生成确定性路线草案：排除已独立验证小节，按继续/薄弱/新内容/验证排序，保存生成时证据快照；`request_id` 幂等；不建任务、不写学习账本', status: 'live' },
  { method: 'POST', path: '/learning/study-plans/{plan_id}/confirm', desc: '确认本人路线草案为当前计划；旧 active 版本保留 superseded，同版本重复确认幂等；计划只导航，不绑定任务', status: 'live' },
  { method: 'GET', path: '/learning/study-plans/current', desc: '读取本人课程当前已确认路线与最新草案；按现证据重算步骤进展、本周建议、期限推算与下一步，不写任务', status: 'live' },
  { method: 'GET', path: '/learning/study-plans/history', desc: '读取本人课程路线版本历史：状态、版本号、完成步数、相邻版本新增/移除/保留差异；只读', status: 'live' },
  { method: 'GET', path: '/learning/study-plans/{plan_id}', desc: '读取本人指定路线版本；小节失效时标记不可用，不静默改挂其他节点', status: 'live' },
  { method: 'POST', path: '/learning/study-plans/{plan_id}/archive', desc: '归档旧草案；当前使用中的路线需先确认新草案，归档不影响学习任务与账本', status: 'live' },
  { method: 'POST', path: '/learning/study-plans/{plan_id}/end', desc: '结束当前使用中的路线；版本保留在历史中，不删除步骤、不影响任务与账本', status: 'live' },
  { method: 'POST', path: '/learning/sections/diagnose', desc: '小节证据诊断：只读本人错题/卡点/错题共性/图依赖前置与可见教材/规则来源，返回确定性受控讲解；零模型、不写账本', status: 'live' },
  { method: 'POST', path: '/learning/sections/ask', desc: '小节自由问答：硬过滤当前小节可见教材/规则/本人资料与本人最近错题，独立预算 24h 12/6、失败也计入；`(stu_id,request_id)` 幂等，不写学习账本', status: 'live' },
  { method: 'POST', path: '/learning/sections/tutor', desc: '小节完整辅导：多轮前文最多 3 轮/12000 字符，只带本节可见教材/规则/本人资料来源、本人错题与前置；错题分析仅作待核对假设，独立预算 24h 12/6 与幂等，不改变任务/掌握度/独立验证', status: 'live' },
  { method: 'GET', path: '/learning/sections/tutor', desc: '读取本人该小节最近一条完整辅导线程；只读、零模型、不占额度', status: 'live' },
  { method: 'POST', path: '/learning/mcp', desc: '登录学生的只读 MCP 工具，提供公开教材检索、外部练习题型查询及分步演算', status: 'live' },
  { method: 'POST', path: '/learning/examples/resolve', desc: '对话绘图：Agent 只提取 BFS 边、起点和目标步骤，后端校验后调用 simulate_example；独立验证需先记受助，不写学习账本', status: 'live' },
  { method: 'GET', path: '/learning/examples/random', desc: 'Capability 随机示例池：按小节/方法/算法/能力返回预置示例，含 example_id 与图示，不含练习预期答案', status: 'live' },
  { method: 'GET', path: '/learning/examples', desc: 'Capability 随机示例池目录：只读元数据，不返回练习答案', status: 'live' },
  { method: 'POST', path: '/learning/examples/validate', desc: '校验图、二叉树、线性结构、数组、哈夫曼权值、KMP 的画布输入并转换演算参数', status: 'live' },
  { method: 'GET', path: '/learning/methods', desc: 'P6/A602 方法演示目录：26 个新增方法的章节、图示类型和限制说明；只读', status: 'live' },
  { method: 'GET', path: '/learning/methods/{method}', desc: 'P6/A602 单个方法的结构化步骤与图示；只读，不写学习账本', status: 'live' },
  { method: 'GET', path: '/learning/evaluation-methods', desc: 'P6/A604 评价方式与评分量表目录：单选、概念、证明、编程静态检查、人工审阅', status: 'live' },
  { method: 'POST', path: '/learning/evaluation-methods/{mode}/check', desc: 'P6/A604 机器预检：证明/概念/编程均需人工审阅，不自动宣称通过', status: 'live' },
  { method: 'GET', path: '/learning/evidence/diagnostic-topics', desc: '课程规则检查点目录', status: 'live' },
  { method: 'GET', path: '/learning/evidence/snapshot', desc: 'P7/A701 本人学情证据快照：facts/hypotheses/unknowns；只读，不建第二套掌握度', status: 'live' },
  { method: 'GET', path: '/learning/weakness-profile', desc: '本人课程 active/pending/resolved 弱点、strengths、unknowns 与教学备注，带证据引用；只读，不建任务、不写掌握度；学情页已接弱点画像卡', status: 'live' },
  { method: 'GET', path: '/learning/learner-state', desc: '本人课程学生卡：薄弱知识点、弱点、误区、卡点、到期复习、提示依赖和偏好；只读投影，不写掌握度', status: 'live' },
  { method: 'GET', path: '/learning/learning-spine', desc: '本人课程学习主线：目标、路线步骤、当前任务、到期复习和唯一下一步；只读，不创建任务', status: 'live' },
  { method: 'GET', path: '/learning/learning-memory', desc: '本人课程 L1 会话摘要、L2 计划节点和 L3 执行节点；只读，不返回答案或掌握度；学情页已接学习记忆卡', status: 'live' },
  { method: 'GET', path: '/learning/strategy-attempts', desc: '本人教学策略尝试历史（策略、支架等级、提示等级、结果、证据引用）；只读', status: 'live' },
  { method: 'GET', path: '/learning/strategy-attribution', desc: '按策略汇总尝试次数、独立通过和受助结果；只读，不做因果结论', status: 'live' },
  { method: 'GET', path: '/learning/strategy-attribution/long-term', desc: '策略尝试后的同课程作答与复习流水，含验证/保持指标；只做关联，不做因果结论；学情页已接只读策略效果卡', status: 'live' },
  { method: 'POST', path: '/learning/reflections', desc: '记录任务前/中/后反思并返回确定性反馈；不写掌握度', status: 'live' },
  { method: 'GET', path: '/learning/reflections', desc: '本人反思记录，可按任务和阶段筛选；只读', status: 'live' },
  { method: 'POST', path: '/learning/weakness-contests', desc: '对弱点画像提出异议并安排核验；只记录争议，不直接改证据或掌握度', status: 'live' },
  { method: 'GET', path: '/learning/weakness-contests', desc: '本人弱点异议历史；只读', status: 'live' },
  { method: 'PATCH', path: '/learning/weakness-contests/{contest_id}', desc: '处理弱点异议状态；证据仍由原验证/复习账本决定', status: 'live' },
  { method: 'GET', path: '/learning/memory-anchors', desc: 'BFS/快排/循环队列/KMP 的检查点 detail_key 注册表；只读', status: 'live' },
  { method: 'GET', path: '/learning/memory-coverage', desc: '按 58 个已登记检查点统计本人课程的有效记忆覆盖率；只读', status: 'live' },
  { method: 'GET', path: '/learning/memory-nodes', desc: 'Trace Memory 生命周期节点（证据/事实/抽象、时效、替代和删除）；支持 section_uid/method/detail_key/node_uid 过滤；只读', status: 'live' },
  { method: 'POST', path: '/learning/memory-nodes', desc: '按检查点记录可纠正的记忆节点；不写掌握度、不改判分', status: 'live' },
  { method: 'POST', path: '/learning/memory-nodes/{node_id}/supersede', desc: '用新断言替代旧记忆节点，旧节点保留时效', status: 'live' },
  { method: 'DELETE', path: '/learning/memory-nodes/{node_id}', desc: '软删除记忆节点；原始学习账本不受影响', status: 'live' },
  { method: 'GET', path: '/practice/questions/{question_id}/calibration', desc: '单题难度校准（CTT p 值）；只读统计，不改题库难度', status: 'live' },
  { method: 'GET', path: '/practice/calibration', desc: '课程题目难度校准汇总；只读，不自动改题', status: 'live' },
  { method: 'GET', path: '/learning/micro-topics', desc: '微知识点试点目录与练习/验证投影：BFS 标记、循环队列回绕、快排相等元素、KMP next；复用现有审核题、选项误区和验证规则，不建任务', status: 'live' },
  { method: 'GET', path: '/learning/goals/contracts/current', desc: '本人该课程最近一份已确认目标合同；只读，不创建任务；学情页已接合同卡', status: 'live' },
  { method: 'GET', path: '/learning/goals/contracts/{goal_id}', desc: '本人已确认目标合同、锚点和冻结路线；只读，不建任务', status: 'live' },
  { method: 'POST', path: '/learning/goals/contracts/{goal_id}/route-proposal', desc: '按本人弱点和合同锚点生成只读路线草案；不创建任务、不写账本；学情页已接生成按钮', status: 'live' },
  { method: 'GET', path: '/learning/study-plans/revision-proposal', desc: 'P7/A702 只读路线修订建议：已验证移除、薄弱保留/新增、失效标记；需确认后才生成草案', status: 'live' },
  { method: 'GET', path: '/learning/catalogs', desc: '本人可用的已准备课程与审核资源目录', status: 'live' },
  { method: 'GET', path: '/learning/runs/{run_id}/workspace-coaching', desc: '恢复本人任务下按作答回执保存的错因追问和变式自测结果', status: 'live' },
  { method: 'POST', path: '/learning/attempts/{attempt_id}/workspace-coaching', desc: '按本人 BFS、中序、循环队列、KMP、哈希或快排分步题错题复算，可重算检查值与做定向自测，正式补练由原命令确认', status: 'live' },
  { method: 'GET', path: '/learning/workspace/discussion', desc: '读取本人课程的开放讲解与自测历史，恢复当前变式', status: 'live' },
  { method: 'POST', path: '/learning/workspace/discussion', desc: '按小节和方法读取可见教材或专题导读，可同轮出规则变式并续问，不写学习成绩', status: 'live' },
  { method: 'GET', path: '/learning/workspace/discussion/sections', desc: '列出当前课程图中有审核能力的小节及稳定 UID', status: 'live' },
  { method: 'GET', path: '/learning/workspace/conversation', desc: '恢复本人课程对话、演算和正式任务位置', status: 'live' },
  { method: 'POST', path: '/learning/workspace/conversation', desc: '处理开放讲解、具体题、回执、绘图、步骤核对及正式目标；可选 assistant 显式生成小节学情建议', status: 'live' },
  { method: 'POST', path: '/learning/workspace/conversation/assistant', desc: '将本人旧助手回执关联到课程对话，恢复建议与检查；不调用模型', status: 'live' },
  { method: 'POST', path: '/learning/workspace/conversation/transition', desc: '按已保存对话复用本人同小节或同方法任务，或打开正式目标确认', status: 'live' },
  { method: 'GET', path: '/learning/runs', desc: '本人任务列表；summary=true 轻量分页；resumable=true 仅返回可继续的任务及下一活动类型，无未提交题目正文或答案', status: 'live' },
  { method: 'GET', path: '/learning/sources/stuck-points/{source_id}', desc: '核对本人未解决卡点、当前课程图及已接入专题，返回来源版本；只读零模型', status: 'live' },
  { method: 'GET', path: '/learning/sources/skill-tree', desc: '核对本人课程图、原目标/当前站UID及完整先修结构，返回已有专题来源版本；只读零模型', status: 'live' },
  { method: 'GET', path: '/learning/sources/review-items/{item_id}', desc: '核对本人SM-2复习项、课程图名字唯一UID及已接入专题，返回来源版本；只读零模型、不评分', status: 'live' },
  { method: 'POST', path: '/learning/runs/{run_id}/source/resolve', desc: '本人任务独立验证完成后明确确认解决原卡点；版本/身份核验、幂等且不改学习账本', status: 'live' },
  { method: 'POST', path: '/learning/runs', desc: '确认专题或通用 node:<uid> 后创建任务；通用任务 20 分钟默认 2 段阅读+2 道练习+2 道规则验证，30/40 分钟按容量扩展练习，未受助通过后 completed/verified；可带卡点或技能树来源，预留前复核身份/版本，相同请求幂等', status: 'live' },
  { method: 'GET', path: '/learning/runs/{run_id}', desc: '读取进度、回执、学习结果、来源状态与调用审计；用任务绑定的确认版本读路线、用 section_uid 定位诊断小节', status: 'live' },
  { method: 'GET', path: '/learning/activities/{activity_id}/review', desc: '只读回看本人已读活动的教材和演示，或已提交活动的题面与回执；保留独立验证保护', status: 'live' },
  { method: 'DELETE', path: '/learning/runs/{run_id}', desc: '彻底删除本人已结束或受阻的历史任务及活动、作答、辅导、诊断、模型调用审计；进行中任务 409；掌握度与复习排期为独立学习数据，不回滚', status: 'live' },
  { method: 'POST', path: '/learning/runs/{run_id}/commands', desc: '确认安排、暂停、切普通对话并暂存任务、恢复（含已受阻的独立验证）、结束或重新规划；校验当前版本', status: 'live' },
  { method: 'POST', path: '/learning/runs/{run_id}/adjustments/{decision_id}/confirm', desc: '本人确认局部补习；校验依据摘要和版本，幂等插入未开始后缀', status: 'live' },
  { method: 'POST', path: '/learning/runs/{run_id}/adjustments/{decision_id}/dismiss', desc: '本人拒绝本次局部建议，幂等保留原安排', status: 'live' },
  { method: 'POST', path: '/learning/activities/{activity_id}/enter', desc: '返回版本化教材推导、公开资料入口及可引用位置，或无答案的正式题干。快排独立验证分别返回完整划分和等值停位的输入项', status: 'live' },
  { method: 'POST', path: '/learning/activities/{activity_id}/acknowledge', desc: '确认读完当前资料，不增加作答分数', status: 'live' },
  { method: 'POST', path: '/learning/attempts/{attempt_id}/help', desc: '记录帮助后返回通用提示；本次不能作为独立通过', status: 'live' },
  { method: 'POST', path: '/learning/attempts/{attempt_id}/replace', desc: '更换当前已受助且未提交的独立验证题并保留曝光和求助历史', status: 'live' },
  { method: 'POST', path: '/learning/attempts/{attempt_id}/submit', desc: '原服务判分并保存答案，返回各账本同步回执', status: 'live' },
  { method: 'POST', path: '/learning/attempts/{attempt_id}/recover', desc: '对已保存尝试补齐同步效果，不重复判分计分', status: 'live' },
  { method: 'POST', path: '/learning/activities/{activity_id}/tutor', desc: '已进入资料解释与同权限reply_to_id追问；相关来源取当前小节可见教材，6.3 BFS 可追加精选公开导读和演算入口；任务额度及持久成本/回答分列', status: 'live' },
  { method: 'POST', path: '/learning/attempts/{attempt_id}/tutor', desc: '提示先记辅助且零补充检索；同回执/权限追问，通用任务提交后讲解与来源拓展及前文持久复核', status: 'live' },
  { method: 'POST', path: '/learning/attempts/{attempt_id}/diagnose', desc: '本人已提交证据的按需诊断，树图错题可先保存对话内小测，持久幂等并沿用诊断预算', status: 'live' },
  { method: 'GET', path: '/learning/attempts/{attempt_id}/diagnosis', desc: '后端已实现只读本人诊断；页面从任务读口恢复，此独立读口未直接接入', status: 'planned' },
  { method: 'POST', path: '/learning/diagnoses/{diagnosis_id}/checks', desc: '本人能力小题核验，校验版本及幂等，树图小测保存后自动发起诊断，小测不计成绩', status: 'live' },
  { method: 'GET', path: '/learning/attempts/{attempt_id}/result', desc: '查看本人已提交作答、解析、教材回看及可用补练；不重放作答', status: 'live' },
  { method: 'POST', path: '/learning/attempts/{attempt_id}/retry-practice', desc: '已同步错练习可插入一次不同变式补练；幂等，不计独立验证', status: 'live' },
  { method: 'POST', path: '/learning/activities/{activity_id}/warmup-check', desc: '核对练习前热身；答错时最多追加一次同目标练习，幂等且不计分', status: 'live' },
  { method: 'POST', path: '/learning/workspace/runtime/turns', desc: '持久接收对话回合，支持在线查公开资料、图和数组原题演算、缺参数续答、画布、本人材料摘录及阅读位置引用。正式命令走 P5 效果账本', status: 'live' },
  { method: 'POST', path: '/learning/workspace/runtime/conversations', desc: '创建本人课程的独立对话', status: 'live' },
  { method: 'GET', path: '/learning/workspace/runtime/conversations', desc: '分页查询、搜索本人独立对话与归档记录', status: 'live' },
  { method: 'GET', path: '/learning/workspace/runtime/conversations/{conversation_id}', desc: '读取本人对话的当前版本与归档状态，独立于侧栏筛选和分页', status: 'live' },
  { method: 'PATCH', path: '/learning/workspace/runtime/conversations/{conversation_id}', desc: '重命名、归档或恢复本人对话', status: 'live' },
  { method: 'GET', path: '/learning/workspace/runtime/turns', desc: '本人课程或独立对话的最近回合。指定对话时带快照和恢复分页', status: 'live' },
  { method: 'GET', path: '/learning/workspace/runtime/turns/{turn_id}', desc: '教学运行时 P3：本人回合快照，含状态、等待、产物、事件序号与保留下限', status: 'live' },
  { method: 'GET', path: '/learning/workspace/runtime/turns/{turn_id}/events', desc: '教学运行时 P3：SSE 事件流；after_seq 游标过期返回 CURSOR_EXPIRED，前端读快照重同步', status: 'live' },
  { method: 'POST', path: '/learning/workspace/runtime/waits/{wait_id}/resume', desc: '教学运行时 P3：单次消费等待并创建关联新回合；旧确认/重复回复不重复推进', status: 'live' },
  { method: 'POST', path: '/learning/workspace/runtime/executions/{execution_id}/cancel', desc: '教学运行时 P3：持久取消请求和代际，迟到回包不覆盖；只读回合不写业务账本', status: 'live' },
  { method: 'DELETE', path: '/learning/workspace/runtime/turns/{turn_id}', desc: '教学运行时 P3：仅终态回合可删除；墓碑阻止后台回写，过期后由保留策略清理', status: 'live' },
  { method: 'GET', path: '/learning/workspace/runtime/teaching-state', desc: '教学运行时 P4：读取本人课程教学状态（目标/约束/证据/假设/策略/预算）与版本；只读', status: 'live' },
  { method: 'GET', path: '/learning/workspace/runtime/effects/{effect_id}', desc: '教学运行时 P5：本人正式命令效果状态与公开摘要；重放不重复写', status: 'live' },
  { method: 'GET', path: '/learning/workspace/runtime/exposures', desc: '教学运行时 P5：本人预览曝光结构签名；不返回题面/选项/答案', status: 'live' },
  { method: 'GET', path: '/learning/workspace/runtime/activity-constraints', desc: '教学运行时 P5：任务完成策略、来源、期望活动序列与已开始前缀；只读', status: 'live' },
  { method: 'GET', path: '/learning/workspace/runtime/rollout', desc: '教学运行时 P8：当前学生会话稳定分桶、目标/对照版本、灰度比例与排空状态；只读', status: 'live' },
  { method: 'GET', path: '/learning/workspace/runtime/capabilities', desc: 'Capability 注册表：7 个核心能力、答案策略、写边界与产物类型；只读', status: 'live' },
]

/* ---------------- 概览 / 主页 ---------------- */

export const HOME_ENDPOINTS: EndpointSpec[] = [
  { method: 'GET', path: '/knowledge/graphs', desc: '本人及共享只读图谱列表，含is_public（统计卡：图谱数）', status: 'live' },
  { method: 'GET', path: '/learning/dashboard-progress', desc: '学科学习进度（统计卡：平均进度）', status: 'live' },
  { method: 'GET', path: '/practice/exercise-records', desc: '做题记录（统计卡：累计做题）', status: 'live' },
  // /review/due 与 /stuck-points?status=open 见 REVIEW/STUCK 清单（2026-10-10 契约测试去重）
  { method: 'GET', path: '/stuck-points?status=open', desc: '未解决卡点数（统计卡：卡点）', status: 'live' },
  // 学习日历/周报见 INSIGHTS 清单（2026-10-11 纵向触达立项）
]

/* ---------------- 学习洞察（学习日历 + 周报，纵向触达 2026-10-11） ---------------- */

export const INSIGHTS_ENDPOINTS: EndpointSpec[] = [
  { method: 'GET', path: '/learning/calendar?weeks=26', desc: '学习日历：按 UTC 日聚合做题数（周一列对齐）+ 连续作答天数（streak 宽口径）+ 每日学习时长分钟数', status: 'live' },
  { method: 'GET', path: '/learning/weekly?offset=0', desc: '周报：本周 vs 上周七指标（做题/正确率/新掌握/卡点解决/复习完成/学习时长；周起始周一）', status: 'live' },
  { method: 'POST', path: '/learning/time-log', desc: '学习时长批量上报（页面可见时长近似；单段服务端 clamp ≤3600s、批量 ≤50、非法项安静跳过；2026-10-11 落地）', status: 'live' },
]

/* ---------------- 今日复习（SM-2 间隔重复队列，落地方案·方向四） ---------------- */

export const REVIEW_ENDPOINTS: EndpointSpec[] = [
  { method: 'GET', path: '/review/due', desc: '到期复习项清单，独立复习卡仅返回标题及上次验证时间', status: 'live' },
  { method: 'POST', path: '/review/{item_id}/recall/enter', desc: '打开本人已到期的独立复习题，返回单选或填空及可选复查形式，刷新返回同题', status: 'live' },
  { method: 'POST', path: '/review/{item_id}/recall/submit', desc: '提交单选或填空复验，按规则更新 SM-2 并记录实际复查形式，重复提交不重复排期', status: 'live' },
  { method: 'POST', path: '/review/cards/generate', desc: '知识点闪卡批量生成（单次≤10；节点存在性以 ai 图数据为准，模板组卡零 LLM；身份冲突返回 skipped.identity_conflict 保留原卡，新卡次日到期）', status: 'live' },
  { method: 'POST', path: '/review/{item_id}/grade', desc: '三档回忆自评：忘了(重置明天) / 费劲(间隔微增) / 顺利(1→6→×EF)；同事务写评分流水（周报数据源）', status: 'live' },
  { method: 'GET', path: '/review/forecast?days=7', desc: '未来 7 天到期量前瞻', status: 'live' },
  { method: 'DELETE', path: '/review/{item_id}', desc: '移出复习队列', status: 'live' },
]

/* ---------------- 卡点本（对话困惑的结构化沉淀，落地方案·方向三） ---------------- */

export const STUCK_ENDPOINTS: EndpointSpec[] = [
  { method: 'GET', path: '/stuck-points?kg_id=&status=open|resolved', desc: '本人卡点清单（{total,items}；item_id补读第一页外原卡，返回定位含已解决条目）', status: 'live' },
  { method: 'POST', path: '/stuck-points', desc: '记入卡点（确认制：换题时提炼出的候选经用户确认才落库，source=chat）', status: 'live' },
  { method: 'POST', path: '/ai/analysis/stuck_extract', desc: '卡点提炼：做题问答会话 → 候选卡点（只出候选不落库；服务端注入已有卡点防重复；失败安静降级空候选）', status: 'live' },
  { method: 'PUT', path: '/stuck-points/{id}', desc: '标记已解决 / 编辑条目（PUT兼容PATCH；统一生命周期及归属不可编辑）', status: 'live' },
  { method: 'DELETE', path: '/stuck-points/{id}', desc: '删除卡点', status: 'live' },
  { method: 'POST', path: '/stuck-points/{id}/redo', desc: '卡点重做：返回该知识点题目 idList（前端带进练习面板）', status: 'live' },
  { method: 'POST', path: '/stuck-points/distill/preview', desc: '同点多条卡点 AI 归并建议（确认制不落库，2026-10-09 落地）', status: 'live' },
  { method: 'POST', path: '/stuck-points/distill/confirm', desc: '执行归并：旧条目 resolved + 新建归并条目（可追溯不删除）', status: 'live' },
]

/* ---------------- 基准库管理（普遍性地基，改善项 2/3/5） ---------------- */

export const BASELIB_ENDPOINTS: EndpointSpec[] = [
  { method: 'GET', path: '/knowledge/graphs?scope=base', desc: '图谱清单（scope 分级：base 基准 / material 资料，2026-10-09 落地；知识库页按分级过滤）', status: 'live' },
  { method: 'POST', path: '/kg/build', desc: '建库入口——上传规范教材构建基准图（可勾选"设为基准图"，默认资料图）', status: 'live' },
  { method: 'GET', path: '/kg/build/status/{task_id}', desc: '构建状态轮询（2026-10-09 起 processing 附 chunk 级进度 progress）', status: 'live' },
  { method: 'GET', path: '/kg/build/quality/{kg_graph_id}', desc: '构建质量报告：失败 chunk / 剪枝剔除 / 章节覆盖率 / 耗时（构建完成回写；旧图未采集 404 明牌）', status: 'live' },
  { method: 'PUT', path: '/knowledge/graphs/{id}/scope', desc: '仅本人私人图可改scope；共享图只读，私人base图仍受删除保护', status: 'live' },
]

/* ---------------- 个人资料（个人层内容增益，改善项 1/4） ---------------- */

export const MATERIALS_ENDPOINTS: EndpointSpec[] = [
  { method: 'POST', path: '/kg/merge/upload', desc: '上传笔记/讲义 → 追加合并进基准图（MERGE upsert，非新建孤图；已接通，见"笔记合并"页）；上传同时自动存档原文到"我的资料"；合并入口对文本类输入自动净化——剥「目录」块与 [mm:ss](url) 时间戳链接等自动生成物（2026-10-11）', status: 'live' },
  { method: 'GET', path: '/kg/merge/preview/{task_id}', desc: '合并预览：将合并 / 将新建节点清单（合并前确认制）；前端对向量疑似同义建议默认勾选并入、支持剔除节点', status: 'live' },
  { method: 'POST', path: '/kg/merge/confirm/{task_id}', desc: '确认落库（描述融合追加，超长候选 LLM 摘要；别名裁决回写；同名同关系边跳过；确认后笔记切片补灌 pgvector 进入 RAG 检索域，失败安静降级）；请求体支持 excluded_nodes 剔除节点（预览删除的不落库，相关边一并丢弃，剔除数随响应明牌；2026-10-11）', status: 'live' },
  { method: 'POST', path: '/kg/merge/discard/{task_id}', desc: '放弃合并——清理预览缓存，不落库任何内容', status: 'live' },
  { method: 'POST', path: '/kg/split/analyze', desc: '同名异义分析：节点关联边按对端顶层章聚成语境簇（规则可复算），产出拆分计划（确认制不落库；图谱页节点详情入口）', status: 'live' },
  { method: 'POST', path: '/kg/split/confirm/{task_id}', desc: '确认拆分：单事务新建拆分节点（挂来源簇顶层章）并重定向所选簇的边；题目/掌握度按名保留在原名节点', status: 'live' },
  { method: 'GET', path: '/materials', desc: '本人及共享资料清单（原文存档；可按 kg_graph_id 过滤；同名按账号区分）', status: 'live' },
  { method: 'GET', path: '/materials/{id}', desc: '查看资料原版全文（content 为 null 表示二进制资料不可预览）', status: 'live' },
  { method: 'DELETE', path: '/materials/{id}', desc: '删除资料：删原文存档 + 删该资料的检索切片；已并入图谱的知识保留', status: 'live' },
  { method: 'GET', path: '/knowledge/annotations', desc: '节点级个人标注（笔记/理解/复盘）清单', status: 'planned' },
]

/* ---------------- 错题共性（文本型状态输入，输入与消费思路·输入 4） ---------------- */

export const MISTAKE_ENDPOINTS: EndpointSpec[] = [
  { method: 'GET', path: '/mistakes/patterns', desc: '当前错题按知识点/题型只读汇总（已接通，错题共性页；不诊断具体误区）', status: 'live' },
  { method: 'POST', path: '/mistakes/insight', desc: 'AI 误区归纳：按知识点归纳当前错题的共性理解偏差与补救建议（手动触发，软证据仅供参考不落库；失败降级空归纳）', status: 'live' },
  { method: 'GET', path: '/practice/exercise-records?wrong=true', desc: '原始错题记录（已接通，共性的数据源）', status: 'live' },
  { method: 'GET', path: '/mistake-patterns', desc: '共性本清单：确认制落库的知识点×题型共性误区（按登录学生隔离；软证据不进掌握度）', status: 'live' },
  { method: 'POST', path: '/mistake-patterns', desc: '确认落库一条共性条目（同知识点×题型 active 幂等刷新描述；图谱锚点服务端核对）', status: 'live' },
  { method: 'PATCH', path: '/mistake-patterns/{id}', desc: '修改共性条目（改描述/建议/证据，或标记解决/重新打开）', status: 'live' },
  { method: 'DELETE', path: '/mistake-patterns/{id}', desc: '移除共性条目（仅本人）', status: 'live' },
]

/* ---------------- 偏好设置（状态类输入的档位，落地方案·user_preferences） ---------------- */

export const PREFERENCE_ENDPOINTS: EndpointSpec[] = [
  { method: 'GET', path: '/preferences', desc: '读取本人五项偏好：日期/目标/讲法/回答方式/AI个性化开关；缺行返回默认值不创建记录', status: 'live' },
  { method: 'PUT', path: '/preferences', desc: '保存偏好；日期/目标null清除，省略保留；开启后用于后续对话与新规划，不改变账本或旧计划', status: 'live' },
]

/* ---------------- 期末急救（试卷解析与复习路径，docs/plans/一人一课-期末急救） ---------------- */

export const OCR_ENDPOINTS: EndpointSpec[] = [
  { method: 'GET', path: '/ocr/limits', desc: 'OCR、建图与试卷共享上传限制；返回单文件/总大小、文件数、PDF 每批页数', status: 'live' },
  { method: 'POST', path: '/ocr/tasks', desc: '提交 PDF/图片 OCR；大 PDF 自动分批，结束页 -1 表示全文', status: 'live' },
  { method: 'GET', path: '/ocr/tasks/{task_id}', desc: '仅本人任务状态与completed_batches/total_batches；旧无归属或他人任务404', status: 'live' },
  { method: 'GET', path: '/ocr/tasks/{task_id}/result', desc: '下载 OCR ZIP；大 PDF 包含汇总 Markdown、分批 JSON/图片及原页范围说明', status: 'live' },
]

export const EXAM_ENDPOINTS: EndpointSpec[] = [
  { method: 'POST', path: '/exam/papers', desc: '上传试卷（PDF/MD/TXT）→ LLM 结构化拆题 → 按 kg_node_name 挂接基准图知识点（置信度分级）', status: 'live' },
  { method: 'GET', path: '/exam/papers/status/{task_id}', desc: '解析进度轮询；pending_confirm 时题目落库，低置信度挂接待人工确认', status: 'live' },
  { method: 'GET', path: '/exam/papers', desc: '试卷清单（状态：pending/processing/pending_confirm/completed/failed）', status: 'live' },
  { method: 'GET', path: '/exam/papers/{id}', desc: '试卷详情：题目清单 + 挂接结果（确认页数据源）', status: 'live' },
  { method: 'GET', path: '/exam/papers/{paper_id}/source', desc: '鉴权读取上传目录内原卷；缺文件404，供原卷对照', status: 'live' },
  { method: 'PUT', path: '/exam/questions/{id}', desc: '人工改挂知识点（服务端验证目标属于绑定图；失败不落库）', status: 'live' },
  { method: 'PUT', path: '/exam/questions/{id}/source-review', desc: '校对完整题面与显式来源核验；旧指纹/已入库卷409，草稿不放行；先迁移025', status: 'live' },
  { method: 'PUT', path: '/exam/questions/{id}/answer', desc: '人工改卷题参考答案（入库确认面板；只动 answer 不影响挂接，2026-10-13 答案校验闸接入）', status: 'live' },
  { method: 'POST', path: '/exam/papers/{id}/answer-preview', desc: '卷题答案预览与校验（入库前人工复核：生成缺失答案 + L0结构/L1复算/L2大模型盲测校验，只报告不拦截，2026-10-13）', status: 'live' },
  { method: 'POST', path: '/exam/papers/{id}/confirm', desc: '确认落定：挂接裁决生效，回写题数与总分（completed 后进入聚合）', status: 'live' },
  { method: 'DELETE', path: '/exam/papers/{id}', desc: '删除试卷及题目（图谱与题库不受影响；试卷不建图）', status: 'live' },
  { method: 'GET', path: '/exam/overview', desc: '多卷聚合+复习路径TopN；可选kg_graph_id，按图/名字统计，掌握度核对当前课程图与兼容UID；返回图ID/UID/冲突标记（B期末急救统计接口.md）', status: 'live' },
  { method: 'POST', path: '/exam/advice', desc: 'LLM 复习建议文案（规则算优先级、LLM 只管说法；失败回退规则文案）', status: 'live' },
]

/* ---------------- 视频导入（B 站链接 → 学习笔记，docs/plans/一人一课-视频导入-视频转笔记） ---------------- */

export const VIDEO_ENDPOINTS: EndpointSpec[] = [
  { method: 'POST', path: '/video/notes', desc: '提交视频转笔记任务（B 站 / YouTube；异步；字幕优先转写兜底；参数 style 三档 / screenshot / video_understanding）', status: 'live' },
  { method: 'POST', path: '/video/notes/upload', desc: '上传本地视频生成笔记（ffmpeg 提音频 → whisper 转写，零平台接口依赖）', status: 'live' },
  { method: 'GET', path: '/video/notes/status/{task_id}', desc: '轮询任务状态；terminal 时幂等回写并返回笔记 Markdown（目录锚点 + 原片时间戳跳转 + 截图内嵌）', status: 'live' },
  { method: 'GET', path: '/video/notes', desc: '视频笔记清单（新→旧，不含正文）', status: 'live' },
  { method: 'DELETE', path: '/video/notes/{id}', desc: '删除视频笔记（仅本人；顺带清理原片截图）', status: 'live' },
  { method: 'POST', path: '/video/notes/{id}/merge', desc: '一键合并进图谱：markdown 转交既有 merge 管线（确认制在前端合并预览承载；目标图缺省第一张 completed，2026-10-11 落地）', status: 'live' },
  { method: 'POST', path: '/video/notes/{id}/questions/generate', desc: '从视频笔记出练习题草稿（共用 ai 出题端点，草稿不入库；超时 180s 适配 LLM，2026-10-11 落地）', status: 'live' },
  { method: 'POST', path: '/video/notes/{id}/archive', desc: '笔记原文存入「我的资料」（不并图的独立动作：存档 upsert + 切片经 ai /video/notes/ingest-chunks 进默认检索域，deep 指定可问答；文件名与合并存档同名收敛，2026-10-11 落地）', status: 'live' },
  { method: 'GET', path: '/video/capabilities', desc: '能力探测（vl_ready 多模态配置 / whisper 模型缓存 / ffmpeg），前端开关明牌', status: 'live' },
  { method: 'GET', path: '/video/notes/shot/{task_id}/{file}', desc: '原片截图文件转发（笔记内嵌图片同域可达）', status: 'live' },
]

/* ---------------- 结构操作（过程性知识载体 M1 栈队/M2 链表/M3 树遍历+账本，docs/plans/一人一课-结构操作交互题） ---------------- */

export const OPERATION_ENDPOINTS: EndpointSpec[] = [
  { method: 'GET', path: '/operation/questions', desc: '结构操作题单（四类结构：栈/队列/链表/树遍历；expected_ops 随题下发供前端即时反馈；2026-10-11 落地）', status: 'live' },
  { method: 'GET', path: '/operation/status', desc: '结构操作三态统计（每题取最新判分，练习页模块卡口径；2026-10-11 落地）', status: 'live' },
  { method: 'POST', path: '/operation/questions/{id}/submit', desc: '终判：后端状态机对全操作序列复算（练习式错步可重试）；做对按客观题口径入掌握度、错步出卡点候选（确认制，2026-10-11 M3 落地）', status: 'live' },
  { method: 'POST', path: '/operation/questions/generate', desc: 'AI 出结构操作题草稿（链表/树遍历；ai LLM 产稿 → backend 状态机校验器逐题把关，不合格明牌淘汰；草稿不入库，超时 180s，2026-10-11 M2 落地）', status: 'live' },
  { method: 'POST', path: '/operation/questions/ingest', desc: '草稿确认入库（确认制第二步：前端勾选 + 服务端再过校验器防直灌坏题，单次≤10，2026-10-11 M2 落地）', status: 'live' },
]

/* ---------------- 既有核心功能（已接通，入口见导航） ---------------- */

export const CORE_LIVE_ENDPOINTS: EndpointSpec[] = [
  { method: 'POST', path: '/practice/recommendation/next', desc: '下一题推荐（后端已实现，页面待接；需登录，按薄弱/当前错题优先新题，附理由、支持本轮排除，无模型调用）', status: 'live' },
  // 旧 /learning/mastery/course 与 /knowledge 手工覆盖接口已移除；掌握度由做题记账。
  { method: 'GET', path: '/kg/graph/data', desc: '图数据（with_mastery=true需严格学生登录：当前图/兼容UID/有效作答合入 mastery 与 mastery_confidence，含未进入章树的知识点，null=未学过；掌握度按作答次数置信封顶，技能树解锁还要求 medium+；with_states=true 另合入本人学习状态角标计数 stuck_open/mistake_active/review_due，仅挂 >0）；目标路径共用，缺掌握度不判通关', status: 'live' },
  { method: 'GET', path: '/kg/graph/node-states', desc: '单知识点学习状态明细（需登录；node_name 必填、graph_name 可选）：未解决卡点描述/证据、活跃共性误区/补救、到期复习的具体题目/概念卡', status: 'live' },
  { method: 'POST', path: '/kg/migration/confirm/{task_id}', desc: '登录确认缓存映射，名字/UID双写；账本改名冲突或图状态变化409，预览不一致400', status: 'live' },
  { method: 'GET', path: '/kg/graph/neighbors', desc: '节点 1-hop 关联子图（双击知识点弹出，含邻居间内部边）', status: 'live' },
  { method: 'POST', path: '/learning/mastery/batch', desc: '批量掌握度（需登录；仅已作答节点；附 UID/统计/档位，空名单返回空）', status: 'live' },
  { method: 'POST', path: '/ai/agent/chat', desc: 'Agent 对话（需登录；服务端画像 + 检索掌握度标注，真实模型对比待验收）', status: 'live' },
  { method: 'POST', path: '/ai/chat/deep', desc: '深度解答（需登录；默认按教材检索注入出处；可选 source_document_ids 指定资料——仅基于该资料回答并标注（资料 章节路径））', status: 'live' },
  { method: 'POST', path: '/ai/chat/guided', desc: '引导式问答（需登录；题目问答的引导模式——题目上下文与判分状态服务端判定，题库参考答案仅讲解态注入；参数 level 1~3 / unveil / repeat / student_answer）', status: 'live' },
  { method: 'GET', path: '/practice/questions', desc: '题目列表（方向四将改为按薄弱加权："为你推荐"）', status: 'live' },
  { method: 'GET', path: '/practice/next-question', desc: '需学生登录；当前课程图刷题四档：未做→错题→跳过沉底→排除已做对；支持知识点/来源卷过滤与本轮 exclude_question_ids 排除（上限1000）；目标学习 prefer_easy=true 同档内先易后难，缺省仍随机，不改统计与范围', status: 'live' },
  { method: 'POST', path: '/practice/questions/{id}/skip', desc: '刷题流跳过落痕（未判分行记已见未做，跳过沉底立项 M1；不算作答不写账本，2026-10-12 落地）', status: 'live' },
  { method: 'GET', path: '/practice/question-status', desc: '需学生登录；当前课程图最新有效判分right/wrong（跳过态 skipped 仅刷题流消费，2026-10-12），无有效判分不返回键（分类题库徽标）', status: 'live' },
  { method: 'GET', path: '/practice/coverage', desc: '题库覆盖度全景（红=零题/黄=1~2/绿≥3 题源口径；章节聚合复用掌握度层级口径；priority_gaps 低掌握零题置顶；实时查询，2026-10-11 落地）', status: 'live' },
  { method: 'POST', path: '/practice/questions/coverage-generate', desc: '缺口补题草稿（双锚定：教材切片锚内容 + 同课程近题锚风格；kg_node_name 服务端强制为缺口节点；草稿不入库走 ingest 确认制，2026-10-11 落地）', status: 'live' },
  { method: 'POST', path: '/practice/questions/ingest', desc: 'AI 出题草稿确认入库（pending_confirm 落库口，视频笔记出题/覆盖缺口补题共用；服务端二次净化，2026-10-11 落地）', status: 'live' },
  { method: 'GET', path: '/daily/today', desc: '每日触达：当日画像快照+每日一题（需登录；当日行缺失惰性生成）', status: 'live' },
  { method: 'POST', path: '/internal/daily/refresh', desc: '每日触达定时预热（ai APScheduler 回调，X-Service-Token 认证，幂等）', status: 'live' },
]

// B提交契约：/practice/submit严格JWT，简答评分故障503不记账；客户端保留输入重试。
