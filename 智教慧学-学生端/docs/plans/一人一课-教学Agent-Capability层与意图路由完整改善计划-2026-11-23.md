# 一人一课：教学 Agent Capability 层与意图路由完整改善计划

> 类型：计划 | 状态：待实施 | 创建：2026-11-23 | 更新：2026-11-23 | 负责人：实施 AI Agent
> 关联：[教学 Agent 完整体重构与全课程交付实施计划](一人一课-教学Agent完整体重构与全课程交付实施计划-2026-11-19.md) / [P4 开放教学策略](一人一课-教学AgentP4开放教学策略与按需专家实施计划-2026-11-20.md) / [P5 正式命令](一人一课-教学AgentP5正式命令与验证边界实施计划-2026-11-20.md) / [任务上下文串台修复计划](一人一课-教学运行时任务上下文串台与工具收尾修复计划-2026-11-23.md) / [串台修复验收](../verification/教学运行时任务上下文串台修复验收-2026-11-23.md)
> 边界：本计划不替换 P3/P4/P5，不改变正式命令默认关闭、任务/作答/掌握度/复习账本的现有边界；先做 Capability 合同与 `tutor/practice/demo` 最小闭环，再逐步接入 `task/review/diagnose/plan`。

## 1. 背景与问题

2026-11-23 现场出现两类“听不懂意图”的问题：

1. 学生说“带我做一道 BFS 相关的题”，等待追问后回答“随便”，助手直接输出完整 BFS 步骤和答案。学生预期是“带我做题/让我练”，不是“演示答案”。
2. 旧草稿目标、恢复回合补充答案曾覆盖当前目标，出现“邻接矩阵”与 BFS 串台；同类问题已在 2026-11-23 的等待恢复修复中处理了路由、旧目标和回显，但**意图判断仍然依赖后端关键词兜底**。

根因不是模型不会算 BFS，而是：

- 当前只有一个“学习助手”入口，讲解、出题、演示、诊断、复习都走同一个 P4 协调者和同一套工具；
- 模型必须在一条万能 prompt 里同时决定“讲/练/演示/诊断”，动作空间过大；
- 为了让等待恢复不反复追问，`p4/runtime.py` 增加了 `_choice_intent`、`_default_drawing_arguments` 等确定性兜底；
- 这些兜底承担了本应属于 LLM 的**教学意图判断**，而且规则太粗：`带我做题` 与 `演示` 只靠关键词区分，`随便` 又被直接映射到 `simulate_example(mode="demonstrate")`；
- 结果就是“要么反复问，要么直接倒答案”。

结论：**计算可以确定性，意图不应该确定性。** 需要把意图判断迁回 LLM，把确定性留给工具执行、判分、权限和副作用。

## 2. 调研结论

### 2.1 DeepTutor

DeepTutor 采用两层插件模型：

- **Tool**：LLM 按需调用的单步函数，如 `web_search`、`rag`、`ask_user`；
- **Capability**：接管整个回合的多阶段流程，如 `chat`、`ask_questions`、`deep_question`、`deep_solve`、`mastery_path`、`visualize`。

关键设计：

- `ChatOrchestrator` 按 `active_capability` 路由，默认 `chat`；Capability 由产品/前端显式选择，不靠隐藏关键词分类；
- `UnifiedContext` 统一承载会话、历史、工具、知识库、附件、记忆、语言和请求配置；
- 每个 Capability 有独立 prompt pack、工具面、阶段和退出条件；
- 工具分用户可开关、上下文自动挂载、Capability 专属三类；
- `ask_user` 是模型可调用的暂停工具，支持 1～4 个问题、每题 2～4 个带描述选项，回答后在同一回合恢复；
- mastery 模式中，LLM 负责教学，确定性引擎负责掌握门禁、判分、间隔复习；
- 所有 Capability 通过统一 `emit_capability_result()` 输出响应、产物、成本和渲染提示；
- 有持久回合、StreamBus、租约、僵尸回合回收、重放和统一事件合同。

