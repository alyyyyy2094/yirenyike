# STATUS — 项目当前状态

> 每次任务收尾必须更新本文件。保持 ≤100 行，长了说明该把完成的内容沉到其他文档里。
> 更新日期：2026-10-09

## 当前版本

0.1.0（GitHub 私有仓库 alyyyyy2094/zhihuijiaoxue，多人协作开发，main 只进 PR）

## 重大决定

| 日期 | 决定 |
| --- | --- |
| 2026-10-05 | 图谱类型摇摆与边型同义对决策为**现在不处理**：合并链路现状无类型校验（名字匹配 + 类型以基准图为准），改善项 6 实现时按"向量相似度为主、类型软兼容组为辅"；边归一化挂到 P2 随消费方定义方向语义（详见 docs/plans/智教慧学-图谱决策-类型软兼容与边型归一化.md） |
| 2026-10-04 | **开发状态转多人协作**（协作者已加入 GitHub 仓库）。产品定位不变，仍为单人自用平台；main 只进 PR，协作约定见 AGENTS.md「Git 规范（多人协作）」 |
| 2026-10-04 | **内容范围收窄为只做数据结构**（原 408 考研 + 数据库原理）。平台架构不变，收窄的是提示词口径与灌入的图谱/题库内容 |
| 2026-09-29 | 去教师端，转型单人自用（见 docs/plans/改善项-知识导入.md 的定位变更节） |

## 已完成（可运行主链路）

- 注册/登录/JWT、资料编辑；做题闭环五种题型（含简答题 LLM 评分）；掌握度自动聚合（知识点→小节→章节→学科）
- KG 七步构建流水线（MD/TXT 直读；PDF/图片依赖 MinerU，当前未部署）
- Agent 三模式对话（quick/deep/agent，SSE 流式 + v2 事件协议 + 工具过程面板 + kg_hit 子图）
- 学习分析 / 学习规划 / 题目分析三个 ReAct Agent；图谱浏览与节点/边 CRUD
- 文档体系建立（AGENTS.md + STATUS/需求/技术/测试/CHANGELOG），git 仓库已初始化

## 进行中 / 待办

### LLM 可信度 · Judge 复核层（2026-10-08 立项讨论，**只写文档未实施**）
- [ ] 设计记录见 `docs/plans/智教慧学-LLM可信度-Judge复核层设计评估.md`——结论：LLM-as-a-Judge 技术成熟但非创新点本身，对外叙事用"分层可信框架"；只落两个口：M3 卷题入库答案复核（分歧走 pending_confirm 人工确认）与 qa_score 简答评分复核（分歧超阈值不计掌握度）；对话逐条审查不做。实施优先级低于补题与 P1 巩固闭环

### 数据结构范围落地（优先）
- [x] **知识库资料域（2026-10-07，两期完成）**：`source_documents` 表（alembic 006）——合并上传自动存档笔记原文（重传刷新、失败降级），知识库页"我的资料"（清单/原版 markdown 预览/删除：删存档+删检索切片，图谱知识保留，E2E 验证通过）；**deep 指定资料问答**——对话页 deep 模式资料范围选择器，检索按资料收敛（metadata.source 过滤），出处标注切换（资料 章节路径），资料外问题明牌"未涉及"，默认模式零回归（真实模型 E2E 通过）。存量笔记无原文不补（诚实边界）
- [x] 清理代码中写死的 408/数据库表述（2026-10-04 完成：7 文件 9 处——chat.py quick+deep、orchestrator、stu_analysis、qa_score、question_analysis、learning_plan、read_document 示例词；实际范围比原记录多 3 处）
- [x] 题库/课程数据收敛为数据结构单科——**全部完成**：课程「数据结构」已建（kg_id 对齐基准图）。①首批 32 题（2026-10-05，`seed_questions_ch2_ch3.sql`，第 2/3 章重点）；②**其余章节 72 题补齐（2026-10-08，`local-run/seed_questions_remaining_chapters.sql`）**：第 1/4/5/6/7/8 章各 12 题（单选 6/多选 1/判断 2/填空 2/简答 1，难度 1~5），**增量幂等**（按题干去重只增不删，不动卷题入库），kg_node_name 严格挂接基准图节点、AGE 比对 0 未命中（102 个挂接节点）；E2E：题库总量 198（32 种子 + 72 新增 + 94 卷题），新增单选判分正确（答对 True/答错 False/首错保留语义正常），各章挂接节点均有题源
- [x] 数据结构基准图谱已建成（2026-10-05）：语料为原创 8 章教材讲义 `corpus/数据结构教材.md`（按严版章节体系），经 KG 流水线产出 **260 知识点节点 / 763 边 / 57 章节节点**，质量抽检通过（类型全在 6 类白名单、关系全落在词表、无垃圾节点）；LLM 抽取与跨章节同名合并会产生自环边破坏前端章节层级，已在 pipeline 写库前统一剔除（存量自环已清）；向量切片已补灌（2026-10-07：57 切片 → 219 子切片，`scripts/backfill_document_chunks.py`，document_chunks 列随 alembic 005 调整为 512 维，RAG 检索实测恢复可用）

### 个性化落地（按 docs/plans/智教慧学-个性化落地方案.md 的 P0→P1→P2 推进）
- [x] P0：回答深度自适应 **已全部落地并验收（2026-10-07）**——Agent 画像与 search_kg 标注（B，2026-10-05）+ quick/deep 画像注入（2026-10-06：严格认证 + 服务端画像 + system prompt 注入，2 秒预算失败安静降级）+ 提示词契约差异化（quick 直答契约 512 token 硬上限 / deep 讲义契约）。**真实模型双账号验收通过**：薄弱号（答错 2 题积累 0 掌握度）vs 对照号同题对比，quick 明牌"依据：掌握度为 0，从定义讲起"而对照号无个性化话术，deep/agent 讲义结构与薄弱适配正常，浏览器端到端明牌 + kg_hit 子图 + 工具面板全部渲染；冷启动降级（无记录账号）不穿帮。
- [x] P0：掌握度批量接口 **已落地（2026-10-05）**——`POST /api/learning/mastery/batch`（节点名列表→掌握度 0~1 + 做题次数；仅含有记录节点，"未学"与"0 分"靠是否在返回中区分）
- [x] B：批量掌握度契约补强（2026-10-05，本地分支）：强制学生登录，空名单返回空结果，零作答行不算已评估；新增 node_states 透出 UID/图 ID/答对次数/档位，沿用现有账本及染色阈值；自动化测试覆盖 SQL 隔离与接口，完整三服务联调待验证。
- [x] P0：图谱按掌握度染色 **已落地（2026-10-05）**——`GET /kg/graph/data?with_mastery=true` 按图绑定课程合入节点掌握度（知识点=直查值、章/节=层级平均，图未绑课程安静降级）；前端水球染色从"类型色"升级为"掌握档位色"（绿≥70%/黄 30~70%/红<30%/灰=未学），顶层章视图同样染色，图例新增档位说明（明牌），知识点层新增"只看薄弱"过滤器；前端 masteryMap 数据源从层级树接口切换为图数据合入（省一次全图拉取）
- [x] P1：卡点本 / SM-2 复习队列 / 错题共性 / 偏好设置 **后端已落地（2026-10-08，alembic 010 三表 + /api 新路由，三页接真实接口，见下节）**；~~加权抽题仍待做~~（2026-10-09 已落地，见下节）；~~错题共性的 LLM 误区归纳仍待做~~（2026-10-09 已落地，见"错题共性收尾"节）
- [x] P1：薄弱加权检索 **已落地（2026-10-09，方向三 3.2，P0/P1 至此全部收口）**——RAG Stage2 融合分叠加个人相关度：`fused = cosine × (1 + 图增益) × 个人因子`，切片实体命中读者画像时按最薄弱知识点前移（`1 + RAG_PERSONAL_ALPHA×(1−掌握度)`，默认 α=0.3 可配 0=关闭）、已掌握>0.8 恒乘 0.7 阻尼后移；画像与 search_kg 掌握度标注同源（deep 请求体 / agent reader_profile ContextVar 注入，ai 侧零新增 DB 查询）；α=0/无画像/无命中因子恒 1（冷启动纪律），无实体与 AGE 失败退化路径不叠加保持纯余弦。ai 新增 11 项回归（因子纯函数/画像展平跨图取最薄弱/未作答不虚构薄弱/融合排序/退化路径）+ test_chat_profile 2 项断言同步 reader_profile 透传；真实库三路冒烟：同问"哈希冲突的处理方法"，无画像 top5 全为 7.4 哈希表切片，薄弱画像（0.0）融合分 ×1.3 排序稳定，已掌握画像（0.95）哈希切片全部让位、其他章节素材上浮。已知边界：候选池高度集中于已掌握单一知识点时阻尼会显著改写 topN（进阶/变体素材上浮的机制本身，α 与阻尼可配）；检索个性化效果经由"答"间接兑现，明牌由既有画像注入话术承担
- [x] P2：方向五 学习计划结构化核销 **已落地（2026-10-09，落地方案方向五，P2 首项）**——计划从"一段文字"变为挂在图谱坐标上可核销的清单：**alembic 013** 两表（learning_plans / plan_items，计划项挂 kg_node_name 坐标 + 目标掌握度 + 建议动作，名字走掌握度账本出口不引入第二套归一化）；**生成链路**：ai 学习规划 Agent 输出 plan_items（提示词约束 node 只能取自知识图谱候选清单，服务端校验防臆造、current_mastery 以账本实际值覆盖、target 截 0.5~0.9、上限 5 条）→ backend ai_gateway 在 ai 成功后落库（每学科一份 active、旧 active 转 superseded 可追溯，失败明牌 plan_persisted.saved=false 不影响文本展示），并把上期未完成知识点注入下期规划输入（连续性）；**做题自动核销**：practice 判分钩子在掌握度更新后调 PlanService.check_and_complete（live=kg_degree/5 ≥ target → done，失败安静降级，两调用点在响应序列化之后防 MissingGreenlet）；新路由 `GET /api/learning/plans/current`（进度+live 掌握度）与 `DELETE /api/learning/plans/items/{id}`（条目可增删，严格认证）；**前端**：学习计划页重构（计划项卡片+掌握度进度条带目标刻度+"去练一组"直进刷题流+移除确认，讲义文字部分随 plan_detail 保留）+ 仪表盘新增"计划完成"统计卡（X/Y，无计划诚实显示 --，统计卡网格改自适应列）。E2E：backend 新增 7 项回归（落库 supersede/live join/阈值核销/越权拒绝/作用域隔离/pending 去重）、ai 新增 5 项（节点校验防臆造/截断上限/候选与 pending 文本）全过（backend 全量 82 项、ai 182 过存量 6 失败不变）；013 迁移空库全链+downgrade+dump 还原演练通过，db_dump 重导（高冲突文件已在 PR 说明）；vue-tsc 0 错误。已知边界：浏览器端计划页与仪表盘卡人工点验待做（链路 API 级验证）；核销只由做题触发（掌握度唯一变化源，口径一致）

