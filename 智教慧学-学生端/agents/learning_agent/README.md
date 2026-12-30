# 学习 Agent 本地运行包

**教学应用超时（2026-12-30）** visual_apps 委托单次模型连接最多 15 秒，并受 PLANNING_VISUAL_TIMEOUT_SECONDS 的较小值限制。读取超时设置不变，不自动重试。普通模型连接仍为 5 秒。后端单次委托整体最多 150 秒并受任务截止约束。

**交互生成（2026-12-30）** 开放工作台统一轨迹的首次生成提示要求复用状态与历史。按提交回退的拒绝操作返回保留数据和更新反馈的状态；仅回退成功操作时保留自管历史。修复和其他入口不受影响。

**规划澄清（2026-12-30）** 生成应用和无需应用时 clarification 均为空字符串，仅缺少必需信息时写入问题并返回空槽。首轮和重试共用提示，校验协议不变。

**修复诊断（2026-12-28）** repair 本地结构日志使用固定规则区分补丁结构、原件缺失、未命中、匹配多处、未改变和尺寸问题，不输出原代码或异常内容。普通调用仍接受原有整页或多项补丁。仅离线工具 visual_w14_repair_lab 启用单点限制，拒绝重叠匹配，复验范围和结果见 W14 验收第 100 节。客户端错误与模型调用次数不变。

**制品纠错（2026-12-27）** compose 的 contract 错误可通过内部 X-Visual-Contract 返回 cumulative_kind、cumulative_scope、text_kind、text_labels、fields_bytes、html_bytes 之一。后端在原有修复预算内将固定中文提示放入下一次 compose 的 issues，不回传被拒制品或字段路径。

**开放工作台 C（2026-12-27）** 后端复用 context.experiment_control_protocol 的可选值 playTrace。显式新建工作台的交互槽在 compose、repair 阶段可获得统一运行时说明，排除共享栈与专用遍历。运行时管理 next、back、reset、inputs、index、恢复和状态上报，页面负责算法和渲染。补丁针对未内联的原片段。确定性可重放的短序列优先采用运行时，固定输入序列使用 fixedInputs 取代 read，由运行时绑定 runAll 并维护 done、步号、输入历史和前进按钮状态。自由输入有 next 时调用 read()。多按钮时去掉 next，给每个操作按钮独立 id 和 data-trace 属性，read(操作名) 返回包含操作和参数的单个字符串。新建时在 html 首个非空行单写 @playTrace:fixedInputs 或 @playTrace:read，在普通顶层脚本定义 initial、applyInput、render 和对应输入，由后端追加唯一入口。勿再调用 playTrace。旧独立调用仍兼容。声明或初始化失败时，后端可在原预算内针对原片段定向修复一次。声明页控件可定位时 tests 的 artifact 不含 HTML，依据题面、控件、初态和 snapshot_fields 推导预期，整套不能只检查播放进度。参数给定后能确定推进到终态时可声明 @playTrace:batch，用 read(state) 生成单步输入，applyInput 返回布尔 done，禁止循环点击。输入历史与算法状态合计须满足 16 KiB 快照限制，避免重复保存冗长记录。见 W14 接口第 3.22～3.29 节。手写交互须注册恢复监听并重新上报完整状态。见 W14 接口第 3.21 节。固定控件协议 w14_controls_v1 保持独立，见 W14 接口第 3.13 节。fixedInputs 和 batch 可在声明后第二行开放工作台 canvas 和 steps 均可接入统一运行时。fixedInputs 和 batch 可在声明后第二行单写 @controls，由工作台提供四个播放按钮；自定义布局省略此行，详见 W14 接口第 3.35 节。
栈与队列的 last_operation 未另行约定时，入栈、入队返回 null，成功标记与写入值另存。内部搬运不改变对外操作的返回值。模型响应校验日志将 JSON 对象解析失败、混合字段未声明的文本和其他契约冲突分别记为 json_object、undeclared_text、contract，保留 schema 和 sequence_schema。只记录固定分类。

**W14 实验反馈端点（2026-12-23，默认关闭）**：新增受服务令牌与学生委托校验的 `POST /visual-experiment/loop-feedback`。仅当 `PLANNING_VISUAL_LOOP_EXPERIMENT=true` 时开放，否则返回 404；端点只调用纯函数 `visual_agent_loop.build_loop_feedback()` 返回固定 `visual_agent_feedback.v1`，不调用模型、不修改冻结测试或发布状态。`/visual-apps/repair` 仅在 `issues` 携带经校验的 `loop_feedback` 且 `stop=false` 时，将其作为受控反馈数据附加给模型提示；`stop=true` 在模型调用前拒绝，未携带该字段时原请求与提示保持不变。最小闭环实验请求带 `context.experiment_control_protocol=w14_controls_v1` 时，仅对 compose/repair 额外追加固定控件协议提示（按钮 `#w14_<动作名>`、参数输入 `#w14_<动作名>_<参数名>`、读取输入并上报完整快照、片段安全边界）；最小闭环 repair 仅要求返回完整制品对象、不返回 `changes` 补丁（非该标记请求保持原提示）。未带该标记的请求提示不变。该端点仍是实验前置接线，未切换默认路径。W14 C 实验契约（2026-12-23）：`/visual-apps/{plan,compose,tests,repair}` 仅在请求 `context.experiment_contract` 通过 `visual_w14_c_model_contract.v1` 严格校验时追加快照字段/初值与精确用例名约束；普通请求无此键时提示与请求保持不变，`review` 不消费该契约。

单次操作计数使用 number 与 result_scope=last_operation，含查询在内的每次对外操作重新计数。累计操作量使用数值字段及 cumulative=true，不能同时标注 last_operation。计划复核优先列出可表达的逻辑序列轨迹，再判断验收项。

plan_check 的 finding 可带 continues_from 指向更早的验收项 id。双方均须有 sequence，后项初态必须等于前项复算终态。独立实验和从原始初态完整重放的复位流程不填该字段。

计划修订复验时，observations.original 仅用于检查是否遗漏旧要求，评分依据为当前 slot.acceptance。若首轮有序列轨迹，observations.sequences 保留初态与操作，observations.continues_from 保留各项接续关系，包括没有前项的 null。

内部模型输出校验失败时，503 响应在 X-Visual-Error 为 invalid_output 时可附 X-Visual-Reason，限 json_object、schema、sequence_schema、undeclared_text、contract。首次 tests 失败使用固定分类提示重试一次，未知或重复分类回退通用提示，不向浏览器转发。

教学应用 review 的 runs 内，before、intermediate、after 可为单次请求内的整数画面编号（0 有效），只表达相等关系。same_layout_as_run_index、same_trace_as_run_index 从零起引用前面完全相同的布局、轨迹。原始浏览器证据留在后端，编号变化不证明功能通过。
教学应用的 tests 阶段在 issues 含 missing_checks 时仅补缺失操作，不套用初测的三例要求。已有用例及断言由后端冻结，追加后完整复验。

教学应用内部响应 usage 的 prompt_tokens 和 completion_tokens 缺失时各自返回 null，后端按未知调用记账并累计已知部分。

## AgentArts 工作台内运行

