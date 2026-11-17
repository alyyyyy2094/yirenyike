"""工作台只读循环；业务动作只返回给学生确认的已有任务入口。"""
import asyncio
import json
import re
import unicodedata
from collections import deque
from time import monotonic
from typing import Annotated, Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError
from sqlalchemy import select

from app.models.learning_run import LearningActivity, LearningAttempt, LearningRun
from app.services.learning_course_status_service import method_progress
from app.services.learning_capabilities import capability_for_section
from app.services.learning_chapter_service import ACTIVE_RUN_STATUSES, RunSnapshot
from app.services.learning_run_service import LearningRunService
from app.services.learning_tool_access import require_answer_tool_access
from app.services.learning_tool_service import ReferenceInput, find_reference
from app.services.learning_topics import policy_for
from app.services.learning_trace_evidence import Checkpoint, TraceAlgorithm, TraceInput, compare_trace
from app.services.planning_client import PlanningClient

Message = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1600)]
GOALS = {"bfs": "复习 6.3 图的广度优先遍历（BFS），完成独立验证",
         "circular_queue": "复习 3.3 循环队列计数器，完成独立验证",
         "tree_inorder": "复习 5.3 二叉树的中序遍历，完成独立验证"}
_FORMAL_METHODS = {"bfs": ("6.3 图的遍历", "bfs"), "tree_inorder": ("5.3 二叉树的遍历", "inorder")}
MODEL_LIMIT = 4
TOOL_LIMIT = 3
_recent: dict[int, deque[float]] = {}
_STEP_MARKER = re.compile(r"第\s*([0-9]{1,2})\s*(?:步|个操作|次(?:操作)?)")
_QUEUE_LITERAL = re.compile(r"(?:完成后|后)?的?\s*队列\s*(?:是|为|:|=)?\s*(?:\[([^\[\]]*)\]|(空(?:队列)?))")
_QUEUE_FIELD = r"(front|rear|count)\s*[=:是为]\s*([0-9]+)"
_QUEUE_FIELDS = re.compile(rf"{_QUEUE_FIELD}(?:\s*[,、]\s*{_QUEUE_FIELD}){{0,2}}", re.IGNORECASE)
_TREE_FIELD_NAMES = {"当前": "node", "当前节点": "node", "节点": "node", "栈": "stack", "递归栈": "stack",
                     "已访问": "visited", "已访问序列": "visited"}
_TREE_FIELD = r"(当前(?:节点)?|节点|(?:递归)?栈|已访问(?:序列)?)\s*(?:[:=是为]\s*)?(\[[^\[\]]*\]|空|[A-Za-z0-9]+)"
_TREE_FIELDS = re.compile(rf"{_TREE_FIELD}(?:\s*[,、;]\s*{_TREE_FIELD}){{0,2}}")
_BFS_STEP_NOTE = "BFS 的起点入队算第 1 步，每次入队或出队各算一步。"
_INORDER_STEP_NOTE = "从进入根节点开始计步；进入、访问和返回各算一步，空子树不计步。栈从根写到栈顶，返回步记录离开的节点。"
_REUSE_RECORDS = re.compile(r"(?:沿用|保留|保持|照用).{0,12}(?:记录|步骤|状态|检查点)|(?:记录|步骤|状态|检查点).{0,6}(?:不变|照旧)")
_SOURCE_REQUEST = re.compile(r"(?:找|搜|推荐|发|给|查看).{0,16}(?:资料|教材|阅读链接)|(?:有哪些|有没有|哪里有).{0,12}(?:资料|教材)")
_QUESTION_SUFFIX = re.compile(r"\s*[,;。:!?]\s*(?:帮我|请|只|哪里|哪一|对不对|有问题|能否|怎么)")
_NONDEFAULT_STEP = {
    "bfs": re.compile(r"出队(?:才|时才)(?:算|计)(?:一|1)?步|入队不(?:单独)?(?:算|计)(?:一|1)?步"),
    "tree_inorder": re.compile(r"(?:只(?:有|在)?访问(?:时)?(?:才)?|访问(?:时)?才)(?:算|计)(?:一|1)?步|空子树(?:也|要|单独)计步"),
}
_EMPTY_SLOT = re.compile(r"空一[格槽]|(?:留|牺牲)(?:一|1)(?:个)?(?:槽位|位置)|不(?:用|使用)\s*count\b", re.IGNORECASE)
_CHECKPOINT_QUESTIONS = {
    "bfs": "你还记得某一步的队列吗？给我步号和当时的队列内容即可。",
    "circular_queue": "你还记得哪次操作后的状态？请写下步号和当时的 front、rear 或 count。",
    "tree_inorder": "能给我一个步号，以及当时的节点、递归栈或已访问序列吗？",
}
_CLARIFICATION_QUESTIONS = {
    "start": "这道图遍历题从哪个顶点开始？",
    "graph": "能发一下题目的边表吗？",
    "step_counting": f"{_BFS_STEP_NOTE}你记录步骤时采用的是这个口径吗？",
    "capacity": "这道循环队列题的容量是多少？",
    "operations": "题目要求按什么顺序入队或出队？",
    "root": "这棵二叉树的根节点是哪一个？",
    "tree": "能发一下各节点的左、右孩子吗？没有孩子的位置可以写「空」。",
    "question": "你现在最想核对哪一部分？",
}