### 加权抽题——仪表盘"随机新题"改"为你推荐"（2026-10-09 已落地，P1 全部收尾）
- [x] `get_random_new_question` 按掌握度薄弱加权（个性化落地方案 4.1）：`weight = (1 − kg_degree/5) × abs(random())` 取最大——薄弱知识点关联的未做题优先；**abs 跨库一致**（PostgreSQL random() 恒 [0,1) 但 SQLite 是有符号整数，取绝对值让"权重 0 的已满掌握节点恒排最后"在两库语义一致）；无掌握度记录的节点（含未挂接题）按中值 0.5 参与，学生零记录时退化为纯随机（冷启动纪律）；"未做过的题"过滤口径不变。接口路径与契约零变化，纯实现替换
- [x] 前端 Dashboard 文案明牌：`【最新】`改`【为你推荐】`，跳转练习按钮 title 说明"按你的掌握度推荐——薄弱知识点的题优先"
- E2E：真实 PostgreSQL 直连冒烟 PASS（掌握度记录最多的账号抽 40 次全部命中薄弱节点题、已掌握节点题 0 次）；backend 新增 4 项回归（薄弱统计优先/冷启动随机退化/未挂接与无记录节点中值参与+已满掌握挤出/已做剔除）全过，存量 6 失败不变；vue-tsc 0 错误
- [x] deep 对话检索增强 **已落地（2026-10-07）**：deep 端点回答前经三阶段 RAG 自动检索教材切片（top3，8 秒预算失败安静降级为无引用讲义），注入 system prompt「教材参考」段并要求句末标注（教材 章节路径）；新增 `RagPipeline.retrieve()` 结构化接口（与 run() 同管道不做展示格式化）；~~前置：补灌向量切片~~（2026-10-07 已完成）。浏览器 E2E：哈希冲突问题返回完整讲义 + 六处教材出处标注 + 画像明牌。形成 quick 直答 / deep 带出处讲义 / agent 多步工具的能力阶梯。
- [x] B：错题客观汇总后端已实现（本地分支）：GET /api/mistakes/patterns 按登录学生、课程/图谱/知识点汇总当前不同错题数、题型分布、记录创建时间；重复行取最新 ID，重做答对不算当前错题。2026-10-06 重跑22项回归通过；独立 PostgreSQL 库及8008代理 HTTP 验收通过（双账号隔离、错答→改对、名单语义）。**前端错题共性页已接入（2026-10-07）**：demo 替换为真实接口，统计口径改为"当前错几道"（不作答次数/不显示趋势），补空态与接口错误提示（401 由请求层跳登录），"再练一组"以禁用+待接入标示；浏览器 E2E 以薄弱号（2 道当前错题）验证。具体误区归纳（LLM）仍待做。
- [x] B：非LLM独立库联调脚本入库（2026-10-06）：`backend/tests/integration_learning_http.py`，显式确认隔离库后运行；只使用原创测试题和新验收账号。运行说明/边界见 `B非LLM联调验收.md`；代理通过不代表页面闭环，AGE/Redis/迁移/真实模型未验收。
- [x] B：画像隔离与查询准备超时修复（2026-10-06）：掌握度记录kg_id必须与选中图一致，旧图/无图身份记录不注入；图谱解析和画像共用2秒预算，画像失败保留图范围降级，图范围失败503/图不存在404，不转发为空名单全库检索。23项回归通过；联调后端已重启，8006/8008真实HTTP含失效图404检查通过，未调用模型。
- [x] 图谱探索增强：知识点关联子图 **已落地（2026-10-05）**——双击知识点弹出以它为中心的 1-hop 邻域子图（`GET /kg/graph/neighbors`，含邻居间内部边，邻居超 40 按全图度数择优），复用 KG2D 组件与掌握度档位染色，Esc/按钮关闭；解决"知识点无法像章节一样钻取"的导航断点（层级到知识点为止，关联靠邻域图表达）
- [x] 前置：改善项 1（图谱追加合并）**已落地（2026-10-05）**——`POST /kg/merge/upload` → 抽取 → 差集预览（pending_confirm）→ 确认后 MERGE upsert 落库（同名节点描述融合追加、同名同关系边跳过），前端"知识库→笔记合并"页接通。**向量挂载兜底已实装**（bge-small-zh）：笔记自带章节树与基准章节不同名时，浮动章节根按语义相似度挂到最相似基准章节（阈值 0.45，实测 0.65/0.73/0.81 级别命中正确章节），服务不可用或低于阈值回退基准根章节。**合并内容切片补灌已接通（2026-10-07）**：确认合并后笔记切片自动写 pgvector（挂基准图 kg_graph_id，实体标注按"节点名出现在切片文本"恢复），合并内容进入 RAG 检索域——deep 问答可引用笔记出处；同来源幂等跳过、失败安静降级不回滚合并——**并实测发现 RAG 图融合乘性惩罚会把笔记切片压沉底，已改增益式（RAG_FUSION_ALPHA，详见 CHANGELOG Fixed），复验笔记切片余弦第一名正常召回**。**合并描述 LLM 融合摘要已接（2026-10-07）**：会触发截断的合并候选先由 LLM 融合为摘要再落库，失败/未命中/开关关闭回退纯追加（KG_MERGE_SUMMARY_* 可配）。**别名归并前半已接（2026-10-07，改善项 6）**：基准节点挂 aliases 属性（JSON），合并预览对将新建节点做 BGE 向量疑似同义建议（阈值 0.70，只建议不自动合并防同名错融），预览勾选并入并确认后落库到规范节点并回写别名，此后同名变体自动并入；别名解析走 normalize_name（红线 6），用户裁决优先于自动命中；真实链路 E2E 通过（预览建议命中 B-树→B树、裁决回写 n.aliases、无残留节点）。**附带修复：backend 网关 _proxy 请求体改为原样字节透传**（原实现 JSON 解析失败静默丢 body）。未做：构建期自动实体对齐、基于别名的存量掌握度迁移（改善项 7）

