# 教学 Agent Capability 层与意图路由验收

> 类型：验收 | 状态：本机通过（工程与确定性链路） | 创建：2026-11-23 | 更新：2026-11-23 | 负责人：实施 AI Agent
> 关联：[计划](../plans/一人一课-教学Agent-Capability层与意图路由完整改善计划-2026-11-23.md) / [接口](../interfaces/教学Agent-Capability层与意图路由-2026-11-23.md)
> 边界：本页证明 P0～P3 的工程合同、显式/auto 路由、等待选项、practice/demo、随机示例、可视化输入、诊断/规划/复习/任务和 H1～H4 主要模块；不证明目标生产部署、多主机、真人试学、教师独立审校、真实长周期效果或 P4 可选 reading/exam。

## 1. 交付范围

| 阶段 | 交付 | 状态 |
| --- | --- | --- |
| P0 | `CapabilitySpec`/注册表/`capability` 字段/`capability_selected`/列表 API/配置开关 | 完成 |
| P1 | practice/demo、等待选项与 `selected_option`、随机示例池、图画布、删除 `_choice_intent` 意图分流、前端模式/等待卡 | 完成 |
| P2 | task/review、树画布/线性/数组编辑器、`check_visual_input_coverage.py` | 完成 |
| P3 | diagnose/plan 确定性只读、47 小节/26 方法覆盖审计、串/KMP 只读预览 | 完成 |
| P4 | reading/exam 可选能力 | 未启用（按计划后置，不阻塞） |
| H1 | 统一 envelope、usage、Activity Trace、前端轨迹面板 | 完成 |
| H2 | Mastery 阶段、题型映射、确定性判分、人工复核边界 | 完成（模块与测试） |
| H3 | L1 会话摘要、薄弱概念、`read_learning_history`、多阶段题库出题 | 完成（模块与工具） |
| H4 | Capability checkpoint（教学状态 JSON）、上下文预算、untrusted 包装、新只读工具 | 完成（可靠性沿用 P3 租约/恢复） |
| H5 | 确定性图示 review、46 例场景集 | 部分：收藏/笔记/资源层/生成式图示/学生模拟器后置 |

## 2. 自动化验证

| 项 | 结果 |
| --- | --- |
| Agent 单元测试 | **230 通过**（新增 capability router/prompt 3 项） |
| 后端 Capability 专项 | **11 通过**（显式/auto/等待选项/随机示例/practice/demo/禁用回退/API） |
| 后端 P4 回归 | **35 通过**（含 4 个子测试） |
| 后端 P3/P5/API/合同回归 | **47 通过** |
| 后端全量 | **1316 通过 / 1 跳过 / 558 子测试** |
| 质量模块专项 | **9 通过**（Mastery、Trace Memory、多阶段出题、Visualize、安全、预算、覆盖、场景集） |
| 前端全量 | **293 通过 / 37 文件** |
| `vue-tsc --noEmit` | 通过 |
| 前端生产构建 | 见第 5 节 |
| 输入覆盖审计 | 47 小节：42 有输入、5 只读；26 方法全部登记；缺口 0 |
| 场景集 | 46 例，覆盖 route/practice/demo/parse/diagnose/plan/review/task/wait/safety/context/compat |
| 文档自检 | 见第 5 节 |

关键专项：

- `test_teaching_runtime_capabilities.py`：未知能力 422、旧客户端默认 tutor、auto 低置信度澄清、等待选项 4 项、无效选项 422、随机示例换题、practice 作答前无步骤/作答后确定性反馈、demo 完整步骤、统一 envelope/trace。
- `test_capability_quality_modules.py`：概念/证明必须人工复核、模型不能宣布掌握；多阶段题面不含答案/解析；图示 review 检出未声明节点；注入文本不改工具白名单；预算裁剪。
- `test_capability_router.py`：路由只输出能力 ID/置信度；未知 ID 拒绝；teaching prompt 按能力加载。
- `test_teaching_runtime_p4.py`：原 35 项回归全绿，含等待恢复、旧目标清理、任务上下文、图算法确定性前置。

## 3. 关键验收口径