参考：[DeepTutor AGENTS.md](https://github.com/HKUDS/DeepTutor/blob/main/AGENTS.md)、[Chat agent loop](https://github.com/tekorakle/DeepTutor/blob/740ec413/deeptutor/agents/chat/agent_loop.py)、[ask_user 规则](https://github.com/HKUDS/DeepTutor/blob/60fb3bdfddb30b7740c7ce3bd9b28d908f2af6db/deeptutor/tools/prompting/hints/zh/ask_user.yaml)、[Mastery tools](https://github.com/HKUDS/DeepTutor/blob/60fb3bdfddb30b7740c7ce3bd9b28d908f2af6db/deeptutor/capabilities/mastery/tools.py)。

### 2.2 Khanmigo

- 每个功能是独立 workflow，有自己的 system prompt、guardrail 和可配置步骤；
- 先按请求类型分流（程序性数学、通用数学/科学、写作、人文）；
- 数学请求走 Math Agent，用 Python/SymPy 实际计算；
- 通常先做“学生错在哪”的分析调用，再生成苏格拉底式辅导；
- prompt 明确要求不直接给答案，优先提问和提示。

参考：[Khanmigo AIED 论文](https://arxiv.org/pdf/2608.11259)。

### 2.3 共同结论

1. LLM 主判教学动作，但只在当前 Capability 的窄工具面内决策；
2. 模式/意图优先显式选择，`auto` 路由也应由 LLM 输出结构化结果，不用正则；
3. 歧义用 `ask_user`/wait 处理，给结构化选项；
4. 正确性、判分、掌握门禁交给确定性引擎；
5. 不同 Capability 使用不同 prompt 和工具面，避免一个 prompt 同时约束所有教学行为。

## 3. 目标与非目标

### 3.1 目标

- G1：新增 Capability 合同、注册表和路由，不替换 P3/P4/P5。
- G2：把意图判断从 `_choice_intent` 等正则迁到“显式 Capability + LLM 路由 + ask_user”。
- G3：完整版提供 7 个核心 Capability：`tutor`、`practice`、`demo`、`diagnose`、`plan`、`review`、`task`。
- G4：`practice` 区分 `guided` 与 `independent`；出题后等待作答，作答后确定性判分，独立验证期间禁止答案泄漏。
- G5：每个 Capability 独立 prompt pack、工具白名单、状态和产物。
- G6：前端可显式选择模式；等待卡支持结构化选项；旧客户端缺省 `tutor` 兼容。
- G7：按 Capability 建立评测、灰度和回退，不一次性切默认入口。

### 3.2 非目标

- 不重写 P3 持久回合、P5 正式命令、P6 内容与 P7 学情。
- 不照搬 DeepTutor 的完整插件、TutorBench、Trace Forest、Partner 体系。
- 不在本计划内打开正式写命令默认开关。
- 不新增第二个模型服务；仍复用 agents `/teaching/step` 与现有 DeepSeek 配置。
- 不做教师/班级/管理员体系。

## 4. Capability 目录

### 4.1 核心 Capability

| ID | 职责 | 典型请求 | 允许工具 | 退出条件 |
| --- | --- | --- | --- | --- |
| `tutor` | 讲解、答疑、追问、教材依据 | “这步为什么”“讲讲 BFS” | 读教材、读本人证据、查公开资料 | 解释文本/讲解产物 |
| `practice` | 出题、带练、判分、错后补练 | “带我做一道题”“再来一道” | 找题、practice 演算、步骤核对 | 出题等待/判分反馈 |
| `demo` | 演算、画图、方法演示 | “画一下 BFS”“演示 Dijkstra” | demonstrate 演算、方法演示、绘图 | 图示 + 步骤 |
| `diagnose` | 学情、错因、卡点诊断 | “我哪里不会”“分析错题” | 读证据、错题、卡点、尝试记录 | 诊断报告 |
| `plan` | 目标澄清、路线、任务建议 | “我想学树”“怎么安排” | 目标解析、路线/导航只读 | 目标确认/路线草案 |
| `review` | 到期复习、延迟复测 | “今天复习什么”“再测一次” | 复习项、SM-2、延迟题 | 出题等待/复习结果 |
| `task` | 正式任务控制（平台型） | “开始/暂停/结束/换题/提交” | P5 正式命令 | applied / failed / unknown |

### 4.2 可选 Capability

| ID | 启用条件 | 说明 |
| --- | --- | --- |
| `reading` | 教材精读、章节导读、划线提问成为独立页面和状态机时 | 否则先由 `tutor` 的 `read_visible_source` 覆盖 |
| `exam` | 期末急救/试卷讲评/整卷分析进入对话运行时 | 否则保留独立页面 |

### 4.3 不作为独立 Capability 的能力

- **独立验证**：`practice.independent` 子模式，答案策略 `withhold_until_submit`，允许写验证结果；不单独做 `verify`。
- **方法演示**：`demo` 的一种策略；不单独做 `method`。
- **题目生成/审核**：内容生产，由 P6 题库和 `find_exercise` 承担。
- **正式写命令**：归 `task`，不进入教学循环。
- **自由问答**：`tutor` 的默认路径。

## 5. 合同与数据模型

### 5.1 CapabilitySpec

建议先放在 `backend/app/services/teaching_runtime/capabilities/spec.py`：

```python
@dataclass(frozen=True)
class CapabilitySpec:
    id: str
    label: str
    description: str
    prompt_pack: str
    tools: tuple[str, ...]
    required_context: tuple[str, ...] = ()
    answer_policy: Literal["full", "hints_only", "withhold_until_submit"] = "full"
    write_policy: Literal["none", "review_only", "formal", "verification"] = "none"
    exit_kinds: tuple[str, ...] = ("finish",)
    artifact_types: tuple[str, ...] = ()
    visible_to_user: bool = True
```

注册表：

```python
CAPABILITIES: dict[str, CapabilitySpec] = {
    spec.id: spec for spec in (
        TUTOR, PRACTICE, DEMO, DIAGNOSE, PLAN, REVIEW, TASK,
    )
}
```

### 5.2 回合字段

`AcceptRuntimeTurn` 新增可选 `capability`：

```json
{
  "course_id": 1,
  "message": "带我做一道bfs相关的题",
  "capability": "practice",
  "run_id": null,
  "section_uid": null
}
```

- 显式值必须是注册表中的 ID；
- `"auto"` 或省略：进入路由；
- 旧客户端省略：默认 `tutor`，行为与当前接近；
- `capability` 持久化在 turn input 和教学状态中，恢复回合继承；
- 回合内不允许切换 Capability；切换只发生在下一回合。

### 5.3 状态

不先加数据库列，先存入 `TeachingState` JSON：

```text
TeachingState.capability: str
TeachingState.capability_state: dict
```

各模式的 `capability_state`：

- `practice`: `pending_exercise`、`attempt_id`、`mode=guided|independent`、`challenge`
- `demo`: `last_artifact_id`
- `plan`: `draft_plan_id`
- `review`: `review_item_id`
- `diagnose`: `last_report_id`
- `task`: `pending_formal_action`

稳定后再评估是否加 `learning_turns.capability` 列；本计划默认不迁移。

### 5.4 结果 envelope

每个 Capability 统一输出：

```text
{
  capability_id,
  status,
  response_text,
  artifacts[],
  sources[],
  render_hints,
  usage,
  error
}
```

现有事件 `artifact_validated`、`turn_finished` 继续使用；新增 `capability_selected`、`capability_finished` 事件，前端可展示当前模式。

## 6. 路由

### 6.1 三种入口

1. 前端显式选择：`tutor / practice / demo / diagnose / plan / review / task`；
2. `auto`：LLM 路由；
3. 缺省：`tutor`。

### 6.2 auto 路由合同

由 agents 新增 `POST /route-capability` 或复用 `/teaching/step` 的轻量模式：

```json
{
  "capability": "practice",
  "confidence": 0.82,
  "reason": "学生要求带练，并接受默认题面",
  "needs_clarification": false
}
```

规则：

- 只允许输出注册表中的 ID；
- `confidence < 0.65` 或 `needs_clarification=true` 时不猜，进入 `ask_user`/等待；
- 模型不可用/输出非法：默认 `tutor`，并给出安全澄清，不直接执行演示或正式写；
- 路由不决定正式写权限；正式写仍由 `task` + P5 校验。

### 6.3 歧义处理

- 选项优先：`出题带练` / `直接演示` / `先讲解`；
- 一次只问一个决定；
- 用户回答“随便/你定”时，按当前 Capability 的安全默认继续：
  - practice → 出题，不直接给完整答案；
  - demo → 演示；
  - tutor → 先给简短解释并询问方向；
  - 不确定 → `tutor` + 一个短澄清。

### 6.4 删除正则意图判断

P1 完成后删除：

- `_choice_intent`
- `_default_drawing_arguments` 在意图路径中的使用（保留给“明确要求演示”的 demo 内部）
- `_VAGUE_CHOICE` 的意图分流（保留“恢复回合不覆盖目标”的上下文保护）

`p4/preflight.py` 只保留：

- 学生**明确给出**栈/队列/边表/起点/权值并要求计算或演示；
- 显式只读工具；
- 安全/正确性校验。

不得再用关键词决定“练习还是演示”。

## 7. Prompt 与工具面

### 7.1 Prompt 目录

建议：

```text
agents/learning_agent/learning_agent/prompts/
  tutor.yaml
  practice.yaml
  demo.yaml
  diagnose.yaml
  plan.yaml
  review.yaml
  task.yaml
  router.yaml
```

每份包含：

- 角色与不可越界规则；
- 当前 Capability 的目标；
- 允许动作/工具；
- 退出条件；
- 答案策略；
- 产物格式；
- 不做什么（例如 practice 不在作答前给完整步骤）。

### 7.2 工具面

| Capability | 只读工具 | 计算/内容工具 | 写工具 |
| --- | --- | --- | --- |
| `tutor` | 教材、证据、资料 | 无或按需演示 | 无 |
| `practice` | 证据、错题、题目 | `find_exercise`、`simulate_example(practice)`、`compare_trace` | 验证结果/复习（按 P5/P6 约束） |
| `demo` | 教材、资料 | `simulate_example(demonstrate)`、方法演示 | 无 |
| `diagnose` | 证据、错题、卡点 | 无 | 无 |
| `plan` | 目标、路线、导航 | 无 | 不直接建任务 |
| `review` | 复习项、证据 | 延迟题/SM-2 | 复习回执 |
| `task` | 任务/活动 | 无 | P5 正式命令 |

工具组合必须由 Capability 白名单 + 上下文门控共同决定，不能使用全局工具集。

## 8. practice 与 independent 设计

### 8.1 guided

1. 学生要求带练/出题；
2. LLM 选择图/题面（可 `ask_user` 确认“我出题/你贴题”）；
3. `simulate_example(mode="practice")` 生成题面和图，**不返回 steps**；
4. 进入 `learner_answer` 等待；
5. 学生作答后，`prediction` 回填并判分；
6. 返回“回答正确/不正确，应为 X”+ 可核对的步骤；
7. 可继续下一题或错后补练。

### 8.2 independent

- 入口：P5/任务验证，不由普通聊天自由进入；
- 答案策略 `withhold_until_submit`；
- 不挂完整演示、教材答案、题库答案工具；
- 只允许提交、提示（受限）、换题（受限）；
- 通过后写验证结果，不写整节掌握度冒充通过；
- 失败保留原任务，不自动重试。

### 8.3 判分来源

- `simulate_example` 的确定性 `prediction` 判分；
- P5 原判分/回执；
- P6 方法级规则与评价方式；
- 证明/概念/编程题只做预检，必须人工复核；不得由模型单独宣布通过。

## 9. 前端与 API

### 9.1 前端

- `RuntimeChatPanel` 增加模式选择器；默认“自动”；
- 显示当前 Capability chip（讲解/出题带练/演示/诊断/规划/复习/任务）；
- 等待卡支持选项按钮，保留自由输入；
- 产物按 Capability 渲染：讲解文本、练习题卡、图示、诊断报告、路线草案、复习卡、正式命令回执；
- 切换模式只在回合边界；切换时明确提示“当前对话上下文会保留/会重置哪些部分”。

### 9.2 API

- `AcceptRuntimeTurn.capability` 可选字段；
- `GET /api/learning/workspace/runtime/capabilities` 返回注册表可见项；
- `POST /api/learning/workspace/runtime/turns` 响应带 `capability`；
- `GET /turns/{id}` 快照带 `capability`/`capability_state` 的公开摘要；
- 事件新增 `capability_selected`、`capability_finished`；
- 错误码：`CAPABILITY_UNKNOWN`、`CAPABILITY_CONTEXT_MISSING`、`CAPABILITY_NOT_ALLOWED`。

### 9.3 兼容

- 缺省 `capability` → `tutor`；
- 旧前端不传能力时行为不变；
- 新前端可回退 `?capability=tutor`；
- 正式命令默认关闭不变。

## 10. 评测与验收

### 10.1 场景矩阵

至少覆盖：

- 讲解：概念、步骤、教材引用、追问；
- 出题：默认题面、学生贴题、`随便/你定`、答对、答错、错后补练；
- 演示：BFS/DFS/Prim/拓扑/关键路径/树/链表/哈夫曼；
- 诊断：错题、卡点、先修、无证据；
- 规划：单节/章节/整门课、目标澄清、路线确认；
- 复习：到期、延迟复测、错后复习；
- 任务：开始/暂停/继续/结束/换题/提交；
- 串台：旧目标、任务切换、恢复回合、跨小节；
- 独立验证：答案泄漏、工具越权、未受助。

### 10.2 指标

- 路由准确率（显式 + auto）；
- 答案泄漏率（practice 作答前出现完整答案）；
- 出题完成率、判分正确率、反馈可读性；
- 串台率（旧目标/旧任务/跨节）；
- 等待恢复成功率、重复追问率；
- 首 token 延迟、模型调用数、成本；
- 每 Capability 的错误率与回退次数。

### 10.3 验收门

- practice 作答前不出现完整答案；
- demo 才允许完整步骤；
- independent 不出现答案/完整演示；
- 能力切换不把旧 run/section/证据带入；
- 旧客户端不传 capability 的行为不回退；
- 现有后端全量、Agent、前端、`vue-tsc`、构建、文档自检通过。

## 11. 实施阶段

### P0：合同、注册表与 tutor（不改行为）

交付：

- `CapabilitySpec`、注册表、`capability` 字段；
- 默认 `tutor`；
- 记录 `capability` 与 `capability_selected` 事件；
- 不加新工具、不改 prompt 行为。

验收：

- 现有测试全绿；
- 显式 `capability` 能路由，未知值 422/409；
- 旧客户端行为不变。

回退：关闭 `TEACHING_RUNTIME_CAPABILITIES_ENABLED` 或忽略字段，全部走 `tutor`。

### P1：practice + demo（修当前问题）

交付：

- `practice` Capability：出题、等待、判分、反馈；
- `demo` Capability：完整演示/画图；
- `ask_user` 选项卡（至少“出题带练/直接演示”）；
- 删除 `_choice_intent` 的意图分流；
- 前端模式选择器与等待选项。

验收：

- “带我做一道 BFS 题” → practice 题面等待；
- “随便” → 出题，不直接给答案；
- 答 C → “回答正确”+ 步骤；
- “画一下 BFS” → demo 完整步骤；
- 不出现重复 AI 回显、无等待框残留。

### P2：task + review

交付：

- `task` 接 P5 正式命令，权限/幂等/失败回执不变；
- `review` 接 SM-2/到期复习/延迟复测；
- 前端模式与回执卡。

验收：

- 正式命令仍默认关闭；
- 暂停/继续/结束/换题/提交的 applied/failed/unknown 与现有 P5 一致；
- 复习不建第二套队列。

### P3：diagnose + plan

交付：

- `diagnose` 接 P7 证据/错题/卡点；
- `plan` 接目标会话/路线/导航；
- 只读报告/草案，不直接建任务。

验收：

- 诊断不写掌握度；
- 路线确认前不建任务；
- 目标澄清与现有 goal session 兼容。

### P4：可选 reading/exam

按产品需要再评估，不阻塞前三个阶段。

## 12. 风险与回退

| 风险 | 缓解 |
| --- | --- |
| Capability 数量膨胀 | 先 7 个核心，reading/exam 后置；新能力必须证明独立 prompt/工具/状态 |
| Prompt 拆分后质量下降 | 先 A/B 对照旧 prompt；保留回退开关 |
| 工具面收窄导致能力不足 | 上下文门控工具按需挂载；记录 `CAPABILITY_CONTEXT_MISSING` |
| Capability 切换时状态串台 | 只在回合边界切换；切换时清 capability_state，保留明确共享上下文 |
| auto 路由误判 | 低置信度 ask_user；默认 tutor；记录路由审计 |
| 延迟/成本上升 | 路由只做一次轻量调用；practice/demo 不重复调模型；保留预算 |
| 旧客户端不兼容 | 缺省 tutor；不强制新字段；前端可回退 |
| 正式写风险 | task 复用 P5 权限、幂等、效果账本；默认关闭 |

回退顺序：

1. 关闭 `TEACHING_RUNTIME_CAPABILITIES_ENABLED`，全部走 `tutor`；
2. 保留 `practice`/`demo` 只读，不开放正式写；
3. 前端回退上一版构建；
4. 数据不迁移，`TeachingState.capability` 可忽略。

## 13. 文件与改动清单

后端：

- `backend/app/services/teaching_runtime/capabilities/spec.py`（新增）
- `backend/app/services/teaching_runtime/capabilities/registry.py`（新增）
- `backend/app/services/teaching_runtime/capabilities/router.py`（新增，auto 路由）
- `backend/app/services/teaching_runtime/p4/runtime.py`（接注册表/工具面）
- `backend/app/services/teaching_runtime/p4/coordinator.py`（按 Capability 组 prompt）
- `backend/app/services/teaching_runtime/p4/strategies.py`（工具白名单）
- `backend/app/schemas/teaching_runtime.py`（`capability` 字段）
- `backend/app/api/teaching_runtime.py`（能力列表/路由）
- `backend/tests/test_teaching_runtime_capabilities.py`（新增）

Agent：

- `agents/learning_agent/learning_agent/teaching_step.py`（按 Capability 加载 prompt）
- `agents/learning_agent/learning_agent/prompts/*.yaml`（新增）
- `agents/learning_agent/learning_agent/router.py`（可选，auto 路由）

前端：

- `frontend/src/features/learning-entry/RuntimeChatPanel.vue`
- `frontend/src/features/learning-entry/runtimeChat.ts`
- `frontend/src/api/teachingRuntime.ts`
- `frontend/src/features/learning-entry/__tests__/*`（新增场景）

文档：

- 本计划
- `docs/plans/README.md`
- `docs/README.md`
- `docs/engineering/Agent开发交接-2026-11-03.md`
- 实施后补接口/验收文档

## 14. 待决策项

1. `capability` 是先存 JSON 还是直接加数据库列？
   - 本计划默认先存 JSON，稳定后再评估列。
2. auto 路由用独立 `/route-capability` 还是塞进 `/teaching/step`？
   - 默认独立轻量合同，避免污染教学决策。
3. `task` 是否算教学 Capability？
   - 本计划算“平台型 Capability”，但 prompt 很薄，主要走 P5。
4. 前端模式是全部暴露还是只暴露 4 个？
   - 首版暴露 `自动/讲解/出题带练/演示`，诊断/规划/复习/任务逐步露出。
5. `reading`/`exam` 是否进入运行时？
   - 后置，不阻塞 P0～P3。

## 15. 结论与下一步

先做 **P0 合同与注册表 + P1 practice/demo**。这一步完成后再删除 `_choice_intent`，用“显式 Capability + LLM 路由 + ask_user”替代正则意图判断。

最小可交付标准：

- `capability` 字段与注册表可路由；
- practice 出题等待、作答判分、反馈正确；
- demo 才给完整步骤；
- 旧客户端与现有 1297 项后端/291 项前端回归不退化；
- 文档、索引、交接同步。

P0～P1 完成前，不宣称“意图理解已解决”；P2～P4 按能力逐步放量，正式命令仍默认关闭。