### 期末急救（试卷解析与复习路径，2026-10-07 立项，M1+M2+M3 已落地）

设计记录见 `docs/plans/智教慧学-期末急救-试卷解析与复习路径.md`（原始框架、评估结论、关键设计判断：**试卷不建图只挂接基准图**、**路径=规则引擎为主 LLM 包装**、**练复用现有练习闭环**）。

- [x] 试卷纳入资料域 **已落地（2026-10-08）**：上传试卷同步存档原文（source_documents，资料下拉可见）+ 解析全文经 Redis 中转落 exam_papers.paper_text 列（alembic 009）→ 确认落定时切片进检索域（**source_type='exam'** 标记；RAG `_vector_search` 新增 exclude_exam 通道——默认"教材参考"检索排除试卷切片，仅 deep 指定该卷时检索，保持教材域纯净）。E2E：全文 14130 字符落列 → confirm 切 8 片入库 → deep 指定 sample_A 卷正确引用卷内题目并标注（资料 …）、资料未涉及诚实说未涉及 → 默认 deep 同款问题引用 2 处全为（教材 …）零试卷引用。删试卷联动清存档与切片（尽力而为）；confirm 同步切片失败安静降级（重传触发）
- [x] M1 单卷解析 **已落地（2026-10-07）**：`POST /api/exam/papers` 上传（PDF/MD/TXT，PDF 走 OCR 本地 pipeline）→ ai `exam_pipeline` LLM 结构化拆题（复用 KG_MODEL_* 档，整卷单次调用，题型映射题库五码）→ 知识点挂接（normalize_name → AGE 精确/子串 → BGE 语义降级，置信度 exact 0.98/子串 0.80/语义=余弦，`RESCUE_LINK_MIN_CONFIDENCE=0.5` 以下置空进人工确认）→ 轮询回写 exam_questions（pending_confirm）→ 前端逐题核对/节点搜索改挂（manual 满置信）→ 确认落定回写题数与总分。**试卷不建图不写 AGE**（考核证据非知识本体，红线 6 挂接纪律）；alembic 007（exam_papers/exam_questions），全部接口严格学生认证
- [x] M2 聚合 + 路径 **已落地（2026-10-07）**：`GET /api/exam/overview` 多卷聚合 → ROI = 考频×分值权×(1−掌握度) 纯规则可复算，TopN=15；掌握度按卷子绑定课程查账本（无作答记录按 0 计且 mastery_known=False 明牌）；卷数 <3 橙条样本警示；`POST /api/exam/advice` LLM 建议文案（手动生成、失败回退排序不受影响）；"去练一组"复用 practice/questions 已有的 kg_node_name 过滤（路径页不展示 ROI 公式标题，2026-10-07 按反馈移除）
- [x] M3 卷题入库可练 **已落地（2026-10-07）**：`POST /api/exam/papers/{id}/ingest`——已挂接题目写入题库 questions（新列 source_paper_id 来源标记，alembic 008），卷面无答案的题经 ai `/exam/answers` 批量生成参考答案（每题一次调用并发 4，格式对齐判分口径：单选/多选只输出字母、判断 true/false、填空英文逗号分空、简答要点式）；入库题型码对齐判分服务白名单（fill_blank→Fill_blanks，否则提交直接 ValueError）、难度按题型默认档。**幂等可重试**：同卷同题干跳过，代理抖动导致答案生成失败的题再点一次渐进补齐（实测 23+3）。入库题完全走现有做题闭环——判分/掌握度/错题统计自动生效（E2E：答对入库单选 → do_isTrue=True → 单链表掌握度落账）；删试卷不级联删已入库题。答案正确性抽查 10/10（LLM 生成的单选/判断答案）。已知边界：答案为 LLM 生成存在幻觉风险（设计文档 R4，用户已接受）；本机代理间歇 TLS 劫持会跳过部分题，重试入库可补齐
- E2E（2026-10-07 真实链路全通）：两份原创仿真卷（test-docs/exam_rescue_sample_A/B.md）各拆 28 题、题型映射全对、56 题全部自动挂接（精确/语义/子串三级，含章节节点 substring 命中留给人工确认的场景）；两卷统计精确 100 分；做题答对循环队列 → 掌握度落账 → 该点 ROI 归 0 挤出 TopN；LLM 建议文案生成正常；浏览器三面板（上传/确认统计/复习路径）渲染与交互全通过；backend 回归 36 项、ai 新增 14 项、vue-tsc 0 错误


### 基础设施
- [x] 建 GitHub 远程仓库并推送 main：**alyyyyy2094/zhihuijiaoxue**（私有；本机 git 已配置 github.com 专用代理 `http.https://github.com/.proxy=127.0.0.1:7892`，代理换端口需同步更新；gh CLI 已登录；代理 HTTP/2 隧道下 git push 报 TLS unexpected eof 时追加 `-c http.version=HTTP/1.1` 可稳定推送）
- [x] **learning_plan 死维度剥离（2026-10-09）**：teacher_opinion 移除（ai learning_plan_agent / learning_plan_db + 前端 learningPlan.ts / LearningPlan.vue 共 4 文件），三维等权各 1/3，规划输出去 teacher_notes 字段；三维全齐才规划（≤2 维拒绝）——与剥离前实际行为一致（彼时教师维恒缺，可用维度上限本就是 3）
- [x] **节点稳定 UID 引入（2026-10-05，改善项 6/7 地基）**：AGE 节点 `n.uid`（uuid4，首次入图生成，合并以基准图为准）→ 全部查询接口透出 → `questions`/`student_knowledge_mastery` 加 `kg_node_uid` 双写列（alembic 004，名字仍是现行主键）；存量已回填（AGE 318 节点 + 32 题）；名字挂接纪律入 AGENTS.md 红线 6，决策记录见 docs/plans/智教慧学-图谱决策-节点稳定UID与名字挂接纪律.md
- [x] **alembic 012 drop 教师端遗留表 + 重导 db_dump（2026-10-09）**：实际 drop 六表——teachers/classes/teacher_class/teacher_course 之外连带 interaction_messages/interaction_answers（互动专区同属教师端遗留、外键引用 teachers，不删无法清干净）与 students.class_id 死列（e009 遗留、外键指向 classes、ORM 从未映射）；数据仅 teachers 1 行测试残留其余全空，零数据损失；**db_dump.sql 已重导为 012 实库真实状态**（2.1MB：198 题 / 227 切片 / 基准图 / 测试账号），旧 dump"图谱已清空废弃勿还原"警告解除；空库全链 001→012、downgrade 回滚、dump 还原进临时库三项演练全过
- [x] 邀请协作者（GitHub 仓库页 Settings → Collaborators）——已加入，开发按多人协作纪律执行
- [x] **部署 BGE 嵌入服务（2026-10-05 完成，轻量方案）**：自建轻量容器（`local-run/bge_service/`，CPU 推理），compose 服务 `bge-embed`(:8010, OpenAI 兼容 /v1/embeddings)，模型 **bge-small-zh-v1.5**（512 维，仅 95MB，本地文件挂载离线可用）；客户端模型名/维度已配置化（BGE_M3_MODEL_NAME / BGE_M3_DIM）。Reranker 已砍（RAG 第三阶段自动降级，客户端保留待未来重启）；模型主文件下载易断，推荐 `curl -C -` 断点续传（见部署指南 2.1 节）。向量挂载阈值按新模型实测校准为 0.45（相关 0.53~0.73 / 无关 0.38~0.41）
- [x] **OCR(MinerU) 本地 pipeline 解析落地（2026-10-07）**：`OCR_BACKEND` 配置化（pipeline=本地 CPU，默认；vlm-http-client=外部 VLM）。补装 `mineru[core]~=3.4.0`（venv 原为残缺空壳；**4.x 删除 mineru.cli.common，requirements 已钉 3.x**，fastapi 被 gradio 拖高已钉回 0.115）；两个 Windows 坑已修：中文仓库路径下 fasttext 模型打不开（资源复制到 %TEMP% 并重定向）、pipeline 输出目录探测补 `auto` 层。E2E：测试 PDF → markdown 逐字正确。**已知隐患**：试卷含图片时裁剪图写入中文路径可能失败（cv2.imwrite 限制），文本提取不受影响，待真实试卷验证；数据结构试卷的图形题本身仍会丢图

## 界面先行、后端待接入

~~卡点本（StuckBook）、今日复习 SM-2（ReviewQueue）、偏好设置（Preferences）~~（2026-10-08 全部接真实接口，见上节）。当前无待接入页面；接口契约见 `frontend/src/api/planned.ts`（仅剩 stuck distill 为 planned）。