| 门 | 结果 |
| --- | --- |
| practice 作答前不出现完整步骤/预期答案 | 通过（等待题面 + 无 `steps`；随机示例 API 不返回 `expected`） |
| demo 才允许完整步骤 | 通过 |
| 独立验证不出现答案/完整演示 | 通过（工具白名单 + 既有独立验证守卫） |
| 等待卡默认选项、自由输入后置 | 通过（前端 `RuntimeWaitCard`，后端 `options`/`__free_text__`） |
| 无效 `selected_option` 422、重复提交幂等 | 通过（P3 等待恢复校验 + 原幂等） |
| 明确数据解析成功；缺数据不补造 | 通过（preflight 仅在明确数据时触发；缺起点/非法顶点返回澄清） |
| envelope/trace 可读、trace 不泄漏答案 | 通过（只保留阶段/工具/耗时/来源数摘要） |
| 模型不能直接宣布掌握 | 通过（Mastery 模块只建议；证明/概念/编程 `needs_review`） |
| 新只读工具只本人可读 | 通过（`ToolScope.CURRENT_STUDENT_COURSE` + 现有授权） |
| 动态出题有来源/审核边界 | 通过（题库优先；无审核不生成正式题） |
| 图示结构/方向/权值审查 | 通过（确定性 review/repair） |
| 旧客户端不传 capability 不回退 | 通过（默认 tutor；禁用开关全部 tutor） |

## 4. 本机实库与真实模型

- 环境：业务库 `chuma`（head `051`），backend `:8006`、Agent `:8081` 健康；演示账号 `a@demo.local`（学生 66）/课程 1。
- 为加载本轮代码，临时启动 backend `:8017`（`INLINE_RUN=true`、worker 关闭）与 Agent `:8082`（同一模型配置）完成首轮回归；**随后已重启业务 backend `:8006` 与 Agent `:8081` 加载本轮代码**，`/health`、`/ready`（head `051`）、`/capabilities` 与 Agent `/route-capability` 均正常。业务 `:8006` 实测 auto→practice 选项后，测试回合已取消/删除、演示学生 66 教学状态已重置为空。
- **真实模型 auto 路由**：`带我做一道 BFS 题` + `capability="auto"` → `practice`，返回 4 个等待选项（random/canvas/paste/demo），等待题面不含完整步骤；
- 选 `random_example` → `graph-bfs-next-01`，状态 `waiting`，`simulate_example` 产物为空/无 `steps`，符合“作答前不给答案”；
- 选 `not-an-option` → **422 `WAIT_OPTION_INVALID`**；
- 选 `change_example` → 新 `example_id` 为 `graph-bfs-discovery-01`，未连续重复；
- 选 `demo` → 状态 `finished`、能力 `demo`、BFS 产物带完整步骤，结果 `trace` 6 条、`usage.tool_calls=1`；
- **画布输入**：`visual_spec` 图（A-B、A-C、B-D、C-D，起点 A）进入 practice → 等待题面；作答 `ABCD` → `finished`，`feedback.correct=true`，`result.trace` 5 条，作答前无步骤；
- **白色主题 UI 走查**：真实浏览器切换 `data-theme=light`，检查对话工作台、等待选项卡、推荐项、输入区与发送按钮；已将新增组件和 `ManualExampleForm` 的深色硬编码改为主题令牌，并修正 `ShortestPathDrawing` 浅色节点/权值/选中态。前端 293 项、`vue-tsc`、生产构建通过。
- **短追问上下文回归**：先 `demo` 演示最短路径（目标范围 6.5），再发 `相关资料呢` + `auto` → 路由 `tutor` 且 `needs_clarification=false`，**不再弹“先讲解/出题/演示/诊断”四选一**；教学状态未按新草稿清空，目标范围仍为 6.5，协调者调用 `read_visible_source` 返回教材资料，回合 `finished`。修复两处根因：① tutor 的低置信度/需澄清不再强制模式选择；② 无任务短追问不触发清空教学状态；同时补齐 Agent `TeachingStepInput.capability_label`，避免 `/teaching/step` 因额外字段 422 导致 `MODEL_UNAVAILABLE`；
- 以上测试回合已通过 `DELETE /turns/{id}` 清理，演示学生 66 的教学状态已重置为空；未执行任何正式写动作。
- 未验证：真实模型 30～50 例盲评、路由误判率/成本、目标生产多实例/弱网/真机。

## 5. 复验命令

