# 一人一课（个人学习与账号隔离）

技能树已有中序/栈当前站可带入持续任务，分别保存原目标与当前站，返回时按稳定UID核对原目标并读取最新掌握度。代码与隔离完整HTTP已通过，本机8001/8006已加载；中序隔离页面完成全活动、刷新返回及切号，真实模型0次，见[页面验收](docs/verification/技能树来源页面与运行加载验收-2026-11-06.md)。栈浏览器和更多专题仍未覆盖，当前站完成不等于整条路径达标；字段见[来源接口](docs/interfaces/技能树任务来源与返回-2026-11-06.md)。

卡点现可正式绑定中序/栈学习任务，服务端核对本人来源、课程与专题，刷新后可返回原卡点；独立验证完成后由学生明确确认解决。本机8006已加载接口，隔离浏览器完整执行、刷新返回和切号验证通过，并修复定位高亮，见[页面验收](docs/verification/卡点来源页面与运行加载验收-2026-11-06.md)。真实模型0次；业务来源契约见[来源验收](docs/verification/卡点任务来源与返回验收-2026-11-06.md)。双专题诊断阶段结论保留在[收尾验收](docs/verification/Agent诊断分支收尾验收-2026-11-06.md)，更多专题和教学质量继续跟踪。

用户授权后已结束准确旧栈提案并保留历史，数据库单份教材资料已更新，其他24份不变。一个新任务3次调用，两份回答保留容量/整体逆序前提并引用新版资料，有限判定见[新版快照与逆序复验验收](docs/verification/Agent新版教材快照与逆序复验验收-2026-11-06.md)。此前原问题与修复过程保留在[教材勘误验收](docs/verification/Agent链栈容量复验与教材勘误验收-2026-11-06.md)和[教学抽检](docs/verification/Agent诊断方向与教学内容抽检验收-2026-11-06.md)，不代表任意自由讲解均正确。

双专题辅导解释可选择补充同图本人可见文档及固定公开教材，单独显示出处并保存，刷新不重复检索；公开关键条件使用有限审核讲解。栈诊断总结改为程序事实，具体卡点仍需小题核验。现可承接同权限已保存回答追问，新任务默认总额24/辅导16/每活动6，创建时冻结服务端配置，失败/未知占用与已保存回答分列。字段及真实失败边界见[追问接口](docs/interfaces/Agent连续追问与可配置额度-2026-11-05.md)和[验收](docs/verification/Agent连续追问与可配置额度验收-2026-11-05.md)。

当前双专题任务已接通资料解释、提交前提示、提交后讲解，以及有限自动受阻诊断与学生确认的局部补习。三角色共用任务冻结预留，补习保留原独立验证要求；读取和刷新不重发模型。需迁移037，旧NULL任务保留12/8/2原额度；当前交付与限制以[STATUS](docs/STATUS.md)为准。

辅导和规划失败增加私有分层审计；无来源讲解及冻结活动顺序均有对应生成约束。栈三条连续回答见[辅导验收](docs/verification/Agent辅导失败诊断与栈追问验收-2026-11-06.md)，中序/栈规划与完整受控执行见[规划验收](docs/verification/Agent规划失败诊断与活动约束验收-2026-11-06.md)，隔离双完整后端/Agent的并发与恢复见[恢复验收](docs/verification/Agent真实服务并发与中断恢复验收-2026-11-06.md)。旧失败保留，受控模拟不代表真实学生掌握或提供商故障；浏览器接口与学习账本不变。

中序遍历与栈顺序共用真实规划、执行和按需诊断。登录后进入 `/student/plan`，确认目标范围和安排，提交作答后可主动分析，查看证据、暂定解释、不确定性及下一步建议，刷新恢复。两专题共用原判分/账本，诊断不写学习结论。见[诊断接口](docs/interfaces/诊断Agent真实闭环-2026-11-03.md)与[新对话交接](docs/engineering/Agent开发交接-2026-11-03.md)。

同日完成[后端字段盘点与输入适配](docs/interfaces/B线数据映射与输入适配-2026-11-03.md)：最小行投影可转换为规划输入并返回缺口，未知曝光历史不能冒充独立新题。只读 SQL/HTTP 已实现；来源版本、资源审核及完整曝光/帮助仍需 A 提供，真实事实口因此始终返回 `adoption_ready=false`。

`/student/plan` 只保留对话工作台；旧版 AI 规划入口与数据已删除。普通练习、技能树、复习和卡点保留原入口。2026-11-02 的交互试用保留在 `/preview/learning`，与正式任务数据分离。当前真实任务仅支持中序遍历与栈顺序，其他专题和来源入口继续按[实施计划](docs/plans/一人一课-统一学习任务服务-实施计划-2026-11-01.md)推进。

2026-10-15账号隔离：所有业务API须携带登录JWT；列表、详情、统计、检索、原文/截图、任务结果及写操作按本人身份校验。私人资源仅本人可见和修改，共享教材/公共题库供各账号只读学习；图谱响应新增`is_public`。学习分析/规划/题目分析拒绝指定其他学生；异步任务ID无归属时返回404。部署须先升级迁移030（保留主线026～029）；装过旧账号026的库须按部署指南专门修复版本，不能直接stamp。旧私人数据需显式认领，详见[账号隔离验收](docs/verification/账号隔离验收-2026-10-15.md)和[部署指南](部署指南.md)。

2026-10-14来源核验闭环：`PUT /api/exam/questions/{id}/source-review`可人工校对题干/选项/题型并显式核验。先升级迁移025，再重启后端；草稿及过期题面核验不能放行。改题清旧答案/挂接，须重新改挂及校验答案；已入库卷拒绝改题。改挂必须核对绑定图真实节点。PDF文字层唯一旁证只修特定代码括号/跨页误标；图与公式不保证自动准确，详见OCR验收文档。

2026-10-14 OCR修复：单文件上限默认200MB，可通过`DOCUMENT_UPLOAD_MAX_MB`调整；独立OCR最多5文件/总大小500MB。大PDF默认20页一批（`OCR_PDF_BATCH_PAGES`），结束页`-1`表示全文；任务页面持续查询真实状态，不以等待10分钟判断失败。下载ZIP保留全文Markdown与分批JSON、图片及源页映射。当前共享分支基于`main@ce6d8f8`，不包含本地整合分支的建议持久化、原题准备及其它未提交修复；无需增加数据库迁移。


2026-10-14试卷OCR本地补修：可选 `EXAM_VISUAL_OCR_ENABLED=true`，复用现有 `VIDEO_VL_*` 做原页转录；缺配置/调用失败明确失败，不静默降级。数字、公式和图仍需原卷核验，不自动更新旧试卷。见 [试卷OCR保真验收](docs/verification/试卷OCR保真验收.md)。

第二轮新增鉴权`GET /api/exam/papers/{paper_id}/source`与“对照原卷”，展开完整题干选项；原文件缺失明确404。长期保留原卷应配置后端`EXAM_UPLOAD_DIR`为持久目录（默认空值兼容临时目录）。需原卷核验的图/公式跳过自动答案生成及题库入库；保护不等于OCR已全部准确。

