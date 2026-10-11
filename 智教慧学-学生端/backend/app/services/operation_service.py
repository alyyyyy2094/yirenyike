"""结构操作交互题服务 — 纯规则状态机判分（零 LLM）

设计：docs/plans/智教慧学-结构操作交互题-过程性知识载体.md（拍板记录见五·二节）。
状态统一为"序列槽位模型"：栈 = 槽位 + top（-1 为空），队列 = 槽位 + front/rear
（front 指向下一个出队位、rear 指向下一个入队位，front==rear 为空）——
一套表示、状态转移可逐步复算。frontend/src/utils/operationMachine.ts 是本文件
的同逻辑 TS 移植，两侧共用 frontend/src/utils/operationFixtures.json 回归锚定；
提交以后端全量复算为准（防两端漂移，非反作弊——expected_ops 本就下发前端）。

错步交互为练习式：错步当场给出原因但不推进状态、允许重试；
is_correct = 期望序列最终全部走通，first_wrong_idx 记录首个出错步骤（0 基）。
"""
from copy import deepcopy
from typing import Any

from sqlalchemy import select

from app.models.operation import OperationQuestion, OperationRecord

# 结构类型白名单（与模型 CheckConstraint 同口径）；M1 状态机只实现前两类
STRUCTURE_TYPES = ("stack", "queue", "linked_list", "tree_traversal")
M1_TYPES = ("stack", "queue")
OPS_BY_TYPE = {"stack": ("push", "pop"), "queue": ("enqueue", "dequeue")}
INSERT_OPS = ("push", "enqueue")  # 带值入结构的操作
REMOVE_OPS = ("pop", "dequeue")

MAX_ACTIONS = 200  # 单次提交动作数上限（含错步重试），防异常超长

# ---- 文案常量：与 operationMachine.ts 逐字一致，fixture 回归同时断言文案 ----
MSG_STACK_FULL = "栈满，无法再 push"
MSG_POP_EMPTY = "对空栈执行 pop"
MSG_QUEUE_FULL = "队满，无法再 enqueue"
MSG_DEQUEUE_EMPTY = "对空队执行 dequeue"


def _unknown_op_msg(stype: str, op: str) -> str:
    label = {"stack": "栈", "queue": "队列"}.get(stype, stype)
    return f"{label}不支持操作「{op}」"


def _unknown_type_msg(stype: Any) -> str:
    return f"未知结构类型「{stype}」"


def normalize_action(raw: Any) -> dict | None:
    """归一单步操作为 {"op","value"}；非法形态返回 None。

    value 统一转字符串（题目里的元素统一按字符串比较：'3' 与 3 同值）。
    """
    if not isinstance(raw, dict):
        return None
    op = raw.get("op")
    if not isinstance(op, str) or not op.strip():
        return None
    value = raw.get("value")
    return {
        "op": op.strip(),
        "value": None if value is None or str(value).strip() == "" else str(value).strip(),
    }


def describe_action(action: dict) -> str:
    if action["op"] in INSERT_OPS:
        return f"{action['op']}「{action['value']}」"
    return action["op"]


def apply_step(state: dict, action: dict) -> tuple[dict | None, str | None]:
    """单步状态转移（纯函数，不改入参）。

    返回 (新状态, None) 或 (None, 错误文案)。错误文案与 TS 移植逐字一致。
    """
    stype = state.get("type")
    if stype == "stack":
        slots = state["slots"]
        top = state["top"]
        if action["op"] == "push":
            if top + 1 >= len(slots):
                return None, MSG_STACK_FULL
            new = deepcopy(state)
            new["slots"][top + 1] = action["value"]
            new["top"] = top + 1
            return new, None
        if action["op"] == "pop":
            if top < 0:
                return None, MSG_POP_EMPTY
            new = deepcopy(state)
            new["slots"][top] = None
            new["top"] = top - 1
            return new, None
        return None, _unknown_op_msg(stype, action["op"])
    if stype == "queue":
        slots = state["slots"]
        front, rear = state["front"], state["rear"]
        if action["op"] == "enqueue":
            if rear >= len(slots):
                return None, MSG_QUEUE_FULL
            new = deepcopy(state)
            new["slots"][rear] = action["value"]
            new["rear"] = rear + 1
            return new, None
        if action["op"] == "dequeue":
            if front == rear:
                return None, MSG_DEQUEUE_EMPTY
            new = deepcopy(state)
            new["slots"][front] = None
            new["front"] = front + 1
            return new, None
        return None, _unknown_op_msg(stype, action["op"])
    return None, _unknown_type_msg(stype)