class CheckpointBindingError(ValueError):
    """引文和结构化参数不同步；可请 Agent 在当前轮修复。"""


class CopilotTurn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    course_id: int = Field(gt=0, lt=2**63)
    message: Message
    history: list[Message] = Field(default_factory=list, max_length=3)
    run_id: str | None = Field(default=None, min_length=1, max_length=64)
    attempt_id: str | None = Field(default=None, min_length=1, max_length=64)


class ClarificationNeed(BaseModel):
    """模型只选择缺项，用户看到的追问由后端生成。"""
    reason: Literal["checkpoint", "start", "graph", "step_counting", "capacity", "operations", "root", "tree", "question"]
    algorithm: TraceAlgorithm | None = None

    def question(self) -> str:
        if self.reason == "checkpoint":
            note = _INORDER_STEP_NOTE if self.algorithm == "tree_inorder" else ""
            return _CHECKPOINT_QUESTIONS.get(self.algorithm, "能发一个有步号的中间状态吗？") + note
        if self.reason == "step_counting" and self.algorithm == "tree_inorder":
            return _INORDER_STEP_NOTE + "你记录时用的是这个计步方式吗？"
        return _CLARIFICATION_QUESTIONS[self.reason]


def _budget(student: int) -> None:
    now = monotonic()
    for owner in tuple(_recent):
        records = _recent[owner]
        while records and records[0] <= now - 60:
            records.popleft()
        if not records:
            del _recent[owner]
    records = _recent.setdefault(student, deque())
    if len(records) >= 8:
        raise HTTPException(429, "副驾请求频率过高，请稍后再试。")
    records.append(now)


