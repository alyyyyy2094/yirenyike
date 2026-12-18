"""结构操作交互题服务 — 纯规则状态机判分（零 LLM）

设计：docs/plans/一人一课-结构操作交互题-过程性知识载体.md（拍板记录见五·二节）。
状态统一为"序列槽位模型"：栈 = 槽位 + top（-1 为空），队列 = 槽位 + front/rear
（front 指向下一个出队位、rear 指向下一个入队位，front==rear 为空），
链表 = 节点值序列（head 隐含在首位）——一套表示、状态转移可逐步复算。
树遍历特例：静态树 + 按序点选（pick），无状态转移，校验器用"期望序列必须
等于树本身算出的遍历序"自证可解。

frontend/src/utils/operationMachine.ts 是本文件的同逻辑 TS 移植，两侧共用
frontend/src/utils/operationFixtures.json 回归锚定；提交以后端全量复算为准
（防两端漂移，非反作弊——expected_ops 本就下发前端）。

错步交互为练习式：错步当场给出原因但不推进状态、允许重试；
is_correct = 期望序列最终全部走通，first_wrong_idx 记录首个出错步骤（0 基）。
账本闭环（M3）：做对按客观题口径入掌握度（判对满账/判错零账）；错步产出
卡点候选（source='operation'，确认制在前端——学生点「记入」才落 stuck_points）。
AI 只做题源：/operations/generate 出草稿，本服务校验器把关 + ingest 确认制落库。
"""

from app.core.account_scope import service_headers
import logging
from copy import deepcopy
from typing import Any

import httpx
from sqlalchemy import select

from app.core.config import settings
from app.core.unit_of_work import commit_or_flush, reset_session_after_error
from app.models.operation import OperationQuestion, OperationRecord

logger = logging.getLogger(__name__)

# 结构类型白名单（与模型 CheckConstraint 同口径）；四类状态机均已实现
STRUCTURE_TYPES = ("stack", "queue", "linked_list", "tree_traversal")
# AI 出题只开放 M2/M3 两类（栈/队列出题价值低，种子题已覆盖）
AI_GEN_TYPES = ("linked_list", "tree_traversal")
OPS_BY_TYPE = {
    "stack": ("push", "pop"),
    "queue": ("enqueue", "dequeue"),
    "linked_list": ("insert_at", "delete_at", "delete_value"),
    "tree_traversal": ("pick",),
}
INSERT_OPS = ("push", "enqueue", "insert_at")  # 带值入结构的操作
POS_OPS = ("insert_at", "delete_at")           # 带位号的操作（链表按位，1 基）
VALUE_MATCH_OPS = ("push", "enqueue", "insert_at", "delete_value", "pick")

TRAVERSALS = ("preorder", "inorder", "postorder")
MAX_LIST_NODES = 8   # 链表初始节点上限
MAX_TREE_NODES = 7   # 树规模上限（拍板记录 2）
MAX_ACTIONS = 200    # 单次提交动作数上限（含错步重试），防异常超长


def operation_question_version(question):
    from app.services.learning_catalog import digest
    fields = ("id", "course_id", "kg_node_name", "structure_type", "initial_state", "expected_ops", "difficulty",
              "title", "description", "values_pool", "hint", "enabled")
    return digest({field: getattr(question, field) for field in fields})

# ---- 文案常量：与 operationMachine.ts 逐字一致，fixture 回归同时断言文案 ----
MSG_STACK_FULL = "栈满，无法再 push"
MSG_POP_EMPTY = "对空栈执行 pop"
MSG_QUEUE_FULL = "队满，无法再 enqueue"
MSG_DEQUEUE_EMPTY = "对空队执行 dequeue"


def _unknown_op_msg(stype: str, op: str) -> str:
    label = {"stack": "栈", "queue": "队列", "linked_list": "链表", "tree_traversal": "遍历"}.get(stype, stype)
    return f"{label}不支持操作「{op}」"