def _matches(expected: dict, action: dict) -> bool:
    """期望步骤与实际动作匹配：op 相同；入操作还要求值相同。"""
    if expected["op"] != action["op"]:
        return False
    if expected["op"] in INSERT_OPS:
        return expected["value"] == action["value"]
    return True


def _mismatch_error(state: dict, expected: dict, action: dict, step_idx: int) -> str:
    """错步归因：同 op 值不同 / 操作在当前状态本就非法 / 单纯顺序不对。"""
    exp_desc = describe_action(expected)
    step_no = step_idx + 1
    if action["op"] == expected["op"]:
        return f"第 {step_no} 步应执行 {exp_desc}，你入的值是「{action['value']}」"
    _, state_err = apply_step(state, action)
    if state_err:
        return f"第 {step_no} 步应执行 {exp_desc}，但此刻{state_err}"
    return f"第 {step_no} 步应执行 {exp_desc}，你执行的是 {describe_action(action)}"


def validate_question_payload(initial_state: Any, expected_ops: Any,
                              values_pool: Any = None) -> list[str]:
    """确定性校验器：题目草稿（种子题 / M2 AI 生成）必须自证可解。

    返回错误列表（空 = 通过）。校验三层：结构合法（类型白名单 + 槽位/指针
    不变量）→ 操作词表合法 → 期望序列在状态机上可完整走通（无死局）。
    """
    if not isinstance(initial_state, dict):
        return [_unknown_type_msg(initial_state)]
    stype = initial_state.get("type")
    if stype not in STRUCTURE_TYPES:
        return [_unknown_type_msg(stype)]
    if stype not in M1_TYPES:
        # 白名单内但状态机未实现（M2/M3 预留），现阶段一律拒绝入库
        return [f"结构类型「{stype}」状态机未实现（M2/M3）"]
    slots = initial_state.get("slots")
    if not isinstance(slots, list) or not slots:
        return ["initial_state.slots 必须是非空数组"]

    errors: list[str] = []
    if stype == "stack":
        top = initial_state.get("top")
        if not isinstance(top, int) or isinstance(top, bool) or not (-1 <= top < len(slots)):
            errors.append("栈 top 指针非法")
        elif any(v is not None for v in slots[top + 1:]):
            errors.append("栈不变量破坏：top 之上存在非空槽位")
    else:
        front, rear = initial_state.get("front"), initial_state.get("rear")
        if (not isinstance(front, int) or isinstance(front, bool)
                or not isinstance(rear, int) or isinstance(rear, bool)
                or not (0 <= front <= rear <= len(slots))):
            errors.append("队列 front/rear 指针非法")
        else:
            if any(v is not None for v in slots[:front]):
                errors.append("队列不变量破坏：front 之前存在非空槽位")
            if any(v is not None for v in slots[rear:]):
                errors.append("队列不变量破坏：rear 之后存在非空槽位")
    if errors:
        return errors

    pool: list[str] | None = None
    if values_pool is not None:
        if (not isinstance(values_pool, list) or not values_pool
                or any(not isinstance(v, (str, int, float)) or isinstance(v, bool) for v in values_pool)):
            return ["values_pool 必须是非空标量数组"]
        pool = [str(v) for v in values_pool]

    state = deepcopy(initial_state)
    for i, raw in enumerate(expected_ops):
        action = normalize_action(raw)
        if action is None:
            return [f"第 {i + 1} 步操作格式非法"]
        if action["op"] not in OPS_BY_TYPE[stype]:
            return [f"第 {i + 1} 步：{_unknown_op_msg(stype, action['op'])}"]
        if action["op"] in INSERT_OPS and not action["value"]:
            return [f"第 {i + 1} 步：{action['op']} 缺少入值"]
        if pool is not None and action["op"] in INSERT_OPS and action["value"] not in pool:
            return [f"第 {i + 1} 步：入值「{action['value']}」不在 values_pool 中"]
        state, err = apply_step(state, action)
        if err:
            return [f"第 {i + 1} 步走不通：{err}"]
    return []


