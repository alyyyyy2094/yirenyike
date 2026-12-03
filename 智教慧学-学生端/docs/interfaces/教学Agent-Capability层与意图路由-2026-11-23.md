# 教学 Agent Capability 层与意图路由

> 类型：接口 | 状态：已实现并本机验证 | 创建：2026-11-23 | 更新：2026-11-24 | 负责人：实施 AI Agent
> 关联：[计划](../plans/一人一课-教学Agent-Capability层与意图路由完整改善计划-2026-11-23.md) / [验收](../verification/教学Agent-Capability层与意图路由验收-2026-11-23.md) / [P4 教学状态](教学AgentP4教学状态与协调者接口-2026-11-20.md) / [P5 正式命令](教学AgentP5正式命令适配-2026-11-20.md)
> 边界：本层不替换 P3 持久回合、P5 正式命令、P6 内容与 P7 学情；正式写默认关闭不变；无数据库迁移。

## 1. 能力注册表

`GET /api/learning/workspace/runtime/capabilities` 返回 7 个核心能力：

| ID | 标签 | 答案策略 | 写边界 |
| --- | --- | --- | --- |
| `tutor` | 讲解 | full | none |
| `practice` | 出题带练 | hints_only | review_only |
| `demo` | 演示 | full | none |
| `diagnose` | 诊断 | full | none |
| `plan` | 规划 | full | none |
| `review` | 复习 | hints_only | review_only |
| `task` | 任务 | full | formal |

合同在 `backend/app/services/teaching_runtime/capabilities/spec.py`。`CapabilitySpec` 声明 prompt 包、工具白名单、必需上下文、答案策略、写策略、退出条件与产物类型。主对话采用 auto，显式能力字段供旧客户端及结构化操作使用。

## 2. 回合字段

`POST /api/learning/workspace/runtime/turns` 新增可选字段：

```json
{
  "course_id": 1,
  "request_id": "preview-chat-...",
  "message": "带我做一道 BFS 题",
  "capability": "practice",
  "visual_spec": {"kind": "graph", "algorithm": "bfs", "nodes": ["A", "B"], "edges": [["A", "B"]], "start": "A"},
  "example_id": "graph-bfs-next-01"
}
```

| 字段 | 说明 |
| --- | --- |
| `capability` | 注册表 ID 或 `auto`；省略时普通消息默认 `tutor`，显式 `formal` 命令默认 `task`；未知值 422 `CAPABILITY_UNKNOWN` |
| `visual_spec` | 画布语义输入，严格 Schema 校验后转工具参数；非法输入返回澄清等待 |
| `example_id` | 随机示例池 ID；后端只接受池内示例 |

能力持久化在 `TeachingState.capability`/`capability_state` JSON。独立对话在等待中可继承原能力和待办动作。已验证演算输入存于同一会话，供后续按需引用。

## 3. auto 路由

独立会话通过受保护的 `POST /route-capability` 传最多四个同会话已完成回合的短文本以及当前演算的原始条件。可选输出包括最多六个有序 `actions`、`hints_only` 和一条 `clarification`。每个动作可单独带 `hints_only`，省略兼容旧路由。动作只读，允许引用原例并更改起点或有向性。后端保存步骤编号、当前局部约束及剩余动作；末尾的答后讲解要等对应带练有核对结果才执行。协调者读取当前步骤、来源用途及在线状态，同一动作内的重复调用走受限修正或部分收尾。正式任务按现有确认接口执行。路由与协调者一并部署。

等待态通过 `result.response_text`、`artifacts` 和 `result.usage` 保留已完成的讲解、按执行顺序排列的结果以及本回合用量，`wait` 保留原题与待补参数。P4 与 P5 走同一套教学动作转移，P5 额外处理显式正式命令。继续作答沿用版本与幂等校验，剩余动作随等待持久化。后续动作失败时，失败回执可与前面已完成的内容一起读取。

动作可携带已登记的课程方法 ID。自然语言演示和方法按钮复用 26 个确定性方法的结构化载荷。明确小节的题库带练使用审核题版本与现有预览曝光签名，题面和选项可恢复。提交前隐藏解答。带练反馈为只读教学结果，正式评分继续走任务服务。