def _unknown_type_msg(stype: Any) -> str:
    return f"未知结构类型「{stype}」"


def _coerce_pos(raw: Any) -> int | None:
    """位号归一：int 收下（bool 除外），纯数字字符串转 int，其余视为非法 None。"""
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw
    if isinstance(raw, str) and raw.strip().isdigit():
        return int(raw.strip())
    return None


def normalize_action(raw: Any) -> dict | None:
    """归一单步操作为 {"op","value","pos"}；非法形态返回 None。

    value 统一转字符串、pos 统一转 int（题目里的元素统一按字符串比较：'3' 与 3 同值）。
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
        "pos": _coerce_pos(raw.get("pos")),
    }


def describe_action(action: dict) -> str:
    op = action["op"]
    if op in ("push", "enqueue"):
        return f"{op}「{action['value']}」"
    if op in ("pop", "dequeue"):
        return op
    if op == "insert_at":
        if action.get("pos") is None:
            return f"插入「{action['value']}」（位置缺失）"
        return f"在第 {action['pos']} 位插入「{action['value']}」"
    if op == "delete_at":
        if action.get("pos") is None:
            return "删除（位置缺失）"
        return f"删除第 {action['pos']} 位"
    if op == "delete_value":
        return f"删除值「{action['value']}」"
    if op == "pick":
        return f"访问「{action['value']}」"
    return op


def apply_step(state: dict, action: dict) -> tuple[dict | None, str | None]:
    """单步状态转移（纯函数，不改入参）。

    返回 (新状态, None) 或 (None, 错误文案)。错误文案与 TS 移植逐字一致。
    树遍历无状态转移：pick 恒返回原状态（序列比对在 replay 的匹配逻辑里）。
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
    if stype == "linked_list":
        slots = state["slots"]
        op = action["op"]
        if op == "insert_at":
            pos = action.get("pos")
            if pos is None or pos < 1 or pos > len(slots) + 1:
                return None, f"插入位置非法（当前长度 {len(slots)}，有效 1~{len(slots) + 1}）"
            new = deepcopy(state)
            new["slots"] = slots[:pos - 1] + [action["value"]] + slots[pos - 1:]
            return new, None
        if op == "delete_at":
            pos = action.get("pos")
            if pos is None or pos < 1 or pos > len(slots):
                return None, f"删除位置非法（当前长度 {len(slots)}，有效 1~{len(slots)}）"
            new = deepcopy(state)
            new["slots"] = slots[:pos - 1] + slots[pos:]
            return new, None
        if op == "delete_value":
            if action["value"] not in slots:
                return None, f"链表中不存在值为「{action['value']}」的节点"
            new = deepcopy(state)
            new["slots"] = list(slots)
            new["slots"].remove(action["value"])
            return new, None
        return None, _unknown_op_msg(stype, op)
    if stype == "tree_traversal":
        if action["op"] == "pick":
            return state, None  # 无状态转移：点对推进由 replay 的匹配判定
        return None, _unknown_op_msg(stype, action["op"])
    return None, _unknown_type_msg(stype)


def _matches(expected: dict, action: dict) -> bool:
    """期望步骤与实际动作匹配：op 相同；带位号操作位号须同、带值操作值须同。"""
    if expected["op"] != action["op"]:
        return False
    if expected["op"] in POS_OPS and expected.get("pos") != action.get("pos"):
        return False
    if expected["op"] in VALUE_MATCH_OPS and expected.get("value") != action.get("value"):
        return False
    return True


def _mismatch_error(state: dict, expected: dict, action: dict, step_idx: int) -> str:
    """错步归因：同 op 值不同 / 操作在当前状态本就非法 / 单纯顺序不对。"""
    exp_desc = describe_action(expected)
    step_no = step_idx + 1
    if action["op"] == expected["op"] and action["op"] in ("push", "enqueue"):
        return f"第 {step_no} 步应执行 {exp_desc}，你入的值是「{action['value']}」"
    _, state_err = apply_step(state, action)
    if state_err:
        return f"第 {step_no} 步应执行 {exp_desc}，但此刻{state_err}"
    return f"第 {step_no} 步应执行 {exp_desc}，你执行的是 {describe_action(action)}"