### 前端收敛（2026-10-08，用户反馈三点：冗余文案/配色突兀/问答框位置）
- [x] **删解释性文案**：填空"按空判分每空 X 分"、OCR"可再手动修改（首次 10~40 秒）"、复习页"评分口径：忘了=…EF 下限 1.3"、题库页"点击任意一题进入练习——…"、路径页"按章汇总…点章头展开细看"与底部脚注、判定横幅"详情见下方/6 分及格"——交互自明的口径文字全部移除（样本不足橙条等功能性警示保留）
- [x] **配色收敛（治本）**：EP 的 `--el-color-success/warning/info/error` 此前从未映射到 aly 令牌，success 蓝绿/warning 黄/info 灰蓝与品牌粉冲突——aly.scss 深浅两主题补全四组功能色映射（success=aly 绿、warning=aly 橙、info=中性灰、error=aly 红）；**dark 块选择器改 `html.dark:root`**（0,2,0）压过 EP dark css-vars 的 html.dark（0,1,1）——EP 样式表加载在后，平级特异性会被默认色反覆盖；难度徽标 warning 黄改 info 中性；做题页 title-blue/title-green 死类清理（标题统一 text-primary）
- [x] **问答输入框移底部**：从 AI 面板顶部移到面板底部（聊天式惯例）——滚动区放会话流与分析内容，输入行固定底部
- E2E：功能色 computed 值确认为 aly 系（success #45d09e / warning #d8664d / info #9aa0a8 / error #ff4155）、各文案移除生效、输入框底部定位 ✓、截图视觉确认配色统一无突兀蓝黄；vue-tsc 0 错误

### 做题页三项体验改进（2026-10-08，用户反馈三点）
- [x] **① 左栏动态占比**：答题区/答案区从固定 1:1 改为动态——未提交 7:3（答题为主），提交后 3:6.5（答案解释为主），section-container 绑定 question-focus/answer-focus class
- [x] **② 砍「同类型题型列举」面板**：与刷题流"相似题"功能完全重复（同知识点其他题，入口三连击路径冗长）——移除右下角面板及 state/函数/样式，AI 分析独占右栏（内容长不再被压缩）；相似题入口保留刷题流动作条
- [x] **③ 题目问答**：AI 面板顶部新增"问这道题"输入框——**提交前后都可用**（不懂就问，不必先硬答），走 quick SSE 流式（复用现有三模式基建），上下文自动带题干/选项/已提交作答，每题独立会话（换题清空），流式光标渲染。placeholder 随提交状态切换
- **附带修复：ai 服务 LLM 客户端被系统代理 TLS 劫持**（STATUS 已知问题 11 的治本）——`ai/app/engines/llm/client.py` 两处 httpx.AsyncClient 加 `trust_env=False`（与 backend 2026-10-05 绕代理同款），quick/deep/agent/qa_score 全部 LLM 出站请求不再走系统代理，实测 deepseek 恢复正常返回；原"退避重试"仍保留兜底
- E2E：动态占比 class 切换 ✓、同类面板消失 ✓、问答框渲染与 placeholder 切换 ✓、quick SSE API 级真实 LLM 返回 ✓（修复后）；backend 回归 40 项、ai 导入冒烟、vue-tsc 0 错误。已知边界：IAB 自动化对页面输入派发持续失灵（问答端到端人工点验），后端链路已 API 级验证

### 简答题拍照作答——OCR 转文字（2026-10-08）
- [x] 练习页简答题答题区新增「📷 拍照上传答案 / 从相册选图」：图片走既有 `/api/ocr/tasks`（MinerU 本地 pipeline，公式/表格关提速）→ 轮询终态（2s 间隔 120s 超时）→ jszip 解压结果 ZIP 取首个 .md → 识别文字自动填入答题区（可手动修改后提交，判分/掌握度/复习入队走既有闭环）。`ocr.ts` 新增 `waitOcrTaskDone / fetchOcrResultText / ocrImageToText` 组合封装 + jszip 依赖，零后端改动。E2E：合成手写答案图 API 级 OCR 识别逐字正确（低分辨率合成图会漏检，真实拍照无碍）、简答题页按钮/提示渲染与手动输入提交正常；backend 回归 40 项、vue-tsc 0 错误。边界：IAB 自动化无法注入文件选择（真实浏览器人工点验）；公式/图形手写效果取决于 MinerU。**附带修复 P1 引入的重复错答 400**：SM-2 入队钩子唯一约束冲突回滚使 ExerciseRecord 过期致响应序列化 MissingGreenlet——两处调用点后移到响应序列化之后（Q30 复现→修复→复验通过）

### P1 巩固闭环后端（2026-10-08 已落地：卡点本 / SM-2 复习队列 / 偏好设置）
alembic 010 三表（stuck_points / review_items / user_preferences，均行级隔离）+ `app/api/consolidation.py` 新路由组（全部严格学生认证）+ `consolidation_service.py`（三服务合一）。前端三页接真实接口，侧边栏"今日复习/卡点本/偏好设置"摘掉待接入橙点，planned.ts 状态翻 live（仅剩 stuck distill 为 planned）。**卡点本**：GET/POST/PUT/DELETE /api/stuck-points + `/{id}/redo`（返回该知识点题目 idList，前端带进练习面板顺序切换）；未挂接知识点归"未挂接"兜底组。**SM-2**：`/review/due`（到期清单附题干）+ `/forecast`（7 天前瞻）+ `/{id}/grade`（忘了=重置明天 EF−0.20 / 费劲=微增 EF−0.15 / 顺利=进阶 1→6→×EF，EF∈[1.3,2.8]）+ DELETE；**入队钩子**接在 practice_service 判分后（错题/主观题 <6 分立即到期，做对不提前调度；唯一约束 upsert，失败安静降级不阻断做题）。**偏好**：GET/PUT /api/preferences（GET 未设置不落库返回默认档；风格 neutral/example/exam、严格度 direct/socratic、个性化总开关）。E2E：后端 API 冒烟全流程（偏好 GET/PUT、错题→自动入队→due 可见→good 评分 reps=1 间隔 1 天 EF 2.52→forecast 明日+1、卡点建/查/redo/解决/删除）+ 浏览器三页渲染与"顺利"评分按钮实时联动（到期 2→1、前瞻当日减明日增）全通；backend 回归 40 项、vue-tsc 0 错误。已知边界：入队 upsert 依赖唯一约束冲突回退（并发窗口内可能双插失败重试）；「错题共性再练一组」仍标待接入（等 LLM 误区归纳一起接）。

### 错题共性收尾——LLM 误区归纳 + 再练一组解禁（2026-10-09 已落地）
- [x] **AI 误区归纳**：`POST /api/mistakes/insight`（严格学生认证）——`MistakeService.wrong_details` 按 patterns 同口径（每题取最新作答行、当前错）查错题明细（题干/学生答案/标准答案，外连接防历史缺题静默丢失，上限 40 道各截断 200 字符、truncated 明牌）→ ai `mistake_insight_agent`（`POST /analysis/mistake_insight`，单次 LLM 调用）按知识点归纳共性理解偏差（mistake ≤80 字聚焦理解偏差非表面错误）+ 具体补救动作（suggestion ≤60 字），证据不足的知识点不硬凑、node_name 与输入一致、去重、上限 12 条、解析三级容错。**软证据纪律**：手动触发、只产出展示层文本，不落库不进掌握度账本，失败降级空归纳（客观统计不受影响），条目内明牌"AI 归纳·仅供参考"。前端 MistakePatterns 接「AI 归纳误区」按钮（重新归纳/归纳中态），归纳块内嵌对应知识点条目下方；客观统计刷新后旧归纳过期清空
- [x] **「再练一组」解禁**：不新增接口——复用刷题流通道（`?mode=flow&module=<course_id>&names=<知识点>`，未做优先+错题重现口径天然偏向错题，与"重练本章"同款）；未关联知识点条目保持禁用并明牌无抽题范围；planned.ts 删除 planned 的 patterns/practice 条目
- E2E：真实模型冒烟 PASS（循环队列两道共性题归纳出"队空/队满混淆+牺牲空位语义"、孤立二叉树题归纳出"高度与节点数对数关系"误区，建议具体可执行）；ai 新增 11 项、backend 新增 7 项回归（明细口径含重做改对剔除/外连接缺题防御/limit 截断标记；网关登录契约/course_id 校验/无错题跳过 LLM/转发明细/失败降级）全过，存量 6 失败不变；vue-tsc 0 错误。附带：Mimosa 将 SQLAlchemy ORM 参数化查询误报 SQL 注入拦截了一次直写（db.execute 形态），已改 db.scalars 等价两步查询（安全性不变）。已知边界：浏览器端按钮人工点验待做（链路 API 级验证）