- 前端默认发送 `capability="auto"`。
- `agents /route-capability` 只允许注册表能力 ID；原有 `capability/confidence/reason/needs_clarification`、可选 `actions/hints_only/clarification` 和用量字段保留；2026-11-30 起新增只读 `matched_rules` 规则命中轨迹，见[路由规则表](Agent路由规则表-2026-11-30.md)。
- 置信度 < 0.65 或 `needs_clarification=true` 时不猜：回落 `tutor` + 选项澄清。
- 模型不可用/输出非法：回落 `tutor`，不直接演示或正式写。
- `has_task` 仅在本回合已校验绑定本人进行中或已暂停的任务时为 true。普通对话只有满足该条件才允许 `task`。该能力提供操作说明；写入由显式入口校验和执行。

独立对话里，明确换题优先读当前待答题的绑定。刚判完题时可沿用紧邻且已判分回合的练习绑定，按原方法换题。查询限定为本人当前会话。未绑定可操作任务的 `task` 分类会回到普通教学。普通换题回到 `practice`，缺少知识点时只询问练习主题。正式换题仍走原操作入口及独立验证规则。

## 4. 等待选项

`RuntimeWait` 新增：

```json
{
  "options": [
    {"id": "random_example", "label": "随机示例（推荐）", "description": "先给题，你作答后判分", "recommended": true},
    {"id": "canvas", "label": "我在画布上画", "description": "自己加顶点、边、权值、起点", "recommended": false}
  ],
  "allow_free_text": true,
  "free_text_label": "以上都不合适，自己说"
}
```

恢复接口新增 `selected_option`：

```json
{"request_id": "resume-...", "selected_option": "random_example"}
```

规则：

- 选项必须属于本次等待，否则 422 `WAIT_OPTION_INVALID`；
- `__free_text__` 是保留 ID，选择后必须提交 `answer`；
- 选项与自由文本同时提交时以选项为准，并记录 `selection_conflict`；
- 重复 `request_id` 幂等；旧客户端裸 `answer` 继续兼容；
- 选项优先、自由输入只在“以上都不合适”后展开。

## 5. practice 与 demo

### 5.1 practice

- 作答前不返回 `steps`、预期答案或解析；
- 随机示例池按小节/方法/算法取题，记录 `example_id`，支持“换一个”；
- 学生作答后由 `simulate_example(mode=practice)` 的确定性 `prediction` 判分，返回“回答正确/不正确，应为…”；
- 独立验证只挂载受限提示/换题工具，答案策略 `withhold_until_submit`；
- 无可用可判分示例时明确询问“改成演示/换知识点”，不静默演示。

### 5.2 demo

- 只有 `demo` 在作答前展示完整步骤；
- 学生明确给出边表/起点/权值时调用确定性 `simulate_example`；
- 没有明确数据时从随机示例池抽题，不补造数据；
- 图/树/链表/数组/栈队列/哈夫曼等输入统一走 `VisualSpec`。

## 6. 随机示例与可视化输入

- `GET /api/learning/examples/random?section_code=&method=&algorithm=&capability=&exclude=&seed=`：随机预置示例，含 `example_id`、参数、图示、难度；练习响应不含预期答案。
- `GET /api/learning/examples`：只读示例目录。
- `POST /api/learning/examples/validate`：`GraphSpec`/`TreeSpec`/`LinearSpec`/`ArraySpec`/`WeightSpec`/`StringSpec` 语义校验，返回工具参数或错误；不执行演算。
- `backend/tools/audits/check_visual_input_coverage.py` 检查学习方法的输入类型与固定演示路径。当前登记 47 小节、26 种方法，其中 42 小节有输入类型、5 小节只读。
- 示例池在 `backend/app/services/learning_examples/catalog.py`，读取时用 `simulate_example` 严格复算；坏示例不进入课堂。
- 工作台“添加图或表”打开绘图画布。图和二叉树编辑节点与连线，数组和链表拖动卡片调整顺序，栈与两种队列拖入操作卡片，哈夫曼可合并权值，KMP 可排列字符并拖动模式串对齐。各画布保留当前会话的临时草稿，通过 `VisualSpec` 提交语义数据。支持即时出题的画布包括 BFS、栈、普通队列、循环队列和哈夫曼。
- `LinearSpec.structure=queue` 转为 `simulate_example(algorithm=queue, operations=…)`，按 FIFO 回放。单链表传 `list_values` 并逐节点回放。KMP 传 `text` 和 `pattern`，按下标从 0 开始、`next[0]=-1` 复算，返回比较位置、对齐偏移及首个命中下标。画布拖动位置与 KMP 手动对齐偏移属于前端草稿。