# ---------------- 树遍历辅助 ----------------

def _iter_tree(node: Any) -> list[str]:
    """前序收集树节点值（仅用于校验节点数与值唯一性）。"""
    if node is None:
        return []
    if not isinstance(node, dict) or not isinstance(node.get("value"), str) or not node["value"].strip():
        raise ValueError("树节点须为 {value: 非空字符串, left, right}")
    left = _iter_tree(node.get("left"))
    right = _iter_tree(node.get("right"))
    return [node["value"].strip()] + left + right


def compute_traversal(node: Any, mode: str) -> list[str]:
    """按遍历序计算节点值序列（前序=根左右 / 中序=左根右 / 后序=左右根）。"""
    if node is None:
        return []
    if mode == "preorder":
        return [node["value"]] + compute_traversal(node.get("left"), mode) + compute_traversal(node.get("right"), mode)
    if mode == "inorder":
        return compute_traversal(node.get("left"), mode) + [node["value"]] + compute_traversal(node.get("right"), mode)
    return compute_traversal(node.get("left"), mode) + compute_traversal(node.get("right"), mode) + [node["value"]]


def validate_question_payload(initial_state: Any, expected_ops: Any,
                              values_pool: Any = None) -> list[str]:
    """确定性校验器：题目草稿（种子题 / AI 生成）必须自证可解。

    返回错误列表（空 = 通过）。校验分层：结构合法（类型白名单 + 槽位/指针
    不变量）→ 操作词表合法 → 期望序列在状态机上可完整走通（无死局）；
    树遍历额外要求期望序列 === 由树本身算出的遍历序（防挂羊头卖狗肉）。
    """
    if not isinstance(initial_state, dict):
        return [_unknown_type_msg(initial_state)]
    stype = initial_state.get("type")
    if stype not in STRUCTURE_TYPES:
        return [_unknown_type_msg(stype)]
    slots = initial_state.get("slots")
    if stype == "tree_traversal":
        return _validate_tree_payload(initial_state, expected_ops)

    if not isinstance(slots, list) or not slots:
        return ["initial_state.slots 必须是非空数组"]
    if stype == "linked_list":
        if len(slots) > MAX_LIST_NODES:
            return [f"链表初始节点数不得超过 {MAX_LIST_NODES}"]
        if any(not isinstance(v, (str, int, float)) or isinstance(v, bool) or str(v).strip() == "" for v in slots):
            return ["链表槽位必须是非空标量"]

    errors: list[str] = []
    if stype == "stack":
        top = initial_state.get("top")
        if not isinstance(top, int) or isinstance(top, bool) or not (-1 <= top < len(slots)):
            errors.append("栈 top 指针非法")
        elif any(v is not None for v in slots[top + 1:]):
            errors.append("栈不变量破坏：top 之上存在非空槽位")
    elif stype == "queue":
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
    else:  # linked_list：槽位即节点，全部非空（head 隐含首位）
        pass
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
        if action["op"] in POS_OPS and action.get("pos") is None:
            return [f"第 {i + 1} 步：{action['op']} 缺少位号"]
        if pool is not None and action["op"] in INSERT_OPS and action["value"] not in pool:
            return [f"第 {i + 1} 步：入值「{action['value']}」不在 values_pool 中"]
        state, err = apply_step(state, action)
        if err:
            return [f"第 {i + 1} 步走不通：{err}"]
    return []