```bash
cd 智教慧学-学生端/backend
.venv/Scripts/python.exe -m pytest tests/test_teaching_runtime_capabilities.py -q
.venv/Scripts/python.exe -m pytest tests/test_capability_quality_modules.py -q
.venv/Scripts/python.exe -m pytest tests/test_teaching_runtime_p4.py tests/test_teaching_runtime_p3.py \
  tests/test_teaching_runtime_api.py tests/test_teaching_runtime_p5.py -q
.venv/Scripts/python.exe tools/audits/check_visual_input_coverage.py --strict

cd 智教慧学-学生端/frontend
npx vue-tsc --noEmit
npm test -- --run
npm run build

cd 智教慧学-学生端/agents/learning_agent
"E:/agentarts/.venv/Scripts/python.exe" -m unittest discover -s tests -q

cd 智教慧学-学生端
python tools/check_docs.py
```

## 6. 未完成与风险

- **P4 可选能力**：`reading`/`exam` 未注册，按计划等产品需要再评估。
- **H5 资源层**：收藏、笔记、任务看板、书籍阅读工作台、生成式图示/视频、学生模拟器未做；本轮只完成确定性图示 review 与场景集。
- **真实模型 auto 路由**：工程路由合同、单元测试与真实 HTTP smoke 通过；真实 `deepseek-flash` 的路由准确率、误判率和成本尚未做 30～50 例盲评。
- **真人试学/教师独立审校**：未完成；`owner_confirmed` 不等于独立教师签名。
- **目标生产**：多主机/LB/TLS、弱网/真机、目标库放量未验；正式命令仍默认关闭。
- **前端画布**：自定义结构统一在拖拽画布编辑，移动端真机手势待验。

## 7. 边界与不证明

- 本页不证明目标生产部署、多主机滚动、目标库放量或正式命令默认开启。
- 不证明真实模型 30～50 例路由准确率、成本与长期教学效果。
- 不证明真人试学、独立教师审校、P6 教师签名或 P7 长周期数据。
- 不证明 P4 可选 `reading`/`exam`、H5 收藏/笔记/资源层/生成式图示/学生模拟器。

## 2026-11-28 工作台绘图画布

从输入框下方的“添加图或表”打开画布。可添加节点或载入示例，拖动节点并观察连线变化。选择“连边”后依次点两个顶点。二叉树分别选“连左孩子”或“连右孩子”，依次点父节点和孩子。点连线可删除，带权图可在选中边后修改权值。

图和树分别保留编辑中的草稿，关闭再打开或切换类型都可继续编辑。切换会话或刷新页面后从空白开始。画布提交沿用校验接口，校验通过后回到当前对话查看演示。图画布选 BFS 时可出题。

Chrome 在 1366px 和 390px 两种宽度下使用接口替身核对了节点和边同步移动、键盘移动、设置权值、左右孩子限制、草稿保留、关闭时丢弃校验结果、Prim 和二叉树演示及 BFS 出题。390px 另外使用模拟触摸拖动节点。两种宽度均无页面脚本错误，实际手机手势仍待验证。

把浏览器中的结构数据送入实际后端校验和演算函数，Prim 总权值为 10，样例二叉树中序为 D、B、A、C、E，BFS 出题响应先返回题面。后端绘图和示例接口相关 20 项通过，前端 308 项测试、类型检查和生产构建通过。

### 线性结构、数组与字符串扩展

工作台从同一入口切换到数组、单链表、栈、普通队列、循环队列、哈夫曼或 KMP。空白画布可添加卡片或载入示例。选中卡片可以修改单项值。拖动改变顺序后，数组枢轴随选中的卡片移动，链表箭头指向新顺序中的下一节点。操作卡拖入栈或队列的操作区，哈夫曼可拖卡片合并，KMP 可拖动模式串与主串对齐。

Chrome 在 1366px 和 390px 验证九类画布，覆盖草稿恢复、键盘排序、触摸模拟和七类新画布的提交参数。用真实后端演算输出复核窄屏图卡，普通队列按 FIFO 移出 1、保留 2，链表按 C、A、B 回放，KMP 从下标 4 匹配成功。KMP 在 31,620 个短字符串组合上核对首个匹配位置。前端 297 项、类型检查和生产构建通过，后端运行时与绘图回归 89 项通过。额外治理检查中的长消息裁剪用例在本轮和旧代码均失败，属于已有问题。
