# 知识图谱边基线数据包（2026-11-29）

> 类型：审计附件 | 状态：AI 子 Agent 完成 124 条复核/裁决；84 条证据复核、结构异常修复、边合同 v2 分层与 27 张事实卡已写入；真人/教师审校仍未完成 | 创建：2026-11-29 | 更新：2026-12-01 | 负责人：项目维护者
> 关联：[基线抽样说明](../知识图谱边基线抽样-2026-11-29.md) · [修复计划](../../plans/一人一课-知识图谱可信地基修复计划-2026-11-29.md) · [标注指南](labeling-guide.md)
> 边界：只读抽样与标注材料；不修改图谱、业务表或教学账本。

## 文件

| 文件 | 用途 |
|---|---|
| `frame.csv` | 第 5～8 章概念—概念边抽样框，192 条 |
| `sample.csv` | 按关系分层的 124 条样本 |
| `sample-with-evidence.csv` | 样本 + 教材切片命中 + 笔记章节重叠 |
| `annotator-A.md` | AI 预标 A（124 条已填；待人工复核） |
| `result-annotator-A.md` | AI 预标结果：总体/按关系/错误类型/下一步（不是真人基线） |
| `dependency-overrides-2026-11-30.json` | 依赖/前提的种子判定表（供校验器使用） |
| `dependency-review-2026-11-30.json` | 校验器输出的执行前全量机器清单 |
| `dependency-review-after-2026-11-30.json` | 第一批复验：37 依赖 + 2 前提，0 fix/delete，13 uncertain |
| `dependency-uncertain-decisions-2026-11-30.json` | 13 条 uncertain 的最终人工裁决 |
| `dependency-uncertain-fix-log-2026-11-30.json` | 13 条裁决执行日志 |
| `dependency-review-after-uncertain-2026-11-30.json` | 第二批复验：26 依赖 + 0 前提，0 uncertain |
| `kg-integrity-after-contract-2026-11-30.json` | 边合同回填后的结构审计 |
| `core-prerequisites-2026-11-30.json` | 23 条核心先修补边 + 26 条已有依赖证据 |
| `core-prerequisites-apply-2026-11-30.json` | 核心先修/证据执行日志 |
| `dependency-review-after-core-2026-11-30.json` | 补边后语义清单：49 依赖全部 keep |
| `kg-integrity-after-core-2026-11-30.json` | 补边后结构审计：800 边、49 依赖、49/190 证据 |
| `semantic-evidence-backfill-2026-11-30.json` | 自动补 84 条语义边证据的逐条窗口 |
| `kg-integrity-after-evidence-2026-11-30.json` | 补证据后结构审计：133/190 证据、三态 known 40/unknown 220/none 8 |
| `fact-cards-pilot-2026-11-30.json` | 5 个试点概念的历史事实卡数据（引文为改写版，保留作历史记录） |
| `fact-cards-apply-2026-11-30.json` | 5 张试点事实卡写入 AGE 的执行日志 |
| `fact-cards-core-2026-11-30.json` | 15 张核心事实卡（逐字教材引文 + `review_status=unreviewed`） |
| `fact-cards-core-2026-11-30-apply.json` | 15 张核心事实卡写入 AGE 的执行日志 |
| `annotator-B-subagent-2026-12-01.md` | 124 条独立 AI 子 Agent 复核（不是真人） |
| `annotator-final-subagent-2026-12-01.json` / `result-final-subagent-2026-12-01.md` | 124 条 A/B 不一致的 AI 子 Agent 裁决与最终统计 |
| `edge-review-part1/2-subagent-2026-12-01.json` | 84 条自动证据的子 Agent 复核决策 |
| `edge-review-*-apply-2026-12-01.json` | 证据/结构修复的 before/after 执行日志 |
| `structural-edge-review-subagent-2026-12-01.json` | 8 条方向异常、2 组反向、6 条启发式反向、8 条分类伪装的裁决（已应用版为幂等 keep/uncertain，另存 `structural-edge-review-applied-decisions-2026-12-01.json`） |
| `fact-cards-p0-2026-12-01.json` / `fact-cards-p0-2026-12-01-apply.json` | 新增 5 张事实卡（顺序表/单链表/栈/队列/二叉树遍历）与写入日志，合计 20 张 |
| `kg-integrity-after-p0-final-2026-12-01.json` | P0 执行后的最终只读审计：362 节点 / 778 边 |
| `primary-section-final-2026-12-01.json` | `primary_section_uid`/`chapter_kind` 回填结果（343/362 有主归属） |
| `dependency-fix-log-2026-11-30.json` | 依赖边修复执行日志（逐条旧边/新边/删除创建数） |
| `node-types-p1-2026-12-01.json` / `node-type-migration-apply-20261201.json` | P1 历史 Chapter 概念节点类型迁移决策与执行日志 |
| `edge-evidence-p1-2026-12-01.json` / `edge-evidence-p1-apply-20261201.json` | P1 10 条语义边补证据/改目标决策与执行日志 |
| `prereq-batch-p1-2026-12-01.json` / `prereq-batch-p1-apply-20261201.json` | P1 12 条核心先修补边决策与执行日志 |
| `primary-overrides-p1-2026-12-01.json` / `primary-overrides-p1-apply-20261201.json` | P1 5 个知识点主归属修正决策与执行日志 |
| `edge-layer-migration-apply-20261201.json` | P1 778 条边 backbone/fact/pedagogy 分层迁移日志 |
| `fact-cards-p1-2026-12-01.json` / `fact-cards-p1-2026-12-01-apply.json` | 新增 7 张事实卡（哈夫曼树/线索二叉树/邻接表/希尔排序/基数排序/关键路径/并查集），合计 27 张 |
| `kg-integrity-after-p1-2026-12-01.json` / `.md` | P1 后的最终只读审计：362 节点 / 790 边 |
| `rag-hub-eval-gain0-20261201.*` / `rag-hub-eval-gain03-20261201.*` | 27 概念事实卡弱标签的 RAG 度增益/枢纽惩罚评估 |
| `prereq-batch-p1b-2026-12-01.json` / `prereq-batch-p1b-apply-20261201.json` | P1 追加 13 条核心先修决策与执行日志 |
| `edge-relation-fix-p1b-2026-12-01.json` / `edge-relation-fix-p1b-apply-20261201.json` | 2 条无直接证据旧关系改挂（拓扑排序→队列、Dijkstra→堆） |
| `primary-overrides-p1b-2026-12-01.json` / `primary-overrides-p1b-apply-20261201.json` | 十字链表主归属修正（4.2→6.2） |
| `rag-hub-eval-p1b-20261201.*` | 枢纽惩罚 + 10/20/40% 删边降级评估 |
| `kg-integrity-after-p1b-2026-12-01.json` / `.md` | P1 追加批次后的只读审计：362 节点 / 803 边 |
| `pedagogy-review-2026-12-01.json/.md` / `pedagogy-promote-2026-12-01*.json` | 81 条 pedagogy 复核清单与 65 条升 fact 决策/日志 |
| `prereq-batch-p1c-2026-12-01.json` / `-apply.json` | P1c 新增 22 条核心先修决策与执行日志 |
| `primary-overrides-p1c-2026-12-01.json` / `-apply.json` | Kruskal 主归属修正（5.7→6.4） |
| `primary-overrides-p1c-chapters-2026-12-01.json` / `-apply.json` | 4 个 unattached 主题补规范主归属 |
| `node-types-p1c-2026-12-01.json` / `node-types-p1c-apply-20261201.json` | 4 个 unattached 主题转 Concept |
| `anchor-role-migration-*.json` | 539 条 `包含` 边 anchor_role 迁移日志 |
| `pedagogy-delete-2026-12-01.json` / `-apply.json` | 16 条无证据/证据不足 pedagogy 边移出 base |
| `node-types-p1c-sections-2026-12-01.json` / `-apply.json` | 26 个非规范 section 转 Concept |
| `delete-notes-p1c-2026-12-01.json` / `-apply.json` | 4 个用户笔记/结语节点移出 base |
| `prereq-batch-p1d`～`p1i-*.json` / `-apply.json` | 逐章可信补齐批次：207 条 reviewed 先修 |
| `node-roles-p1i-2026-12-01.json` / `-apply.json` | 44 个别名/伞概念/外部扩展节点角色 |
| `kg-integrity-after-p1i-2026-12-01.json` / `.md` | P1d～P1i 后最终只读审计：358 节点 / 941 边、unknown 0 |
| [依赖边修复执行记录](../依赖边修复执行记录-2026-11-30.md) | 执行前后统计、残留 uncertain 与回滚边界 |
| [依赖边证据抽检](../依赖边证据抽检-AI复核-2026-11-30.md) | AI 抽检 20 条自动证据、84 条初筛与 57 条空证据清单 |
| [事实卡复核](../事实卡复核-AI-2026-11-30.md) | 15 张事实卡逐张 AI 复核（pass 11/fix 4） |
| [内容勘误](../内容勘误-折半查找判定树-2026-11-30.md) | 折半查找判定树“完全二叉树”源句修正 |
| `pilot-30.csv` | 30 条 pilot，覆盖 9 类关系、4 章 |
| `pilot-annotator-A.md` / `pilot-annotator-B.md` | pilot 人工空白表（本轮未使用） |
| `pilot-ai-A.csv` / `pilot-ai-B.csv` | 两路独立 AI 预标（非真人） |
| `pilot-result.md` | AI 双评一致率、混淆矩阵与逐条理由 |
| `summary.json` | 机读汇总：快照、分布、证据覆盖、pilot 结果 |

## 怎么用

1. 先读[基线抽样说明](../知识图谱边基线抽样-2026-11-29.md)与[标注指南](labeling-guide.md)。
2. 当前 `annotator-A.md` 是 AI 预标；`annotator-B-subagent-2026-12-01.md` 是独立 AI 子 Agent 复核；`result-final-subagent-2026-12-01.md` 是 AI 子 Agent 裁决。三者都不是真人基线。
3. 人工复核优先看 30 条 `依赖`、15 条 `uncertain`、33 条 `wrong`（去重后约 60～70 条），不必从 124 条重头看。
4. 复核确认后再计算正确/错误/不确定分布；AI 子 Agent 复核不能替代真人/教师结论。

## 复现边界

- 图快照：`kg_ds_textbook_f1504950`，读取日期 2026-11-29。
- 随机种子：20261129。
- 若图后续变更，需重新抽样并记录新快照。