def _trace_reply(value: dict) -> str:
    note = {"bfs": _BFS_STEP_NOTE, "tree_inorder": _INORDER_STEP_NOTE}.get(value["algorithm"], "")
    if value["status"] == "needs_steps":
        return ("仅凭最终结果还不能定位过程。"
                + _CHECKPOINT_QUESTIONS[value["algorithm"]] + note)
    if value["status"] == "observed_match":
        reply = f"按这次采用的题面条件复算，你给出的 {value['observed']} 个检查点都一致。未记录的步骤还无法判断。"
        return reply + note
    chosen = value["chosen"]
    displayed = "、".join(chosen) or "空" if isinstance(chosen, list) else str(chosen)
    if value["algorithm"] == "bfs":
        action = "入队" if value["event"] == "enqueue" else "出队"
        duplicate_hint = "同一顶点入队时就应标记。" if len(set(chosen)) < len(chosen) else ""
        return (f"按{value['order']}复算，第一处可观察偏差在第 {value['step']} 步。"
                f"你记录的队列是「{displayed}」。核对 {value['vertex']} {action}后，"
                f"这一操作到底应让队列改变几项。{duplicate_hint}{_BFS_STEP_NOTE}")
    if value["algorithm"] == "tree_inorder":
        field = {"node": "本步节点", "visited": "已访问序列", "stack": "递归栈"}[value["field"]]
        hint = {"node": "分清进入子树、访问节点与返回三种动作。",
                "visited": "核对当时是否已完成左子树；只有执行访问时才把节点加入序列。",
                "stack": "核对当时是进入了新节点还是处理完两个子树后返回。"}[value["field"]]
        return (f"第一处可观察偏差在第 {value['step']} 步的{field}，你记录的是「{displayed}」。"
                f"{hint}{note}未记录的步骤还无法判断。")
    return (f"第一处可观察偏差在第 {value['step']} 个操作后的 {value['field']}，"
            f"你记录的是 {displayed}。检查这次操作是否成功，再确定下标或计数是否应更新。"
            "未记录的中间状态不能据此推断。")


def _step_spans(text: str) -> dict[int, str]:
    text = unicodedata.normalize("NFKC", text)
    markers = list(_STEP_MARKER.finditer(text))
    spans = {int(marker[1]): text[marker.end():markers[index+1].start() if index+1 < len(markers) else None]
             for index, marker in enumerate(markers)}
    if len(spans) != len(markers):
        raise CheckpointBindingError("检查点原话中存在冲突的步号，请引用同一份记录。")
    return spans


def _literal_points(algorithm: str, spans: dict[int, str]) -> dict[int, Checkpoint]:
    """仅恢复明确写出的状态；有歧义的片段交还给 Agent，不猜值。"""
    points = {}
    for step, span in spans.items():
        value = span.strip(" ,，、;；。\t\r\n")
        if algorithm == "bfs" and (queue := _QUEUE_LITERAL.fullmatch(value)):
            labels = [part.strip() for part in re.split(r"[,、→]", queue[1] or "")] if queue[1] and queue[1].strip() else []
            points[step] = Checkpoint(step=step, queue=labels)
        elif algorithm == "circular_queue":
            value = re.sub(r"^(?:完成后|后|的|:|\s)+", "", value)
            if _QUEUE_FIELDS.fullmatch(value):
                fields = re.findall(_QUEUE_FIELD, value, flags=re.IGNORECASE)
                state = {name.lower(): int(number) for name, number in fields}
                if len(state) != len(fields):
                    raise CheckpointBindingError("同一步状态字段重复，请引用无冲突的记录。")
                points[step] = Checkpoint(step=step, **state)
        elif algorithm == "tree_inorder":
            value = re.sub(r"^(?:完成后|后|:|\s)+", "", value)
            if not _TREE_FIELDS.fullmatch(value):
                continue
            state = {}
            for name, raw in re.findall(_TREE_FIELD, value):
                field = _TREE_FIELD_NAMES[name]
                if field in state:
                    raise CheckpointBindingError("同一步状态字段重复，请引用无冲突的记录。")
                if field == "node" and re.fullmatch(r"[A-Za-z0-9]+", raw):
                    state[field] = raw
                elif field != "node" and (raw == "空" or raw.startswith("[")):
                    labels = raw[1:-1].strip()
                    state[field] = [part.strip() for part in re.split(r"[,、→]", labels)] if labels else []
                else:
                    raise CheckpointBindingError("本步节点应是一个标签；递归栈和已访问序列用方括号或「空」。")
            points[step] = Checkpoint(step=step, **state)
    return points


def _mentions_checkpoint(text: str, algorithm: str | None) -> bool:
    try:
        spans = {step: _QUESTION_SUFFIX.split(span.split("。", 1)[0], maxsplit=1)[0]
                 for step, span in _step_spans(text).items()}
        return any(_literal_points(item, spans) for item in ((algorithm,) if algorithm else _CHECKPOINT_QUESTIONS))
    except (CheckpointBindingError, ValidationError):
        return False


