# STATUS — 项目当前状态

> 每次任务收尾必须更新本文件。保持 ≤100 行，长了说明该把完成的内容沉到其他文档里。
> 更新日期：2026-10-06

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

### 数据结构范围落地（优先）
- [x] 清理代码中写死的 408/数据库表述（2026-10-04 完成：7 文件 9 处——chat.py quick+deep、orchestrator、stu_analysis、qa_score、question_analysis、learning_plan、read_document 示例词；实际范围比原记录多 3 处）
- [ ] 题库/课程数据收敛为数据结构单科——**部分完成（2026-10-05）**：课程「数据结构」已建（kg_id 对齐基准图），首批 32 题经 `local-run/seed_questions_ch2_ch3.sql` 灌入（第 2 章链表 + 第 3 章栈队列重点，单选 15/多选 3/判断 6/填空 5/简答 3，难度 1~5，kg_node_name 全部严格挂接基准图节点、校验 0 未命中；做题闭环 E2E 四题型判分/掌握度落账/首错标记均正常）；其余章节题目待补
- [x] 数据结构基准图谱已建成（2026-10-05）：语料为原创 8 章教材讲义 `corpus/数据结构教材.md`（按严版章节体系），经 KG 流水线产出 **260 知识点节点 / 763 边 / 57 章节节点**，质量抽检通过（类型全在 6 类白名单、关系全落在词表、无垃圾节点）；LLM 抽取与跨章节同名合并会产生自环边破坏前端章节层级，已在 pipeline 写库前统一剔除（存量自环已清）；document_chunks=0 属预期——BGE-M3 未部署，向量切片待部署后补

### 个性化落地（按 docs/plans/智教慧学-个性化落地方案.md 的 P0→P1→P2 推进）
- [ ] P0：回答深度自适应——B 已接 Agent 画像与 search_kg 标注（2026-10-05，本地分支，18 项测试通过）；服务端按登录学生/所选教材查已有账本，冷启动/查询失败降级；真实模型双账号回答对比及浏览器明牌验收待做，quick/deep 尚未接入。
- [x] P0：掌握度批量接口 **已落地（2026-10-05）**——`POST /api/learning/mastery/batch`（节点名列表→掌握度 0~1 + 做题次数；仅含有记录节点，"未学"与"0 分"靠是否在返回中区分）
- [x] B：批量掌握度契约补强（2026-10-05，本地分支）：强制学生登录，空名单返回空结果，零作答行不算已评估；新增 node_states 透出 UID/图 ID/答对次数/档位，沿用现有账本及染色阈值；自动化测试覆盖 SQL 隔离与接口，完整三服务联调待验证。
- [x] P0：图谱按掌握度染色 **已落地（2026-10-05）**——`GET /kg/graph/data?with_mastery=true` 按图绑定课程合入节点掌握度（知识点=直查值、章/节=层级平均，图未绑课程安静降级）；前端水球染色从"类型色"升级为"掌握档位色"（绿≥70%/黄 30~70%/红<30%/灰=未学），顶层章视图同样染色，图例新增档位说明（明牌），知识点层新增"只看薄弱"过滤器；前端 masteryMap 数据源从层级树接口切换为图数据合入（省一次全图拉取）
- [ ] P1：卡点本 / SM-2 复习队列 / 错题共性 / 加权抽题（**前端页面已铺好**，见下）
- [x] B：错题客观汇总后端已实现（本地分支）：GET /api/mistakes/patterns 按登录学生、课程/图谱/知识点汇总当前不同错题数、题型分布、记录创建时间；重复行取最新 ID，重做答对不算当前错题。2026-10-06 重跑22项回归通过；独立 PostgreSQL 库及8008代理 HTTP 验收通过（双账号隔离、错答→改对、名单语义）。前端页面接入和具体误区归纳待做。
- [x] B：非LLM独立库联调脚本入库（2026-10-06）：`backend/tests/integration_learning_http.py`，显式确认隔离库后运行；只使用原创测试题和新验收账号。运行说明/边界见 `B非LLM联调验收.md`；代理通过不代表页面闭环，AGE/Redis/迁移/真实模型未验收。
- [x] 图谱探索增强：知识点关联子图 **已落地（2026-10-05）**——双击知识点弹出以它为中心的 1-hop 邻域子图（`GET /kg/graph/neighbors`，含邻居间内部边，邻居超 40 按全图度数择优），复用 KG2D 组件与掌握度档位染色，Esc/按钮关闭；解决"知识点无法像章节一样钻取"的导航断点（层级到知识点为止，关联靠邻域图表达）
- [x] 前置：改善项 1（图谱追加合并）**已落地（2026-10-05）**——`POST /kg/merge/upload` → 抽取 → 差集预览（pending_confirm）→ 确认后 MERGE upsert 落库（同名节点描述融合追加、同名同关系边跳过），前端"知识库→笔记合并"页接通。**向量挂载兜底已实装**（bge-small-zh）：笔记自带章节树与基准章节不同名时，浮动章节根按语义相似度挂到最相似基准章节（阈值 0.45，实测 0.65/0.73/0.81 级别命中正确章节），服务不可用或低于阈值回退基准根章节。未做：LLM 描述融合摘要、别名归并

