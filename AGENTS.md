# 一人一课 · AI 开工入口

仅做数据结构课程，多学生账号隔离。个人资源与学习状态仅本人可用，共享教材和题库只读，无教师或管理员角色。项目代码在 `智教慧学-学生端/`。本页和 [STATUS](智教慧学-学生端/docs/STATUS.md) 每次必读，其余按任务选读。

## 开工三步

1. 核对 `git worktree list`、`git status -sb`、`git log -1`，检查他人未提交内容。运行 `git fetch origin`，比较 `main...origin/main`。有更新时在可安全更新的 main 工作树拉取主线；他人占用时从最新 origin/main 建独立工作树。接续功能先核实未合入的基线，勿只看 main。
2. 每个对话一条分支（feature/、fix/、docs/），同窗口按文件分工。先在 STATUS 查冲突并标注负责人，多窗口在[任务表](智教慧学-学生端/docs/engineering/AI开发任务管理表-2026-12-20.md)登记分支、工作树和文件归属。不得覆盖其他窗口。禁止直接提交或推送 main。主线只经 PR；只做本地提交，推送、创建远端 PR、合并须用户明确授权，发 PR 前 `git pull --rebase origin main`。
3. 按下表读对应章节，勿全量加载。新决策只覆盖明确替代的条款。重大取舍用 grill-me 分轮确认，日常修复直接处理。会话恢复先核实代码、进程和日志，再续做。

## 按任务选择入口

| 任务 | 阅读顺序 |
| --- | --- |
| 查范围与历史 | [文档导航](智教慧学-学生端/docs/README.md) · [需求](智教慧学-学生端/docs/需求文档.md) · [计划索引](智教慧学-学生端/docs/plans/README.md) · [变更](智教慧学-学生端/CHANGELOG.md) |
| 迭代、主控与多窗口 | [迭代规范与常用命令](智教慧学-学生端/docs/engineering/AI协同开发与持续迭代指导规范-2026-12-20.md) → [分工与中断恢复](智教慧学-学生端/docs/engineering/多模型开发任务分配与交接指南-2026-12-20.md) → [任务表](智教慧学-学生端/docs/engineering/AI开发任务管理表-2026-12-20.md) · [Git 流程](智教慧学-学生端/docs/协作流程图.md) |
| 后端、AI、Agent | 先读[技术文档对应模块](智教慧学-学生端/docs/技术文档.md)和[接口表](智教慧学-学生端/README.md)。Agent 另读[开发交接](智教慧学-学生端/docs/engineering/Agent开发交接-2026-11-03.md)和[服务说明](智教慧学-学生端/agents/learning_agent/README.md) |
| 环境、验证与文档 | [部署](智教慧学-学生端/部署指南.md) · [测试](智教慧学-学生端/docs/测试文档.md) · 新增或移动文档前读[文档规范](智教慧学-学生端/docs/文档规范.md) |

Vue 3 前端 8008 仅经 /api 调用 FastAPI 后端 8006。后端以服务令牌分别委托 AI 8001（检索、OCR、图谱）和学习 Agent 8081（规划、诊断、辅导）。浏览器不直连内部服务。PostgreSQL 5432 含 AGE 和 pgvector，Redis 6379 承载队列。

## 生成式 UI 专项

- 先读[开发总览](智教慧学-学生端/docs/engineering/生成式UI开发总览-2026-12-20.md)。产品与架构查[优化决策](智教慧学-学生端/docs/plans/一人一课-生成式UI总体优化决策-2026-12-20.md) → [技术设计](智教慧学-学生端/docs/engineering/生成式UI系统架构与技术设计-2026-12-20.md)。OPT-Q084 替代原 Q75 的一次性交付要求。
- 开发按[V1.0 实施计划](智教慧学-学生端/docs/plans/一人一课-生成式UI-V1.0开发实施计划-2026-12-20.md) → [任务包](智教慧学-学生端/docs/engineering/生成式UI-V1.0开发任务包-2026-12-20.md) → [接口契约](智教慧学-学生端/docs/interfaces/生成式UI任务接口-2026-12-18.md)。主控和独验用[窗口提示词](智教慧学-学生端/docs/engineering/生成式UI-V1.0主控与独立验收提示词-2026-12-20.md)与[验收规范](智教慧学-学生端/docs/verification/生成式UI验收与持续评测规范-2026-12-20.md)。
- 不可信制品只在无生产凭据、无私人数据和无数据库写权限的隔离环境执行。历史评测不代表候选版通过。

## 不可越过的边界

1. **永不提交**：`.env`（含 API Key）、`node_modules/`、`.venv/`、`.python-runtime/`、`*.tar.gz`、`.mimosa/`；
2. `docs/plans/` 是决策记录：**只新增，不改写不删除**；
3. 注释、文档、commit message 一律中文；代码遵循各服务现有风格（backend 的 service 层模式、ai 的 dataclass + 降级路径模式、agents 的 dataclass + Protocol + 严格 JSON Schema 模式）；
4. 改 `.env.example` 新增配置时，必须同步 `backend/app/core/config.py` 或 `ai/app/config.py`，反之亦然；agents 的模型/服务令牌配置在工程外，新增配置须同步 `agents/learning_agent/README.md`，只写配置名，不写实际值；
5. **图谱名字挂接纪律**：任何新的图谱节点名字挂接代码，归一化必须走 `normalize_name`、关系词必须走既有词表常量，禁止出现第二套归一化逻辑（详见 docs/plans/一人一课-图谱决策-节点稳定UID与名字挂接纪律.md）。
6. **「默认关闭」≠「未使用」**：任何「退场 / 删除 / 视为死代码」默认关闭的组件或开关前，必须先核对部署侧 `.env` 实际配置（`TEACHING_RUNTIME_*` 等），确认没有显式启用、也没有被别处引用；只在计划里凭「代码默认值为 False」就判定可删即事故（AM-08 曾据此删掉本机在用的 P4/P5，已 revert #169/#172）。

## 收尾

- 动数据库前执行 `alembic heads` 确认单头，迁移随分支提交。重新导出 `local-run/db_dump.sql` 前先在 PR 或群里说明。
- 按[联动清单](智教慧学-学生端/docs/engineering/AI协同开发与持续迭代指导规范-2026-12-20.md)同步 STATUS、CHANGELOG、受影响的契约、索引和任务表。按测试文档验证，改文档在学生端运行 `python tools/check_docs.py`，新文档暂存后再查。
- 写清提交、环境、复现命令、实际结果和缺口。不得以模拟、构建或历史结果冒充真实闭环。阻塞时继续可独立完成的工作。
- 每提交只做一件事，代码与配套文档同交。格式 `<type>: <中文一句话>`，type 取 feat / fix / docs / refactor / test / chore。