def _has_current_checkpoints(texts: list[str], algorithm: str | None) -> bool:
    return _mentions_checkpoint(texts[-1], algorithm) or (
        bool(_REUSE_RECORDS.search(texts[-1]))
        and any(_mentions_checkpoint(text, algorithm) for text in texts[:-1])
    )


def _trace_conflict(algorithm, message: str) -> tuple[str, str] | None:
    """学生明确声明不同规则时，不用默认规则替代。"""
    if not isinstance(algorithm, str):
        return None
    wording = unicodedata.normalize("NFKC", message)
    if algorithm == "circular_queue" and _EMPTY_SLOT.search(wording):
        return "unsupported", "你采用的是空一槽或非计数器方案，不能用计数器规则核对。"
    if pattern := _NONDEFAULT_STEP.get(algorithm):
        if any(not wording[:match.start()].endswith(("不是", "并非", "不按")) for match in pattern.finditer(wording)):
            note = _BFS_STEP_NOTE if algorithm == "bfs" else _INORDER_STEP_NOTE
            return "clarify", "你给出的计步方式和工作台不同，不能直接比步号。" + note + "愿意换成这个口径核对吗？"
    return None


def _checked_trace(args: dict, texts: list[str]) -> dict:
    args = dict(args)
    quote = args.pop("quote", "")
    data = TraceInput.model_validate(args)
    if not isinstance(quote, str) or (quote and not any(quote in text for text in texts)):
        raise CheckpointBindingError("quote 必须是学生消息中的连续原文。")
    spans = _step_spans(quote)
    literal = _literal_points(data.algorithm, spans)
    if not data.checkpoints and not spans:
        # 未引用时只提示重提参数，不自动采用聊天正文。
        if _has_current_checkpoints(texts, data.algorithm):
            raise CheckpointBindingError("已有检查点，请补上原话 quote 及 checkpoints 后重试 trace。")
    if spans and not data.checkpoints and literal.keys() != spans.keys():
        raise CheckpointBindingError("quote 已含步骤，须将步号和观测值转为 checkpoints 后重试 trace。")
    if data.checkpoints:
        if not spans:
            raise CheckpointBindingError("检查点缺少学生原话依据。")
        for point in data.checkpoints:
            span = spans.get(point.step, "")
            if point.step in literal:
                faithful = point == literal[point.step]
            elif data.algorithm == "tree_inorder":
                faithful = False
            elif point.queue is not None:
                tokens = re.findall(r"[A-Za-z][A-Za-z0-9]*|[0-9]+", span)
                faithful = bool(point.queue) and tokens == point.queue
            else:
                fields = re.findall(_QUEUE_FIELD, span, flags=re.IGNORECASE)
                matches = {name.lower(): int(value) for name, value in fields}
                faithful = len(matches) == len(fields) and matches == point.model_dump(
                    exclude_none=True, exclude={"step", "queue"})
            if not span or not faithful:
                raise CheckpointBindingError("检查点标识与原话不一致。")
    supplied = {point.step for point in data.checkpoints}
    missing = spans.keys() - supplied
    if not missing <= literal.keys():
        raise CheckpointBindingError("并非所有已引用的步骤都已转成 checkpoints，请重新提取。")
    if missing:
        points = [*data.checkpoints, *(point for step, point in literal.items() if step in missing)]
        data = TraceInput.model_validate({**args, "checkpoints": [point.model_dump() for point in points]})
    return compare_trace(data)