### 基础设施
- [x] 建 GitHub 远程仓库并推送 main：**alyyyyy2094/zhihuijiaoxue**（私有；本机 git 已配置 github.com 专用代理 `http.https://github.com/.proxy=127.0.0.1:7892`，代理换端口需同步更新；gh CLI 已登录）
- [ ] learning_plan 死维度剥离：teacher_opinion（ai 两文件 + 前端两文件，权重 4→3）
- [x] **节点稳定 UID 引入（2026-10-05，改善项 6/7 地基）**：AGE 节点 `n.uid`（uuid4，首次入图生成，合并以基准图为准）→ 全部查询接口透出 → `questions`/`student_knowledge_mastery` 加 `kg_node_uid` 双写列（alembic 004，名字仍是现行主键）；存量已回填（AGE 318 节点 + 32 题）；名字挂接纪律入 AGENTS.md 红线 6，决策记录见 docs/plans/智教慧学-图谱决策-节点稳定UID与名字挂接纪律.md
- [ ] alembic 新增迁移 drop 教师端遗留表（teachers/teacher_class/teacher_course/classes），随后重新导出 db_dump（**注意：2026-10-04 图谱数据已清空，db_dump.sql 里的旧图谱视为废弃；重导出前不要还原 dump，否则旧图会回来**）
- [x] 邀请协作者（GitHub 仓库页 Settings → Collaborators）——已加入，开发按多人协作纪律执行
- [x] **部署 BGE 嵌入服务（2026-10-05 完成，轻量方案）**：自建轻量容器（`local-run/bge_service/`，CPU 推理），compose 服务 `bge-embed`(:8010, OpenAI 兼容 /v1/embeddings)，模型 **bge-small-zh-v1.5**（512 维，仅 95MB，本地文件挂载离线可用）；客户端模型名/维度已配置化（BGE_M3_MODEL_NAME / BGE_M3_DIM）。Reranker 已砍（RAG 第三阶段自动降级，客户端保留待未来重启）；模型主文件下载易断，推荐 `curl -C -` 断点续传（见部署指南 2.1 节）。向量挂载阈值按新模型实测校准为 0.45（相关 0.53~0.73 / 无关 0.38~0.41）
- [ ] OCR(MinerU) 服务部署（未部署时 PDF/图片建图降级，Preferences 页可见状态）

## 界面先行、后端待接入（前端已铺 UI，用 demo 数据 + "待接入"徽标）

卡点本（StuckBook）、今日复习 SM-2（ReviewQueue）、错题共性（MistakePatterns）、偏好设置（Preferences）。接口契约已在 `frontend/src/api/planned.ts` 登记（status: planned）。

## 已知问题 / 技术债

1. 每日画像/每日一题定时任务未实现
2. quick 对话定义了 `quick_profile()` 但实际用 `deepseek_profile()`（`ai/app/api/chat.py`）
3. 部分学生接口可选认证且回退用户 ID 1（`backend/app/core/deps.py`）
4. RAG 图信号融合只查默认第一张图（`ai/app/engines/rag/pipeline.py` `resolve_default_graph`），多图语义不一致
5. 删图谱时 AGE 清图是尽力而为，失败仅告警，可能留孤儿图（`backend/app/api/knowledge.py`）
6. AGE Cypher 用 f-string 拼接（有转义非参数化）；`mastery_service.py:27` 存在 GBK 乱码补丁 `"鍖呭惈"`
7. `.env` 中 MCP_SERVER_URLS 指向内网地址，换环境即失效；模型 Key 当前为空（AI 功能不可用，其余正常）
8. backend 已新增 B 掌握度契约/记账测试，其他业务与 frontend 自动化覆盖仍待补；alembic 迁移会建 teachers 等遗留表（历史不追溯）
9. ai 存量 6 个单元测试失败（test_pruning / test_kg_hierarchical / test_cross_chapter_cap，stash 对照确认与 2026-10-04 提示词清理无关），待排查；本地 ai venv 缺 pytest，已在 requirements.txt 显式补声明
10. ~~掌握度层级树遇自环"包含"边递归爆栈~~（2026-10-05 已修）：笔记合并写入层漏剔除自环（主建图路径有剔除、追加合并路径没有），致 mastery/hierarchy 无限递归爆栈且被 try/except 静默吞掉——已清存量 9 条自环、storage_append 写入跳过自环、mastery 建树加 on_path 防环兜底

## 下一步建议顺序

## 下一步建议顺序

P0 收尾：回答深度自适应（读者画像注入 + search_kg 掌握度标注，批量接口已就绪）→ 题库其余章节补题 → P1 巩固闭环后端 → 改善项 1 后续（别名归并、LLM 描述融合摘要）