def _validate_tree_payload(initial_state: dict, expected_ops: Any) -> list[str]:
    """树遍历校验：树合法（≤7 节点、值唯一）+ 期望序列 === 树本身算出的遍历序。"""
    mode = initial_state.get("traversal")
    if mode not in TRAVERSALS:
        return [f"traversal 必须是 {'/'.join(TRAVERSALS)} 之一"]
    try:
        values = _iter_tree(initial_state.get("tree"))
    except ValueError as exc:
        return [str(exc)]
    if not values:
        return ["树至少要有一个节点"]
    if len(values) > MAX_TREE_NODES:
        return [f"树规模不得超过 {MAX_TREE_NODES} 个节点（拍板记录 2）"]
    if len(set(values)) != len(values):
        return ["树节点值必须唯一（点选按值定位，重值有歧义）"]
    expected = []
    for i, raw in enumerate(expected_ops):
        action = normalize_action(raw)
        if action is None or action["op"] != "pick" or not action["value"]:
            return [f"第 {i + 1} 步：树遍历只支持按序点选（pick + value）"]
        expected.append(action["value"])
    computed = compute_traversal(initial_state["tree"], mode)
    label = {"preorder": "前序", "inorder": "中序", "postorder": "后序"}[mode]
    if expected != computed:
        return [f"期望序列与树的{label}遍历序不一致（应为 {computed}）"]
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
        "description": q.description,
        "initial_state": q.initial_state,
        "expected_ops": q.expected_ops,
        "values_pool": q.values_pool if q.values_pool else derive_values_pool(q.expected_ops),
        "hint": q.hint,
        "difficulty": q.difficulty,
        "kg_node_name": q.kg_node_name,
    }