def _manual_trace(message: str) -> dict:
    """显式手动输入，按字段解析；模型不可用时也能复算。"""
    lines = message.splitlines()
    algorithm = {"核对步骤 BFS": "bfs", "核对步骤 循环队列": "circular_queue",
                 "核对步骤 中序遍历": "tree_inorder"}.get(lines[0].strip())
    if algorithm is None:
        raise ValueError("请选择 BFS、循环队列或中序遍历核对模板。")
    data: dict = {"algorithm": algorithm, "checkpoints": []}
    if algorithm == "tree_inorder":
        data["children"] = {}
    for line in lines[1:]:
        if not line.strip():
            continue
        label, separator, content = line.replace("：", ":", 1).partition(":")
        label, content = label.strip(), content.strip()
        if not separator:
            raise ValueError("每行请填写「字段：值」。")
        values = [part.strip() for part in re.split(r"[,，、]", content)] if content else []
        if label == "边" and "edges" not in data:
            data["edges"] = [[vertex.strip() for vertex in edge.split("-")] for edge in values]
        elif label == "起点" and "start" not in data:
            data["start"] = content
        elif label.startswith("邻点 ") and algorithm == "bfs":
            vertex = label.removeprefix("邻点 ").strip()
            order = data.setdefault("neighbor_order", {})
            if vertex in order:
                raise ValueError("同一顶点只填写一次邻点顺序。")
            order[vertex] = values
        elif label == "容量" and "capacity" not in data:
            data["capacity"] = int(content)
        elif label == "操作" and "operations" not in data:
            data["operations"] = [None if v == "出队" else int(v) for v in values]
        elif label == "根" and algorithm == "tree_inorder" and "root" not in data:
            data["root"] = content
        elif label.startswith("孩子 ") and algorithm == "tree_inorder":
            node = label.removeprefix("孩子 ").strip()
            if node in data["children"] or len(values) != 2 or not all(values):
                raise ValueError("同一节点只写一行，依次写左、右孩子，空位置写「空」。")
            data["children"][node] = dict(zip(("left", "right"), (None if v == "空" else v for v in values)))
        elif (match := re.fullmatch(r"第\s*([0-9]+)\s*步", label)):
            point: dict = {"step": int(match[1])}
            if algorithm == "bfs":
                point["queue"] = [] if values == ["空"] else values
            elif algorithm == "tree_inorder":
                parsed = _literal_points(algorithm, {point["step"]: unicodedata.normalize("NFKC", content)})
                if not parsed:
                    raise ValueError("中序检查点请填写节点、栈或已访问序列。")
                point = parsed[point["step"]].model_dump(exclude_none=True)
            else:
                for value in values:
                    field, eq, number = value.partition("=")
                    field = field.strip()
                    if not eq or field not in ("front", "rear", "count") or field in point:
                        raise ValueError("循环队列检查点请填写 front=数值、rear=数值或 count=数值。")
                    point[field] = int(number)
            data["checkpoints"].append(point)
        else:
            raise ValueError("存在未识别或重复的字段，请对照模板。")
    return compare_trace(TraceInput.model_validate(data))


