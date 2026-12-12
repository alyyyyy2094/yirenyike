# AgentArts 正式任务全编排计划

> 类型：计划 | 状态：首版已实施；ECS 部署与真实提交待验 | 创建：2026-12-12 | 更新：2026-12-12 | 负责人：项目维护者
> 关联：[工作台能力迁移](一人一课-AgentArts工作台能力迁移-计划-2026-12-11.md)、[竞赛网页接口](../interfaces/AgentArts竞赛学生网页-接口-2026-12-11.md)、[验收](../verification/AgentArts竞赛学生网页验收-2026-12-11.md)

## 目标

把 AgentArts 高代码运行时从“能创建/读取正式任务”推进到“能在同一个对话里完整执行正式任务”：

- 创建任务、确认并开始、暂停、继续、结束；
- 进入当前活动、读取题面或阅读材料、完成阅读；
- 请求提示、提交学生明确给出的答案、查看判分与诊断；
- 对答错的练习追加同目标补练、对使用帮助的独立验证换题；
- 读取任务进度、活动、回执和最近诊断；
- 所有判分、掌握度、SM-2、任务账本和回执仍只由 backend `LearningWriteEntry` 写入。

## 架构

```text
浏览器 /student/chat/agentarts
  → backend /api/agentarts/chat（学生 JWT）
  → AgentArts highcode v21
  → backend /api/internal/agentarts/workbench/*（服务令牌 + 演示学生）
  → LearningWriteEntry / LearningRunService / 辅导与诊断服务
```

高代码运行时只持有 `WORKBENCH_URL`/`WORKBENCH_TOKEN`/`STUDENT_ID`，不持有数据库连接、JWT 密钥或模型密钥。正式写入不复制状态机，全部回到原 P3/P4 服务。

## 实施内容

### 1. 内部桥扩展

在原有 `POST /runs`、`GET /runs/{id}`、`POST /runs/{id}/commands` 基础上新增：

```text
GET    /catalogs
GET    /runs
GET    /current
DELETE /runs/{run_id}
POST   /current/commands
POST   /runs/{run_id}/enter
POST   /current/enter
POST   /runs/{run_id}/acknowledge
POST   /current/acknowledge
POST   /runs/{run_id}/answer
POST   /current/answer
POST   /runs/{run_id}/hint
POST   /current/hint
POST   /runs/{run_id}/warmup
POST   /runs/{run_id}/tutor
POST   /current/tutor
POST   /runs/{run_id}/diagnose
POST   /current/diagnose
POST   /runs/{run_id}/retry-practice
POST   /current/retry-practice
POST   /runs/{run_id}/replace
POST   /current/replace
POST   /runs/{run_id}/recover
POST   /current/recover
GET    /attempts/{attempt_id}/result
GET    /attempts/{attempt_id}/diagnosis
POST   /diagnoses/{diagnosis_id}/checks
```

`/current/*` 只在最近一条 `active/paused/awaiting_confirmation` 任务上操作，适合单演示学生的比赛入口；`/runs/{id}/*` 保留显式任务 ID，便于页面动作和后续多账号扩展。

### 2. 返回投影

- 任务：身份、目标、范围、版本、状态、当前活动、步骤、回执、完成进度和安排提案；
- 活动内容：题面、选项、填空字段、阅读正文摘要、阅读步骤、预测题、外部题型；
- 作答：判分对错、是否受助、答案解析、诊断摘要和下一步；
- 辅导：回答正文、检查题、短来源标题；
- 不返回数据库连接、JWT、模型密钥或未提交题目的答案键。

### 3. 高代码工具

新增：

```text
list_learning_tasks
control_learning_task(confirm/pause/resume/end)
enter_learning_activity
acknowledge_learning_activity
answer_learning_activity
hint_learning_activity
tutor_learning_task
diagnose_learning_task
retry_learning_activity
warmup_learning_activity
replace_learning_activity
recover_learning_task
delete_learning_task
```

`read_learning_task` 不传 `run_id` 时读取当前任务。系统提示词明确：创建任务后必须让学生确认；只有学生明确给出答案时才提交；不替学生作答。

### 4. 页面动作

`actions` 增加 `label` 与 `activity_id`，页面按状态显示“查看待确认安排 / 查看当前题目 / 查看当前活动 / 查看任务回执 / 打开教学任务”。动作仍只负责切到“教学任务”页签，不绕过 backend。

### 5. 图示渲染

`simulate_example` 返回的 `graph`/`diagram`/`steps` 由 highcode 投影为六类 `visual`：

- `graph`：BFS/DFS/最短路径/并查集森林，节点/边/访问顺序，页面用 `GraphDiagram`；
- `tree`：二叉树/AVL/哈夫曼，`tree_root/tree_nodes/tree_edges`，页面用 `LearningTree`；B/B+ 树和广义表 `multiway=true`，页面用 `AgentArtsTree`；
- `sequence`：栈/循环队列/链表/快速排序/归并/折半，`items/pointers/active_indexes/linked`，页面用 `AgentArtsSequence`；
- `table`：KMP next、多路归并、置换选择、败者树，`headers/rows`，页面用 `AgentArtsTable`；
- `hash`：散列桶链，`buckets/active_index`，页面用 `AgentArtsHash`；
- `matrix`：稀疏矩阵网格，`row_count/col_count/cells`，页面用 `AgentArtsMatrix`。

backend 对六类结构做白名单校验（节点/边/项数/指针/表格/桶/矩阵上限），只放行结构、索引、顺序和短标签，不执行任意 SVG/HTML。highcode 对栈、循环队列、二叉树、KMP、Dijkstra、排序、链表、折半查找、AVL、B/B+ 树、散列、稀疏矩阵、广义表、多路归并、置换选择、败者树和并查集有确定性解析，无模型 Key 时也能画图。每个步级算例同时返回 `visual_frames`（最多 16 帧），前端播放器支持上一步/播放/下一步/拖动进度条；`visual` 保留为最后一帧兼容单图消费方。

### 6. 开关与回滚

- `AGENTARTS_WORKBENCH_ENABLED` 默认关闭；关闭时内部桥 404。
- 高代码未配置 `WORKBENCH_URL`/`WORKBENCH_TOKEN`/`STUDENT_ID` 时，正式任务工具报“正式任务桥未配置”，其余证据/演算/教材工具不受影响。
- 保留 `teaching-agent:v10` 作为回滚镜像；最终部署 `teaching-agent:v21` 并更新运行时。

## 验收

- backend 桥：服务令牌、演示学生白名单、字段白名单、创建/确认/进入/提交/提示/诊断/结束/删除；
- highcode：工具声明、确定性路由、动作投影、服务令牌/学生头；
- 本机真实桥：创建 6.3 任务 → 确认 → 进入阅读 → 完成阅读 → 进入练习 → 提示 → 提交 → 诊断 → 结束 → 删除；
- 前端：类型检查、全量测试、生产构建；
- ECS：v21 运行时 READY，页面四问保持通过，正式任务可在对话内推进到提交；
- 边界：提交会真实写入演示学生的作答、掌握度和 SM-2；验收记录需标注测试任务与清理情况。

## 未完成

- ECS 多账号委托（当前固定演示学生）；
- Caddy/前端可重建部署与回滚演练；
- 自由目标澄清会话完整搬进 highcode（当前仍依赖 `resolve_learning_target` + 小节选择）；
- 今日复习、学习路线、课程学情等非正式任务页面的对话化。