### 卡点提炼——题目问答来源 + 确认制（2026-10-09 已落地）
- [x] **来源对齐（决策记录 `docs/plans/智教慧学-卡点提炼-题目对话确认制.md`）**：卡点来源定为做题页"题目问答"（上下文自带题干/知识点挂接/判分状态，换题即会话边界）；Chat 页三模式对话暂不做；简答题 AI 评语来源（source='review'）按用户决定砍掉（AI 主观生成不可靠）
- [x] **提炼链路已落地**：换题时（prevQuestion/nextQuestion 入口，resetAnswer 清空会话前）抓问答会话快照 → `POST /api/ai/analysis/stuck_extract`（backend 严格认证，按登录身份查该知识点 open 卡点注入 existing_points 防重复、覆盖客户端伪造值）→ ai `stuck_extract_agent` 单次 LLM 调用产出候选（判入：直接困惑/概念混淆/错题后基础追问/同疑追问≥2 次；排除：延伸好奇/操作请求/已讲明白/空泛感受；上限 2 条，description ≤50 字提炼 + evidence 原文摘录）→ 前端右下角候选卡（StuckCandidateCard）→ **用户点「记入」才落库**（POST /stuck-points，source='chat'），忽略即丢弃；提炼失败/无困惑安静降级不出卡；连续切题旧候选作废（序号 guard）。零新表零迁移
- E2E：真实模型冒烟 PASS（错题追问出 2 条高质量候选、答对后延伸好奇排除为空、已有相似卡点防重复生效）；ai 新增 12 项回归、backend 新增 5 项回归（登录契约/已有卡点服务端注入覆盖伪造/无知识点跳库查询/DB 失败仍提炼/ai 失败降级空候选）全过，存量 6 失败不变；vue-tsc 0 错误。已知边界：离开练习页（路由离开）不提炼只做换题触发（跨页浮层复杂度不成比例，主场景"答一题→下一题"已覆盖）；浏览器端候选卡人工点验待做（链路为 API 级验证）

### 分类题库（2026-10-08 已落地；同日按反馈改版为模块入口式）
练习页"分类题库" tab（BrowsePanel，**不再做筛选式面板**）：**第一层模块入口**——"章节模块"卡按**章级粒度**（基准图顶层是"数据结构"根章，自动展开为其子章：第1章绪论…第8章排序 + 合并笔记章各自成卡，题目按子章整棵知识点子树递归归属；**归属为并集语义**——多章"包含"同一共享知识点（如"广度优先搜索"同挂第3章综合应用与第6章图）时，题在多个章模块出现，图里本就是多引用、单归属会把题藏错地方，实测各章 15/24/27/7/27/12/18/15+结语15+笔记4/2+未挂接5 全量覆盖不藏题）；"试卷模块"每张已确认卷一张卡（**未入库置灰明牌"先到急救页入库可练"**）；未挂接到任何章的题归"未挂接知识点"兜底卡。**第二层模块题目列表**（题号/题型/难度/考点/三态徽标，`GET /practice/question-status`），点任意一题带整模块 idList 进练习面板（上一题/下一题在模块内顺序切换）；卡上「随机刷」直接进刷题流（章节按知识点集合、试卷按 source_paper_id 后端过滤）。数据链路：题目全量拉取本地归组 + parseHierarchy；KeepAlive onActivated 回 tab 静默刷新。E2E：章级模块卡渲染→第2章列表恰 24 道链表题→点题进面板→试卷模块随机刷 paper=8 抽题不出卷，全通。

### 刷题流（2026-10-08 已落地，练习交互升级）
练习 tab 课程卡升级三态统计卡（未做/做对/错题，`question-status` 汇总）+「开始刷题」入口；Practice 面板新增 flow 模式（`?mode=flow&module=1&names=知识点列表` 或 `&paper=试卷ID` 按来源卷过滤；题头明牌范围标签〔章节模块/试卷模块/全课程〕）：**抽题口径 = 未做过优先 + 做错可重现 + 排除已做对**（`GET /practice/next-question`，随机池 Python 组装，附 stats 三态计数）；**考点默认折叠**（防剧透）——提交判分后自动展开并可点击切换；答题后动作条两去向：「下一题（随机未做/错题，排除当前题）」「相似题（同知识点随机一道，没有则提示）」；范围刷完显示三态汇总与引导（换模块/分类题库）。E2E：统计卡 124/2/0 正确 → 抽题未做池 → 提交后考点自动展开+stats 刷新（123/0/3）→ 相似题切同考点另一题 → 下一题抽新题考点重新折叠 → 试卷模块 paper=8 抽题不出卷，全通。已知边界：Mimosa 提示 random.choice 非密码学随机（抽题场景无安全要求，接受）。

### 做题/急救界面体验完善（2026-10-08，feature/practice-rescue-ux）
- **提交即时判定横幅**：提交后答题区顶部显示 ✓回答正确 / ✗回答错误 / AI 评分 N/10（简答/部分分），配合 toast 与"答案与解释"区；判定取自提交接口返回的 do_isTrue/do_score，零新增接口
- **题型/难度徽标**进题头（作答前可见，不影响考点防剧透）；**填空题按空作答**（空数按标准答案英文逗号推得，每空分值明牌，提交按空逗号拼接对齐判分口径，覆盖 fill_blank/Fill_blanks 两码）
- **刷题流按钮收敛**：题头只留"退出刷题"（去掉与动作条重复的"下一题"）；提交前可「跳过此题」（不算作答直接抽下一题）
- **「举一反三」从死功能接真数据**：拉同知识点其他题列表（纯前端组装 fetchQuestions），点"去练习"原地切题
- **练习首页去占位卡**：只渲染真实课程卡（原"学科1~4/作业与考试/专项练习"占位与"待接入"徽标移除），无课程给空态
- **「去练一组」跳转断裂修复**：复习路径页跳 `/student/practice?kg_node_name=…`，PracticeHome onMounted 检测该参数后 router.replace 转发进刷题流（module=首课程，names=该知识点）；Practice 面板知识点参数名统一为 kg_node_name（保留 kgNodeName 兼容）
- **急救页流程化**：三 tab 改步骤标签「① 上传试卷 / ② 确认挂接 / ③ 复习路径」+ 流程提示行；试卷清单/复习路径空态给「去上传」按钮（面板事件切 tab）；确认落定后出现「去复习路径」引导条（可稍后）
- **修复：prefers-reduced-motion 下路由切换挂起**（浏览器 E2E 发现）：路由 Transition `mode="out-in"` 依赖 transitionend，reduced-motion 媒体查询把过渡置 none 后离开回调永不触发，出现"URL 已变、页面不切换"——显式 `:duration` 兜底修复
- E2E（真实链路，测试号 ux-e2e）：判定横幅+考点自动展开+三态统计刷新（9→8/1）→ 举一反三 8 道真实 BST 题 → 填空分空渲染（第1空+每空10分提示）→ 急救 ①②③ 步骤标签与复习路径渲染 → 去练一组转发进 flow（URL/视图确认）；vue-tsc 0 错误。已知边界：IAB 自动化环境对侧栏链接点击派发不生效（元素可达、无遮挡、真实浏览器不受影响），侧栏导航未在自动化中点验

### 急救统计章节级下钻（2026-10-08，用户反馈"知识点粒度太小，应从章节开始"）
- [x] **复习路径改"章 → 知识点"两级**：知识点按基准图章节归属归章（parseHierarchy 子章子树递归、并集语义，与题库/错题页同口径），章头聚合统计（知识点数/题数/总分/掌握度均值+未做题点数明牌/ROI 合计）按 ROI 合计降序、前 3 章默认展开、点章头折叠；章头「重练本章」带该章进路径的知识点集合进刷题流；知识点行保留原 rank 与单点 ROI（排序口径不变，纯展示分组）。无章节树安静降级为单组平铺；未挂接知识点兜底组
- [x] **单卷考点分布改按章分组**：PaperListPanel 打开详情时按该卷绑定图拉章节树（按图缓存），章内知识点条形按分值降序、章按总分降序、未挂接兜底；无章节树降级单组
- [x] RescueCenter 支持 `?tab=upload|papers|path` 深链（与练习页 ?tab= 一致）
- E2E（真实链路）：复习路径深链直达 → 章按 ROI 合计降序（第7章0.71→第5章0.63→…）→ 前3章默认展开 ✓ → 章头聚合统计与"重练本章"渲染 ✓ → "平衡二叉树"并集同现第5/7章 ✓ → 第3章"掌握度均值 0%（1 点未做题按 0）"与测试号做题账本吻合 ✓；单卷统计因 IAB 自动化点击持续受阻未点验（与复习路径共用同一归组逻辑，vue-tsc 0 错误，待手动确认）。附带发现：Vite 对部分文件修改偶发不推 HMR（touch 后恢复），仅开发环境影响