def replay(initial_state: dict, expected_ops: list, actions: list) -> dict:
    """全序列复算（终判权威口径）。

    练习式语义：错步不推进状态、可重试；每个期望步骤记录 attempts（含错步
    点击）与首条错误文案。is_correct = 期望序列最终全部走通；期望走完后的
    多余动作记入 overflow_actions（不改判结果，前端做完即锁定按钮，正常为空）。
    """
    # 期望序列防御性归一：库里题目均经校验器把关，此处兜底脏数据不抛 KeyError
    normalized_expected = [normalize_action(e) for e in expected_ops]
    if any(e is None for e in normalized_expected):
        raise ValueError("题目期望序列含非法操作")
    steps = [
        {"step_idx": i, "expected": exp, "ok": False, "attempts": 0, "error": None}
        for i, exp in enumerate(normalized_expected)
    ]
    state = deepcopy(initial_state)
    ei = 0
    overflow: list[str] = []
    for raw in actions:
        action = normalize_action(raw)
        if action is None:
            continue  # 前端保证不会出现；防御性忽略
        if ei >= len(steps):
            overflow.append(describe_action(action))
            continue
        steps[ei]["attempts"] += 1
        if _matches(steps[ei]["expected"], action):
            state, _ = apply_step(state, action)  # 校验器保证期望序列可走通
            steps[ei]["ok"] = True
            ei += 1
        elif steps[ei]["error"] is None:
            steps[ei]["error"] = _mismatch_error(state, steps[ei]["expected"], action, ei)
    first_wrong = next((s["step_idx"] for s in steps if s["error"] is not None), None)
    return {
        "steps": steps,
        "is_correct": ei == len(steps),
        "first_wrong_idx": first_wrong,
        "overflow_actions": overflow,
        "final_state": state,
    }


def derive_values_pool(expected_ops: list) -> list[str]:
    """values_pool 缺省推导：期望序列中全部入值（无干扰项，去重保序）。"""
    pool: list[str] = []
    for raw in expected_ops:
        v = (raw or {}).get("value")
        if v is not None and str(v) not in pool:
            pool.append(str(v))
    return pool


def question_out(q: OperationQuestion) -> dict:
    """题目下发口径：expected_ops 随题下发（前端即时反馈必需，拍板记录四）。"""
    return {
        "id": q.id,
        "course_id": q.course_id,
        "structure_type": q.structure_type,
        "title": q.title,
        "initial_state": q.initial_state,
        "expected_ops": q.expected_ops,
        "values_pool": q.values_pool if q.values_pool else derive_values_pool(q.expected_ops),
        "hint": q.hint,
        "difficulty": q.difficulty,
        "kg_node_name": q.kg_node_name,
    }


class OperationService:
    """结构操作题：题单 / 三态统计 / 提交终判。M1 不做掌握度入账与卡点（M3）。"""

    async def list_questions(self, db) -> list[dict]:
        rows = (await db.scalars(
            select(OperationQuestion)
            .where(OperationQuestion.enabled.is_(True))
            .order_by(OperationQuestion.id)
        )).all()
        return [question_out(q) for q in rows]

    async def status(self, stu_id: int, db) -> dict:
        """三态统计（练习页模块卡口径）：每题取最新一条判分，对/错/未做。"""
        qids = list((await db.scalars(
            select(OperationQuestion.id).where(OperationQuestion.enabled.is_(True))
        )).all())
        records = (await db.scalars(
            select(OperationRecord)
            .where(OperationRecord.stu_id == stu_id)
            .order_by(OperationRecord.id)
        )).all()
        latest: dict[int, OperationRecord] = {}
        for r in records:  # id 升序遍历，后写覆盖 = 每题最新
            latest[r.question_id] = r
        # 键直接 str 化（pydantic 不转 dict 键类型；前端亦按字符串题 id 取用）
        per_question = {str(qid): ("right" if latest[qid].is_correct else "wrong")
                        for qid in qids if qid in latest}
        return {
            "total": len(qids),
            "right": sum(1 for v in per_question.values() if v == "right"),
            "wrong": sum(1 for v in per_question.values() if v == "wrong"),
            "untouched": len(qids) - len(per_question),
            "per_question": per_question,
        }

    async def submit(self, stu_id: int, question_id: int, actions: list, db) -> dict:
        q = await db.get(OperationQuestion, question_id)
        if q is None or not q.enabled:
            raise LookupError("操作题不存在或已停用")
        if not isinstance(actions, list) or not (1 <= len(actions) <= MAX_ACTIONS):
            raise ValueError(f"操作序列须为 1~{MAX_ACTIONS} 条")
        result = replay(q.initial_state, q.expected_ops, actions)
        normalized = [a for a in (normalize_action(raw) for raw in actions) if a is not None]
        record = OperationRecord(
            stu_id=stu_id,
            question_id=question_id,
            action_log=normalized,
            step_results=result["steps"],
            is_correct=result["is_correct"],
            first_wrong_idx=result["first_wrong_idx"],
        )
        db.add(record)
        await db.flush()  # 先取主键再提交（commit 后属性过期）
        record_id = record.id
        await db.commit()
        perfect = result["is_correct"] and result["first_wrong_idx"] is None
        return {"record_id": record_id, "perfect": perfect, **result}
