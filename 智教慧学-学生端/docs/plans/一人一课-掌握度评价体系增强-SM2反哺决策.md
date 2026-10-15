# 一人一课 · 掌握度评价体系增强 — SM-2 反哺决策（P4）

> **定位**：决策记录（`docs/plans/` 只新增）。记录 P4「SM-2 复习自评回流掌握度」的拍板，及对"入账源唯一"红线的豁免。
> **状态**：**已实施**，2026-10-15。
> 关联：`docs/plans/一人一课-掌握度评价体系增强.md`、`docs/plans/一人一课-掌握度评价体系增强-决策记录.md`（P0~P4 总案）、`backend/app/services/mastery_service.py`、`backend/app/services/consolidation_service.py`、`backend/alembic/versions/029_mastery_review_count.py`

---

## 一、红线豁免（本次唯一的口径变更）

原设计记录《掌握度评价体系增强》§5 约束 1 为：**「入账源唯一＝做题判分」**。

本次经拍板**修订为**：**「入账源＝做题判分 + 复习自评（SM-2）」两类有效信号**。

其余红线照旧：确定性可复算、不引入模型猜掌握度、不破坏身份纪律、不建第二套账本。

> 因 `docs/plans/` 约定只新增不改写，本豁免以**本决策记录**为准；原设计记录的表述不再单独修订。

## 二、回流映射（确定性、可离线复算）

复习评分（`ReviewGradeRequest.rating` ∈ `good`/`hard`/`forget`，对应 顺利/费劲/忘了）按档调整掌握度：

| 评分 | 调整 |
| --- | --- |
| good（顺利） | `min(5, x + 0.3)` |
| hard（费劲） | `max(0, x − 0.5)` |
| forget（忘了） | `max(地板, x × 0.8)`，地板 = `MASTERY_DECAY_FLOOR`（默认 1.5） |

- **基准 `x`** 取**时间衰减后的有效值**（`_apply_decay(存表值, last_answered_at, now)`），与读取层同口径——避免"忘了"把陈旧高分反推得更高。
- 回流后 `last_answered_at = now`（该知识点此刻被复习），`review_count += 1`。

## 三、实现约束

1. **只调整已存在的账本行**：某知识点若从未作答过（无账本行），复习评分**不凭空造账本**（`apply_review_feedback` 返回 0）。
2. **不动 `answered_count` / `correct_count`**：新增独立计数 `review_count`（迁移 **029**），"做题次数"语义不被复习污染。
3. **同事务、不阻断主链路**：回流在 `ReviewService.grade` 内与 SM-2 调度、评分流水同一事务；回流异常仅 `logger.warning`，评分照常提交。
4. **节点归属**：`target_type=node/card` 直接用 `kg_node_name`；`target_type=question` 经 `questions.kg_node_name` 解析；解析不到则不回流。

## 四、边界与诚实说明

- 复习自评是**主观自评**，不是客观判分；其权重（±0.3/−0.5/×0.8）为**经验值**，可调。
- 未接**同名多课程**的歧义治理：按 `(stu_id, kg_node_name)` 命中该学生该名字的**所有**账本行（单人单课程下通常唯一）。
- 与时间衰减叠加使用：连续多次复习自评会使值向 5 收敛（good）；长期不复习仍会随时间衰减到地板。

## 五、验收

- 新增 `backend/tests/test_review_mastery_feedback.py`：node 目标 good/hard/forget 三档 + `review_count` 累加 + `answered_count` 不变；question 目标经题目解析节点；无账本行不凭空创建。
- backend 全量通过；迁移 **029** 单 head（`student_knowledge_mastery.review_count`），已应用本地库。