class OperationService:
    """结构操作题：题单 / 三态统计 / 提交终判（含掌握度入账与卡点候选）/ AI 草稿。

    账本闭环（M3）：做对按客观题口径入掌握度（判对满账/判错零账）；错步只产出
    卡点候选返回前端，确认制——学生点「记入」才走既有 POST /stuck-points 落库。
    """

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

    async def submit(self, stu_id: int, question_id: int, actions: list, db,
                     *, commit: bool = True) -> dict:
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

        # 账本闭环（M3）：做对入掌握度；错步产出卡点候选（确认制在前端，不落库）。
        # 两者失败都不阻断判分主链路（practice 提交同模式）。
        stuck_candidates: list[dict] = []
        identity = q.initial_state.get("_learning_identity") or {}
        valid_identity = False
        if q.course_id is not None and identity:
            from app.services.course_scope import load_scope
            try:
                course, _, nodes = await load_scope(db, q.course_id, lock=True)
                node = nodes.get(q.kg_node_name)
                valid_identity = bool(node and identity.get("kg_id") == course.kg_id and
                    (not identity.get("uid") or not node.get("uid") or identity["uid"] == node["uid"]))
                if valid_identity and identity.get("uid") and identity["uid"] == node.get("uid"):
                    record.learning_source = dict(course_id=course.course_id, kg_id=course.kg_id,
                                                  node_uid=identity["uid"], node_name=q.kg_node_name,
                                                  question_version=operation_question_version(q))
            except (ValueError, RuntimeError):
                pass
        if result["first_wrong_idx"] is not None and valid_identity:
            bad = result["steps"][result["first_wrong_idx"]]
            stuck_candidates.append({
                "kg_node_name": q.kg_node_name,
                "description": f"结构操作「{q.title}」第 {result['first_wrong_idx'] + 1} 步出错：{bad['error']}",
                "evidence": f"期望 {describe_action(bad['expected'])}；实际动作序列见作答记录 #{record_id}",
                "source": "operation",
                "kg_id": identity["kg_id"],
                "kg_node_uid": identity.get("uid"),
            })
        mastery_recorded = False
        allow_mastery = valid_identity
        if allow_mastery:
            from app.models.learning import StudentKnowledgeMastery
            prior = await db.get(StudentKnowledgeMastery, (stu_id, q.course_id, q.kg_node_name))
            if prior is not None and (prior.kg_id != identity["kg_id"] or (
                    prior.kg_node_uid and identity.get("uid") and prior.kg_node_uid != identity["uid"])):
                allow_mastery = False
        if result["is_correct"] and allow_mastery:
            try:
                from app.services.mastery_service import MasteryService
                course_id, kg_id = await self._resolve_course(db, q.course_id)
                if course_id:
                    await MasteryService().update_knowledge_mastery(
                        stu_id=stu_id, course_id=course_id, kg_node_name=q.kg_node_name,
                        question_type="operation", do_score=None, do_isTrue=result["is_correct"],
                        db=db, kg_id=kg_id,
                        kg_node_uid=identity.get("uid"), difficulty=q.difficulty,
                        retried=result["first_wrong_idx"] is not None, commit=False,
                    )
                    mastery_recorded = True
            except Exception:
                # 同一事务不能在部分账本写入失败后继续提交作答。
                await reset_session_after_error(db)
                raise

        if allow_mastery and identity.get("uid"):
            try:
                from app.services.ability_mastery_service import AbilityMasteryService
                from app.services.learning_ability_dimensions import dimensions_for_node

                course_id, _ = await self._resolve_course(db, q.course_id)
                node_uid = identity.get("uid")
                applicable = dimensions_for_node(node_uid, q.kg_node_name)
                if course_id and "operate" in applicable:
                    assisted = bool(result["is_correct"] and result["first_wrong_idx"] is not None)
                    await AbilityMasteryService().record_evidence(
                        db, stu_id, course_id, node_uid, q.kg_node_name, "operate",
                        "correct" if result["is_correct"] else "wrong",
                        independent=not assisted,
                        kg_id=identity.get("kg_id"),
                        occurred_at=record.created_at,
                        commit=False,
                    )
            except Exception:
                logger.warning("[OperationService] 五格能力状态写入失败，判分照常", exc_info=True)

        if commit:
            await commit_or_flush(db)
        else:
            await db.flush()
        perfect = result["is_correct"] and result["first_wrong_idx"] is None
        return {
            "record_id": record_id,
            "perfect": perfect,
            "mastery_recorded": mastery_recorded,
            "stuck_candidates": stuck_candidates,
            **result,
        }

    async def _resolve_course(self, db, course_id: int | None) -> tuple[int | None, int | None]:
        """课程解析：题目带课程用之，否则缺省首课程（practice ingest 同惯例）。"""
        from app.models.course import Course
        if course_id is not None:
            row = await db.get(Course, course_id)
            return (row.course_id, row.kg_id) if row else (None, None)
        rows = (await db.scalars(select(Course).where(Course.course_name == "数据结构").order_by(Course.course_id))).all()
        if not rows:
            return None, None
        return rows[0].course_id, rows[0].kg_id

    # ---------------- AI 题源（M2/M3）：草稿生成 + 确认制落库 ----------------

    async def generate_drafts(self, structure_type: str, count: int) -> dict:
        """转发 ai 出题草稿 → 本地校验器把关（判定全在 backend，ai 只做 LLM 解析）。"""
        if structure_type not in AI_GEN_TYPES:
            raise ValueError(f"AI 出题只支持 {'/'.join(AI_GEN_TYPES)}")
        count = max(1, min(count, 5))
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=180.0) as client:
                resp = await client.post(
                    f"{settings.AI_SERVICE_URL}/operations/generate",
                    headers=service_headers(),
                    json={"structure_type": structure_type, "count": count},
                )
                result = resp.json()
        except Exception as exc:
            raise RuntimeError(f"AI 出题服务不可用：{exc}") from exc
        raw = result.get("drafts") if isinstance(result, dict) else None
        drafts: list[dict] = []
        skipped = 0
        reasons: list[str] = []
        for item in (raw or [])[: count * 3]:
            if not isinstance(item, dict):
                skipped += 1
                continue
            errs = self.validate_draft(item)
            if errs:
                skipped += 1
                if len(reasons) < 5:
                    reasons.append(f"「{str(item.get('title') or '未命名')[:20]}」{errs[0]}")
                continue
            drafts.append(self._clean_draft(item))
            if len(drafts) >= count:
                break
        return {"drafts": drafts, "skipped": skipped, "invalid_reasons": reasons}

    async def ingest_drafts(self, drafts: list, db) -> dict:
        """确认制落库口：服务端再过一遍校验器（防直灌坏题），逐条入库。"""
        if not isinstance(drafts, list) or not (1 <= len(drafts) <= 10):
            raise ValueError("草稿须为 1~10 条")
        inserted: list[int] = []
        skipped = 0
        for item in drafts:
            errs = self.validate_draft(item) if isinstance(item, dict) else ["草稿格式非法"]
            if errs:
                skipped += 1
                continue
            identity = None
            course_id = None
            node_name = item.get("kg_node_name")
            if node_name:
                from app.services.course_scope import load_scope
                try:
                    course, _, nodes = await load_scope(db, item.get("course_id"))
                    node = nodes.get(node_name)
                    if node is None:
                        skipped += 1
                        continue
                    identity = {"kg_id": course.kg_id, "uid": node.get("uid")}
                    course_id = course.course_id
                except (ValueError, RuntimeError):
                    skipped += 1
                    continue
            row = OperationQuestion(
                course_id=course_id,
                structure_type=str(item["structure_type"]),
                title=str(item["title"]).strip()[:255],
                description=(str(item.get("description") or "").strip() or None),
                initial_state={**item["initial_state"], "_learning_identity": identity},
                expected_ops=item["expected_ops"],
                values_pool=(item.get("values_pool") or None) or None,
                hint=(str(item.get("hint") or "").strip() or None),
                difficulty=max(1, min(int(item.get("difficulty") or 2), 5)),
                kg_node_name=node_name or None,
                enabled=True,
            )
            db.add(row)
            await db.flush()
            inserted.append(row.id)
        await commit_or_flush(db)
        return {"inserted": len(inserted), "ids": inserted, "skipped": skipped}

    @staticmethod
    def validate_draft(item: dict) -> list[str]:
        """草稿三道关：题面完整 → 类型一致且属 AI 出题白名单 → 状态机校验器。

        description（题面陈述）强制非空——模拟执行型题面是"消除猜谜"的关键：
        期望序列必须由题面明示或可推导，否则做对无学习意义（2026-10-11 拍板）。
        """
        title = str(item.get("title") or "").strip()
        if not title:
            return ["缺少题面标题"]
        if not str(item.get("description") or "").strip():
            return ["缺少题面陈述（description 须明示完整操作序列/目标）"]
        stype = item.get("structure_type")
        initial = item.get("initial_state")
        actual = initial.get("type") if isinstance(initial, dict) else None
        if actual != stype:
            return ["structure_type 与 initial_state 不一致"]
        if stype not in AI_GEN_TYPES:
            return [f"AI 出题只支持 {'/'.join(AI_GEN_TYPES)}"]
        if not isinstance(item.get("expected_ops"), list) or not item["expected_ops"]:
            return ["缺少期望操作序列"]
        return validate_question_payload(initial, item["expected_ops"], item.get("values_pool"))

    @staticmethod
    def _clean_draft(item: dict) -> dict:
        """草稿下发前端的收敛形态（字段截断与 ingest 口径一致）。"""
        try:
            difficulty = max(1, min(int(item.get("difficulty") or 2), 5))
        except (TypeError, ValueError):
            difficulty = 2
        pool = item.get("values_pool")
        return {
            "title": str(item["title"]).strip()[:255],
            "description": (str(item.get("description") or "").strip() or None),
            "structure_type": str(item["structure_type"]),
            "initial_state": item["initial_state"],
            "expected_ops": item["expected_ops"],
            "values_pool": [str(v) for v in pool] if isinstance(pool, list) and pool else None,
            "hint": (str(item.get("hint") or "").strip() or None),
            "difficulty": difficulty,
            "kg_node_name": (str(item.get("kg_node_name") or "").strip()[:128] or None),
        }
