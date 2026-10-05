# 更新日志

格式参照 Keep a Changelog；每条对应一次功能/修复合并，同一版本内追加。
类型：Added（新增）/ Changed（变更）/ Fixed（修复）/ Removed（移除）。

## [0.1.0] - 2026-10-04

### Added
- B 掌握度批量契约补强（2026-10-05）：沿用现有接口与账本，新增 node_states（图 ID、UID、作答/答对次数、更新时间及染色档位）；要求学生登录，显式空名单返回空结果，零作答手工行不误判为已评估；新增后端自动化回归测试，无新增业务表。
- 图谱节点稳定 UID 体系（2026-10-05，改善项 6/7 地基）：节点首次入图生成 uuid4 存 AGE `n.uid`（追加合并时 uid 以基准图为准，身份延续），`/kg/graph/data|search|neighbors` 全部透出 uid；`questions`/`student_knowledge_mastery` 加 `kg_node_uid` 双写列（alembic 004，名字仍是现行挂接主键，uid 供重建/别名迁移锚定）；做题闭环双写（题库 uid → 掌握度落库，缺值渐进补齐）；存量回填脚本 `ai/scripts/backfill_node_uid.py`（AGE 318 节点）与 `local-run/backfill_kg_node_uid.sql`（32 题按名回填）；名字挂接纪律入 AGENTS.md 红线 6。E2E：图数据 318/318 带 uid、search/做题双写与既有 uid 一致
- 知识点关联子图视图（2026-10-05）：图谱页双击知识点弹出以它为中心的 1-hop 关联子图——ai 新增 `GET /kg/graph/neighbors`（基于全图快照 Python 层提取，含邻居间内部边，邻居超 40 按全图度数择优），backend 网关透传，前端新增 KnowledgeSubgraphOverlay 弹层复用 KG2D 组件与掌握度档位染色（Esc 关闭）；补齐"层级钻取到知识点即断"的导航断点。E2E：二叉树 33 邻居/34 节点/112 边、头结点 7 邻居，404 与网关链路验证通过
- P0 个性化前两项落地（2026-10-05）：① 掌握度批量接口 `POST /api/learning/mastery/batch`（节点名列表 → 掌握度 0~1 + 做题次数，仅含有记录节点，"未学"与"0 分"靠是否在返回中区分）；② 图谱按掌握度染色——`GET /kg/graph/data?with_mastery=true` 按图绑定课程合入节点掌握度（知识点=直查值、章/节=层级平均，未绑课程安静降级），前端水球染色升级为掌握档位色（绿≥70%/黄 30~70%/红<30%/灰=未学），顶层章视图同样染色，图例加档位说明（明牌），知识点层新增"只看薄弱"过滤器，masteryMap 数据源从层级树切换为图数据合入（省一次全图拉取）。E2E：318 节点 13 个有值 / 305 个未学，批量接口全量与过滤模式验证通过
- 数据结构课程与首批题库落地（2026-10-05）：新增 `local-run/seed_questions_ch2_ch3.sql` 一键灌题脚本——课程「数据结构」kg_id 自动对齐 completed 基准图，32 题覆盖第 2 章线性表（链表重点）与第 3 章栈和队列：单选 15 / 多选 3 / 判断 6 / 填空 5 / 简答 3，难度 1~5 金字塔分布；kg_node_name 全部严格挂接基准图真实知识点节点（23 个，SQL 校验 0 未命中）；判分格式与前端渲染约定对齐（判断题 true_false + 英文 true/false、填空英文逗号分空、多选排序归一化、简答走 LLM 评分）。E2E：四种题型判分正确、掌握度按节点落账（对 5 错 0）、错题首错标记正常
- BGE 嵌入服务轻量化部署 + 追加合并向量挂载兜底（2026-10-05）：新增 `local-run/bge_service/` 轻量容器（CPU 推理，OpenAI 兼容 /v1/embeddings），compose 服务 bge-embed(:8010)，模型 **bge-small-zh-v1.5**（512 维，95MB，本地文件挂载）；embedding 模型名/维度配置化（BGE_M3_MODEL_NAME / BGE_M3_DIM）；Reranker 砍除（RAG 第三阶段自动降级，客户端保留）。追加合并的浮动章节根按 BGE 语义相似度挂到最相似基准章节（阈值 0.45 实测校准，低阈值/服务不可用回退基准根章节），E2E 验证：哈希/遍历/最短路径三份笔记分别以 0.65/0.53/0.73 相似度命中 7.4/5.3/6.5 节，顶层章保持唯一
- 知识图谱追加合并落地（改善项 1，借鉴 LightRAG，2026-10-05）：新增 `POST /kg/merge/upload`（抽取后与基准图做差集出合并预览）、`/kg/merge/preview|confirm|discard`；同名节点 MERGE upsert + 描述去重融合追加（类型以基准图为准），同名同关系边跳过；新增 ai `kg_pipeline/storage_append.py` 读写层；前端「知识库→笔记合并」页从界面先行转为真实流程。E2E：binary_tree.md 并入基准图（260→284 节点，合并增强 9 / 新建 24 / 新边 103 / 重复跳过 5）
- 追加合并层级兜底（2026-10-05）：笔记自带章节树与基准章节不同名时其根会浮为顶层章（树根同名合并会丢失 Chapter 身份）——写入层自动把浮动章节根挂到基准根章节下（降级规则，正解为 BGE 向量挂载）；E2E：排序笔记并入后顶层章保持唯一
- 数据结构基准图谱建成（2026-10-05）：新增原创 8 章教材讲义 `corpus/数据结构教材.md`（按严蔚敏版章节体系，47 节），经 KG 流水线建图 260 知识点节点 / 770 边 / 57 章节，质量抽检通过
- 文档体系：AGENTS.md（AI 会话入口）、docs/STATUS.md（活状态）、需求文档、技术文档、测试文档
- git 仓库初始化（main，首次提交含全部源码与离线包说明）
- GitHub 远程仓库落地：alyyyyy2094/zhihuijiaoxue（私有），main 全部历史已推送