## 7. diagnose / plan / review / task

- `diagnose`：读取本人小节证据或整课证据快照，输出事实/暂定假设/未知/下一步；不写掌握度。
- `plan`：调用现有目标解析，返回候选小节与“需学生确认”；不创建任务、不确认路线。
- `review`：调用现有 `ReviewService.due_items`，只展示到期项；作答前不给答案，不建第二套队列。
- `task`：普通聊天只解释当前任务；开始/暂停/继续/结束/换题/提交仍必须显式 `formal` 命令，走 P5 权限、幂等和效果账本。

## 8. 统一结果与 Activity Trace

回合 `result` 新增 envelope 字段：

```json
{
  "capability": "practice",
  "capability_label": "出题带练",
  "status": "finished",
  "response_text": "回答正确。",
  "artifacts": [],
  "sources": ["tool:simulate_example:1.0.0"],
  "render_hints": {"primary": "visual", "practice": true},
  "usage": {"model_calls": 0, "route_calls": 0, "tool_calls": 1, "tokens": 0, "cost_usd": null, "wall_ms": 120},
  "error": null,
  "trace": [{"stage": "工具", "label": "只读工具完成", "status": "done", "tool": "simulate_example"}],
  "trace_ref": "turn:turn-...:trace"
}
```

- 保留旧 `text`/`artifacts`/`formal_effect` 字段；
- 新增 `capability_selected`、`capability_finished` 事件；
- Trace 只含阶段、工具名、耗时、来源数摘要，不复制教材正文、题面、选项或答案；
- 前端 `RuntimeTracePanel` 默认折叠展示。

## 9. 横切模块

| 模块 | 位置 | 边界 |
| --- | --- | --- |
| Mastery 阶段/题型评分 | `backend/app/services/mastery/` | 模型只建议；单选/填空确定性判分，概念/证明/编程只预检且需人工复核 |
| Trace Memory | `backend/app/services/learning_memory/` | L1 会话摘要/薄弱概念/教学备注；只本人可读，不跨账号 |
| 多阶段出题 | `backend/app/services/learning_questions/multistage.py` | Explore→Plan→Quiz；题库优先，公开题面不含答案/解析/提示 |
| Visualize review | `backend/app/services/visualize/review.py` | 确定性检查节点/边/权值/表头；生成式图示后置 |
| 安全包装 | `backend/app/services/security/untrusted.py` | 教材/题库/工具结果标记为不可信；移除 URL；不改工具白名单 |
| 上下文预算 | `backend/app/services/teaching_runtime/context_budget.py` | 估算/裁剪协调者输入并记录 `_context_budget` |
| 新只读工具 | `catalog.py` | `read_learning_history`、`read_review_due`、`read_study_plan`；本人课程、只读 |

## 10. Agent prompt 包

`agents/learning_agent/learning_agent/prompts/*.yaml` 提供 `tutor/practice/demo/diagnose/plan/review/task/router` 八份 prompt。`teaching_step` 在公共 JSON 合同后追加当前能力规则；`route-capability` 使用独立 `router.yaml`，不混入教学工具决策。新增 `PyYAML==6.0.3` 依赖。

## 11. 错误码与兼容

新增错误码：`CAPABILITY_UNKNOWN`、`CAPABILITY_CONTEXT_MISSING`（保留）、`CAPABILITY_NOT_ALLOWED`（保留）、`WAIT_OPTION_INVALID`。

- 缺省 `capability` → `tutor`，旧客户端行为不变；
- `TEACHING_RUNTIME_CAPABILITIES_ENABLED=false` 时全部回落 `tutor`；
- 无迁移，`TeachingState` 新字段为 JSON 可选字段；
- 回退旧代码时新字段可能被旧 `extra=forbid` 拒绝并回退空状态，属可接受代价。

## 2026-11-24 BFS 对话诊断与独立小测