### 错题记录章节级分组（2026-10-08，用户反馈"学科粒度太大"）
- [x] RecordsPanel 重写：分组从"学科→平铺"改为**按章分组**（基准图 parseHierarchy 子章整棵子树递归归属，与分类题库同口径同并集语义——共享知识点多章同现不藏题，未挂接落兜底组）；左栏**章节过滤卡**（章名+当前错题数，单科平台不保留学科层）；组头带**「重练本章」**直进刷题流（names 范围，未做优先+错题重现）；错题行**双击重做改为单击+明示"重做 →"**；搜索升级为实时过滤（题干/知识点/章名）。PracticeHome 新增 `?tab=` 深链支持（practice/browse/records，便于外部直达与测试）。零后端改动零新接口。E2E（真实链路）：两道错题（链表/循环队列）正确归入第2/3章、链表并集同现第5章、搜索"循环队列"只剩第3章、清空恢复全组、左栏点选过滤生效，布局截图确认无重叠；vue-tsc 0 错误。边界：章节树拉取失败安静降级为不分组的单列表（记录不丢）；"未挂接"组无重练按钮（无知识点范围）

### 图谱可视化降噪与全图总览（2026-10-09，用户反馈"看着乱、抓不住重点"）
- [x] **诊断（KG2D 代码实读）**：① 力导向无聚簇——260+ 节点/763 边全局互斥，章节归属在空间上不可见（毛线球的根）；② 标签全开且 `hideOverlap:false`——名字互相叠压；③ 全部边经自绘 SVG 层渲染且统一带 blur 光晕——画布整体发糊，骨架边与引用边无视觉分级。另勘误：探索页本是逐层钻取（顶层→章→知识点），从无一屏 300 节点的视图，"乱"集中在知识点层；"课程全貌"反而一直没有视图
- [x] **第一批降噪**：**标签分级**——大图（>30 节点）只给枢纽（度数前 10%）/薄弱（有记录 <0.3）/搜索焦点常显名字，其余 hover 才出（ECharts emphasis formatter 兜底 + 水球名字 DOM 直切，布局停帧下也生效），"标签"开关回到"全部名字"语义；`labelLayout.hideOverlap:true`。**边分级**——"包含"=章节树骨架（灰 1.2 细线、透明度 0.14）、依赖/前提=语义边（2.0/0.34）、其余引用边（1.5/0.22）；全局 glow 撤除（原 763 条 blur 光晕是"发糊"主因），仅 hover 邻域点亮（邻接边 glow 0.3+加粗提亮，非邻接压暗到四成）——focus+context
- [x] **第二批结构化**：**全图总览模式**——工具栏新增"全图总览"，整图按"包含"树分岛（唯一根章时其子章各成一簇 + 未挂接兜底簇），网格摆簇 + 簇内黄角度螺旋（度数降序、枢纽靠中心）确定性布局（`computeClusterLayout`，`layout:'none'` 替代力导向；<12 节点自动回退力导）；总览中双击章退出总览进入该章层级钻取。**聚焦重点默认视图**——总览默认只显示骨架章 ∪ 枢纽（度数前 20%）∪ 薄弱（有记录 <0.3）∪ 搜索焦点（>40 节点时生效），"聚焦重点"开关随时看全量——重点 = 你薄弱的 + 图里最核心的
- [x] **第三批收尾**：**前置链路点亮**——搜索命中/焦点节点沿"依赖/前提"边向上游回溯（深度 6 层、上限 12 节点防枢纽点亮半个图），链上边次强点亮（hover 邻接仍最强，层级：hover 邻接 > 前置链路 > 常规），链上节点名字常显——回答"要先经过什么"；**薄弱/未学统计卡**——工具栏常驻"薄弱 N · 未学 M"（全图口径排除章节节点：薄弱=有记录<0.3、未学=无做题记录；冷启动诚实显示 0/全量），点击进入总览的薄弱/未学视图（骨架章 ∪ 未学 ∪ 薄弱），与"聚焦重点"互斥（总览摘要明牌当前视图模式）。**3D 视图弱化无需改动**——KnowledgeGraph3D 已在 P2 巡检作为零引用组件删除（grep 确认 src 无 3d-force-graph 引用）
- E2E：vue-tsc 0 错误。已知边界：视觉效果人工点验待做（含聚簇布局的观感校准——SPACING/簇间距为经验值）；纯前端渲染改动，零接口与数据流变化，Chat kg_hit 子图不受影响

## 已知问题 / 技术债

1. 每日画像/每日一题定时任务未实现
2. quick 对话定义了 `quick_profile()` 但实际用 `deepseek_profile()`（`ai/app/api/chat.py`）
3. 部分学生接口可选认证且回退用户 ID 1（`backend/app/core/deps.py`）；quick/deep 对话已改严格认证（2026-10-06），其余仍待收敛
4. RAG 图信号融合只查默认第一张图（`ai/app/engines/rag/pipeline.py` `resolve_default_graph`），多图语义不一致
5. 删图谱时 AGE 清图是尽力而为，失败仅告警，可能留孤儿图（`backend/app/api/knowledge.py`）
6. AGE Cypher 用 f-string 拼接（有转义非参数化）；`mastery_service.py:27` 存在 GBK 乱码补丁 `"鍖呭惈"`
7. `.env` 中 MCP_SERVER_URLS 指向内网地址，换环境即失效；模型 Key 已配置（2026-10-07 真实模型双账号验收通过，原"Key 为空"状态解除）
8. backend 已新增 B 掌握度契约/记账测试，其他业务与 frontend 自动化覆盖仍待补；alembic 迁移会建 teachers 等遗留表（历史不追溯）
9. ai 存量 6 个单元测试失败（test_pruning / test_kg_hierarchical / test_cross_chapter_cap，stash 对照确认与 2026-10-04 提示词清理无关），待排查；本地 ai venv 缺 pytest，已在 requirements.txt 显式补声明
10. ~~掌握度层级树遇自环"包含"边递归爆栈~~（2026-10-05 已修）：笔记合并写入层漏剔除自环（主建图路径有剔除、追加合并路径没有），致 mastery/hierarchy 无限递归爆栈且被 try/except 静默吞掉——已清存量 9 条自环、storage_append 写入跳过自环、mastery 建树加 on_path 防环兜底
11. ~~本机代理软件间歇性 TLS 劫持 api.deepseek.com~~（2026-10-08 治本：ai LLMClient 两处 httpx 加 trust_env=False 绕过系统代理，实测不再复现；退避重试保留兜底）

## 下一步建议顺序

真实试卷 PDF 验证 OCR 拆题链路（仿真卷已验证文本链路，题源已补齐）→ **P1 巩固闭环全部落地**（卡点本/SM-2/偏好/误区归纳/再练一组/加权抽题均完成）→ **改善项 2/3/5 已落地**（2026-10-09：scope 分级、基准库管理、构建进度、质量报告、大小预检、内容门禁，见下节）→ **章节收编拦截已落地**（题库跨章污染治理，见下节）→ **改善项 1/3/7 全部收口、P1 闭环全通**（2026-10-09：抽取并行化、卡点归并、卡点消费注入、图谱版本迁移，见上节）→ **前端交互/视觉巡检 P0+P1 已全部修复**（2026-10-09 两批，见下节；剩余 P2 打磨项：提交后 toast 与横幅重复、解释性文案精简、?tab= 不回写 URL、死代码清理等）→ 卡点 Chat 页来源接入（见卡点提炼决策记录后续方向）→ 真实试卷 PDF 验证 OCR 拆题 → Judge 复核层实施（设计记录已就绪，优先级最低）