工作台镜像通过 Docker 命名构建上下文直接复制本包与提示词。云端启动原 `service.create_app`，与工作台共享进程，独立监听 `127.0.0.1:8081`，由 `AI_SERVICE_TOKEN` 校验委托。原工作台继续使用原独立服务。云端调用规划、诊断、辅导和协调时只走回环，按原模型合同读取 `DEEPSEEK_API_KEY`、`DEEPSEEK_BASE_URL`、`DEEPSEEK_MODEL`、`PLANNING_AGENT_ENABLED` 和 `PLANNING_RATE_LIMIT_PER_MINUTE`。密钥仅由部署环境注入。无公网出口时，可为云端单独设置 `PLANNING_MODEL_PROXY`，值为 `http://<私网 IPv4>:18504`。只允许以 CONNECT 连接 `api.deepseek.com:443`，TLS 证书在 Agent 端校验。未配置时沿用直连。构建与切换见[部署指南](../../部署指南.md#agentarts-工作台直迁2026-12-12)。

**2026-12-18 MCP 工具增补**：`trace_prerequisite_gap` 加入助手 MCP 与 P4 共用只读工具（`POST /api/learning/mcp` 的 `tools/list` 共 8 个工具）。工具按当前学生课程图谱返回可信先修候选、掌握度与决策，不写掌握度、不发题、不返回答案键；独立验证期拒绝、个性化关闭拒绝；委托绑定的 `node_uid` 仍受授权节点枚举限制，全课程 MCP 允许传 `node_uid` 并由服务层按课程图谱校验。闭包由 AI `POST /kg/prerequisite-gap` 计算。见[先修诊断接口](../../docs/interfaces/先修诊断与前置检查-接口-2026-12-14.md)。

**2026-11-30 架构硬化**：模型连接改为进程内共享连接池，避免每次调用重新 TLS 握手；新增并发闸门、请求体上限、结构化访问日志、`GET /ready`、`GET /version` 与受保护的 `GET /metrics`。后端委托超时统一大于 Agent 模型超时（默认 30 秒），修复“后端先放弃、模型仍在跑”的重复计费风险。模型请求显式携带 `temperature`/`max_tokens`，调用记录新增 `prompt_sha256` 用于质量回归归因；backend 规划、诊断、辅导和局部重规划审计已保存该指纹。JSON 解析统一到 `json_parse.py`，历史对话不再用当前守卫复检。P4 检查点/BFS、练习、演示、诊断/计划/复习、学生卡、能力路由、确定性收尾分别拆到 `p4/coaching.py`、`practice.py`、`demo.py`、`roles.py`、`personalization.py`、`routing.py`、`finish.py`，`runtime.py` 从 3,928 行降到约 1,669 行。backend 新增 `tool_specs.py` 作为只读工具唯一元数据表，策略、P4 动作清单、助手 manifest 和 P4 `ToolDefinition` 从它派生；执行适配器仍按助手/P4 两条入口保留。

**传输与限流（2026-11-30）**：对 429/500/502/503/504 做有界指数退避（默认最多 2 次，支持 `Retry-After`；流式正文一旦发布不重试）；新增按学生分钟级滑动窗口限流和 `PLANNING_AGENT_ENABLED` kill switch。限流是进程内计数，多实例部署时按实例生效，不冒充全局配额。新增配置见下方“显式调用 DeepSeek”表。

**流式请求体回放（2026-12-04）**：`BodySizeLimitMiddleware` 回放已缓冲的请求体后，后续 `receive` 必须委托原始 `receive` 等待真实断开；不能立即返回 `http.disconnect`，否则 `StreamingResponse` 会把流当作客户端断开并取消，表现为 200 但 0 行事件，后端误判为 `MODEL_UNAVAILABLE`。

**回答范围（2026-12-04；2026-12-08 调整）**：协调者先判断学生问的是定义、步骤、复杂度、易错点、条件、对比还是完整讲解，只回答被问到的部分；一句话/简要问题用 1～3 句且只给答案，不附 `chunk_id`、`quote`、`unreviewed` 或事实卡状态。事实卡 `found=true` 时只选相关字段，不主动罗列 conditions/steps/invariants/common_errors。**回答正文不再输出任何“unreviewed / 未审校 / 不是已审教材结论 / 证据来自项目讲义或基准语料 / 出版教材”之类审校或来源免责声明**（学生明确要求依据/逐字引用时也只用 `chunk_id`/`quote` 给出来源，不附加免责句）；审校与来源状态只保存在回合元数据中。

**2026-12-01 收尾**：请求体上限改为 ASGI 层按实际字节计数，分块请求也不能绕过；服务令牌支持 `PLANNING_SERVICE_TOKEN_PREVIOUS` 双令牌轮换；新增容器镜像、构建标识注入和夜间压测流水线。容器与轮换步骤见下方“容器与滚动发布”。

**2026-12-04 模型 HTTPS 证书修复**：模型调用统一在 `llm_planning.py` 注入 `truststore`，改用系统证书库，与 AI 服务一致。代理开启 TLS 解密时，`certifi` 不含代理根证书会导致间歇性 `CERTIFICATE_VERIFY_FAILED`；表现为 `/ready` 正常但回合落到“模型服务暂时不可用”。新增依赖 `truststore>=0.9`，本机外部 venv 需同步安装。

**2026-12-02 旧契约删除**：`POST /plan`、`roles/diagnosis.py`、`roles/tutoring.py`、`adapters/` 和 `diagnosis_samples.py` 已删除；`PLANNING_LEGACY_PLAN_ENABLED`、旧 `/plan` 指标和 `/capabilities` 旧字段同步移除。backend `PlanningClient` 只向 `/v2/plan` 发送 v0.2；历史 v0.1 任务仍可只读查看，但重新规划会返回 410，需重新创建任务。Schema 从 67 份降到 63 份。详见[旧契约删除记录](../../docs/engineering/Agent旧契约删除-2026-12-02.md)与[验收](../../docs/verification/Agent旧契约删除验收-2026-12-02.md)。

**2026-12-02 生产边界补口**：新增可选服务间请求签名/防重放（HMAC-SHA256 + 时间窗 + nonce，Redis 共享去重）、Nginx 网关限流和 Prometheus/Grafana/Alertmanager 本地观测栈。请求签名默认关闭，设置 `PLANNING_SIGNING_SECRET` 后生效；网关与监控启动见 `local-run/docker-compose.observability.yml`。真实 DeepSeek 120 条留出集已跑通 120/120。见[签名接口](../../docs/interfaces/Agent请求签名与防重放-2026-12-02.md)、[网关接口](../../docs/interfaces/Agent网关限流-2026-12-02.md)、[监控接口](../../docs/interfaces/Agent监控告警部署-2026-12-02.md)与[120 条验收](../../docs/verification/Agent真实模型120条与分层压测-2026-12-02.md)。

通用算法演示沿用 `/teaching/step`。当后端委托 `process_demo_request` 并提供唯一动作 `demonstrate_process` 时，Agent 提议简短的逐步状态或发起针对性澄清。后端验证步骤结构并以草稿展示，权限和判分仍由业务服务控制。见[工作台接口](../../docs/interfaces/教学Agent-Capability层与意图路由-2026-11-23.md#2026-11-28-主动外部检索和通用算法过程)。

`/route-capability` 在能确定方法的单动作中也可填写既有的 `actions[].method`。提示词要求保留学生提供的结点、方向、边权、数组及目标值。服务端按已知方法核对并优先使用学生原话，Agent 的方法候选只用于工具调用。

正式阅读追问通过现有 `/teaching/step` 的 `last_observation.reading_focus` 传入已校验的教材段落或演示帧。助教基于该位置与相邻同位置问答回答，使用单轮的只读收尾契约。见[阅读位置接口](../../docs/interfaces/教学运行时任务上下文与显式工具收尾-2026-11-23.md#阅读位置追问2026-11-25)。

**2026-11-18 当前行为**：学习助手已并入 `/student/plan`，旧 `/student/agent` 仅重定向。学习交互取消每日、任务、活动及目标修订的累计次数限制，调用审计、同号幂等与单次超时/工具循环终止继续保留。以下旧轮的额度说明是历史口径。目标理解 `GoalUnderstandInput.clarifications` 取消五条上限，原始回答全部保留，总上下文仍限 6000 字符；后端超长时先明确提示，不截断旧条件、不调用模型。配套更新 `GoalUnderstandInput.schema.json` 与后端目标会话读口。没有新模型配置。最短路径演算由业务后端确定性执行，不走模型新端点。见[合并及教学反馈验收](../../docs/verification/学习助手与对话工作台合并验收-2026-11-18.md)。

学习副驾试点（2026-11-17）：8081 新增受保护 `POST /workspace/step`。服务令牌和委托学生标识须一致；转给模型的内容不含委托账号标识。每次委托只产生一个 JSON 动作，诊断/辅导共用此入口；后端限时、限制工具并校验结果。规划复用现有目标确认和任务控制器，无新模型配置或迁移。见[接口](../../docs/interfaces/学习工作台MCP工具-2026-11-13.md#学习副驾试点)与[验收](../../docs/verification/学习工作台MCP工具验收-2026-11-13.md#学习副驾试点验收)。

副驾 `trace` 支持无向 BFS、计数器循环队列和 `tree_inorder`；中序的根与左右孩子由原话提取，步骤状态绑定原话，计步与复算由业务后端执行。`sources` 返回索引，不能单凭它输出具体算例结论。

**2026-11-16 工具编排增量**：新增受保护 `/choose-learning-tool`，与原角色共用服务/模型配置，每次只选择一次工具或已有动作；后端按观测驱动最多四轮选择，统一六个只读工具、身份与范围、每日额度和持久回执。模型不获得 JWT/服务令牌/标准答案，也不执行业务写入。新增三份 `ToolDecision*` Schema；网页 `/student/agent` 可用规则检查和原任务入口。真实 deepseek-flash 的两份合成卡点已驱动不同检查参数，尚未发布 AgentArts 云应用。见[接口](../../docs/interfaces/Agent工具编排与限时委托-2026-11-16.md)、[验收](../../docs/verification/Agent工具编排验收-2026-11-16.md)及[云接入](../../docs/engineering/AgentArts学习工具发布接入-2026-11-16.md)。该运行入口是现有 FastAPI 服务，不依赖历史 SDK 样例 `/invocations`；SDK 样例未验证不能冒充本轮云发布。

**2026-11-17 预算收尾**：`ToolDecisionContext.finalize_only` 默认 false，第四轮或时间不足时为 true 且 `tools=[]`，只接受 finish；违约返回 `FINALIZATION_REQUIRED`。后端最终整理失败时可重新核验并保留已有动作，响应附 `close_reason/gaps`，不把程序收尾算作模型成功。工作台明确个人补学请求复用现有助手接口，检查在对话内完成并可恢复；题面核对继续使用原副驾。小测未作答时自由说明替换为固定邀请，避免提前泄露结论。详见[本轮接口](../../docs/interfaces/Agent预算收尾与工作台接续-2026-11-17.md)。

树图对话内小测（2026-11-14）复用 `/diagnose`。后端先保存小测回答，再带已同步的 BFS 或二叉树遍历错答及 `teaching_context.assessment` 委托 Agent。新增能力枚举和两类上下文，运行时仅允许尚待核验的能力。三份诊断 Schema 随后端一起部署。见[教学诊断接口](../../docs/interfaces/Agent教学诊断与核验闭环-2026-11-05.md#树图对话内小测)。

发布候选抽查后，树图小测交给模型的原题证据缩为编号及对错，教学建议根据已保存的小测结果生成。原题观察仍由程序复核并构造显示摘要。输入与输出 Schema 保持兼容。

BFS 精选辅导（2026-11-14）：后端筛选公开教材导读，阅读沿用 `/tutor` 的 `supplementary_sources` 和审核方向，提交后沿用补充讲解。Agent 不访问外部站点，模型 Schema 与服务配置不变。见[接口](../../docs/interfaces/学习工作台MCP工具-2026-11-13.md#bfs-对话式辅导)。

BFS 绘图意图（2026-11-15）：8081 新增受保护 `POST /extract-drawing-intent`，只从学生消息提取无向边、起点和“画到 X 第 n 次入队/出队”的目标步骤，不生成图或步骤；`DrawingIntentDraft` 只允许 `intent/clarify/reject`，顶点必须原话出现，边表最多 12 条。后端校验图结构后调用确定性 `simulate_example`，独立验证仍要求先记受助。一次委托固定 1 模型/0 工具、无重试，不写业务库。见[接口](../../docs/interfaces/学习工作台MCP工具-2026-11-13.md#对话绘图agent-提取参数)与[验收](../../docs/verification/学习工作台MCP工具验收-2026-11-13.md#对话绘图-agent-提取参数验收)。

目标理解提示（2026-11-13）：区分学生背景、教学偏好与学习对象；只有背景时追问学什么。保持原 Schema、调用额度及引文校验。工作台树图和判题由业务端规则生成，当前未通过 MCP 或外部搜索生成，见[目标确认贯穿执行](../../docs/interfaces/目标确认贯穿执行-2026-11-10.md)。

角色与能力注册表增量（2026-11-12，2026-12-02 更新）：本包仍是**一个服务、三个产品角色、多个能力端点**。`role_registry.py` 统一维护角色—能力—端点表；8081 新增受服务令牌保护的 `GET /capabilities`，返回 `service/topology/roles/capabilities/service_endpoints/fallbacks/deprecated`。`planning.understand_goal` 是 planning 的前置能力，`planning.local_replan` 是 planning fallback，`tutoring.section_qa`/`tutoring.section_tutoring` 是 tutoring 专用能力。旧 `/plan` 及其 `planning.legacy_plan` 能力已于 2026-12-02 删除；新规划只走 `/v2/plan`。接口与验收见[角色与能力注册表](../../docs/interfaces/Agent角色与能力注册表-2026-11-12.md)与[验收](../../docs/verification/Agent角色与能力注册表验收-2026-11-12.md)。

目标澄清会话增量（2026-11-09）：`GoalUnderstandInput` 新增可选 `clarifications`（最多 5 轮），原始目标与已保存回答共同作为引文池；`GoalSpan/GoalConstraint.quote` 必须逐字来自原目标或某条回答。澄清摘要只消费 `object/question`，单字对象（如“栈”）允许，漏问号时补齐且不产生“。？”；夹带的 `action/constraints/uncovered` 在契约层清空。Agent 仍为“清单 + 摘要”两次模型请求、零工具、无重试；会话持久化、轮次预算与幂等在后端 `learning_goal_sessions`/`learning_goal_session_turns`（迁移 040）完成。接口与验收见[目标澄清会话](../../docs/interfaces/目标澄清会话-2026-11-09.md)与[验收](../../docs/verification/目标澄清会话验收-2026-11-09.md)。

小节完整辅导增量（2026-11-09）：8081 新增受保护 `POST /tutor-section`，在单轮问答之上支持多轮前文（最多 3 轮/12000 字符）、本人最近错题、前置能力与确定性证据摘要；输出 `answer/focus/check_question/error_analysis/error_refs/uncertainty/followup/citation_source_ids`。错题分析只作待核对假设，引用只能来自本次 `资料1…资料4`（来源 `kind` 支持 `textbook/personal/rule`），错题引用只能来自 `1…N`；一次委托固定 1 模型/0 工具/无重试。新增 `SectionTutoringInput/Context/Source/Error/Prerequisite/Turn/Proposal/CallRecord/Run` 9 份 Schema，调用记录角色 `section_tutoring`，旧契约兼容；需配套后端 039 迁移与 `/learning/sections/tutor`。接口与验收见[小节完整 Agent 辅导](../../docs/interfaces/小节完整Agent辅导-2026-11-09.md)与[验收](../../docs/verification/小节完整Agent辅导验收-2026-11-09.md)。

章节级自由问答增量（2026-11-09）：8081 新增受保护 `POST /ask-section`，只消费后端提供的当前小节可见教材/规则/本人资料来源与本人最近错题；输出严格 JSON（answer/citation_source_ids/uncertainty/followup），引用只能从本次来源编号选择。一次委托固定 1 模型/0 工具/无重试；硬过滤、独立预算、幂等请求与持久审计在后端完成。新增 `SectionQaInput/Context/Source/Error/Proposal/CallRecord/Run` 7 份 Schema，旧契约兼容；需配套部署后端 038 迁移与 `SECTION_ASK_DAILY_LIMIT`/`SECTION_ASK_SECTION_LIMIT`。接口与验收见[小节自由问答](../../docs/interfaces/小节自由问答-2026-11-09.md)与[验收](../../docs/verification/小节自由问答硬过滤与独立预算验收-2026-11-09.md)。

自由目标理解增量（2026-11-08）：8081 新增受保护 `POST /understand-goal`，先列 `current/condition/excluded` 清单，再生成摘要；每次委托固定两次模型请求、零工具、无重试。新增 8 份 Goal Schema（`GoalSpan`、`GoalConstraint`、`GoalInventory`、`GoalSummaryDraft`、`GoalUnderstandInput`、`GoalUnderstandContext`、`GoalCallRecord`、`GoalUnderstandRun`），清单失败降级为空清单，摘要失败返回 `success=false`。清单提示包含“JSON”字样以兼容 DeepSeek `response_format=json_object`；越权守卫、子句兜底、“缺失条件/排除项强制进 constraints”和“课程主题误拒兜底”在后端完成，审计返回 `added/fallback`，不把程序兜底算成模型能力。接口与边界见[自由目标理解服务端契约](../../docs/interfaces/自由目标理解服务端契约-2026-11-08.md)及[验收](../../docs/verification/自由目标理解服务端接入验收-2026-11-08.md)。

扩写召回增量（2026-11-11）：`GoalSummaryDraft` 新增可选 `search_terms`（提示 1～3 个，契约最多 8 个），仅用于口语、模糊、错别字或同义说法的候选召回；清晰目标为空，`clarify/reject` 在契约层清空。该字段不进入条件、排除项、完成依据或新目标，不额外增加模型调用；后端清洗后只做确定性图谱/能力召回，并记录 `plan.recall`/`audit.recall`（source/terms/used/rejected/before/after）。接口见[目标确认贯穿执行](../../docs/interfaces/目标确认贯穿执行-2026-11-10.md)，验收见[LLM 扩写召回验收](../../docs/verification/LLM扩写召回验收-2026-11-11.md)。

栈逆序表述增量：后进先出描述每次弹出当前栈顶；只有全部元素先入栈再连续出栈，整体输出才是整体输入的逆序。生成提示与两端有限词形拒绝同步保留此条件，沿用content/invalid_content及原失败占额，不改写旧回答。无新配置或Schema；容量条件的真实复验、教材仓库勘误及数据库快照暂缓边界见[本轮接口](../../docs/interfaces/Agent链栈容量复验与教材勘误-2026-11-06.md)。

教学内容抽检轮的容量增量：栈资料中的“链栈不存在栈满上溢”不能作为无条件结论复述；生成提示要求保留内存充足的前提或节点分配失败的可能，Agent及后端对已观察到的无条件表述独立拒绝，不替换原文冒充成功。模型Schema/公开字段不变，无新增配置。该历史轮保持共享资料只读、修复后未追加真实抽样，边界见[教学抽检验收](../../docs/verification/Agent诊断方向与教学内容抽检验收-2026-11-06.md)；后续复验见上段。

规划v0.2失败诊断：GenericRun.call_record使用兼容的PlanningCallRecord，新增可选validation_failure，仅固定分类、字段、长度/响应摘要及已校验活动模式/数量，不保存模型原文或候选ID。动态output_schema和required_activity_modes按当前冻结策略要求活动精确顺序/数量，非proposed仍为空活动并说明缺口；双端资源/新题/时间校验不变。仅GenericRun导出Schema变化，旧v0.1和成功提案不变，后端配套保存受限私有回执；无新增配置。

辅导失败诊断：TutoringRun.call_record可选validation_failure记录固定阶段/规则、受限字段、响应字符数及SHA-256；不保存模型原文、输入值或异常消息。MODEL_TUTORING_INVALID与公开响应保持兼容；后端只在可信委托匹配后保存为私有调用审计，不用于学习证据或页面展示。旧记录无该字段仍有效，失败不重发、不退还占用；TutoringRun导出Schema随该字段更新，无新增配置。未取得补充来源时，动态输出Schema限定supplementary_text为空串、supplementary_citation_ids为空数组，提示词同步说明；后续校验仍拒绝自行补造的补充内容，不清空后冒充成功。

连续追问增量：TutoringModelInput v0.1新增默认空conversation（最多3轮/12000字符），仅同目标、同权限的已校验前文，由后端复核资源/回执/来源后注入。前文不能升级答案权限，审核选择路径继续只选编号。27份Schema仅TutoringModelInput变化，旧请求/输出兼容；字段与部署边界见[追问接口](../../docs/interfaces/Agent连续追问与可配置额度-2026-11-05.md)。额度在后端创建任务时冻结，新增后端配置名为LEARNING_AGENT_TOTAL_LIMIT、LEARNING_AGENT_PLANNING_LIMIT、LEARNING_AGENT_DIAGNOSIS_LIMIT、LEARNING_AGENT_TUTORING_LIMIT、LEARNING_AGENT_DIAGNOSIS_ATTEMPT_LIMIT、LEARNING_AGENT_TUTORING_ACTIVITY_LIMIT；新默认24/4/4/16及2/6，历史NULL仍12/4/4/8及2/2。Agent本次委托仍固定1模型/0工具，不重试；已保存回答与实际/未知调用成本分开展示。

有来源拓展与诊断语义增量：`/tutor` v0.1新增可选supplementary_sources、knowledge_status和supplementary_choices，输出新增默认空的supplementary_text/supplementary_citation_ids；补充内容与原题解分开引用，提示权限拒绝补充来源。后端只检索同图可见文档和两页固定HTTPS教材；Agent不自行联网，模型只见来源短别名/标题/片段，不见URL或账号。公开数学/递归核心使用审核方向，模型只选choice_id与supplementary_choice_id，双端原文匹配；本地文档自由解释仍需语义审查。27份导出Schema仅TutoringModelInput/TutoringProposal/TutoringRun变化，旧不传增量的契约兼容；无新配置/迁移，需配套更新后端。字段、冻结/权限及边界见[来源接口](../../docs/interfaces/Agent有来源拓展与诊断语义-2026-11-05.md)和[验收](../../docs/verification/Agent有来源拓展与诊断语义验收-2026-11-05.md)。

有teaching_context的新栈诊断：运行时输出移除summary，模型证据移除assisted；Agent按可信观察及核验对错构造summary，后端逐字匹配，不以没有受助记录确认原因或排除审题。skill_gaps/hypotheses仍是待核验假设；旧自由请求和历史结果兼容，不改写既有审计。每次仍1模型/0工具，检索不提高答案权限或原调用额度。

**运行契约（2026-11-05，2026-11-08 增加 `/understand-goal`，2026-11-09 增加 `/ask-section`、`/tutor-section`，2026-11-12 增加 `/capabilities`，2026-11-15 增加 `/extract-drawing-intent`，2026-12-02 删除 `/plan`）**：8081提供受保护 `/v2/plan`、`/diagnose`、`/tutor`、`/replan-local`、`/understand-goal`、`/ask-section`、`/tutor-section`、`/extract-drawing-intent`、`/capabilities`。每次局部委托固定1模型/0工具，不自动重试；自动触发、可靠待办和确认采纳在业务后端。现行任务冻结额度见页首追问接口；036首版12/4/4/8及2/2只用于历史NULL任务。失败、stale、发送未知均占额，原4份LocalReplan及其他契约兼容；外环字段见[自动调度接口](../../docs/interfaces/Agent自动受阻调度与局部重规划-2026-11-05.md)。

栈教学核验增量：诊断v0.1新增可选 `teaching_context`（程序复算观察、审核能力/前置描述、本人背景及已保存核验结果），输出可选 `skill_gaps`（能力ID、具体待核验假设、实际错答引用与不确定性）。模型可组织解释；运行时输出Schema只列尚未通过的能力并要求skill_gaps字段，能力ID、错答引用、正确焦点及已通过核验能力均双端复核。前置描述为教学目录，不冒充图谱先修边；背景为软证据，不能确定本题错因。后端另行生成/复算2～3个不计分小题，答案键不进入模型或未回答公开结果；保存核验本身零模型、零学习账本，主动更新诊断仍用原预算。无新配置或迁移，需配套部署后端及DiagnosisModelInput/DiagnosisProposal/DiagnosisRun三份Schema。契约及历史兼容见[教学核验接口](../../docs/interfaces/Agent教学诊断与核验闭环-2026-11-05.md)，实际边界见[验收](../../docs/verification/Agent教学诊断与核验闭环验收-2026-11-05.md)。

诊断v0.1增加可选 `diagnosis_choices`（最多3项，完整诊断内容加choice_id）；中序由后端复算所选/参考序列、根位置和首差异，提供review/demonstrate/collect核验方向。模型仅返回严格编号，Agent展开审核内容，后端逐字段匹配，不接受改写事实/引用/动作；正确焦点仅collect。选择模型只接收审核方向及短证据别名，不额外发送原题、选项或目标。未知树格式/参考不符时后端委托前暂缓，栈教学核验契约见页首增量；旧未传上下文的请求保留兼容。每次1模型/0工具，无重试，持久占额不变；不能由有限核验方向确定真实困难原因。公开API及数据库不变，27份Schema中的DiagnosisModelInput需配套更新。

本增量的字段/历史兼容见[诊断事实接口](../../docs/interfaces/Agent诊断事实选择与补习返回-2026-11-05.md)，真实采证与隔离补习页面边界见[验收](../../docs/verification/Agent诊断事实选择与补习返回验收-2026-11-05.md)。需与本轮后端配套部署；旧客户端不传方向的自由生成不具备本轮中序事实保障。

补习选择增量：诊断可选 `remediation_context` 包含规则版本及最近两项错答/受助证据ID，后端与受阻调度共用不同变式、全同步及至少一次受助条件；Agent核对窗口、错答与帮助，模型只见短别名。该事实仅支持考虑短程核验，原因仍不确定，collect仍允许。局部规划可选 `diagnosis_next_action` 保留review_rule/practice_with_help；后一动作的proposed安排必须含practice，双端拒绝只阅读，允许no_change/needs_resources。公开API与预算不变，需配套更新DiagnosisModelInput及LocalReplanInput两份Schema；字段见[补习衔接接口](../../docs/interfaces/Agent补习选择依据与动作衔接-2026-11-05.md)，真实模型与页面边界见[验收](../../docs/verification/Agent补习选择依据与动作衔接验收-2026-11-05.md)。

以下按日期倒序保留历史增量，不代表当前新增：

**2026-11-03 诊断增量**：真实诊断已接通，8081提供受保护 `/diagnose`，`llm_diagnosis.py`只消费后端已提交回执窗口。输出暂定原因、错答证据、不确定性及下一步核验/建议，无工具或业务写入权限；一次委托1次模型调用。诊断持久幂等和每尝试2次/每任务4次预留由后端承担，当时未含跨角色总预算，现行预算见页首。新增4份Diagnosis模型Schema，原15份保持兼容；旧 `diagnosis-sample` 手写契约已于 2026-12-02 随旧角色契约删除。详见[诊断接口](../../docs/interfaces/诊断Agent真实闭环-2026-11-03.md)和[新对话交接](../../docs/engineering/Agent开发交接-2026-11-03.md)。

**2026-11-03 通用框架增量**：8081 新增受保护 `/v2/plan`，后端提供专题策略及最小本人事实，中序遍历与栈的入栈出栈顺序已共用真实模型/采纳/执行服务。新增四份 Generic Schema，旧 11 份与 SDK 8080 样例兼容。详见[通用框架接口](../../docs/interfaces/Agent通用框架与双专题-2026-11-03.md)和[验收](../../docs/verification/Agent通用框架与双专题验收-2026-11-03.md)。模型 HTTPS 始终保持证书校验。

真实服务在本目录运行 `python -B -m learning_agent.service --env-file E:\agentarts\config\planning.env --port 8081`。配置中的 `PLANNING_SERVICE_TOKEN` 必须与后端 `AI_SERVICE_TOKEN` 一致；它与 DeepSeek Key 均只留工程外。`GET /health` 只证明进程能响应并返回配置存在性；`GET /ready` 受服务令牌保护，模型凭据缺失时返回 503；`GET /version` 返回构建标识，`GET /metrics` 返回进程内请求数/延迟文本指标。所有业务端点校验 `X-Service-Token` 与可信委托的 `X-Student-ID`，禁止浏览器直连。`--host`/`PLANNING_AGENT_HOST` 可改绑定地址，容器部署时用 `0.0.0.0`。

本地样例与契约检查不需要 API Key、华为云 AK/SK、数据库或 Redis；显式 `llm-sample` 命令可调用 DeepSeek，需模型 Key。使用 `agentarts-sdk==0.1.10`，开发解释器位于 `E:\agentarts\.venv\Scripts\python.exe`。

当前独立环境已经安装好，无需重复安装。新建同类 Windows 环境时可先创建 Python 3.12 虚拟环境，再用 `python -m pip install -r requirements.local.lock.txt` 重建本次固定依赖；`requirements.txt` 声明固定 SDK、httpx 和 python-dotenv，均已在锁定清单中，无需更新本机依赖。完整锁定清单是本机验证记录，后续 Linux/ARM64 容器需单独验证。

规划有固定规则样例和独立的真实模型入口，真实入口支持已确认的中序遍历与栈顺序两专题。资料解释、提示和提交后讲解使用独立契约；自动受阻外环复用诊断，仅在需要时委托短程补救。目标识别是后端有限目录短语匹配，不代表任意目标语义理解；实际验证边界见页首关联验收。

## 路径与版本管理

- 仓库版本：`G:\数媒\智教慧学-学生端\agents\learning_agent\`，与契约/验收文档一同提交到本轮分支。
- E 盘运行工程：`E:\agentarts\agents\learning_agent\`，交付时复制相同源码并逐文件核对 SHA-256。两处均可独立运行，E 盘工程不引用 G 盘 Python 或业务服务。
- Python、虚拟环境、SDK、缓存仍在 `E:\agentarts\`；源码工程不另建虚拟环境。模型配置独立放 `E:\agentarts\config\planning.env`，不进入源码同步清单或 Git。后续修改先更新仓库版本，检查 E 盘是否有本地改动后再同步。

## 直接运行

在 PowerShell 执行：

```powershell
Set-Location 'E:\agentarts\agents\learning_agent'
& 'E:\agentarts\.venv\Scripts\python.exe' -m learning_agent.cli sample normal
& 'E:\agentarts\.venv\Scripts\python.exe' -m learning_agent.cli check-samples
& 'E:\agentarts\.venv\Scripts\python.exe' -m learning_agent.cli describe-roles
& 'E:\agentarts\.venv\Scripts\python.exe' -m learning_agent.cli describe-capabilities
& 'E:\agentarts\.venv\Scripts\python.exe' -m unittest discover -s tests -v
```

启动本地 HTTP 服务：

```powershell
& 'E:\agentarts\.venv\Scripts\python.exe' agent.py --port 8080
```

另一个 PowerShell 窗口可调用：

```powershell
Invoke-RestMethod -Uri 'http://127.0.0.1:8080/ping'
Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8080/invocations' -ContentType 'application/json' -Body '{"sample_id":"normal"}'
```

入口只接受白名单样例名，固定绑定 `127.0.0.1`。SDK 请求头中的用户/会话标识不作为学生认证；`/invocations` 也不提供任意业务 JSON 的执行入口。SDK HTTP 200 只说明本地处理器返回，须继续看 `success` 和 `proposal.status`，不是学习业务提交成功。

诊断契约命令展示人工编写的输入/输出示例及触发条件，显式返回 `diagnosis_performed=false`，没有调用诊断模型。HTTP 入口仍只处理原规划样例，不接受 `role=diagnosis` 或客户端自选角色。

## 显式调用 DeepSeek

本机已将既有 DeepSeek 凭据配置到工程之外的 `E:\agentarts\config\planning.env`。不要在聊天发送、在命令参数填写或提交 Key。普通测试不会读取此文件，只有以下命令会发送合成任务并产生模型用量：

```powershell
Set-Location 'E:\agentarts\agents\learning_agent'
& 'E:\agentarts\.venv\Scripts\python.exe' -B -m learning_agent.cli llm-sample normal --env-file 'E:\agentarts\config\planning.env' --model deepseek-flash
```

| 本地配置名 | 含义 / 默认值 |
| --- | --- |
| DEEPSEEK_API_KEY | 仅本地保存的模型凭据，必需 |
| DEEPSEEK_BASE_URL | `https://api.deepseek.com` |
| DEEPSEEK_MODEL | `deepseek-flash` |
| PLANNING_TIMEOUT_SECONDS | 30，允许 1～60 秒；后端委托超时必须更大 |
| PLANNING_MAX_OUTPUT_TOKENS | 4096，允许 256～8192；讲解类可单次覆盖 |
| PLANNING_TEMPERATURE | 0.2，允许 0～2；路由/工具选择单次可降到 0 |
| PLANNING_TOP_P | 空（使用供应商默认），允许 0～1 |
| PLANNING_MAX_CONCURRENCY | 16，允许 1～128；进程内同时向上游发起的请求上限 |
| PLANNING_MAX_RETRIES | 2，允许 0～3；仅重试 429/5xx，流式正文发布后不重试 |
| PLANNING_RETRY_BASE_SECONDS | 0.5，允许 0.1～5；指数退避基数，支持 `Retry-After` |
| PLANNING_RATE_LIMIT_PER_MINUTE | 30，允许 0～600；0 关闭按学生分钟限流 |
| PLANNING_VISUAL_TIMEOUT_SECONDS | 互动图示规划/生成单次读取超时，默认 120 秒，范围 1～120 秒 |
| PLANNING_VISUAL_PLAN_MAX_OUTPUT_TOKENS | 互动图示规划输出上限；见 `settings.py` 默认 |
| PLANNING_VISUAL_MAX_OUTPUT_TOKENS | 互动图示单次生成输出上限（含推理），默认 24576，允许 512～100000。任务总预算另计，已有显式配置优先 |
| PLANNING_VISUAL_RATE_LIMIT_PER_MINUTE | 互动图示端点独立限流桶；见 `settings.py` 默认 |
| PLANNING_VISUAL_LOOP_EXPERIMENT | false；设为 true 才开放 W14 实验反馈端点 `/visual-experiment/loop-feedback`，不调用模型、不改默认 `/visual-apps` 路径 |
| PLANNING_ROUTE_CACHE_TTL_SECONDS | 0，允许 0～3600；0 关闭进程内路由短 TTL 缓存 |
| PLANNING_ROUTE_CACHE_MAX_ENTRIES | 256，允许 1～4096；路由缓存 LRU 上限 |
| PLANNING_AGENT_ENABLED | true；false 时业务端点返回 503，`/ready` 报告未就绪 |
| PLANNING_SIGNING_SECRET | 空；设置后业务请求必须带 HMAC 签名，留空只校验服务令牌 |
| PLANNING_SIGNATURE_SKEW_SECONDS | 300，允许 30～3600；请求时间戳允许的偏移秒数 |
| PLANNING_SIGNING_NONCE_TTL_SECONDS | 600，允许 60～86400；nonce 去重保留时间，至少为时间窗两倍 |
| PLANNING_SIGNING_NONCE_REDIS_URL | 空；多实例共享 nonce 时填写 Redis URL，留空为进程内去重 |
| PLANNING_SERVICE_TOKEN_PREVIOUS | 空；令牌轮换期间接受的上一个服务令牌，轮换完成后删除 |
| PLANNING_MAX_REQUEST_BYTES | 512000，允许 16384～8000000；ASGI 层按实际字节计数 |
| PLANNING_BUILD_ID | unknown；部署时写入构建标识，供 `/version` 核对 |
| PLANNING_AGENT_HOST | 127.0.0.1；`main()` 的绑定地址，容器部署时改成 `0.0.0.0` |

配置由 `settings.py` 管理，进程环境变量优先于显式文件；不自动搜索业务 `.env`。2026-11-03 核对[官方模型表](https://api-docs.deepseek.com/)，用户指定 V4.1 Flash 对应 API 标识 `deepseek-flash`。使用 [JSON 模式](https://api-docs.deepseek.com/guides/json_mode/)。生成式 UI 的 /visual-apps 全阶段及 /visuals 规划和生成显式[开启思考](https://api-docs.deepseek.com/zh-cn/guides/thinking_mode/)，强度 high，不传 temperature 和 top_p。成功响应须有非空推理内容或正数推理令牌回执，只消费公开答案，不保存推理正文。原有其他调用仍默认关闭思考；超时、非成功状态、截断、空内容、格式/规则不符都会失败，不自动重试或退回固定样例。

`LlmPlanningAgent.plan(model_input, context, budget)` 返回 `ModelPlanningRun`，只有 `success=true` 且 `proposal.status=proposed` 才得到候选安排；仍需 A 再鉴权/查版本并事务采纳。输入简介必须与所有合法候选逐一对应且版本相同；模型不接收 JWT、学生 ID、原作答、邮箱或正文。简介/目标按不可信数据处理，不能提升候选权限。

`ExecutionBudget` 在请求前累计实际尝试次数，失败也占预算，可在同一可信委托的 HTTP 读取与多次模型调用间复用。调用记录同时含本次与累计次数、服务端报告的 token 数（未知为 null），不落业务库；跨进程持久预算和跨角色编排尚未实现。

2026-12-01 起，9 个模型调用类的 key 检查、预算扣减、transport 调用和 `RoleRejected → ModelRunError` 统一走 `model_runner.ModelRunner`：SectionQa/SectionTutoring/Diagnosis/Tutoring/GenericPlanning 使用 fresh `ExecutionBudget`，Planning 使用共享 budget，Goal/Local/Drawing 使用 precheck 计数。提示词、JSON 解析、领域校验、`validation_failure` 和记录 Schema 仍留在各能力类；接口见[模型调用统一层](../../docs/interfaces/Agent模型调用统一层-2026-12-01.md)。

## 容器与滚动发布（2026-12-01）

仓库提供 `Dockerfile`，构建上下文固定为 `agents/learning_agent`。镜像不含模型 Key 和服务令牌，运行前把工程外 `planning.env` 挂到 `/run/secrets/planning.env`：

```bash
docker build --build-arg PLANNING_BUILD_ID="$(git rev-parse --short HEAD)" \
  -t learning-agent:local .
docker run --rm -p 8081:8081 \
  -v /path/to/planning.env:/run/secrets/planning.env:ro \
  learning-agent:local
```

- 构建标识通过 `--build-arg PLANNING_BUILD_ID` 注入，`GET /version` 与 `/health` 的 `build` 字段返回该值；本地直接运行时仍用同名环境变量。
- 默认 Docker Hub 不可达时，可用 `--build-arg BASE_IMAGE=docker.m.daocloud.io/library/python:3.12-slim` 切换基础镜像源；2026-12-01 本机用该源完成构建和启动验证。
- 镜像内置健康检查 `/health`；编排方在接流量前应再查受保护的 `/ready`，确认模型凭据、服务令牌和 kill switch 状态。
- 滚动发布建议使用蓝绿或逐实例替换：新实例 `/ready` 通过后切流；旧实例先置 `PLANNING_AGENT_ENABLED=false` 停止接收业务请求，等在途请求结束后停止。Agent 没有独立排空接口，不把 `/health` 当成业务就绪。
- 多实例的分钟限流、路由缓存和进程内指标都按实例生效；全局配额、Prometheus 聚合、面板和告警由部署侧采集，不在服务内冒充全局状态。

## 压测与夜间流水线（2026-12-01）

```bash
# 默认只压 /health，不调用模型、不产生费用
python tools/load_test_service.py --requests 200 --concurrency 20 --fail-on-error
# 业务端点需显式提供 payload、服务令牌和数字学生 ID
python tools/load_test_service.py --method POST --path /route-capability \
  --payload tools/fixtures/route_practice.json --token "$PLANNING_SERVICE_TOKEN" --student-id 900
```

`.github/workflows/agent-nightly.yml` 夜间默认只做无模型健康压测；仓库变量 `ENABLE_REAL_MODEL_NIGHTLY=true` 且配置 `DEEPSEEK_API_KEY` 时才启动真实模型单条路由冒烟。压测脚本的延迟是客户端观测值，不是服务端 SLA；运行前确认测试账号和模型预算。

## 网关限流与监控（2026-12-02）

Agent 本身仍只绑本机或容器内端口；公网入口由 `local-run/nginx/agent-gateway.conf.template` 提供：

- 按 IP 120 次/分钟、按学生 30 次/分钟，burst 只吸收短时突发；`/metrics` 只在 9091 内部监听，不挂公网端口。
- 启动：`docker compose -f local-run/docker-compose.observability.yml up -d`，需设置 `PLANNING_SERVICE_TOKEN`；Agent 不在宿主机 8081 时设置 `AGENT_UPSTREAM`。
- Prometheus 抓 `agent-gateway:9091/metrics`，Grafana 自动加载 `Learning Agent 概览`，Alertmanager 把告警发到本地 `alert-sink`。
- 详见[网关接口](../../docs/interfaces/Agent网关限流-2026-12-02.md)与[监控接口](../../docs/interfaces/Agent监控告警部署-2026-12-02.md)。

## 一个服务、三个角色、多个能力端点

```text
learning_agent/
├── shared.py                可信上下文、资源范围、版本、预算和调用记录
├── contracts.py             规划 v0.1 格式及原共用类型的兼容导出
├── planner.py               原规划导入的兼容入口
├── roles/planning.py        规划的固定规则实现和建议校验
├── llm_planning.py          DeepSeek 协议、独立模型契约及共用规则校验
├── model_runner.py          模型请求统一层：key/预算/传输/错误事实
├── route_cache.py           /route-capability 的进程内短 TTL 缓存
├── execution.py             可信委托内共用的实际请求预算
├── settings.py              显式模型配置，凭据隐藏
├── visual_generation.py     互动图示规划/生成严格 JSON 与校验
└── role_registry.py         角色—能力—端点注册表、fallback 标记
```

| 角色 | 能力 | 端点 | 状态 |
| --- | --- | --- | --- |
| planning | `tool_decision` | `POST /choose-learning-tool` | current（有界工具编排） |
| planning | `understand_goal` | `POST /understand-goal` | current（pre-planning） |
| planning | `generic_plan` | `POST /v2/plan` | current |
| planning | `local_replan` | `POST /replan-local` | fallback |
| diagnosis | `attempt` | `POST /diagnose` | current |
| tutoring | `activity` | `POST /tutor` | current |
| tutoring | `section_qa` | `POST /ask-section` | specialized |
| tutoring | `section_tutoring` | `POST /tutor-section` | specialized |
| tutoring | `example_intent` | `POST /extract-drawing-intent` | specialized |
| tutoring | `visual_plan` | `POST /visuals/plan` | specialized |
| tutoring | `visual_app` | `POST /visual-apps/{phase}` | specialized |
| tutoring | `visual_generate` | `POST /visuals/generate` | specialized |

服务级端点为 `GET /health` 与受服务令牌保护的 `GET /capabilities`。三者共用一个运行包，不新增三个服务或 LLM 监督器；局部重规划是 planning 的 fallback，不是独立角色。后端确定性控制器掌握角色调用和业务推进；旧角色工具口仍是声明；新增 tool_decision 由后端工具循环实际执行，原 JWT MCP 与限时委托 MCP 共用执行器，不给模型业务写权限。`PlanningAgent.plan_with_record` 保持离线零调用语义；新模型路径使用独立 `ModelCallRecord` 与实际计数，二者记录均不落库。`describe-roles` 查看三角色状态，`describe-capabilities` 查看完整注册表。

## 后端数据输入适配（已退场）

2026-12-02 已删除 `adapters/backend_http.py`、`adapters/backend_rows.py`、`adapters/planning.py` 及对应的 `test_backend_http.py`/`test_input_adapter.py`。这些是 A 线预研适配层，不是当前生产运行时；当前 Agent 不直接读取后端事实。后续 A 线若重新接入，需要按当时契约重新提供适配器，不能从旧分支直接恢复。backend 的 `GET /api/learning/agent-facts` 已于 2026-12-03 删除。

## 样例及结果

所有资源、账号、任务和版本都是合成夹具，使用 `fixture:` 前缀，不对应真实题号/图谱 UID。每个 `samples/*.json` 同时包含输入、测试专用可信上下文及预期结果；可信上下文只允许本地样例加载器使用，不能作为未来客户端请求格式。

| 样例名 | 预期 |
| --- | --- |
| normal | 学习资料、练习和两道不同结构新题的建议 |
| cold_start | 如实标注无历史，不推断学生能力 |
| assisted_then_new | 已用帮助的题不作独立验证，改用其他合法新题 |
| resource_shortage | 返回资源缺口，不降低验证要求 |
| needs_clarification | 范围未确认，返回澄清 |
| time_constraint | 时间不足，返回澄清，不把到期当学会 |
| cross_account | 拒绝其他账号快照 |
| stale_version | 拒绝过期任务版本 |

## 契约与后续接入

辅导模型 v0.1 使用可选 `guidance_choices`（最多4项；`choice_id/title/text/citation_resource_ids`）。后端为两个专题的提交前提示准备3个审核方向，为栈提交后讲解准备复算的完整/关键步骤，为中序提交后讲解准备完整/空子树/父节点返回三类复算块。选择模式只让模型返回严格 `{choice_id}`，实际文字与引用取自可信方向，不接受改写；所选文字可以包含当前权限已授权的节点/参考结果，模型不另接收原题选项、原始资料或回执。两端保留泄题与语义守卫，后端逐字匹配方向；未知格式、非法树结构、空栈出栈或参考答案不符时委托前暂缓。资料解释保留自由生成并继续抽检。每次仍1模型/0工具、无重试，旧失败记录与占额保留。内部字段结构不变，详见[双专题接口](../../docs/interfaces/Agent双专题复算辅导与恢复边界-2026-11-05.md)与[验收](../../docs/verification/Agent双专题教学与可靠性验收-2026-11-05.md)。

局部规划仍只允许learn/practice；提示词及双端校验拒绝把补习练习称作“做/充当/算作独立验证”的已观察错误，原完成策略保持冻结。这类有限文本守卫不能证明所有理由都正确，真实模型建议仍需复核。

`schemas/` 当前共 64 份，覆盖规划 v0.1、通用规划 v0.2、诊断/辅导模型 v0.1、局部规划 v0.1、自由目标理解、小节自由问答、BFS 绘图意图、教学协调者/能力路由/工作台副驾合同及调用记录；旧格式保持兼容，新增字段须同步本 README 与对应 `docs/interfaces/`。2026-12-02 已删除 `DiagnosisInput`、`DiagnosisResult`、`TutoringInput`、`TutoringResult` 四份旧角色契约快照，数量由 67 降到 63；2026-12-18 新增 `AnswerBasis.schema.json`，数量为 64。用 `python -m learning_agent.cli export-schemas` 重新生成；`tests/test_schema_snapshot.py` 会阻止仓库快照漂移。2026-12-01 小节问答/辅导新增可选 `checkpoint_feedback`（`label/hint/submitted_at`），只作为上一次检查点偏差的待核对线索，不写成确定错因或掌握结论。模型路径使用 `learning-planning-model.v0.1` / `engine=llm`，不会修改旧零调用结果格式；两条路径共用活动校验。

`local_replanning.py` 的 `LlmLocalReplanner` 只消费后端提供的已提交证据摘要、冻结策略、原活动锚点和合法候选，输出 `LocalDraft`（proposed/no_change/needs_resources）。最多选择两个 learn/practice，不生成试题或独立验证，不降低通过要求；校验总时间、版本和身份。`/replan-local` 与其他真实接口使用相同服务令牌/学生委托检查，缺 Key 零调用，非法输出不修补重发。完整 JSON 外壳与字段见关联接口。

`PlanningAgent.plan(request, context)` 只产生建议。`TrustedContext` 必须由后端从当前登录态、任务和版本构造；`validate_proposal` 可供后端适配前复用，仍不能代替真实资源重查、鉴权、数据库事务、请求幂等或写回回执。两棵新树是首链可校准默认值，由可信完成策略控制，不是所有学习目标的通用达标线。

后续模型凭据与 AgentArts 平台凭据分别配置，真实凭据不进入源码、样例或 Git。首轮交接见仓库 `docs/interfaces/B线首轮规划契约-2026-11-03.md`；当前结构及诊断格式见 `docs/interfaces/三角色边界与诊断契约-2026-11-03.md`，本次验证见 `docs/verification/三角色结构与诊断契约验收-2026-11-03.md`。
## 教学动作路由

`/route-capability` 与 `/teaching/step` 支持可选 `turn_context`。后端负责投影同会话引用、公开等待、实际结果、授权工具及预算，默认启用的后端需要配合支持该字段的 Agent。滚动升级时先更新 Agent，或暂设 `TEACHING_RUNTIME_CONTEXT_ENRICHMENT_ENABLED=false`。关闭时两端使用原输入，详见[内部接口](../../docs/interfaces/工作台ReAct上下文投影-接口-2026-12-08.md)。

2026-12-18 起 `/route-capability` 与 `/teaching/step` 新增可选 `knowledge_pack`（`knowledge-pack.v1`，dict，`json.dumps(ensure_ascii=False).encode()` ≤ 8192 字节；旧请求不传时字段不发送且行为不变）；`/teaching/step` 输出新增可选 `answer_basis`（`graph_verified | unregistered_relation_general_knowledge | no_basis` + ≤240 字符 `note`，严格 `extra="forbid"`）。小包不可用、无 `knowledge_pack` 的旧路径不要求该字段。提示词只允许使用包内节点/关系/动作，`quoted` 才可写原句/`chunk_id`，`relation_only` 不补原句，`unseen` 不说薄弱，`counterparts.relation=null` 时对比须标“图谱未登记”并用 `unregistered_relation_general_knowledge`；回复正文优先只使用包内节点/关系，通用知识补充不得冒充图谱证据。接口见[知识图谱小包与 Agent 融合](../../docs/interfaces/知识图谱小包与Agent融合-接口-2026-12-18.md)。
2026-12-18 个人资料与错题挂图对接（PR3）：`knowledge_pack.personal` 由后端填入；提示词要求仅 `personal.status=ok` 且 `attachments` 非空时才可引用本人确认资料，quote 必须逐字来自 `personal.attachments[].quote`，并与教材分两段并列标出“教材：…”与“你的资料（文件名）：…”（不合并、不判断对错）；错题只陈述真实计数且不当作掌握度；`none/unavailable` 不得提及“你的资料/你的笔记/你的错题”。后端协调者叠加 `PERSONAL:` 硬校验，拒绝无资料假声明与编造引文。接口见[个人资料与错题挂图接口](../../docs/interfaces/个人资料与错题挂图-接口-2026-12-18.md)。

工作台演示使用已有 `actions[].instruction` 和 `method`，保留学生对旧算例的原始修改。遇到后端拦截的演示，`/teaching/step` 可在 `last_observation.kind=demo_mismatch` 中收到预期、实参和差异，在本轮权限内补救一次。如果执行层无法核验演示引用，协调者通过 `last_observation.kind=demo_reference_unavailable` 收到原因，只能澄清原始数据或询问是否换新例。题型约束没有匹配候选时通过 `last_observation.kind=practice_constraint_unmet` 反馈；解释已校验的归并演示时可引用 `turn_context.reference.first_split`。详见[演示约束与结果校验](../../docs/interfaces/工作台意图执行与结果校验-接口-2026-12-08.md)。

`has_task` 表示后端已校验本轮绑定本人进行中或已暂停的正式任务。为 false 时，模型在其他教学能力中选择，开始学习目标仍由学生通过显式入口确认。

`POST /route-capability` 接收后端传入的本轮目标、可选的同会话历史和当前演算条件。输出可带按顺序执行的只读动作（最多六项）、针对当前题目的澄清问题和仅提示约束。动作的 `hints_only` 可省略或设为布尔值；只有明确全程仅提示或单动作时才使用根约束。答后讲解由后端绑定到对应作答，协调者的 `last_observation` 带当前步骤和来源用途。动作授权、输入校验及等待恢复由业务后端负责。路由契约更新需要后端与 Agent 协同部署。

2026-11-30 起，模型输出后的确定性兜底集中为 `ROUTE_RULES` 有序规则表（30 条，规则 ID、触发条件和作用集中可审计）；响应新增只读 `matched_rules`，访问日志记录 `rule_ids`，不记录学生原话。规则只做安全兜底，不替代模型语义判断，也不进入判分、掌握度或正式写权限。接口见[路由规则表](../../docs/interfaces/Agent路由规则表-2026-11-30.md)。

2026-12-03 起，`/route-capability` 在缓存和模型前执行 `premodel_route`，首批只处理 `has_task=true` 的明确“继续本任务”（`task_continue_command`）；含糊、复合、无任务、旧题重答和跨课程请求仍交给模型。响应新增 `route_path=deterministic|model`，`/metrics` 新增 `learning_agent_route_path_total`。接口见[回合接管、路由与主动核验](../../docs/interfaces/Agent回合接管路由与主动核验-接口-2026-12-03.md)。

`/teaching/step` 入参新增可选 `personalization_context`（只读学生卡摘要）和 `teaching_policy`（支架上限建议：`recommended_strategy`、`hint_rung`、`max_hint_rung`、`fade_rule`）。Agent 只读；独立验证时 `max_hint_rung` 不超过 2，不得给完整解。缺省兼容旧请求。2026-11-26 补全后，后端在答对/答错/求助时自动更新 `hint_rung` 和 `last_take_up`，并把上下文预算元信息作为 `context_budget` 传入；学生卡压缩体新增 `last_reflection`（阶段、0～3 分、建议、下一步提示），Agent 只读，不得把反思当掌握度。合同 Schema 与 14 条路由统一由 `learning_agent/agent_contracts.py` 导出，测试比对 `service.py` 防漂移。接口见[学生卡与学习主线](../../docs/interfaces/学生卡与学习主线-2026-11-26.md)与[个性化教学补全](../../docs/interfaces/个性化教学补全-2026-11-26.md)。

## 教学回复流

后端可为 `POST /teaching/step` 发送 `Accept: application/x-ndjson`。Agent 返回受服务令牌保护的 `chunk`、`result` 或 `error` 帧，并在收到完整 DeepSeek 结果后做原决策 Schema 校验。业务端只为普通讲解提取顶层 `reply`，可预览范围由业务端的学习权限决定。其余调用继续用原 JSON 响应。模型流只读取公开正文增量及用量字段。[DeepSeek 接口](https://api-docs.deepseek.com/zh-cn/api/create-chat-completion/)

## 在线资料与开放题动作

协调者使用 `find_reference` 结果中的标题、发布者、语言、出处和状态选择下一步。在线发现条目标为待核。资料导读用于说明原站导航，引用需有受授权的原文证据。

`review_open_answer` 仅在学生请点评本人作答时列入允许的动作。用学生完整原话，选择概念、推理、证明、复杂度、程序或写作量表。按结论、依据、边界给可核对的逐项修改建议。没有收到作答时先请学生补充。产物由后端验证并标为待人工复核，正式分数由现有业务入口处理。详见[运行时契约](../../docs/interfaces/教学Agent-Capability层与意图路由-2026-11-23.md)。

## 生成式教学应用 v2

复用已有模型和服务鉴权。后端发送 X-Service-Token、X-Student-ID 以及与请求头一致的 student_id 字符串。POST /visual-apps/{phase} 与旧互动图共用学生限流、visual_timeout_seconds 和 visual_max_output_tokens。每个阶段一次独立请求，模型重试为零。成功响应附 usage 的 prompt_tokens 和 completion_tokens。制品累计字段、文本标记或字节数不合规时，本地日志仅追加固定 rule 编号，不含模型内容或字段路径，HTTP 分类不变。模型失败或返回非法结构为 503。

- plan 接收 instruction、source、mode、selection、context 和 previous。返回 intent、plan，最多四个槽，缺条件可返回 clarification。
- 当 mixed 字段的值为字符串时，真实文本数据须显式声明 text_data=true，状态码须列入 labels。两种声明互斥。测试不能将未声明的显示文案用作混合字段的返回值断言。可选 result_scope 仅区分 last_operation（最近一次操作）、history（历史累计）、state（当前状态），不携带实例结果。
- 完整复位默认恢复初始输入、空值表示和操作返回值，题设另有约定时优先遵循题设。拒绝操作和复位分开取证，不能用复位后的状态证明上一步已拒绝。
- plan_check 在高风险槽生成前按原始要求、意图和槽核对每一项验收条件。findings 按 id 覆盖全部验收项，只有 fail 可提出完整 correction，修订后须另一次对照原文复核。可完整表达单一逻辑序列时，finding 附加 sequence，含 initial、steps、result、items。步骤为 insert、remove、peek 或 reset，末步结果按当前验收句或纠正句记录。复核时不得丢失或替换原操作。首次响应不符合协议时，后端可带 issues 重发原计划一次，与修订复核共用两次上限。日志仅记阶段与固定错误类别。
- compose 在此基础上接收 intent、slot 和 plan_hash，输出绑定槽及状态协议的自足 HTML 片段，上限 65536 字节。
- tests 针对 artifact 设计声明式动作与末次状态预期。review 用 observations 和原始要求独立核对每项验收条件。
- compose 返回的 snapshot_fields 是生成测试前固定的快照字段说明，包含 kind、meaning、labels，旧制品缺失时为空对象。原地修复不得改写。tests 可读取完整说明，reference 接收类型、枚举和累计量标志。仅宿主布尔字段 done 额外传递生命周期定义。其他字段 meaning、制品实现和测试预期不传递。
- recount 只接收 instruction、intent、slot 和含单个带编号输入及控件的 observations，独立返回 additive、rule 和累计量增量程序 program。不能见到制品、测试预期、争议值或原参考程序。
- reference 根据 instruction、intent、slot 和 observations 中的初始状态、控件、步骤和目标键独立生成同步 JavaScript 函数表达式 program（上限 12000 字符）。contract 取 consistent、conflict 或 unclear，仅 consistent 返回非空 program。value_sensitive 表示至少一条用例在轮换同一控件的不同输入后应改变被断言的结果。Agent 不执行源码。
- repair 凭 issues、artifact 和计划返回完整候选。后端独占修复预算、安全检查、运行验证与发布，不能将模型自审当作真实运行证明。

严格字段见 learning_agent/visual_apps.py。只发送本人授权且最小化的来源上下文，禁止在 instruction 之外拼接系统指令。模型不可访问服务令牌、直接调用业务工具或执行学生代码。

- explain 接收当前版本的标题、意图、状态快照及学生问题，仅返回纯文本 answer 和 usage。由宿主确认提问，后端负责再次检查来源和 revision。
- tests 可用只读的初始控件、快照和候选测试进行执行前复核。repair 可返回 changes，每个 before 须唯一匹配，依次替换，返回前复核制品大小，业务端仍执行所有安全与运行检查。

宿主只读请求 LearningUI.requestData({request_id,kind}) 中 kind 仅支持 verification、presentation，分别返回当前展示版本的验证范围或标题和来源类型。请求 ID 仅限 1 至 64 位 ASCII 字母、数字、下划线与短横线。应用监听 dataResult 和 requestDenied。初始化与核心操作不得依赖该可选信息。

遍历实验按教学目标在 plan 选择 traversal.graph.v1 或 traversal.tree.v1，后续阶段按槽使用同一协议。生成、测试及修复均须遵守[遍历快照与控件约定](../../docs/interfaces/生成式UI任务接口-2026-12-18.md)。后端按初始结构独立复算，测试不提交嵌套对象的局部预期。

生成式 UI 按槽选择核验协议，组合结构以对外操作为准。规划、重规划均保留原始题设。见[模型独立评测](../../docs/verification/生成式UI模型独立评测-2026-12-19.md)。

教学应用模型已响应但结果解析或结构校验失败时，内部 503 额外携带 X-Visual-Error 头，值为 invalid_output。连接失败、未配置模型以及普通 503 不带此标记，禁止据此重建制品。内部 503 仅在 X-Visual-Error=invalid_output 时可附带 X-Visual-Prompt-Tokens 和 X-Visual-Completion-Tokens。各自仅接受单个规范十进制非负安全整数。缺项仍计已知部分，双零或不完整计入未知调用；后端不向浏览器转发这些头。

### 生成式 UI 嵌套快照（2026-12-21）

`snapshot_fields` 中对象或对象数组可用 `fields` 声明子字段。独立参考方只接收嵌套键名、类型、可空性和数组元素类型，不接收实现或预期答案。声明后逐层核对键集合和类型，旧格式可省略。

## 教学应用模型故障（2026-12-26）

受保护的 `/visual-apps/{phase}` 调用在模型故障 503 上增加 `X-Visual-Failure`，限定为 MODEL_BUSY、MODEL_TIMEOUT、MODEL_UNAVAILABLE、MODEL_HTTP_300 至 MODEL_HTTP_599、MODEL_INCOMPLETE、MODEL_RESPONSE_INVALID、MODEL_RESPONSE_TOO_LARGE、MODEL_EMPTY_OUTPUT 或 UNCLASSIFIED。已有 invalid_output 单独处理。上游 200 的内容截断、空输出或结构异常仅按已知项发送 X-Visual-Prompt-Tokens 和 X-Visual-Completion-Tokens，计数须为 0 至 2^53−1 的整数。缺项保持未知，不据此重试。普通后端仍返回通用错误，分类仅供内部 Agent 调用方使用。

受保护的 `/visual-apps/{phase}` 在 503 且 X-Visual-Failure 为 MODEL_TIMEOUT 时，可附加 X-Visual-Timeout-Stage。仅按 HTTPX 异常类型记录 connect（建立连接）、write（写入请求）、read（读取响应）或 pool（等待连接池）。采集器只接受单个合法值，字段缺失、重复、异常或分类不符时 timeout_stage 为 null。阶段不证明供应商已接收或计费。超时不补记零令牌，不自动重试。