填空与本轮刷题修复5d0fdf6已推送并创建[PR21](https://github.com/alyyyyy2094/zhihuijiaoxue/pull/21)，未合并或部署。概念填空支持完整短肯定答句，数值/代码/公式默认精确。后续有效作答身份/主页抽题/重复历史行修复仅本地提交，backend331项通过，见[有效作答复核](docs/audits/B有效作答逻辑复核-2026-10-12.md)。

2026-10-12填空/刷题体验：填空支持全角ASCII/空白格式容错、LIFO/FIFO明确术语别名及题库逐空accepted_answers，代码/符号/顺序默认严格；刷题流按账号/范围保存本轮排除和暂时跳过，支持回看/重开，耗尽不重复回退。契约及边界见 [填空与刷题验收](docs/verification/B填空与本轮刷题体验验收.md)。

2026-10-12 B独立暂存课程/真实AGE与后端HTTP学习闭环已验收，范围与复验见 [暂存闭环记录](docs/verification/B暂存学习闭环验收.md)。闪卡生成遇身份冲突返回`skipped[].reason=identity_conflict`并保留原卡；后端PG会话固定UTC，旧历史时间不自动改写。本次未验收真实模型或浏览器页面。

最新B合流验收与接口边界见 [B验收记录](docs/verification/B主线合流与新学习载体验收.md)：迁移唯一head024，旧B编号库先对账；补题草稿支持kg_id/kg_node_uid，确认入库拒绝失效身份，图不可用503；操作题卡点候选透传图/UID。本轮无真实模型或页面验收。

面向**数据结构**单科（内容范围已由 408 考研 + 数据库原理收窄，见 [docs/需求文档.md](docs/需求文档.md)）的多账号学习平台（一人一账号），支持多个学生账号的数据隔离，保留单一学生角色。当前保留知识图谱、题目练习、学习分析、AI 对话（Agent/GraphRAG）等核心能力；教师端、互动专区已随定位变更移除。

> 本 README 以仓库中的实际代码为准。AI 编码会话请先读仓库根 [AGENTS.md](../AGENTS.md)——那里有全部文档的索引。新方向的规划见 [docs/plans/](docs/plans)。

## 当前已接通功能

- 注册、登录、个人资料编辑和 JWT 会话（单用户角色）。
- 主页（含学习概览）：个人信息（首字符头像、评级、座右铭与编辑入口）、**今日提醒横幅**（SM-2 到期/卡点/计划核销聚合，有任务粉色强调一键直达、清完安静确认、零记录引导开始）、学科进度与"为你推荐"（未做新题按掌握度薄弱加权，薄弱知识点的题优先）、巩固跳转、课程学情/学习路线卡、统计卡（图谱数/平均进度/待复习/卡点/计划完成，后三卡可点击直达且到期时高亮提醒）和功能地图。
- 知识图谱探索：选择图谱、查看节点与边、搜索知识点、查看节点详情和关联题目、按掌握度档位染色、双击知识点查看 1-hop 关联子图；全图总览按章节聚簇布局（默认聚焦重点：骨架章 + 枢纽 + 薄弱），"薄弱/未学"统计一键直达该补的课，搜索命中自动点亮前置上游链路，标签分级与 hover 邻域聚焦降噪。技能树闯关视图：知识点按教材章序分层、层内按小节聚拢，水球与命中区随缩放对齐（点球即可点），依赖边默认只点亮悬停与前置链路（指向锁定知识点的边为灰虚线，「全部依赖边」开关看全量），行带下方显示章内已掌握比例条。
- 笔记追加合并：上传笔记与基准图做差集预览，确认后合并落库，浮动章节按 BGE 语义相似度挂载进基准章节树；跨章收编拦截保证笔记不会把其他章已有知识点"收编"进自己的章节子树（题库/复习路径不跨章串味）；合并内容切片进入 RAG 检索域（deep 问答可引用笔记出处）。合并入口自动净化文本类输入——剥笔记头引用块、文档标题、「目录」块与 `[mm:ss](url)` 时间戳链接等自动生成物（视频笔记杂质治理）；预览中"疑似已有"的建议按类型一致过滤，命中默认门槛（相似度足够 + 名字互含）的自动勾选并入，其余展示供人工判断，杂质节点可在预览中直接 ✕ 剔除不落库。
- 视频导入：支持 **B 站、YouTube 链接或本地视频上传**，AI 基于视频字幕（无字幕自动 whisper 音频转写）整理成结构化学习笔记——**风格三档（默认精简）**、自带**目录锚点**、章节标题带**原片时间戳跳转链接**、可选**原片截图**（ffmpeg 截帧 + 感知去重内嵌）与**视频理解**（画面帧拼图喂多模态模型，需配置 `VIDEO_VL_*`）；可预览、复制、下载 .md 后走「笔记合并」进基准图。AI 字幕需在 .env 配置 `BILIBILI_COOKIE` 登录态。
- 同名异义拆分：图谱页节点详情可对"一名多义"节点（如链表与线索二叉树的头结点）按章语境聚类分析，人工裁决拆走哪个语境并命名新节点，确认制落库（题目/掌握度保留在原名节点，首例"头结点·线索二叉树"已在基准图落地）。
- 期末急救：上传往年试卷（PDF/MD/TXT）→ LLM 结构化拆题 → 按知识点挂接基准图（置信度分级+低置信度人工确认，试卷不建图）→ 单卷考点统计 → 多卷聚合 ROI 复习路径（考频×分值×薄弱，可复算）→ 薄弱点一键去练。

急救统计后端支持 `GET /api/exam/overview?kg_graph_id=图ID`：同名知识点按图分开，个人掌握度核对当前课程图与兼容UID；新增图ID/UID/冲突标记。接口与C接入边界见 [B期末急救统计接口](docs/interfaces/B期末急救统计接口.md)。本次后端修复已通过125项测试与独立库HTTP，页面按所选图接入仍待C验收。
- 错题共性：按知识点/题型汇总当前错题（已接真实接口，不诊断具体误区）；可选「AI 归纳误区」按知识点提炼共性理解偏差与补救建议（软证据仅供参考），归纳结果可「记入共性本」**确认制落库**（迁移 031），与卡点一样注入四类对话的"讲法"（软证据，不计入掌握度）；「再练一组」带知识点直进刷题流。
- 卡点本：做题页"题目问答"换题时自动提炼候选卡点（判入困惑信号、排除好奇与操作请求），确认制——用户在候选卡点「记入」才落库；按知识点分组展示、标记解决、一键重做；同点多条卡点 AI 归并（确认制）；所有对话模式（快速/深度/智能体）自动注入未解决卡点上下文，回答针对性回应历史困惑。
- 题目练习：单选、多选、判断、填空和简答题；提交后保存做题记录。
- 分类题库与刷题流：练习页"章节模块 / 试卷模块"两层入口（题按章子树并集归属，共享知识点不藏题），题目列表带做题三态徽标（做对/做错过/未做）；「开始刷题」按"未做优先 + 做错可重现 + 排除已做对"抽题，考点默认折叠防剧透，答后可去下一题或同考点相似题。
- 做题闭环：客观题自动判定，填空题按空计分，简答题调用 AI 按 10 分制评分，并据此更新知识点/学科掌握度。
- 做题记录和错题记录（按章分组、可搜索、"重练本章"直进刷题流）。
- 题目问答与卡点提炼：练习页 AI 面板可对当前题提问（提交前后都可用，quick 流式）；换题时自动从问答会话提炼候选卡点，用户「记入」才落库。
- 今日复习（SM-2）：错题与低分主观题判分后自动入队，到期清单附题干，"忘了/费劲/顺利"三档自评驱动 1→6→×EF 间隔阶梯，附 7 天到期量前瞻。
- 偏好设置：解释风格/回答方式用于AI对话，AI个性化开关控制画像/历史卡点与档位注入；日期/目标用于新规划。缺失/读取失败沿用原行为，讲法为软建议，不改变评分、掌握度或旧计划。
- AI 助学：快速回答、深度回答、Agent 智能体三种模式，支持流式输出、工具调用过程和知识图谱命中结果展示；检索排序按读者画像薄弱加权（薄弱相关素材前移、已掌握让位，无学习记录不加权）。
- 我的资料：合并上传的笔记与试卷原文自动存档，可查看原版 markdown、删除（联动清检索切片，图谱知识保留）；deep 模式可指定某一篇资料或某张试卷作答，资料未覆盖时明牌"未涉及"。
- 学习计划：按学科生成结构化计划——计划项挂知识点坐标（目标掌握度 + 建议动作），做题把掌握度推过目标后**自动核销**，支持移除计划项与"去练一组"；讲义文字部分（每周计划/优先突破点）一并保留；上期未完成项自动进入下期规划；对数据不足提供兜底状态。
- OCR 文档解析：上传 PDF 或图片，异步查询任务并下载 ZIP 结果；练习页简答题支持拍照/选图作答（OCR 识别文字自动填入，可修改后提交）。
- 知识图谱自动构建：上传 PDF/Markdown/TXT（可勾选设为基准图），并发抽取（默认 4 路）带 chunk 级进度条与构建质量报告（失败切片/剪枝/章节覆盖率/耗时）；基准图重建后可做版本迁移（学习记录不清零）。
- 基准库管理：图谱按"基准图/资料图"分级——基准图是笔记合并的目标并受误删保护，资料图可自由删除重建；按分级过滤清单、点击徽标切换分级。

## 系统架构

```text
浏览器
   │  /api/*
   ▼
backend（FastAPI：认证、业务数据、网关）
   ├── HTTP + X-Service-Token ──► ai（FastAPI：LLM、OCR、KG Pipeline）
   ├── HTTP + X-Service-Token ──► agents（FastAPI：规划/诊断/辅导，:8081）
   ├── PostgreSQL（业务表、AGE 图、pgvector 文档切片）
   └── Redis（KG 异步队列、任务结果缓存）
                                      │
                                      ├── DeepSeek 兼容 LLM（多档 profile）
                                      ├── OCR：MinerU 本地 CPU pipeline（默认）/ 可选外部 VLM
                                      ├── BGE embedding 服务（bge-small-zh-v1.5，:8010 自建容器）
                                      └── 可选 MCP Server
```

`agents/learning_agent` 是独立服务：由后端服务令牌委托，不直连浏览器；模型与服务令牌配置在工程外，启动和契约见 [Agent README](agents/learning_agent/README.md)。

### 知识图谱构建流程

`POST /api/kg/build` 上传文件后，后端保存临时文件（mkstemp 服务端命名 + 扩展名白名单）、写入 `kg_graphs` 元数据并把任务发送到 Redis。AI worker 随后执行：

1. PDF/图片通过 OCR 转成 Markdown；Markdown/TXT 可直接读取。
2. 按 Markdown 标题层级和段落切分文档。
3. 根据章节路径生成 `Chapter` 节点。
4. 调用知识图谱模型抽取知识点和关系。
5. 合并、去重、挂载章节节点，并可抽取跨章节依赖。
6. 将图写入 Apache AGE。
7. 使用 BGE embedding（bge-small-zh-v1.5，512 维，经 `BGE_M3_*` 配置项接入）生成文档切片向量，写入 PostgreSQL 的 `document_chunks` 表。

### Agent 与 RAG

Agent 通过 OpenAI function calling 决定是否调用工具。目前代码内置的主要工具包括：

- `search_kg`：查询 AGE 中的知识节点，未精确命中时可用节点向量进行语义降级搜索。
- `read_document`：执行"向量粗排 → AGE 图信号融合 → Reranker 精排"的文档检索（Reranker 为包内自建容器 bge-reranker-base，未启动时第三阶段自动降级为两阶段）。
- MCP 工具：AI 服务启动时读取 `MCP_SERVER_URLS`，动态注册可用的 Streamable HTTP MCP Server 工具。

## 技术栈

| 层次 | 当前实现 |
| --- | --- |
| 前端 | Vue 3、TypeScript、Vite、Vue Router、Pinia、Element Plus、Tailwind CSS 4 + SCSS（aly 设计令牌体系）、Axios、jszip（OCR 结果 ZIP 解包） |
| 可视化 | ECharts（2D 图谱/统计）、Three.js + 3d-force-graph（3D 图谱）、Marked + KaTeX（回答渲染） |
| 业务后端 | FastAPI、SQLAlchemy 2.0（asyncio）+ asyncpg、Pydantic Settings、Alembic、httpx（服务间转发与 LLM 出站）、unittest 回归测试 |
| 认证 | JWT（`python-jose`）+ 密码哈希（`passlib/bcrypt`）；backend→ai 服务间 `X-Service-Token` |
| AI 服务 | FastAPI、自研 LLMClient（httpx 直写 OpenAI 兼容协议：流式、工具调用积攒、DSML 标记清洗、退避重试）、Agent/ReAct 编排、MinerU 3.x（OCR 本地 pipeline）、NetworkX（图合并去重）、PyTorch（MinerU 传递依赖）、psycopg2（分析/规划直查 PostgreSQL）、mcp 客户端、pytest |
| 数据库 | PostgreSQL 16：Apache AGE（知识图谱）、pgvector（切片向量，512 维）、pg_trgm |
| 队列与调度 | Redis 7（KG 构建队列 `chuma:tasks`、构建进度、结果缓存）、APScheduler（每日任务占位） |
| 嵌入服务 | bge-small-zh-v1.5（512 维、95MB，自建 CPU 容器 :8010，OpenAI 兼容 `/v1/embeddings`，`local-run/bge_service/`）；BGE-Reranker 精排（bge-reranker-base 约 1.1GB，自建 CPU 容器 :8011，`/v1/score`，未启动时 RAG 第三阶段自动降级） |
| OCR | MinerU 本地 CPU pipeline（默认，`OCR_BACKEND=pipeline`，约 1~5 分钟/份）或外部 VLM（`OCR_BACKEND=vlm-http-client`，需 6GB+ 显存） |
| 外部能力 | DeepSeek 兼容 LLM（quick/deep/图谱抽取/评分分档 profile）、可选 MCP Server（`MCP_SERVER_URLS` 动态注册联网/数据库工具） |

## 项目结构

```text
.
├── frontend/                 # Vue 3 前端（仅学习端页面）
│   ├── src/pages/student/    # 主页（含学习概览）、图谱、练习、AI 助学、OCR、建库等页面
│   ├── src/components/       # 聊天、图谱可视化等组件
│   └── src/router/           # 路由与登录态守卫（无角色区分）
├── backend/                  # 业务后端
│   ├── app/api/              # 认证、学习、练习、AI/OCR/KG 网关
│   ├── app/services/         # 业务服务和掌握度聚合
│   ├── app/models/           # SQLAlchemy 模型
│   └── alembic/versions/     # 数据库迁移（含历史遗留的教师端表）
├── ai/                       # AI 引擎
│   ├── app/agent/            # Agent 编排、工具注册和数据查询工具
│   ├── app/kg_pipeline/      # OCR → 切片 → 抽取 → AGE/pgvector
│   ├── app/engines/          # LLM、RAG 接口和客户端
│   └── app/tasks/            # Redis worker 和 APScheduler
├── agents/learning_agent/    # 独立 Agent 服务（规划/诊断/辅导，:8081）
├── docs/                     # 需求/技术/测试/状态文档，规划方案（docs/plans/）
├── local-run/                # 本地中间件编排（AGE + pgvector 的 PostgreSQL、Redis）
├── test-docs/                # 知识图谱构建测试语料
└── .env.example              # 环境变量模板
```

## 获取代码

```powershell
git clone https://github.com/alyyyyy2094/yirenyike.git
Set-Location yirenyike
```

## 环境要求

- Node.js 18+（前端 Vite；建议 `npm ci`）。
- Python 3.12+。
- PostgreSQL：必须提供 Apache AGE、pgvector 和 pg_trgm 扩展——直接用 `local-run/docker-compose.yml`。
- Redis 7+。
- OpenAI 兼容 LLM（DeepSeek 官方或任意兼容网关）、embedding 服务与 Reranker 精排（包内自带轻量容器，模型权重本地挂载）；OCR 默认走 MinerU 本地 CPU pipeline（首次解析自动下载模型约 1.5GB），无需部署外部服务，可选切换外部 VLM。

## 配置环境变量

```powershell
Copy-Item .env.example .env
```

至少检查：`DATABASE_URL`、`AGE_*`（与 PostgreSQL 同实例）、`AI_SERVICE_URL`、`AI_SERVICE_TOKEN`/`SERVICE_TOKEN`（两者相同值）、`REMOTE_MODEL_*`（实际使用的模型）、`OCR_VLM_URL`、`BGE_M3_URL`（配套 `BGE_M3_DIM=512`、`BGE_M3_MODEL_NAME=bge-small-zh-v1.5`，按部署指南 2.1 节启动）、可选 `MCP_SERVER_URLS`。

## 本地开发启动

### 1. 启动 PostgreSQL 和 Redis

```powershell
Set-Location local-run
docker compose up -d
```

`Dockerfile.db` 基于 `apache/age:release_PG16_1.5.0` 镜像加装 pgvector，已满足知识图谱和 RAG 的扩展要求。

### 2. 安装并迁移 backend

```powershell
Set-Location backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --port 8006
```

### 3. 启动 ai

```powershell
Set-Location ai
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8001
```

### 4. 启动 frontend

```powershell
Set-Location frontend
npm ci
npm run dev
```

`vite.config.ts`：前端 `http://localhost:8008`（strictPort），`/api` 代理到 `http://localhost:8006`。

从零重建整套环境的完整步骤（含数据库数据还原）见 [部署指南.md](部署指南.md)。

## 常用接口

工作台通过 `POST /api/learning/mcp` 提供登录后的只读教材检索、外部题型查询和分步演算。BFS 可以读图推演，二叉树深度优先遍历可以按访问顺序点选，循环队列首练可以预测下标和计数。循环队列通过独立验证后，次日在「今日复习」做同考点未见题。见[接口](docs/interfaces/学习工作台MCP工具-2026-11-13.md#循环队列分步首练二叉树点选与到期复习)。

刷题流`GET /api/practice/next-question`、`GET /api/practice/question-status`要求有效学生JWT；核对当前课程图与最新作答归属，分数题按六分线进入三态，未判分不记错题。参数、空态与C联调边界见[刷题流联调接口](docs/interfaces/B刷题流联调接口.md)。

| 模块 | 典型接口 |
| --- | --- |
| 认证 | `POST /api/auth/register/student`、`POST /api/auth/login`、`GET /api/auth/me`、`PUT /api/auth/profile` |
| 试卷来源核验 | `PUT /api/exam/questions/{id}/source-review`（校对题干/选项/题型及显式核验；需登录及025迁移，草稿不放行，旧指纹/已入库卷409） |
| AI 个性化 | `POST /api/ai/agent/chat`、`POST /api/ai/chat/quick`、`POST /api/ai/chat/deep`（需学生登录；服务端注入学习画像，客户端不得指定他人身份或自填画像；真实模型双账号验收已通过 2026-10-07） |
| 下一题推荐 | `POST /api/practice/recommendation/next`（严格登录；非LLM规则推荐、排除本轮已展示题、返回理由与无答案题干；页面待接，见 docs/interfaces/B下一题推荐接口.md） |
| 卡点记录 | `POST/GET /api/stuck-points`、`PATCH/DELETE /api/stuck-points/{id}`（严格登录；统一卡点记录，支持PUT兼容、{total,items}列表，学生确认及图谱核对，见 docs/interfaces/B卡点记录接口.md） |

| 学习与掌握度 | `GET /api/learning/progress`、`GET /api/learning/mastery/hierarchy`（含 unassigned_knowledge_points：未进入章树的真实知识点，参与课程汇总与图谱掌握度）、`POST /api/learning/mastery/batch`（需登录；节点名 → 掌握度 0~1，附 UID/作答统计/档位；空名单返回空结果，详见 docs/interfaces/B掌握度接口.md）、`GET /api/learning/plans/current`（旧版计划接口已删除） |
| 题目练习 | `GET /api/practice/questions`、`POST /api/practice/submit`、`POST /api/practice/questions/ingest`（AI 出题草稿确认入库：服务端二次净化题型码/选项答案一致性/难度 clamp + 选项质量 lint 提醒随响应透出，课程缺省首课程）、`GET /api/practice/exercise-records`、`GET /api/practice/next-question`（刷题流抽题四档：未做→错题→跳过沉底→排除已做对；支持知识点/来源卷过滤与本轮 exclude_question_ids 排除，目标学习可传 prefer_easy=true 同档先易后难，默认随机、不改变统计范围）、`POST /api/practice/questions/{id}/skip`（刷题流跳过落痕：未判分行记"已见未做"，不算作答不写账本，2026-10-12 落地）、`GET /api/practice/question-status`（课程题目做题三态）、`GET /api/practice/coverage`（题库覆盖度全景：红=零题/黄=1~2/绿≥3 题源口径 + 缺口优先清单，实时查询）、`POST /api/practice/questions/coverage-generate`（缺口补题草稿：教材切片+同课程题风双锚定，kg_node_name 服务端强制为缺口节点，草稿走 ingest 确认制；均需登录，2026-10-11 落地） |
| 结构操作 | `GET /api/operation/questions`（结构操作题单：栈/队列/链表/树遍历四类过程性练习，expected_ops 随题下发供前端即时反馈）、`GET /api/operation/status`（三态统计：每题取最新判分）、`POST /api/operation/questions/{id}/submit`（终判：后端纯规则状态机对全操作序列复算，练习式错步可重试；做对按客观题口径入掌握度、错步出卡点候选确认制）、`POST /api/operation/questions/generate`（AI 出题草稿：链表/树遍历，ai 产稿 → backend 状态机校验器逐题把关不合格明牌淘汰，草稿不入库）、`POST /api/operation/questions/ingest`（草稿确认入库：服务端二次校验，单次≤10；均需登录，2026-10-11 落地） |
| 错题统计 | `GET /api/mistakes/patterns`（需登录；可选 course_id、limit；当前错题客观汇总，前端错题共性页已接入，见 docs/interfaces/B错题统计接口.md）、`POST /api/mistakes/insight`（需登录；LLM 按知识点归纳共性误区与补救建议，软证据仅供参考，失败降级空归纳） |
| 错题共性本 | `GET/POST /api/mistake-patterns`、`PATCH/PUT/DELETE /api/mistake-patterns/{id}`（需登录；**确认制**落库知识点×题型的共性误区，同 active 条目幂等 upsert，按账号隔离；软证据仅注入对话"讲法"，不改判分/掌握度） |
| 巩固闭环 | `GET/POST /api/stuck-points`、`PUT/DELETE /api/stuck-points/{id}`（卡点本）、`POST /api/stuck-points/{id}/redo`（该知识点题目 idList）、`POST /api/ai/analysis/stuck_extract`（卡点提炼：做题问答会话→候选卡点，确认制不落库）、`GET /api/review/due`（题+知识点+概念闪卡三类）、`POST /api/review/cards/generate`（知识点闪卡批量生成，单次≤10，节点存在性以 ai 图数据为准）、`GET /api/review/forecast`、`POST /api/review/{id}/grade`（SM-2 三档自评，同事务写评分流水）、`DELETE /api/review/{id}`、`GET/PUT /api/preferences`（偏好档位；均需登录，2026-10-08 落地） |
| 学习洞察 | `GET /api/learning/calendar?weeks=26`（学习日历：UTC 日聚合做题数+连续作答天数+每日学习时长分钟）、`GET /api/learning/weekly?offset=0`（周报：本周 vs 上周七指标含时长）、`POST /api/learning/time-log`（学习时长批量上报：页面可见时长近似，单段 clamp ≤3600s，非法项安静跳过；均需登录，2026-10-11 落地） |
| 学情建议与对话工作台 | `/student/plan` 运行时对话面板承载学情建议、工具记录和不计分检查；旧 `/student/agent?turn=...` 重定向恢复。个人补学/小节确认走 assistant 回执，预算收尾保留已核验动作并返回 `close_reason/gaps`；`/api/learning/assistant/turns*` 与云委托接口保留。见[工具接口](docs/interfaces/Agent工具编排与限时委托-2026-11-16.md)与[收尾接续](docs/interfaces/Agent预算收尾与工作台接续-2026-11-17.md)；云应用尚未发布 |
| A 线学习可靠性 | `GET /api/learning/receipts/{request_id}`、`POST /api/learning/receipts/{request_id}/recover`（普通练习/操作/自评带 Idempotency-Key 生成回执）、`GET /api/learning/mastery/evidence`、`GET /api/learning/catalogs/{course_id}/readiness`、`GET /api/learning/sources/operation-records/{record_id}`、`GET /api/review/{id}/study`；中序/栈 rules 模式、中序次日复测复用 `/review/{id}/recall/*`；迁移 044。练习/操作/复习已接回执恢复，学情页已接掌握度依据，操作练习结算面板已接发起学习任务，见 [A 线接口](docs/interfaces/A线任务与学习结果回执-2026-11-16.md) |
| 持续学习任务 | `GET /api/learning/catalogs`、`POST /api/learning/goals/resolve`、`POST /api/learning/goals/understand`（自由目标理解，越权守卫/清单摘要/约束审计；前端已接入理解入口，未接入专题只展示理解结果并允许手动选可用专题）、`POST/GET /api/learning/goals/sessions`（目标澄清会话：持久化追问/回答/剩余轮次与每日剩余次数，同一会话最多 6 轮、每学生 24h 12 轮，迁移 040；intent 后仍走现有目标解析）、`POST /api/learning/targets/resolve`（通用目标只读解析：稳定 UID、小节、审核能力、可见资源就绪与目标卡本人证据 `learner`；近邻动作/方法拒绝；前端已接目标选择/就绪/证据展示，不建任务/不调用模型）、`POST /api/learning/chapters/summary`（章节只读汇总与单节任务序列：小节就绪、本人证据、已完成/进行中/未开始与推荐顺序；每次只建一个 `node:<小节UID>` 任务，进度由本人任务聚合，2 道未受助变式后才 `verified`；新增 `route` 阶段/时间估算/里程碑，每步仍是单节任务）、`POST /api/learning/courses/route`（课程只读路线：批量聚合全章或 `chapter_uids` 所选章、个人证据摘要、总分钟/预计次数与全局下一步；接口保留，当前工作台确认目标后使用已确认路线，每步仍是单节任务）、`POST /api/learning/sections/diagnose`（小节证据诊断：只读本人错题、卡点、错题共性、图“依赖”前置与可见教材/规则/本人资料来源，返回确定性受控讲解；零模型、不写账本）、`POST /api/learning/sections/ask`（小节自由问答：硬过滤当前小节可见教材/规则/本人资料与本人最近错题，独立预算 24h 12/6、失败也计入；请求幂等，不写学习账本）、`POST/GET /api/learning/sections/tutor`（小节完整辅导：多轮前文最多 3 轮/12000 字符，只带本节可见教材/规则/本人资料来源、本人错题与前置；错题分析仅作待核对假设，与单轮问答共用 24h 12/6 预算与幂等，不改变任务/掌握度/独立验证）、`GET/POST /api/learning/runs`（`GET` 支持 `summary=true&limit&offset` 轻量分页，`resumable=true` 仅列可继续任务及下一活动类型，详情返回绑定的确认目标与 `section_uid`；`POST` 支持 `scope=node:<uid>` 通用任务：47/47 小节规则覆盖，20 分钟默认 2 段阅读+2 道练习+2 道规则验证，30/40 分钟按容量扩展练习，2 道未受助变式后 `completed/verified`，前端已接目标卡/进度/刷新，不调用模型）、`GET /api/learning/runs/{id}`、`POST /api/learning/runs/{id}/commands`、`POST /api/learning/activities/{id}/enter`、`POST /api/learning/activities/{id}/acknowledge`、`POST /api/learning/attempts/{id}/help`、`POST /api/learning/attempts/{id}/submit`、`GET /api/learning/attempts/{id}/result`、`POST /api/learning/attempts/{id}/retry-practice`（错练习可补练一次，不计独立通过）、`POST /api/learning/activities/{id}/warmup-check`（练习前热身答错时最多追加一次同目标练习，幂等且不计分）、`POST /api/learning/attempts/{id}/recover`（JWT 本人、资源/任务版本与请求幂等；需迁移036、双专题审核池和受保护 Agent 8081；任务读口含本人诊断/自动决策/累计预算，未提交答案不返回） |
| 历史删除 | `DELETE /api/learning/runs/{id}`（JWT；仅 `completed`/`ended`/`blocked`；彻底删除任务、活动、作答、辅导、诊断与模型调用审计，进行中返回 409；掌握度与复习排期是独立学习数据，不回滚；无迁移） |
| 错因对话与变式自测 | `POST /api/learning/attempts/{attempt_id}/workspace-coaching` 按本人 BFS、递归中序、循环队列、KMP、哈希或快排分步题的错题回执复算；`GET /api/learning/runs/{run_id}/workspace-coaching` 恢复对话。检查点重算和变式不计分，确认后按原任务补练。[接口](docs/interfaces/学习工作台MCP工具-2026-11-13.md#错因对话与变式自测) |
| 快排正式练习试点 | `POST /api/learning/activities/{id}/enter` 在新建的快排第一次划分练习返回 `quick_partition_practice`，含初始数组及说明，作答沿用原提交接口。错答结果显示首处检查值的偏差与提示，两道独立新题仍核对完整划分。[试点接口](docs/interfaces/学习工作台MCP工具-2026-11-13.md#快排第一次划分试点) |
| 定向补练与学习结果 | `POST /api/learning/attempts/{attempt_id}/retry-practice` 可在符合条件的任务中安排定向验证；`GET /api/learning/runs/{run_id}` 返回检查点支持与学习结论，`POST /api/learning/courses/status` 读取本人近期检查值偏差。[验收](docs/verification/工作台定向纠错与学习结果验收-2026-11-17.md) |
| 对话教学视图 | 回合快照可选 `result.render_hints.lesson`（v1 单段/v2 多段）。`POST .../runtime/turns` 可选 `visual_focus` 引用本人上回合产物、帧、实体或课程节点。`GET /api/kg/graph/neighbors` 可带 `course_id` 校验课程绑定，返回关系分层/先修标记并附本人当前掌握度与作答证据。[接口](docs/interfaces/对话工作台动态教学视图-接口-2026-12-14.md) |
| 教学运行时 P3 | `POST/GET /api/learning/workspace/runtime/turns`、`GET .../turns/{turn_id}`、`GET .../turns/{turn_id}/events`（SSE）、`POST .../waits/{wait_id}/resume`、`POST .../executions/{execution_id}/cancel`、`DELETE .../turns/{turn_id}`。持久回合、事件游标、等待恢复、租约、取消和删除。新回合可附本人校对后的材料摘录，主入口为 `/student/plan`。[接口](docs/interfaces/教学运行时P3-持久回合与事件流-2026-11-20.md) |
| 全课程可验证带练 | 普通对话可按小节号或方法名开始带练和隔日复验。复用教学运行时回合与等待续答，默认固定题，成绩沿用正式入口。[接口](docs/interfaces/工作台全课程可验证带练-接口-2026-11-27.md) |
| 正式任务暂停与补题 | 使用 `POST /api/learning/runs/{id}/commands` 的 `suspend_for_chat` 并暂停当前任务。任务详情的 `can_resume_verification` 表示可尝试用 `resume` 补足受阻任务的独立题。[接口](docs/interfaces/教学运行时任务上下文与显式工具收尾-2026-11-23.md#切普通对话和恢复独立验证) |
| 独立教学对话 | `POST/GET /api/learning/workspace/runtime/conversations`、`GET/PATCH .../conversations/{conversation_id}`：创建、搜索、读取当前版本、重命名、归档。回合和教学状态可按本人对话读取，主聊天支持历史及等待恢复。[接口](docs/interfaces/教学运行时P3-持久回合与事件流-2026-11-20.md#独立对话2026-11-24) |
| 教学运行时 P4 | 沿用 turns/events/resume/cancel；新增 `GET /api/learning/workspace/runtime/teaching-state`，快照增加教学状态/策略/假设/预算/专家摘要；`auto` 进入协调者，按需委托规划/诊断/辅导。默认入口为学习工作台，正式写动作仍受开关约束。[接口](docs/interfaces/教学AgentP4教学状态与协调者接口-2026-11-20.md) |
| 教学运行时 P5 | `POST /api/learning/workspace/runtime/turns` 增加显式 `command.kind="formal"`：resume/confirm/pause/end/submit/help/replace/retry_practice/confirm_goal/start 转原有任务/作答/目标服务；`learning_turn_effects`（迁移 050）以 `effect_id` 幂等；`learning_preview_exposures`（迁移 051）只记录预览结构签名，树/BFS 讨论预览也已纳入；新增 `GET .../effects/{effect_id}`、`GET .../exposures`、`GET .../activity-constraints`（含 `policy_source`、`expected_modes`、真实 `started_prefix`）。默认开关关闭、业务库未迁移；A505 接口端到端已通过，页面/部署待续。[接口](docs/interfaces/教学AgentP5正式命令适配-2026-11-20.md) |
| P6 方法演示与评价 | `GET /api/learning/methods`、`GET /api/learning/methods/{method}` 返回 26 个新增方法的确定性步骤、树/表/时间线图示和限制说明；`GET /api/learning/evaluation-methods`、`POST /api/learning/evaluation-methods/{mode}/check` 登记概念/证明/编程静态检查与人工审阅边界。页面 `/student/methods`；只读、不写学习账本；证明/编程预检不自动通过。[验收](docs/verification/P6收口验收-2026-11-22.md) |
| 教学运行时 P8 灰度与排空 | `GET /api/learning/workspace/runtime/rollout?course_id=...` 返回当前学生会话的稳定分桶、目标/对照版本、灰度比例与排空状态；`TEACHING_RUNTIME_DRAIN_ENABLED=true` 时新回合和等待恢复返回 503 `RUNTIME_DRAINING`，已受理执行与后台恢复继续。回合受理时记录实际运行版本，后台恢复按回合版本路由；运维工具 `tools/teaching_runtime_rollout.py` 提供 status/drain/verify/assign。本机业务已完成 10%→100% 灰度，旧工作台已删除；目标主机/LB/TLS 未验。[接口](docs/interfaces/P8灰度排空与回退接口-2026-11-22.md) |
| 教学运行时权威版本 | `GET /api/learning/workspace/runtime/authority` 返回默认权威 P3、当前目标版本、正式命令唯一写入口和 P4/P5 负责人/复核日期/退场条件；`/rollout` 附带 `authority`。P4/P5 仍默认关闭，历史回合按 `_runtime_version` 读取、缺失回退 P3。[接口](docs/interfaces/教学运行时权威版本与退场-接口-2026-12-05.md) |
| 教学运行时 Capability | `GET /api/learning/workspace/runtime/capabilities` 返回 tutor/practice/demo/diagnose/plan/review/task 七个能力与答案/写边界；`POST .../turns` 支持 `capability`、`visual_spec`、`example_id`，自动路由走 Agent `/route-capability`；等待恢复支持 `selected_option`；回合结果统一 `capability/status/response/usage/trace/render_hints` envelope。默认正式命令仍关闭。[接口](docs/interfaces/教学Agent-Capability层与意图路由-2026-11-23.md) |
| 学习工作台 | `/student/plan` 固定渲染学习工作台：单列对话优先，学习目标/任务上下文/正式操作折叠，活动卡内联，任务路线按需切换，诊断/历史保留。旧欢迎语、旧对话记录、旧输入框和旧聊天组件已删除；`?entry` 与 `VITE_LEARNING_ENTRY` 不再生效，回退需部署上一版前端。[验收](docs/verification/旧工作台删除与新工作台UI验收-2026-11-22.md) |
| Phase 3 目标环境预检 | `GET /ready` 只读检查数据库、`alembic_version` 与运行时表，并带服务令牌探测 AI `/ready`；AI 不可达、令牌被拒绝或 `AI_SERVICE_TOKEN`/`SERVICE_TOKEN` 不一致时返回 503 `not_ready`，供负载均衡摘流；`backend/tools/check_phase3_target.py` 支持多实例 `/health`/`/ready`/`/rollout`、迁移 head、在途/`unknown`、重复事件 seq 与分桶一致性预检，`--exercise` 才发只读 `note` 回合。真实目标主机和多主机滚动未开始。[验收](docs/verification/Phase3目标环境预检与多实例演练验收-2026-11-22.md) |
| P7 学情证据与路线修订 | `GET /api/learning/evidence/diagnostic-topics` 返回共享检查点目录。`GET /api/learning/evidence/snapshot?course_id=...` 返回本人 facts/hypotheses/unknowns 和 diagnostics，事实只来自原账本，假设带 basis/confidence/refs；`GET /api/learning/study-plans/revision-proposal?course_id=...` 返回只读路线修订建议（已验证移除、薄弱保留/新增、失效标记），需学生确认后才走草案/确认。`/student/study` 已接证据分区面板，`/student/route` 已接修订建议面板；均不建任务、不改计划/掌握度。[接口](docs/interfaces/P7学情证据与路线修订-2026-11-22.md) |
| 教学 Agent 目标合同、学习记忆与弱点画像 | `GET /api/learning/weakness-profile?course_id=...` 返回 active/pending/resolved 弱点、strengths、unknowns、首次/最近时间和 teaching_notes；`GET /api/learning/learning-memory?course_id=...` 返回 L1 会话摘要、L2 计划节点和 L3 执行节点；`GET /api/learning/micro-topics` 返回 4 个微知识点试点及只读 `drills`（现有审核题、选项误区和验证规则）；`GET /api/learning/goals/contracts/current?course_id=...` 读取最近合同，`GET /api/learning/goals/contracts/{goal_id}?version=n` 读取指定版本；`POST /api/learning/goals/contracts/{goal_id}/route-proposal?version=n` 按弱点、先修和锚点生成只读路线草案。首次创建已确认任务时合同路线自动写成学习路线 draft，已有 active/draft 不覆盖；新目标版本会使旧合同和旧合同路线失效，旧任务仍可只读恢复；无显式安排的步骤优先引用微知识点锚点。迁移 053 新增 `learning_goal_contracts` 与任务合同/锚点引用；接口不写掌握度，任务绑定仍走原正式命令。学情页已接弱点、合同/草案和学习记忆卡；两项证据 92/92 双形状，实时路由连续三次 60/60，见[审计](docs/audits/路由评测实时基线-2026-11-26.md)与[P1/P2 收口验收](docs/verification/目标合同与学习记忆P1P2收口验收-2026-12-01.md)。[接口](docs/interfaces/教学Agent目标合同与弱点画像-2026-11-26.md) |
| 学习记忆节点（检查点粒度） | `GET /api/learning/memory-anchors` 返回 **58 个检查点 / 48 个方法**的 `detail_key` 注册表（BFS/最短路、快排、循环队列、KMP、线性探测、Prim/Floyd、树遍历、8.2～8.6 排序及其余验证方法）；`GET /api/learning/memory-coverage?course_id=...` 返回已覆盖/注册检查点、按方法统计和逐项覆盖；`GET /api/learning/memory-nodes?course_id=...` 支持 `section_uid`/`method`/`detail_key`/`node_uid`/`anchor_level`/`node_type` 过滤；`POST /api/learning/memory-nodes` 与 `POST .../{id}/supersede` 记录可纠正的 evidence/fact/abstract，`DELETE` 软删除。迁移 057 增加检查点坐标和 active 结论唯一约束；确定性作答同步后懒创建，错答写 evidence、独立通过写 fact、受助通过不写 fact。Agent 只读工具 `read_learning_memory` 按精确坐标→方法→小节→节点逐级回退，无记录返回 `no_record=true`，并把 `items[].claim` 交给协调者。学习档案“细节记忆”已接覆盖率、筛选、查看证据、纠正/替代和软删除；内部维护口支持计划→审批→执行和状态监控。记忆节点不写掌握度、不改判分、不替代教材证据。[接口](docs/interfaces/学习记忆节点粒度与接入-2026-11-30.md) · [P3 收口](docs/verification/学习记忆质量治理P3收口验收-2026-12-01.md) |
| 学生卡与学习主线 | `GET /api/learning/learner-state?course_id=...` 返回只读学生卡：薄弱知识点、弱点、误区、卡点、到期复习、提示依赖与偏好；`GET /api/learning/learning-spine?course_id=...` 返回唯一学习主线：目标、路线步骤、当前任务、到期复习和下一步。P4 协调者默认注入压缩学生卡与支架建议（独立验证 `max_hint_rung=2`）；不写掌握度、不创建任务、无迁移。[接口](docs/interfaces/学生卡与学习主线-2026-11-26.md) |
| 个性化教学补全 P2/P4～P8 | 提示阶梯自动升降/淡出并写策略尝试；路线草案增加先修阻断、时间预算、成功率和 `why`；题目支持选项级误区、CTT 难度校准和生成题独立校验；弱点可提异议，偏好新增答案策略/例子优先/节奏，学习主线带元认知提示；Trace Memory 支持生命周期节点和策略归因；P5 正式命令统一策略校验、协调者上下文预算、Agent Schema/路由注册表。迁移 054 已在本机业务库执行并重启三服务。[接口](docs/interfaces/个性化教学补全-2026-11-26.md) |
| 个性化教学补全迭代二 | `POST/GET /api/learning/reflections` 记录任务前/中/后反思并返回 0～3 分确定性反馈；`GET /api/learning/strategy-attribution/long-term` 关联策略尝试后的同课程作答与复习流水；`LearningWriteEntry` 让 REST 与 P5 正式命令共用任务/练习/目标确认写入口；新增 14 天模拟轨迹和答案泄漏压力工具。迁移 055 已在本机业务库执行。[接口](docs/interfaces/个性化教学补全迭代二-2026-11-26.md) |
| 课程学情与学习路线 | `POST /api/learning/courses/status`（整课证据分类、掌握度分档、近期/前一时段正确率与趋势、证据强度、知识点级掌握、错题/卡点摘要和整课/章节/小节结论；首屏另返回只读 `headline`/`attention`，排序去重、最多 5 条，旧字段保留）、`POST /api/learning/courses/status/explain`（只读 AI 解释，失败 503 保留规则结论）、`POST /api/learning/navigation/resolve`（章级展示可选小节、节级定位稳定 UID，有匹配任务返回 `run_id`，未匹配不建任务）、`POST /api/learning/study-plans/draft`（`request_id` 幂等）、`POST /api/learning/study-plans/{id}/confirm`、`GET /api/learning/study-plans/current?course_id=...`、`GET /api/learning/study-plans/history?course_id=...`、`GET /api/learning/study-plans/{id}`、`POST /api/learning/study-plans/{id}/archive`、`POST /api/learning/study-plans/{id}/end`（路线只导航，不绑定任务；期限推算、版本历史与相邻差异；本周建议最多 5 步；迁移 041+042）、`POST /api/learning/study-plans/{id}/verification` 与 `.../verification/{verification_id}/hint|submit`（全课程已登记路线步骤的“我会了，先考我”，迁移 059；短题不计分，达到两种题形独立证据后才生成待确认调整草案）；前端 `/student/study` 只读学情、`/student/route` 独立路线、`/student/evidence` 学习档案和首页“课程学情/学习路线/学习档案”三个一跳入口，详见[接口](docs/interfaces/课程学情与学习路线-2026-11-16.md)与[主动核验接口](docs/interfaces/Agent回合接管路由与主动核验-接口-2026-12-03.md) |
| 确认目标与路线 | `POST /api/learning/goals/sessions/{id}/confirmation`、`GET /api/learning/goals/sessions/{id}/route?version=n`（本人目标版本、排除、顺序和方法；多方法时返回 `method_options`，确认必须带 `method`，跨节方法选定后落到对应小节；明确顺序的多步目标按各步方法执行；全课 47 节的确认保存能力版本、教材锚点及规则，阅读与独立通过分别记录；宽泛目标返回 `action_options`/`action_question`，确认可带 `action_option_id`（单选，缺省用 `recommended`）或 `action_option_ids`（多选 1～3 项），结果用 `selections` 保存逐项安排；路线按“选中安排 × 小节”生成独立步骤，同节 WPL 与哈夫曼编码分开完成、分别验证；模糊/口语目标摘要可带 `search_terms`（仅召回，不写条件），`plan.recall`/`audit.recall` 记录扩写前后候选，`plan.clauses` 保留顺序目标的每步及待澄清项；`POST /runs` 绑定 `confirmed_goal`，多选同节需带当前步骤的 `action_option_id`/`method`，与路线共用小节和审核规则预检，无时长约束；双链表指针及 Floyd 矩阵按具体方法验证，见[接口](docs/interfaces/目标确认贯穿执行-2026-11-10.md)） |
| 局部补习 | `POST /api/learning/runs/{id}/adjustments/{decision_id}/confirm`、`POST /api/learning/runs/{id}/adjustments/{decision_id}/dismiss`（request_id/expected_version/proposal_id；重新核验依据，确认只插未开始后缀，拒绝保留原安排） |
| 卡点任务来源 | `GET /api/learning/sources/stuck-points/{source_id}`（本人open、当前课程图/专题及摘要；只读）；创建任务可带source，任务GET含持久来源/状态；`POST /api/learning/runs/{run_id}/source/resolve`（request_id/expected_version/confirmed=true，独立验证完成后学生确认解决；不额外记分）；卡点列表支持item_id精确过滤补读原卡，见[接口](docs/interfaces/卡点任务来源与返回-2026-11-06.md) |
| 技能树任务来源 | `GET /api/learning/sources/skill-tree`（JWT本人，course_id/graph_id/target_uid/node_uid，只读零模型）；创建source支持skill_tree或原stuck_point，采纳/重规划复核版本，任务读口保留原目标/当前站；AI受保护`GET /kg/graph/skill-context`提供原始结构事实，见[接口](docs/interfaces/技能树任务来源与返回-2026-11-06.md) |
| 活动辅导 | `POST /api/learning/activities/{id}/tutor`、`POST /api/learning/attempts/{id}/tutor`（JWT/request_id/expected_version/request_kind/student_question，可选knowledge_scope及reply_to_id；同目标/权限连续追问、提示零补充检索、分开展示来源；通用 `node:<小节UID>` 任务已接通受控提示/讲解与按需诊断，相关来源取当前小节本人可见教材，6.3 BFS 另可引用公开导读并返回演算入口；先记帮助及持久复核，GET含前文父节点和任务冻结额度/成功回答/未知成本，见[追问接口](docs/interfaces/Agent连续追问与可配置额度-2026-11-05.md)、[通用辅导验收](docs/verification/通用任务Agent辅导验收-2026-11-09.md)与[通用诊断验收](docs/verification/通用诊断模型与自由问答入口验收-2026-11-09.md)） |
| 工作台 MCP | `POST /api/learning/mcp`（JWT；8 个只读工具：`find_reference` 查教材，`find_exercise` 查外部题型，`simulate_example` 分步演算，`read_learning_evidence` / `read_learning_memory` / `list_resumable_runs` / `resolve_learning_target` / `trace_prerequisite_gap` 先修闭包） |
| AgentArts 竞赛学生网页 | 页面 `/student/chat/agentarts`。代理 `/api/agentarts/workspace/runtime/*` 复用工作台请求、快照与 SSE。新增 `POST .../actions/{path}`（任务白名单）和两入口的 `GET .../turns/{turn_id}/trace`（本人回合执行链路），学生 JWT 由常驻后端验证。旧聊天、会话和演示任务桥接口已移除。见[接口](docs/interfaces/AgentArts竞赛学生网页-接口-2026-12-11.md#工作台直迁接口2026-12-12)与[验收](docs/verification/AgentArts竞赛学生网页验收-2026-12-11.md#工作台直迁验收2026-12-12) |
| 对话绘图 | `POST /api/learning/examples/resolve`（JWT；Agent 只提取 BFS 边、起点和目标步骤，后端校验后调用 `simulate_example`；独立验证须先记受助；不写学习账本、无迁移） |
| 随机示例与可视化输入 | `GET /api/learning/examples/random`、`GET /api/learning/examples`、`POST /api/learning/examples/validate`：按小节、方法或算法选取示例，统一校验图、树、线性结构、数组、哈夫曼和 KMP 画布输入。练习先返回题面。 |
| 到期独立复习 | `GET /api/review/due` 返回到期卡片，`POST /api/review/{item_id}/recall/enter` 打开未见题，`POST /api/review/{item_id}/recall/submit` 核对结果并更新原 SM-2 排期。支持循环队列和方法复验，打开题目和作答回执可包含实际复查项。方法复验支持单选和填空。 |
| 快排独立验证试点 | 活动 `enter` 返回完整划分或等值停位的输入项，答后回执提供补练，`GET /api/learning/runs/{run_id}` 投影两项通过及隔日复验。见[试点验收](docs/verification/工作台定向纠错与学习结果验收-2026-11-17.md#快排独立验证试点2026-11-25)。 |
| 学习步骤回看 | `GET /api/learning/activities/{activity_id}/review` 回看本人已读资料与已交作答，保持当前步骤及独立验证保护。见[回看接口](docs/interfaces/学习工作台MCP工具-2026-11-13.md#学习步骤回看)。 |
| 工作台公开资料与算法演示 | `POST /api/learning/workspace/runtime/turns` 支持在线查公开专题、用文字图边和数组演算、缺参数时续答，以及通用步骤卡。`POST /api/learning/activities/{id}/enter` 的阅读卡可展示公开专题入口。见[接口](docs/interfaces/教学Agent-Capability层与意图路由-2026-11-23.md#2026-11-28-主动外部检索和通用算法过程)。 |
| 正式阅读与首练 | `POST /api/learning/activities/{activity_id}/enter` 提供按小节和方法的推导、可引用的教材段落或演示帧，以及首练不计分热身。向 `POST /api/learning/workspace/runtime/turns` 提交 `reading_focus` 可在同一对话解释引用位置。见[接口](docs/interfaces/教学运行时任务上下文与显式工具收尾-2026-11-23.md#阅读位置追问2026-11-25)。 |
| 受助验证题换题 | `POST /api/learning/attempts/{id}/replace`（JWT、request_id、expected_version；仅本人当前已受助未提交的独立验证题；保留曝光，沿用新变式规则，不产生作答成绩） |
| 作答诊断 | `POST /api/learning/attempts/{id}/diagnose`（request_id/expected_version；已提交本人证据→真实模型→暂定解释/核验与建议，持久幂等、每尝试2次/每任务4次诊断预算）；`GET /api/learning/attempts/{id}/diagnosis`（只读）；前端 `/student/plan` 任务进度可主动分析，刷新从任务读口恢复；见[接口](docs/interfaces/诊断Agent真实闭环-2026-11-03.md)与[开发交接](docs/engineering/Agent开发交接-2026-11-03.md) |
| 能力小测 | `POST /api/learning/diagnoses/{id}/checks`（request_id/expected_version/answers，本人锁、幂等及资源复核）。二叉树遍历与 BFS 小测提交后自动发起诊断，栈核验仍可主动更新诊断。沿用诊断预算，小测不计成绩或独立通过。见[教学核验接口](docs/interfaces/Agent教学诊断与核验闭环-2026-11-05.md) |
| 每日触达 | `GET /api/daily/today`（当日画像快照+每日一题，需登录；当日行缺失惰性生成）、`POST /api/internal/daily/refresh`（ai 定时任务预热回调，X-Service-Token 认证，幂等；2026-10-10 落地） |
| 图谱 | `GET /api/knowledge/graphs`（可 `?scope=base|material` 分级过滤）、`PUT /api/knowledge/graphs/{id}/scope`（改分级；base 图删除受保护）、`POST /api/kg/build`（可传 scope）、`GET /api/kg/build/status/{task_id}`（processing 附 chunk 级进度）、`GET /api/kg/build/quality/{kg_graph_id}`（构建质量报告）、`GET /api/kg/graph/data`（`with_mastery=true` 合入本人掌握度、`with_states=true` 合入学习状态角标、`with_personal=true` 合入本人已确认挂接数与 UID 优先错题统计，失败降级 `personal_status=unavailable`）、`GET /api/kg/graph/node-states`（支持 `node_uid`；单知识点状态明细）、`GET /api/kg/graph/personal-states`（节点本人资料片段与错题统计）、`GET /api/kg/graph/neighbors`（节点 1-hop 关联子图） |
| 图谱追加合并 | `POST /api/kg/merge/upload`、`POST /api/kg/merge/upload-text`（粘贴文字/Markdown，≤20000 字）、`GET /api/kg/merge/preview/{task_id}`、`POST /api/kg/merge/confirm/{task_id}`、`POST /api/kg/merge/discard/{task_id}`；目标只允许本人私有图（material 优先） |
| 图谱版本迁移 | `POST /api/kg/migration/plan`（三级配对预览：同名/别名/向量）、`POST /api/kg/migration/confirm/{task_id}`（确认映射名字/UID双写；账本主键或课程冲突409，预览不一致400；均需登录） |
| 我的资料 | `GET /api/materials`（含 attached_count/pending_attachment_count）、`GET /api/materials/{id}`（原版全文）、`DELETE /api/materials/{id}`（删存档+检索切片，个人挂接标 stale，图谱知识保留）、`POST /api/materials/{material_id}/attach/suggest?course_id=`、`GET /api/materials/attachments?course_id=&material_id=`、`POST /api/materials/attachments/{id}/confirm`（可选改挂标准节点）、`POST /api/materials/attachments/{id}/reject` |
| 期末急救 | `POST /api/exam/papers`（上传试卷解析）、`GET /api/exam/papers/status/{task_id}`、`GET /api/exam/papers`、`GET /api/exam/papers/{id}`、`GET /api/exam/papers/{paper_id}/source`（鉴权原卷对照，文件缺失 404）、`PUT /api/exam/questions/{id}`（人工改挂）、`PUT /api/exam/questions/{id}/answer`（人工改参考答案）、`POST /api/exam/papers/{id}/confirm`、`POST /api/exam/papers/{id}/answer-preview`（入库前生成参考答案 + 答案校验闸 L0/L1/L2，只报告不拦截）、`POST /api/exam/papers/{id}/ingest`（卷题入库可练 M3，待来源核验题跳过；响应含 verify_flagged 答案自检计数）、`DELETE /api/exam/papers/{id}`、`GET /api/exam/overview`（聚合+ROI 复习路径）、`POST /api/exam/advice`（LLM 建议文案）（均需登录；`POST /api/exam/answers` 为 ai 服务内部端点、backend 转发，非本服务路由） |
| 视频导入 | `POST /api/video/notes`（提交 B 站/YouTube 视频转笔记任务，参数 style 三档/screenshot/video_understanding）、`POST /api/video/notes/upload`（上传本地视频）、`GET /api/video/notes/status/{task_id}`（轮询，笔记含目录锚点/时间戳跳转/截图内嵌）、`GET /api/video/notes`（清单）、`DELETE /api/video/notes/{id}`、`POST /api/video/notes/{id}/merge`（一键合并进图谱：转交既有 merge 管线，确认制在合并预览承载）、`POST /api/video/notes/{id}/archive`（原文存入「我的资料」，不并图；切片进默认检索域，deep 指定可问答）、`POST /api/video/notes/{id}/questions/generate`（AI 从笔记出题草稿，不入库）、`GET /api/video/capabilities`（能力探测）、`GET /api/video/notes/shot/{task_id}/{file}`（截图转发；均需登录。转写兜底需 faster-whisper，首跑自动下载模型） |
| AI 对话 | `POST /api/ai/chat/quick`（做题页自由提问可带 `question_id`：服务端判定本题未提交时约束不直接剧透答案，2026-10-13）、`POST /api/ai/chat/deep`（可选 `source_document_ids` 指定资料问答）、`POST /api/ai/chat/guided`（引导式问答：题目上下文与判分状态服务端判定，参考答案仅讲解态注入，level 1~3/unveil/repeat）、`POST /api/ai/agent/chat`（SSE） |
| AI 分析 | `POST /api/ai/analysis/question`、`POST /api/ai/analysis/stuck_extract`（卡点提炼）；卡点归并＝`POST /api/stuck-points/distill/preview|confirm`、错题误区归纳＝`POST /api/mistakes/insight`（后两者客户端直连 backend；`/ai/analysis/stuck_distill`、`/ai/analysis/mistake_insight` 为 ai 服务内部端点、backend 转发，非本服务路由）。旧版 `POST /api/ai/analysis/stu_analysis` 与 `POST /api/ai/analysis/learning_plan` 均已删除 |
| OCR | `GET /api/ocr/limits`、`POST /api/ocr/tasks`、`GET /api/ocr/tasks/{task_id}`、`GET /api/ocr/tasks/{task_id}/result` |

## 当前限制与未完成项

持续任务页现可从“任务进度”查看本人已提交作答的回执与解析，刷新后按需调用结果只读接口，不重放判分或任务推进。切页、切账号及异步回执处理的本批范围见[C线验收](docs/verification/C线任务恢复与回执验收-2026-11-03.md)。

`GET /api/kg/graph/data?with_mastery=true` 必须学生登录；个人染色核对当前课程图、兼容UID与有效作答。`with_states=true`（同样严格登录）另按节点名合入本人学习状态角标计数（未解决卡点/活跃错题共性/到期复习，仅 >0 挂字段；卡点·共性按本图或未标图过滤，复习项表无图列故按名统计）；`with_personal=true` 合入已确认个人资料挂接数 `personal_attachment_count` 与 UID 优先错题统计 `wrong_count/mistake_active/stuck_open`，失败置 `personal_status=unavailable` 不伪装 0；全部只读不进掌握度账本、不影响判分与排序。个人资料挂接为建议→学生确认/拒绝状态机，跨账号 404，删除资料后 stale 不再引用；详见[个人资料与错题挂图接口](docs/interfaces/个人资料与错题挂图-接口-2026-12-18.md)。独立真实AGE验收范围见 [B真实AGE联调验收](docs/verification/B真实AGE联调验收.md)。

1. `frontend/Dockerfile` 不存在；中间件请用 `local-run/` 编排。
2. 历史遗留的 teachers/classes/interaction 等教师端表与 `students.class_id` 死列已在 alembic 012 drop——`alembic upgrade head` 后的库不再包含；中间历史迁移文件不追溯修改。
3. 部分学生接口使用可选认证并在无凭据时回退到用户 ID 1；正式部署前应补齐服务端鉴权。
4. `/rag/query/stream` 当前使用 `deepseek_profile()`；quick以直答提示词与512 token上限区分，`quick_profile()`仍供Agent使用。
4. quick 对话的 profile 定义与实际路由实现不一致：定义了 `quick_profile()`，但 `/rag/query/stream` 使用 `deepseek_profile()`。
5. ai 服务存量 6 个单元测试失败待排查（test_pruning / test_kg_hierarchical 等，与近期改动无关，见 docs/STATUS.md 已知问题 9）。
3. 全部学生接口已收敛为严格认证（2026-10-10 移除可选认证的 uid=1 匿名回退）；AGE 层查询已全面参数化（psycopg3 扩展协议）；历史技术债余项见 docs/STATUS.md 已知问题。

## 路线图（docs/plans/）

0. **代码治理与遗留清理（2026-12-03 起）**：按[代码管理与遗留清理计划](docs/plans/一人一课-代码管理与遗留清理-计划-2026-12-03.md)推进启动依赖、安全默认值、死代码、分层拆分、Playwright E2E、Dockerfile/依赖锁和 CI；当前进度以 [STATUS](docs/STATUS.md) 为准。
1. **改善项 1/2/3/5/6/7（知识导入治理）已全部落地**：追加合并（差集预览确认制 + BGE 章节挂载 + 描述融合摘要 + 切片进检索域 + 别名归并）、图谱分级与基准库管理、构建进度/质量报告/内容门禁、跨章收编拦截（2026-10-09）、图谱版本迁移（2026-10-09，学习记录不清零）、同名异义拆分（2026-10-10，按章语境聚类 + 确认制，首例"头结点"已在基准图落地）；剩余延伸：构建期自动实体对齐；
2. **个性化落地（P0/P1 + P2 方向五）已全部落地**（见《个性化落地方案》）：P0（图谱掌握度染色、回答深度自适应、掌握度批量接口）2026-10-07 真实模型双账号验收通过；P1（卡点本 + 题目问答提炼 + 归并 + 对话注入、SM-2 复习队列、偏好设置、错题共性 + AI 误区归纳、加权抽题"为你推荐"、薄弱加权检索）2026-10-08~09 落地；P2 旧版 AI 规划已于 2026-11-16 删除，由新学习路线 `learning_study_plans` 取代；P2 剩余：前置补漏未排期；
3. **期末急救 M1+M2+M3 已全部落地**（2026-10-07~08）：拆题/挂接/ROI 路径/卷题入库可练全通，待真实试卷 PDF 验证 OCR 拆题链路；
4. **后续候选**（设计/决策记录已就绪，未排期）：Judge 复核层（LLM 可信度，优先级最低，见 docs/plans/）、卡点 Chat 页来源接入。

## 相关文档

- [文档分类导航](docs/README.md)、[计划与决策主题索引](docs/plans/README.md)
- [需求文档](docs/需求文档.md)（当前定位的唯一事实来源）
- [技术文档](docs/技术文档.md)、[测试文档](docs/测试文档.md)、[项目状态](docs/STATUS.md)、[更新日志](CHANGELOG.md)
- [个性化落地方案](docs/plans/一人一课-个性化落地方案.md)
- [个性化输入与消费思路](docs/plans/一人一课-个性化输入与消费思路.md)
- [改善项清单（知识导入方向）](docs/plans/一人一课-改善项-知识导入.md)
- [知识导入缺陷分析](docs/plans/一人一课-知识导入-缺陷分析.md)

简答提交契约（2026-10-09）：POST /api/practice/submit必须学生JWT；评分不可用/非法结果/AI既有失败标记返回503且本次不保存，客户端应保留输入供重试。有效0分正常记账。原图阅卷及真实模型评分质量待联调。

2026-11-18 合并候选：学习助手与对话工作台共用 `/student/plan`；普通讲解补解题算例，统一会话支持最短路径带权图、逐轮距离与核对。学习累计次数限制已取消，接口的无上限字段采用 `null`，单次请求仍限时且幂等。该候选已接入 `feature/workspace-assistant-merge-20261118` 评审分支，未切换日常服务；详见[验收与原因分析](docs/verification/学习助手与对话工作台合并验收-2026-11-18.md)。


## 生成式教学应用
| 接口 | 作用 |
|---|---|
| POST /api/visual-apps/jobs，GET /api/visual-apps/jobs/{jid}、/events，POST 同任务 /cancel | 新建、查询、续传与取消 |
| GET /api/visual-apps，GET /api/visual-apps/{aid}/versions、/versions/{n} | 本人列表和版本 |
| PUT /api/visual-apps/{aid}/versions/{n}/state、/{aid}/favorite，POST /api/visual-apps/{aid}/restore、/{aid}/actions | 保存、收藏、恢复、确认复习 |
| POST /api/visual-apps/{aid}/versions/{n}/explain | 按当前状态修订提问，不改变版本 |
| GET、PUT /api/visual-apps/preferences | 本人偏好 |

生成式 UI 合并后迁移头为 065，旧试验库请先读[部署指南](部署指南.md)。当前[独立验收报告](docs/verification/生成式UI全链路验收报告-2026-12-19.md)尚未通过发布。