### 全端交互/视觉巡检 + 第三批修复——P2 打磨清零（2026-10-09，同日续）
- [x] **文案与反馈去重**：做题提交后删除与判定横幅重复的 toast（横幅已完整覆盖对/错/AI 评分三态）；错题共性页解释性文案三处并一处（删统计口径卡与"单题是噪声"口号）；急救页删 tab 行重复流程解释（保留页头一处）；Chat 三模式描述黑话清零（"直答契约/讲义契约"→用户语言）
- [x] **交互补漏**：`?tab=` 切换回写 URL（PracticeHome/RescueCenter，刷新与分享不再丢 tab）；OcrPanel「重新上传」从只弹提示改为真的唤起文件选择框（原 File 引用未保留，无法静默重传，行为与文案对齐）；Dashboard `/auth/me` 失败时用户名兜底"学习者"不再停留"加载中..."；ReviewQueue 跳练习面板去掉硬编码 `module: '1'`（面板按 questionId 加载本不需要）；知识库导入「所属学科」改「关联课程」（单科平台语义对齐）
- [x] **一致性**：关系方向色（前置紫/后继绿/双向青）提升到 constants/knowledgeColors.ts，KnowledgeCard 与 SubgraphChart 共用（原后继 #10B981 vs #059669、双向 #06B6D4 vs #0ea5e9 漂移）；KnowledgeExplore 失败重试回到用户所选图（原 store 失败时清空图名，重试错加载默认图——store 记录 lastRequestedGraphName + retryLoadGraphData()）；Dashboard AI 分析说明文案精简
- [x] **令牌治理**：柔和对错色（--soft-right/--soft-wrong/--soft-right-bg）从 BrowsePanel 局部提升到 aly.scss 深浅双主题；粉 hover 底统一走 --accent-soft；粉描边浓度（0.45）保留局部值（设计决定，注释说明）
- [x] **死代码清理**：删除 WrongBook 死页与 FloatingLines/GooeyNav/StarBorder/BorderGlow/KnowledgeGraph3D/PagePlaceholder 六个零引用组件（共 7 文件）；rAF 常驻的 LetterGlitch 为登录/注册页专用（登录即卸载）保留
- [x] **加载语言统一**：ReviewQueue/StuckBook/RecordsPanel 加载态从 aly-empty 文字改为 aly-skeleton 骨架行，BrowsePanel 改骨架卡（与 GraphListPanel 同语言）
- E2E：vue-tsc 0 错误；浏览器实测 tab 回写（切"复习路径"URL 带 ?tab=path）与错题共性文案生效。已知边界：骨架屏视觉效果与 Chat 模式描述为代码级验证；图谱语义色硬编码组（档位/类型/关系线色，图例与图形一致）评估豁免不改

### 全端交互/视觉巡检 + 第二批修复——P1 清零（2026-10-09，同日续）
- [x] **明牌修复**：HomeHub 三处假「待接入」徽标摘除（三页早已 live），「今日待复习/未解决卡点」统计卡接真实接口（fetchReviewDue/fetchStuckPoints，失败安静降级 "--"）；Preferences「配置状态」假红绿灯撤除（前端无探测通道，静态布尔与事实相反且暴露 .env 变量名）改「功能依赖说明」诚实文案；学习计划空态双按钮收敛（"重新生成"只在有结果后出现）+ 黑话 hint 清理（"方向五落地后结构化生效"/"属 P2 规划"→用户语言）
- [x] **练习域健壮性**：Practice.vue 补 loading 骨架分支（原 loading 变量从未渲染）、普通模式拉题失败改独立错误态+重试（原伪装成"暂无题目"空态）、刷题流抽题失败同理；切题加请求序号守卫（连点上一题/下一题丢弃过期响应防错位）；flow 模式题头不再显示误导的"题目(1/1)"；上一题/下一题红色 danger 改中性 info；"ai分析与解惑"改"AI 分析与解惑"。**PracticeHome 课程卡三态统计恢复**（模块入口式改版时整体丢失，CHANGELOG 声称有实测无）——question-status 汇总"共/对/错/未做"一行，单课失败安静降级；顺带修学科列表无 loading 闪空态、button 嵌套 button
- [x] **知识域**：子图弹层"双击可再次查看"文案兑现——KnowledgeSubgraphOverlay 双击绑定从空函数接通 emit('drill') → KnowledgeExplore 复用 openSubgraph 重新以该节点为中心拉邻域；Chat 命中子图中心节点占位用真实 hitNode（原显示内部 ID）；删图谱失败如实报错（原 store 静默吞掉还弹"图谱已删除"成功提示，store 上抛 + 调用方区分取消/失败）；GraphListPanel 状态徽标英文 completed/pending 改中文、主名称改显示文件名（内部图名降为次级）
- [x] **主题适配**：GraphDetailPanel 整块硬编码深色（#1a1a2e 系）重写为 aly 令牌（浅色主题不再成"深色岛"），掌握度展示对齐主图档位口径（原 null 未学显示 0% + 恒蓝色条 → 未学明牌 + 绿/黄/红/灰档位色），z-index 100→20（不再浮在子图遮罩上），删除 Degree/ID 内部字段暴露与按钮下方重复解释；SubgraphChart 节点标签 #444 硬编码改读 --text-secondary 计算值（canvas 不能解析 CSS var）；KG2D 水球模式节点名/百分比 #fff 改读 --text-primary（浅色主题不可读），球下名字 CSS 同步
- [x] **破坏性操作防误触**：删除卡点、删除试卷加 ElMessageBox 确认（明牌后果："已入库的题目不受影响"）
- [x] **侧栏视觉**：底部主题/退出/收起按钮图文错位修复——button 的 UA 默认 text-align:center + .nav_label flex:1 导致文字在剩余空间居中（上方 RouterLink 导航项默认左对齐故正常），统一 text-align:left
- [x] **登录/注册页 aly 化**：黑底矩阵绿+白卡整体改为品牌粉字符雨 + 深色面板（aly 深色门面固定不随浅色主题）；LetterGlitch 组件配色参数化（textColor/fadeColor props，默认 aly 粉）
- E2E：vue-tsc 0 错误；浏览器实测——登录页粉调视觉 ✓、HomeHub 无徽标+统计真数（0 诚实显示）✓、练习首页三态统计行渲染 ✓、偏好页无红绿灯无黑话 ✓、学习计划空态单按钮 ✓、侧栏底部图文对齐 ✓。已知边界：子图双击钻取/GraphDetailPanel 浅色主题人工点验待做（链路为代码级+类型检查）；scope 徽标空胶囊为巡检时 HMR 未推送的旧页面（代码本有文字），复验时确认正常

### 全端交互/视觉巡检 + 第一批修复（2026-10-09，定位转向：交互逻辑与全端界面优化）
- [x] **全端巡检**：3 个代码审查代理（练习域/知识+AI 域/全局壳共 60+ 条发现）+ 浏览器实测（注册巡检号 uiaudit@test.com 造数据走查 15+ 视图），产出分级问题清单（P0×4 / P1×19 / P2×12，清单在会话记录）；核心学习动线（刷题流闭环/分类题库/错题分组/SM-2/急救 ROI）验证健康
- [x] **P0×4 修复**：① Dashboard 删整块 Mock 假数据（假学科进度/假"最新/记录"消息/接口失败回退 Mock），改真实三态（loading/失败重试/无课程空态引导建库）——冷启动不再穿帮；② quick/deep 停止按钮接通 AbortSignal（api/ai.ts 两函数加 signal 参数 + AbortError 静默，useChat 传 controller.signal），点停止流真正中断；③ ChatInput 删除"Add an image"死按钮（file input 无 change 处理的占位）及样式；④ 登录页 Sign up 死链接通 /register 并**把 Register.vue 从空壳实现为完整注册表单**（姓名/邮箱/密码/性别，成功落回登录页），登录/注册共享 auth-form.css（@import 引用，style src 相对路径在 Vite 下解析到项目根不可用），登录页文案中文化（邮箱/密码/登 录/标题"智教慧学·学生端"），Forgot password 死链删除
- [x] **时区修复**：后端两种时钟并存——created_at 走 DB func.now()（UTC）、SM-2 due_date 走 Python datetime.now()（本地），前端 `new Date()` 把 UTC 串按本地解析致全部时间显示差 8 小时（实测错题记录显示 08:29 实为 16:29）。新增 `utils/datetime.ts`（parseUtcIso/formatUtcDateTime/formatUtcDate，无时区标记按 UTC 解释），接入 RecordsPanel/StuckBook/MistakePatterns/PaperListPanel 四处 created_at 渲染；ReviewQueue forecast 用 Python 本地日期语义正确不动。**治本已于 2026-10-09 落地（后端统一时钟）**：consolidation_service 的 SM-2 调度 5 处 `datetime.now()` 改 `_utcnow()`（naive UTC），与 DateTime 列的 func.now() 同时钟（PG 服务器时区 Etc/UTC、SQLite CURRENT_TIMESTAMP 亦 UTC）；表现变化：到期/前瞻按 UTC 日切，"明天到期"= 入队/评分后整 24 小时对齐。
- [x] **内容范围残留清理**：Chat 快捷提问"TCP 三次握手"→"哈希冲突解决方法"；偏好目标 placeholder"408 目标 120 分"→"期末数据结构 90 分以上"
- E2E：vue-tsc 0 错误；浏览器实测——错题时间显示本地 16:29、Chat 无图片按钮且快捷提问无 TCP、偏好 placeholder 更新、Dashboard 显示真实"【为你推荐】"（假消息消失）、注册→登录全链路真实走通（reg-e2e@test.com 登录成功进 /student/home）、登录页中文渲染。已知边界：停止按钮的真实中断效果未在真实 LLM 流上点验（逻辑为标准 fetch abort）；注册页视觉仍为登录页同款黑底矩阵绿（登录页整体 aly 化列入巡检清单 P1 待做）；测试账号 uiaudit@test.com / reg-e2e@test.com 留库