### Changed
- 新增图谱治理决策记录《图谱决策-类型软兼容与边型归一化》（2026-10-05）：核实合并链路无类型校验（名字匹配 + 类型以基准图为准），类型摇摆不影响合并成败，约束改善项 6 按"向量相似度为主、类型软兼容组为辅"设计、抽取 prompt 补类型锚点；核验词表内同义对（包含↔组成部分/使用↔基于/依赖↔前提）对现有消费方（层级解析/RAG 融合）零影响，边归一化决策挂到 P2 前置补漏随消费方定义方向语义
- 文档全面同步 BGE 轻量化部署（2026-10-05）：部署指南补 BGE 环境变量清单与绿点预期、测试文档修正配置状态预期并新增笔记合并验证步骤、技术文档配置表与 RAG 阶段描述更新（512 维/Stage3 降级）、README 环境变量清单同步
- 提示词学科口径收窄为数据结构：清理 7 个文件共 9 处写死的 408/数据库原理表述（对话 quick/deep/Agent 三模式、学习分析、简答题评分、题目分析、学习规划、read_document 检索示例词），实际范围比 STATUS 原记录多 3 处
- 开发状态转多人协作（协作者已加入 GitHub 仓库；产品定位不变）：AGENTS.md Git 规范强化为「main 只进 PR」并补 alembic/planned.ts/db_dump 高冲突文件协作约定；STATUS.md 记录决定、勾掉「邀请协作者」待办并修正版本行
- 新增 docs/协作流程图.md：日常开发拉取/推送/PR 合并全流程图（Mermaid）+ 命令速查；AGENTS.md 文档索引同步
- 产品内容范围由"408 考研 + 数据库原理"收窄为**只做数据结构**（代码中提示词/数据清理为待办，见 docs/STATUS.md）
- docs/plans/ 设计文档清除参赛相关叙述（答辩/评委字样），技术内容不变

### Fixed
- 图谱顶层章隐身修复（2026-10-05）：水球渲染改对章/知识点统一生效时，水球叠加层仍残留"跳过 Chapter 节点"的旧逻辑——章节点被透明化却永远不画水球，顶层章视图（仅 1 个根章）整画布空白；删除该跳过使两类节点统一水球化（浏览器端到端验证：顶层章/章节视图/知识点层均正常渲染）
- 笔记合并自环边致掌握度层级树爆栈修复（2026-10-05）：追加合并写入层漏剔除自环（主建图路径有剔除），同名知识点挂同名章节时产生"节点包含自身"边，mastery/hierarchy 建树无限递归爆栈且被 try/except 静默吞掉——已清存量 9 条自环、`storage_append` 写入跳过自环（与主路径同规格）、mastery 建树加 on_path 防环兜底
- 知识图谱 2D 视图性能与清晰度修复（2026-10-05）：画布固定 2x 像素渲染（Windows 125%/150% 显示缩放下不再发糊）；边缘/水球叠加层的 requestAnimationFrame 循环加坐标指纹脏检查，布局静止约 0.75s 自动停帧、拖拽缩放（graphRoam）自动唤醒——消除常驻 60fps 空转导致的卡顿
- 图谱可视化空白修复（2026-10-05）：LLM 抽取与跨章节同名合并产生的自环边（7 条）及"节包含根"环边会令前端顶层章判定为空，已清除存量坏边并在 pipeline 写库前统一剔除自环
- 建图链路三处修复（2026-10-05）：上传临时目录被系统清理时自动创建；backend→ai 本机转发全部绕过系统代理（trust_env=False，修复 Windows 系统代理劫持导致的 502）；KG 写库对 LLM 抽取的 None 描述字段兜底为空串

### Removed
- 参赛版文档归档至 docs/history/：PRD.md、主要思路.docx、赛事通知、architecture-diagram.html
- 删除过时的 docs/sql/001_create_tables.sql（含已废弃教师表，建表以 alembic 迁移为准）
- 删除 离线包说明.md：分发统一走 git + 部署指南，离线包路线废止
- 删除 docs/history/ 归档目录（PRD、主要思路等）及各文档中的参赛作品相关叙述
- 删除 eval/ 参赛时期评测脚本、数据与报告
- 删除历史占位与死代码：GNN 模块（api/gnn、engines/gnn、scripts/train_gnn）、graphrag 占位引擎、kg_extract/build_kg 占位任务、frontend/tree.json（第三方组件库缓存）
- 清理教师端遗留：teacher 登录分支、班级字段与展示（Dashboard/auth store/API 类型）、ChromaDB 配置、相关注释
- 删除全部占位路由（learning 4 个、practice 2 个、knowledge 3 个、ai_gateway /recommend、ai /rag/query）与空壳文件（models/schemas/services 的 knowledge、schemas/gnn）
