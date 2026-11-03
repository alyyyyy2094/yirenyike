# 学习 Agent 本地运行包

本轮按用户选择不接真实 LLM，不需要任何 API Key、华为云 AK/SK、数据库或 Redis。使用 `agentarts-sdk==0.1.10`，开发解释器位于 `E:\agentarts\.venv\Scripts\python.exe`。

当前独立环境已经安装好，无需重复安装。新建同类 Windows 环境时可先创建 Python 3.12 虚拟环境，再用 `python -m pip install -r requirements.local.lock.txt` 重建本次固定依赖；`requirements.txt` 只声明 SDK 的固定版本。完整锁定清单是本机验证记录，后续 Linux/ARM64 容器需单独验证，不能据此宣称云端镜像可用。

已完成 B 线首轮规划骨架及“时点 1”的三角色结构整理。规划可运行固定规则样例；诊断与辅导目前只有契约、校验和接口预留。**没有自由文本理解或真实诊断推理能力**；A 的真实候选工具、任务事务和 C 的页面接线仍按实施计划推进。

## 路径与版本管理

- 仓库版本：`G:\数媒\智教慧学-学生端\agents\learning_agent\`，与契约/验收文档一同提交到本轮分支。
- E 盘运行工程：`E:\agentarts\agents\learning_agent\`，交付时复制相同源码并逐文件核对 SHA-256。两处均可独立运行，E 盘工程不引用 G 盘 Python 或业务服务。
- Python、虚拟环境、SDK、缓存仍在 `E:\agentarts\`；源码工程不另建虚拟环境，也不复制凭据。后续修改先提交仓库版本，检查 E 盘是否有本地改动后再同步。

## 直接运行

在 PowerShell 执行：

```powershell
Set-Location 'E:\agentarts\agents\learning_agent'
& 'E:\agentarts\.venv\Scripts\python.exe' -m learning_agent.cli sample normal
& 'E:\agentarts\.venv\Scripts\python.exe' -m learning_agent.cli check-samples
& 'E:\agentarts\.venv\Scripts\python.exe' -m learning_agent.cli describe-roles
& 'E:\agentarts\.venv\Scripts\python.exe' -m learning_agent.cli diagnosis-sample stuck_after_help
& 'E:\agentarts\.venv\Scripts\python.exe' -m learning_agent.cli diagnosis-sample business_issue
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

## 三个角色与共用层

```text
learning_agent/
├── shared.py                可信上下文、资源范围、版本、预算和调用记录
├── contracts.py             规划 v0.1 格式及原共用类型的兼容导出
├── planner.py               原规划导入的兼容入口
├── roles/planning.py        规划的固定规则实现和建议校验
├── roles/diagnosis.py       诊断输入输出、触发/证据校验及 Protocol
├── roles/tutoring.py        辅导输入输出、答案权限边界及 Protocol
├── role_registry.py         三角色实现状态及待接工具口声明
└── diagnosis_samples.py     两组人工编写的诊断契约示例
```

三者共用一个运行包，不新增三个服务或 LLM 监督器。后端确定性控制器掌握角色调用和业务推进；注册表中的工具口只是待接声明，并非已连接工具。`PlanningAgent.plan_with_record` 可以在不改变原 `plan` 返回值的前提下生成共用调用记录；当前记录不落库，预算字段/记录校验也不能替代后续真实请求计数与跨角色预算累计。

## 后端数据输入适配

`adapters/backend_rows.py` 提供后端对象/查询映射的最小字段投影，`adapters/planning.py` 提供 `PlanningInputAdapter.adapt(goal, trusted_context, rows)` 与异步 `from_source`。返回规划输入和结构化缺口；本人/课程/版本/私人资源不符时拒绝，缺少来源版本或可用图时阻断，缺少审核/用途/时长等元数据时排除资源。

普通作答记录只能证明曾接触该题，不能据“无作答”或最近 assisted=false 证明新颖性和从未用帮助。只有 A 可靠声明曝光与帮助历史均完整后，无记录的题才能作为 unseen；缺少树结构证明也不能保留独立验证权限。投影不复制答案、邮箱、资料正文，不猜图谱名字或制造业务版本。

`BackendReadPort` 是待 A 实现的异步接口，本包没有默认数据库连接，也未新增可让客户端传身份/业务 JSON 的 HTTP 入口。当前可用合成对象和既有 ORM 实例检验字段转换，真实读取与跨服务接线仍待后续完成。字段来源、用法与缺口见仓库 `docs/interfaces/B线数据映射与输入适配-2026-11-03.md`。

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

`schemas/` 含规划、诊断、辅导的输入/输出以及 `CallRecord` 共七份 Schema；修改模型后用 `python -m learning_agent.cli export-schemas` 重新生成。原规划 v0.1 的两份 Schema 保持不变，原 `contracts` 和 `planner` 导入仍可使用。后续规划模型适配点在 `roles/planning.py` 的 `PlanGenerator`；真实模型接入必须增加实际计数和预算累计。

`PlanningAgent.plan(request, context)` 只产生建议。`TrustedContext` 必须由后端从当前登录态、任务和版本构造；`validate_proposal` 可供后端适配前复用，仍不能代替真实资源重查、鉴权、数据库事务、请求幂等或写回回执。两棵新树是首链可校准默认值，由可信完成策略控制，不是所有学习目标的通用达标线。

后续模型凭据与 AgentArts 平台凭据分别配置，真实凭据不进入源码、样例或 Git。首轮交接见仓库 `docs/interfaces/B线首轮规划契约-2026-11-03.md`；当前结构及诊断格式见 `docs/interfaces/三角色边界与诊断契约-2026-11-03.md`，本次验证见 `docs/verification/三角色结构与诊断契约验收-2026-11-03.md`。