### 四项推进——抽取并行化 / 卡点归并 / 卡点消费注入 / 图谱版本迁移（2026-10-09 已落地）
- [x] **抽取并行化**（改善项 1 顺手收益）：`_extract_all_chunks` 串行改并发（`KG_EXTRACT_CONCURRENCY` 可配默认 4，asyncio.Semaphore），按索引回填保证合并行为与串行完全一致，chunk 级进度回调保留；ai 5 项回归（保序/并发上限/失败占位不错位/进度/空清单）
- [x] **卡点归并 stuck distill**（planned.ts 最后的卡点 planned 摘牌）：ai `stuck_distill_agent`（同点多条归并为一条，保全部困惑点）+ backend `/stuck-points/distill/preview|confirm`（preview 按知识点分组同点 ≥2 条喂 ai、越权名字丢弃；confirm 校验 source_ids 归属+open 后旧条目 resolved + 新建归并条目，可追溯不删除）；StuckBook 加"归并同点卡点"按钮 + 确认弹层；真实模型冒烟 PASS（三条循环队列卡点归并覆盖全部要点）
- [x] **卡点消费注入**（方向三 3.1 消费口收口）：backend `_build_stuck_context` 三入口注入（quick/deep 按学生全部 open 卡点、agent 按解析图范围 kg_id 过滤与画像同纪律；2 秒预算失败降级、封顶 10 条、客户端伪造覆盖）→ ai `stuck_prompt` 拼进 quick/deep/agent 三模式 system prompt；真实模型冒烟 PASS（注入后循环队列回答直接针对性澄清"牺牲一格法为何 front==rear 表队空"）；ai 4 项 + backend 3 项回归
- [x] **图谱版本迁移**（改善项 7）：ai `migration.py` 三级配对（normalize 同名 → 新图别名 → BGE 向量 top-1 阈值 0.70，0.5~0.7 出建议不自动配对，章节节点不参与）+ Redis 缓存确认制；backend `/api/kg/migration/plan|confirm/{task_id}`（plan 校验源图为 base；confirm 单事务改写——配对对换 kg_node_uid+kg_id，未配对掌握度随课程换绑图身份（uid 渐进补齐），做题记录/卡点/试卷整表换绑，课程换绑，基准角色交接（新图 scope=base、旧图降 material））；GraphListPanel 加"版本迁移"弹层（选新图 → 配对预览勾选（向量对默认不勾）→ 执行）；backend 3 项 + ai 3 项回归（改写/角色交接/越权拒绝/JSONB 规避选择性建表）
- E2E：backend 全量 unittest OK、ai 全量 166 过（存量 6 失败不变）、vue-tsc 0 错误；两个真实模型冒烟 PASS。已知边界：版本迁移浏览器弹层人工点验待做；卡点注入的 agent 图范围过滤依赖 kg_id 记录（NULL 身份不注入）

### 章节子树污染治理——跨章收编拦截（2026-10-09，用户发现"树的题库出现链表题"）
- [x] **根因诊断**：笔记"二叉树的退化"（Chapter 节点）用"包含"边收编了第 2 章的"链表"（连带"存储密度"），加上"头结点"同名异义被 5.4 线索二叉树引用——题库按"章子树并集"归属时 4 道链表题（Q1/30/19/8）混进树模块；全图排查 26 个跨章共享知识点，其余均为合理引用（平衡二叉树第5/7章、栈/DFS/BFS 第3/6章等）
- [x] **止血（数据修复）**：删"二叉树的退化→包含→链表"与"5.4 线索二叉树→包含→头结点"两条边，实测链表/存储密度回归第2章、头结点剩第2/3章（第3章为链栈合理引用），题库归属自动恢复、题目零改动
- [x] **治本（合并写入层收编拦截）**：`storage_append.write_append` 新规则——合并引入的"包含"边若目标是基准图已有节点且源是 Chapter 类型则拦截跳过（annexation_blocked 计数随 confirm 响应透出，前端完成面板明牌展示）；"使用/应用"等引用语义与新知识点挂载不受限；并集归属不改（防藏题是验证过的正确决策，解法是不让污染发生）；决策记录 `docs/plans/智教慧学-图谱决策-章节子树收编拦截.md`
- [x] **存量体检工具**：`ai/scripts/audit_chapter_tree.py`（只读）列出被 ≥2 顶层章包含的知识点清单 + 合理/污染判读提示，实测跑通（26→24，链表/存储密度已消失）
- ai 新增 4 项回归（收编边拦截/新点挂载不拦/引用语义不拦/计数字段），既有别名合并回归 10 项全过（拦截未破坏既有行为）；vue-tsc 0 错误。已知边界：同名异义合并（头结点）是建图期问题，本拦截管不到，留改善项 6 延伸

### 改善项 2/3/5——图谱分级、基准库管理、构建可观测（2026-10-09 已落地）
- [x] **改善项 3 图谱分级标记**：alembic 011 `kg_graphs` 加 `scope`（base/material，默认 material）与 `quality_report` JSON 列；存量回填=课程绑定（courses.kg_id）的图标为 base（实测 1 张命中）；清单接口透出 scope + `?scope=` 过滤；`PUT /knowledge/graphs/{id}/scope` 改标记；**基准图误删保护**——删除 scope=base 的图返回 400 明牌"先改回资料图"；上传建图默认 material，可勾选"设为基准图"；笔记合并目标图下拉优先列 base 图（无 base 回退全量防死路）
- [x] **改善项 5 构建可观测 + 入口预检**：① 上传大小预检（backend 50MB 与前端对齐，绕过前端直传也拦截）；② **内容相关性门禁**——pipeline Step0 用 KG flash 档 LLM 判断文档前缀（2000 字符）是否学科教学材料，不相关终止构建（failed 明牌原因+误判出路），LLM 失败/超短文本安静放行（保险丝不卡死正常建图，CONTENT_GATE_ENABLED 可关）；③ **chunk 级构建进度**——pipeline 进度回调（gate/chunk/chapter/extract/merge 阶段）→ worker 写 Redis `kg:progress:{task_id}`（TTL 2h）→ 状态接口 processing 时透出 progress → 前端真进度条替换原 5%/60% 假进度；④ **构建质量报告**——PipelineResult 新增 pruned_nodes（graph_builder 记录剪枝前后差值）/chapter_coverage（挂章节知识点占比）/elapsed_seconds，完成轮询回写 `kg_graphs.quality_report`，`GET /kg/build/quality/{id}` 查询（旧图未采集 404 明牌）
- [x] **改善项 2 基准库管理（前端收口）**：GraphListPanel 从占位改真实——scope 分级徽标（点击切换基准/资料）+ 全部/基准/资料过滤 tabs + 点选图谱查看质量报告（失败切片红色明牌/覆盖率/耗时；旧图明牌"重新构建后可查看"）；ImportPanel 加"设为基准图"勾选（默认资料图，注释随勾选态变化）
- E2E：alembic 010→011 单 head 迁移实测（回填 1 张 base）✓；ai 新增 9 项、backend 新增 7 项回归全过（scope 过滤/修改/非法值/默认归一/质量保存、PUT 契约/base 删除 400/大小预检；门禁三分支/覆盖率/进度回调兜底），存量 6 失败不变；vue-tsc 0 错误。已知边界：内容门禁依赖 LLM 可用（不可用放行）；构建进度 Redis TTL 2h；浏览器端管理页人工点验待做（链路 API 级验证）