class WorkspaceCopilot:
    def __init__(self, model=None):
        self.model = model or PlanningClient()
        self.control = LearningRunService()

    async def _attempt(self, db, student, course_id, data):
        row = await db.get(LearningAttempt, data.attempt_id, populate_existing=True)
        if row is None or row.stu_id != student or (data.run_id and row.run_id != data.run_id):
            raise HTTPException(404, "作答不存在")
        run = await self.control._run(db, student, row.run_id)
        if run.course_id != course_id:
            raise HTTPException(404, "作答不属于本课程")
        if row.status != "synced" or not row.submitted_at:
            return {"status": "needs_submitted_receipt"}
        activity = await db.get(LearningActivity, row.activity_id)
        if activity is None or activity.run_id != run.id or activity.stu_id != student:
            raise HTTPException(404, "作答活动不存在")
        resource = await self.control._resource(db, run, activity)
        if row.resource_version != resource.version:
            raise HTTPException(409, "作答版本已变化，请重新打开回执")
        content = resource.content or {}
        form = content.get("external_exercise") or {}
        return {"status": "submitted", "resource_id": resource.id, "version": resource.version,
                "body": str(content.get("question_description") or "")[:800],
                "answer": str(row.answer or "")[:160], "correct": row.correct, "assisted": row.assisted,
                "instance": {key: form[key] for key in ("form", "graph", "capacity", "operations") if key in form}}

    async def _formal(self, db, student, course_id, algorithm):
        if not isinstance(algorithm, str) or algorithm not in GOALS:
            return None
        rows = (await db.execute(select(LearningRun).where(
            LearningRun.stu_id == student, LearningRun.course_id == course_id,
            LearningRun.status.in_(ACTIVE_RUN_STATUSES),
        ).order_by(LearningRun.updated_at.desc()).limit(50))).scalars().all()
        for run in rows:
            inputs = run.planning_input or {}
            if algorithm in _FORMAL_METHODS:
                section, method = _FORMAL_METHODS[algorithm]
                anchor = inputs.get("goal_capability") or {}
                section_uid = anchor.get("section_uid") or ""
                snapshot = RunSnapshot(str(run.id), run.scope, run.status, run.node_uid,
                                       run.node_name, inputs, run.updated_at)
                verified_match = any(
                    item.method == method and item.progress.run_id == run.id
                    for item in method_progress(section_uid, capability_for_section(section), [snapshot])
                )
                if not verified_match:
                    continue
                await self.control._catalog(db, run)
            elif not run.scope.startswith("node:") or policy_for(run).get("capability_id") != "queue.circular_counter":
                continue
            else:
                await self.control._catalog(db, run)
            return {"kind": "resume", "run_id": run.id, "goal": run.goal}
        return {"kind": "confirm_goal", "goal": GOALS[algorithm]}

    async def run(self, db, student: int, data: CopilotTurn) -> dict:
        await self.control._course(db, student, data.course_id)
        if data.run_id:
            run = await self.control._run(db, student, data.run_id)
            if run.course_id != data.course_id:
                raise HTTPException(404, "学习任务不属于本课程")
        if data.attempt_id:
            owns = await db.scalar(select(LearningAttempt.id).join(LearningRun).where(
                LearningAttempt.id == data.attempt_id, LearningAttempt.stu_id == student,
                LearningRun.stu_id == student, LearningRun.course_id == data.course_id,
                *((LearningAttempt.run_id == data.run_id,) if data.run_id else ())))
            if owns is None:
                raise HTTPException(404, "作答不存在")
        await require_answer_tool_access(db, student)
        _budget(student)
        texts, observations, actions, seen = [*data.history, data.message], [], [], set()
        allowed = ["trace", "sources", "formal"] + (["attempt"] if data.attempt_id else [])
        role, trace, attempt, sources = "tutoring", None, None, []
        binding_failed = False
        used, model_steps = 0, 0

        def reply(status, message, proposal=None):
            return {"status": status, "reply": message, "proposal": proposal, "actions": actions,
                    "model_steps": model_steps, "tool_calls": used, "sources": sources,
                    "evidence": ({k: v for k, v in trace.items() if k != "expected"} if trace else None)}

        def binding_reply():
            return reply("clarify", "这次没能把引用的步骤和题面对应起来。你可以用下方的核对模板复算已有记录。")

        if data.message.startswith("核对步骤 "):
            try:
                trace = _manual_trace(data.message)
            except ValueError:
                return reply("clarify", "输入未能复算。请对照核对模板，检查字段、边、操作以及步号。")
            used, actions = 1, ["trace"]
            return reply("clarify" if trace["status"] == "needs_steps" else "answered", _trace_reply(trace))

        try:
            async with asyncio.timeout(30):
                for _ in range(MODEL_LIMIT):
                    # 查询后的空闲阶段释放数据库连接，不在模型网络调用期间占用事务。
                    await db.rollback()
                    model_steps += 1
                    raw = await self.model.workspace_step(student, {"role": role, "messages": texts,
                        "tools": allowed if used < TOOL_LIMIT else [], "observations": observations})
                    step = raw["decision"]
                    action, args = step.get("action"), step.get("args", {})
                    if action in ("clarify", "finish", "unsupported"):
                        await require_answer_tool_access(db, student)
                        if binding_failed:
                            return binding_reply()
                        if action == "clarify":
                            try:
                                need = ClarificationNeed.model_validate(args)
                            except ValidationError:
                                need = ClarificationNeed(reason="question")
                            if (need.reason == "checkpoint" and used < TOOL_LIMIT and len(observations) < TOOL_LIMIT
                                    and _has_current_checkpoints(texts, need.algorithm)):
                                # 模型把已有的步骤误判为缺项；给一次机会补传，不要求学生重贴。
                                binding_failed = True
                                role = "diagnosis"
                                observations.append({"tool": "trace", "code": "CHECKPOINT_BINDING",
                                                     "error": "已有检查点。沿用题面，引用并提取记录后调用 trace。"})
                                continue
                            return reply("clarify", need.question())
                        if action == "unsupported":
                            return reply("unsupported", "目前无法按这个要求核对。你可以继续问当前学习内容，或使用正式学习入口。")
                        text = step.get("reply")
                        if isinstance(text, str) and text.strip() and attempt and attempt["status"] == "submitted":
                            return reply("answered", text.strip()[:700])
                        if sources:
                            if _SOURCE_REQUEST.search(data.message):
                                return reply("answered", "找到可对照的资料，打开下方链接即可查看。")
                            return reply("clarify", "下方是相关资料。资料索引不能核对这道题的具体结果；当前没有足够的可复算证据。")
                        break
                    if not isinstance(action, str) or action not in allowed or not isinstance(args, dict) or used >= TOOL_LIMIT:
                        break
                    if action == "trace" and (conflict := _trace_conflict(args.get("algorithm"), data.message)):
                        await require_answer_tool_access(db, student)
                        return reply(*conflict)
                    identity = json.dumps([action, args], sort_keys=True, ensure_ascii=False)
                    if identity in seen:
                        break
                    seen.add(identity)
                    used += 1
                    await require_answer_tool_access(db, student)
                    actions.append(action)
                    try:
                        if action == "formal":
                            if (not re.search(r"正式|复习|独立验证|检验|测一下", data.message)
                                    or re.search(r"(?:不想|不用|不要|先不|暂不|别|不做).{0,5}(?:正式|复习|独立验证|检验|测一下)", data.message)):
                                raise ValueError("本轮尚未明确请求正式学习。")
                            proposal = await self._formal(db, student, data.course_id, args.get("algorithm"))
                            if proposal:
                                return reply("proposed", "可以继续已有任务。" if proposal["kind"] == "resume"
                                             else "可以进入原来的正式学习流程，请先核对并确认目标。", proposal)
                            raise ValueError("当前试点没有可确认的任务安排。")
                        if action == "attempt":
                            role = "diagnosis"
                            attempt = await self._attempt(db, student, data.course_id, data)
                            value = attempt
                        elif action == "sources":
                            query = ReferenceInput.model_validate(args)
                            value = find_reference(query)
                            sources = value["sources"][:3]
                        else:
                            role = "diagnosis"
                            trace = _checked_trace(args, texts)
                            return reply("clarify" if trace["status"] == "needs_steps" else "answered", _trace_reply(trace))
                        observations.append({"tool": action, "result": value})
                    except CheckpointBindingError as error:
                        binding_failed = True
                        trace = None
                        observations.append({"tool": "trace", "code": "CHECKPOINT_BINDING", "error": str(error)[:300]})
                    except (ValidationError, ValueError) as error:
                        observations.append({"tool": action, "error": str(error)[:300]
                                             if not isinstance(error, ValidationError) else "工具参数不完整或格式错误"})
        except (TimeoutError, HTTPException) as error:
            if isinstance(error, HTTPException) and error.status_code != 503:
                raise
            await require_answer_tool_access(db, student)
            if binding_failed:
                return binding_reply()
            return reply("unavailable", "副驾暂时未收到模型结果。你可以用下方的步骤核对模板，或继续原来的正式学习。")
        await require_answer_tool_access(db, student)
        if binding_failed:
            return binding_reply()
        return reply("clarify", "这次还没拿到足够证据。请给出具体题面、条件和希望核对的一步。")
