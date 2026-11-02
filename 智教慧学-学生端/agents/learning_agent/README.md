# 第一轮规划 Agent 本地骨架

本轮按用户选择不接真实 LLM，不需要任何 API Key、华为云 AK/SK、数据库或 Redis。使用 `agentarts-sdk==0.1.10`，开发解释器位于 `E:\agentarts\.venv\Scripts\python.exe`。

当前独立环境已经安装好，无需重复安装。新建同类 Windows 环境时可先创建 Python 3.12 虚拟环境，再用 `python -m pip install -r requirements.local.lock.txt` 重建本次固定依赖；`requirements.txt` 只声明 SDK 的固定版本。完整锁定清单是本机验证记录，后续 Linux/ARM64 容器需单独验证，不能据此宣称云端镜像可用。

这是 B 线首轮交付：首链规划输入输出、纯校验器、固定规则替身、合成样例及 SDK 入口。**没有自由文本理解能力，不是已上线的真实规划功能**；不创建 LearningRun、不接正式前端，不写掌握度或其他学习账本。A 的真实候选工具、任务事务和 C 的页面接线仍按实施计划推进。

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

`schemas/PlanningInput.schema.json` 与 `schemas/PlanningProposal.schema.json` 是可导出的输入/输出格式；修改模型后用 `python -m learning_agent.cli export-schemas` 重新生成。`learning_agent/contracts.py` 定义字段，`planner.py` 中 `PlanGenerator` 是后续替换真实规划实现的位置；真实模型接入必须另行增加实际模型/工具计数和预算控制，不能沿用本轮固定为零的计数证明真实调用受控。

`PlanningAgent.plan(request, context)` 只产生建议。`TrustedContext` 必须由后端从当前登录态、任务和版本构造；`validate_proposal` 可供后端适配前复用，仍不能代替真实资源重查、鉴权、数据库事务、请求幂等或写回回执。两棵新树是首链可校准默认值，由可信完成策略控制，不是所有学习目标的通用达标线。

后续模型凭据与 AgentArts 平台凭据分别配置，真实凭据不进入源码、样例或 Git。完整交接见仓库 `docs/interfaces/B线首轮规划契约-2026-11-03.md`，验证范围见 `docs/verification/B线第一轮规划骨架验收-2026-11-03.md`。