学习工作台可根据已提交的 BFS 检查点核对首个观测差异，或用队列状态、入队标记两类小测定位后续练习。小测绑定本人会话等待，答案键只保存在内部回合；学习者求助后换题。两道不同结构、未受助的题通过后，`practice_feedback` 提供 `coaching_verification=bfs`、`independent_passed=2` 和 `recorded_grade=false`。页面允许预填正式目标，仍需学生确认；后续复测沿用原任务账本与排期。

## 2026-11-24 在线资料与开放题反馈

- `find_reference` 新增可选 `online`（`never`、`fallback`、`expand`）与 `kind`（`reading`、`exercise`）。显式工具调用默认使用原目录，对话根据用户目标选择联网。在线结果返回 `online_status`（`searched`、`empty`、`unavailable`）。来源带 `review_status`、`allowed_uses`，已核条目给出许可证说明、链接和审校版本。备用原站入口在 `alternate_url`。
- 新增内部工具 `review_open_answer`。输入包含 `profile`、`response`、`findings[]`（`criterion`、`quote`、`suggestion`）及可选 `rubric_id`。三个维度 ID 是 `answer`、`evidence`、`limits`。仅在请求点评本人作答时交给 Agent，逐字校验作答、引文和回合归属。独立验证期间禁用。
- 沿用对话产物保存和恢复，`review_open_answer` 产物状态为 `draft`。数据含量表 ID、作答回合、三项反馈、`review_status=pending_manual_review`、`formal_score=null` 和 `recorded_grade=false`。结果只面向发出请求的学生。
- 在线查询仅将已登记的课程词发送给公开搜索端点。目录外结果只返回指向原站的链接和标题。正文读取或入库、站内带练与正式验证分别判断权限。

逐条来源和实测范围见[核对清单](../audits/工作台外部资料逐条核对-2026-11-24.md)及[验收](../verification/工作台在线资料与开放题反馈验收-2026-11-24.md)。

## 2026-11-28 主动外部检索和通用算法过程

- 对话里直接索要资料走 `find_reference` 的 `online=expand`。服务端归一化当前问题及对话主题，保留已登记的公开算法变体术语。外部检索只发送公共词，OpenDSA 与维基百科可免密钥发现来源，配置 Brave 后增加站点搜索。已登记专题和在线发现的原站合并去重，`online_status` 增加 `disabled` 和 `no_topic`。独立验证期间沿用出站限制。结果仅提供原站入口。
- 阅读活动沿用 `content.reading_guide`，新增可选 `reference_query`（`topic`、`section`）和 `references`。阅读卡显示专题链接，在线按钮用原回合接口搜索当前小节。阅读定位标识仍从原教材和演示数据派生。
- 对话输入区的「在线找资料」通过同一回合接口提交显式 `find_reference`。结果以来源、阅读提示和原文入口显示在当前对话。搜索使用独立输入，现有对话草稿和正在等待的回答可继续使用。
- `simulate_example` 和数组画布的 `quick_partition` 新增 `partition_scheme=swap`。具体约定为把枢轴移到首位、右指针先扫、交换两端错位元素，最后将枢轴交换到相遇位置。正式快排挖坑法题目沿用原判定。
- `demo` 内部增加 `demonstrate_process`。产物为 `draft`，包含 `title`、`example` 和 2～12 个 `steps`。每步含 `title`、`detail` 和可选 `state`。状态项含 `label`、`items` 及零起点 `highlight`。前端逐帧显示状态。服务端校验结构、数量和下标。该产物供教学示意，算法状态未经程序复算，独立作答与只提示场景禁用。

### 共用主题与原题参数

- 资料检索、演示和带练从 `learning_tool_topics` 识别方法，优先使用学生原话中的具体方法。路由 Agent 可在原 `actions[].method` 字段补候选方法，后端只接收目录内有效 ID，并核对已有小节。
- 已知主题依原端口在线搜索。主题词缺失时，中文阅读请求可下载固定的 OI Wiki 公开导航，在后端本地匹配标题。下载 URL 固定，缓存一小时，学生查询和附件不发往索引站点。识别出的条目只提供原站入口，复用来源准入和查重。
- 文字图边支持单个大写拉丁字母或汉字，图演算保留原起点和边。二分查找的整数数组和目标值直接走 `simulate_example`。当前输入优先于历史算例。已有确定性演算识别到题面数据但参数不全时，用既有等待合同保存原话，补答后继续。允许学生明确选择改用示例。
