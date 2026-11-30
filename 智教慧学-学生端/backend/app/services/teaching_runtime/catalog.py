"""P1 首批两个只读动作的合同适配。

- `find_reference`：公开目录与在线索引，只对外发送公共课程术语。
- `read_learning_evidence`：本人课程、异步数据库上下文，输出投影不含题面/答案。

生产调用仍通过既有服务；本模块只提供统一执行器所需的窄输入/输出模型。
"""
from __future__ import annotations

import re
from typing import Any, Literal, Protocol

import httpx
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.core.account_scope import service_headers
from app.core.config import settings
from app.models.kg_graph import KgGraph
from app.models.teaching_runtime import LearningTurn

from app.schemas.learning_section import DiagnoseSectionRequest
from app.schemas.learning_evidence import EvidenceSnapshot
from app.services.learning_internal_tools import (
    ResumableRunsInput,
    list_resumable_runs,
    read_learning_evidence,
)
from app.services.learning_memory import read_learning_history
from app.services.learning_memory.trace_memory import session_summary
from app.services.learning_materials import MaterialQuoteInput, read_chat_material, verify_quotes
from app.services.learning_external_exercises import exercise_references
from app.services.learning_reference_search import discoverable_link
from app.services.learning_online_search import discover, discover_by_public_title, public_query
from app.services.learning_open_review import OpenReviewInput, open_review
from app.services.learning_public_resources import public_exercise_collections
from app.services.learning_method_visuals import build_visualization
from app.services.learning_quantitative import QuantitativeInput, analyze
from app.services.learning_run_service import LearningRunService
from app.services.learning_tool_service import (
    ExampleInput,
    ExerciseInput,
    ReferenceInput,
    find_exercise,
    find_reference,
    simulate_example,
)
from app.services.learning_tool_topics import topic_from_message
from app.services.learning_trace_evidence import TraceInput, compare_trace
from app.services.learning_workspace_sections import (
    DiscussionSection,
    course_index,
    readable_section,
)
from app.services.teaching_runtime.contracts import (
    GuardPolicy,
    ToolContext,
    ToolDefinition,
    ToolScope,
)
from app.services.teaching_runtime.executor import ToolAdapter, ToolExecutor
from app.services.learning_process_demo import ProcessDemo


class FindReferenceInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    query: str = Field(min_length=1, max_length=120)
    section_code: str | None = Field(default=None, pattern=r"^\d{1,2}\.\d{1,2}$")
    online: Literal["never", "fallback", "expand"] = "never"
    kind: Literal["reading", "exercise"] = "reading"


class ReferenceSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str
    original_title: str
    url: str
    guide: str
    publisher: str
    language: str
    id: str = ""
    license_url: str = ""
    use: Literal["link_only"] = "link_only"
    kind: str = "topic"
    version: str = ""
    license_label: str = ""
    alternate_url: str | None = None
    review_status: str = ""
    review_version: str = ""
    allowed_uses: list[Literal["link"]] = Field(default_factory=lambda: ["link"])


class FindReferenceOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sources: list[ReferenceSource] = Field(default_factory=list)
    clarification: str | None = None
    online_status: Literal["searched", "empty", "unavailable", "disabled", "no_topic"] | None = None


class LearningEvidenceInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    course_id: int = Field(ge=1)
    section_uid: str = Field(min_length=1, max_length=160)
    limit: int = Field(default=5, ge=1, le=10)


class LearningEvidenceRecentError(BaseModel):
    """错题只保留归属与受助状态；题面、选项、答案、解析和来源不进入证据工具。"""

    model_config = ConfigDict(extra="ignore")

    attempt_id: str
    activity_id: str = ""
    mode: str = ""
    assisted: bool = False
    submitted_at: str | None = None


class LearningEvidenceOutput(BaseModel):
    """只保留证据与就绪字段；题面、选项、标准答案和讲解不进入本动作输出。"""

    model_config = ConfigDict(extra="ignore")

    course_id: int = Field(ge=1)
    status: str
    message: str = ""
    section_uid: str
    section_name: str
    capability_id: str | None = None
    readiness: dict[str, Any] | None = None
    evidence: dict[str, Any] | None = None
    progress: dict[str, Any] | None = None
    priority: float = 0
    recent_errors: list[LearningEvidenceRecentError] = Field(default_factory=list)
    stuck_points: list[dict[str, Any]] = Field(default_factory=list)
    mistake_patterns: list[dict[str, Any]] = Field(default_factory=list)
    prerequisites: list[dict[str, Any]] = Field(default_factory=list)
    learner_evidence: EvidenceSnapshot | None = None


class LearningEvidencePort(Protocol):
    async def read(self, ctx: ToolContext, args: LearningEvidenceInput) -> dict[str, Any]:
        ...


class ExistingLearningEvidencePort:
    """用现有小节诊断服务读取本人证据；不提交事务、不写学习账本。"""

    def __init__(self, db: Any, student: int):
        self._db = db
        self._student = student

    async def read(self, ctx: ToolContext, args: LearningEvidenceInput) -> dict[str, Any]:
        request = DiagnoseSectionRequest(
            course_id=args.course_id, section_uid=args.section_uid, limit=args.limit,
        )
        return await read_learning_evidence(request, self._db, self._student)


class ReadVisibleSourceInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    course_id: int = Field(ge=1)
    section_uid: str = Field(min_length=1, max_length=160)


class ReadVisibleSourceOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    course_id: int = Field(ge=1)
    section_uid: str
    section_name: str
    title: str
    chunk_id: str
    version: str
    content: str


class ReadVisibleSourcePort(Protocol):
    async def read(self, ctx: ToolContext, args: ReadVisibleSourceInput) -> dict[str, Any]:
        ...


class ExistingVisibleSourcePort:
    """只读当前学生可见教材切片；不返回题库题面、答案或未授权资料。"""

    def __init__(self, db: Any, student: int):
        self._db = db
        self._student = student

    async def read(self, ctx: ToolContext, args: ReadVisibleSourceInput) -> dict[str, Any]:
        index = await course_index(self._db, args.course_id)
        node = index.nodes_by_uid.get(args.section_uid)
        if node is None:
            from fastapi import HTTPException

            raise HTTPException(404, "小节不存在或不可访问")
        course = await LearningRunService()._course(self._db, self._student, args.course_id)
        section = DiscussionSection(node["uid"], node["name"])
        readable = await readable_section(self._db, course, self._student, section)
        if readable is None:
            from fastapi import HTTPException

            raise HTTPException(404, "当前小节没有可见教材切片")
        content, source = readable
        return {
            "course_id": args.course_id,
            "section_uid": args.section_uid,
            "section_name": node["name"],
            "title": source["title"],
            "chunk_id": str(source["chunk_id"]),
            "version": source["version"],
            "content": content,
        }


class FactCardInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    course_id: int = Field(ge=1)
    concept: str = Field(min_length=1, max_length=120)


class FactCardOutput(BaseModel):
    """事实卡只读投影；没有事实卡时 found=false，不补造内容。"""

    model_config = ConfigDict(extra="forbid")

    found: bool
    ambiguous: bool = False
    concept: str
    query_name: str = ""
    node_id: str | None = None
    uid: str | None = None
    type: str = ""
    primary_section_uid: str | None = None
    graph_name: str = ""
    cards: list[dict[str, Any]] = Field(default_factory=list)
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    review_status: str = "unreviewed"
    suggestions: list[str] = Field(default_factory=list)
    candidates: list[dict[str, Any]] = Field(default_factory=list)
    message: str = ""


class FactCardPort(Protocol):
    async def read(self, ctx: ToolContext, args: FactCardInput) -> dict[str, Any]:
        ...


class ExistingFactCardPort:
    """按课程绑定图读取事实卡；经 AI 只读接口，后端不复制图谱查询。"""

    def __init__(self, db: Any, student: int):
        self._db = db
        self._student = student

    async def read(self, ctx: ToolContext, args: FactCardInput) -> dict[str, Any]:
        course = await LearningRunService()._course(self._db, self._student, args.course_id)
        graph = await self._db.get(KgGraph, course.kg_id)
        if graph is None:
            from fastapi import HTTPException

            raise HTTPException(404, "课程图谱不存在或不可访问")
        headers = service_headers()
        headers.setdefault("X-Student-ID", str(self._student))
        try:
            async with httpx.AsyncClient(trust_env=False, timeout=8.0) as client:
                response = await client.get(
                    f"{settings.AI_SERVICE_URL}/kg/graph/fact-card",
                    params={"concept": args.concept, "graph_name": graph.graph_name},
                    headers=headers,
                )
                response.raise_for_status()
                return response.json()
        except httpx.HTTPStatusError as exc:
            from fastapi import HTTPException

            if exc.response.status_code in (404, 422):
                raise HTTPException(exc.response.status_code, "事实卡概念名不合法") from None
            raise HTTPException(503, "图谱事实卡暂时不可读") from None
        except (httpx.HTTPError, ValueError):
            from fastapi import HTTPException

            raise HTTPException(503, "图谱事实卡暂时不可读") from None


class FactCardAdapter:
    def __init__(self, port: FactCardPort):
        self._port = port

    async def __call__(self, args: FactCardInput, ctx: ToolContext) -> dict[str, Any]:
        return await self._port.read(ctx, args)


class ExampleOutput(BaseModel):
    """确定性演算结果保留原工具字段；只读、不计分。"""

    model_config = ConfigDict(extra="allow")

    algorithm: str
    description: str = ""


class ExerciseOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    exercises: list[dict[str, Any]] = Field(default_factory=list)
    collections: list[ReferenceSource] = Field(default_factory=list)


class MethodInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    method: str = Field(min_length=1, max_length=40, pattern=r"^[a-z0-9_]+$")


class MethodOutput(BaseModel):
    model_config = ConfigDict(extra="allow")
    method: str
    label: str
    summary: str
    steps: list[dict[str, Any]]


class QuantitativeOutput(BaseModel):
    model_config = ConfigDict(extra="allow")
    kind: Literal["arithmetic", "table", "expression"]
    summary: str


class MaterialQuoteFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quote: str
    found: bool
    line_start: int | None = Field(ge=1)
    line_end: int | None = Field(ge=1)
    occurrences: int = Field(ge=0)


class MaterialQuoteOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_turn: str
    source_name: str
    findings: list[MaterialQuoteFinding]


class OpenReviewOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rubric_id: str
    profile: str
    topic_rubric_id: str | None
    topic_checkpoints: list[str]
    source_turn: str
    criteria: list[dict[str, Any]]
    review_status: Literal["pending_manual_review"]
    formal_score: None
    recorded_grade: Literal[False]


class TraceCompareOutput(BaseModel):
    """检查点核对结果；差异只报告首个已记录字段，不补造未记录步骤。"""

    model_config = ConfigDict(extra="allow")

    status: str
    algorithm: str
    observed: int = 0
    rule: str = ""
    order: str = ""


class ResumableRunsOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    course_id: int = Field(ge=1)
    runs: list[dict[str, Any]] = Field(default_factory=list)


class ResumableRunsPort(Protocol):
    async def read(self, ctx: ToolContext, args: ResumableRunsInput) -> dict[str, Any]:
        ...


class ExistingResumableRunsPort:
    def __init__(self, db: Any, student: int):
        self._db = db
        self._student = student

    async def read(self, ctx: ToolContext, args: ResumableRunsInput) -> dict[str, Any]:
        return await list_resumable_runs(args, self._db, self._student)


class LearningHistoryInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    course_id: int = Field(ge=1)
    limit: int = Field(default=8, ge=1, le=20)


class LearningHistoryOutput(BaseModel):
    model_config = ConfigDict(extra="allow")

    session: dict[str, Any] = Field(default_factory=dict)
    profile: dict[str, Any] = Field(default_factory=dict)
    boundary: str = ""


class ExistingLearningHistoryPort:
    def __init__(self, db: Any, student: int):
        self._db = db
        self._student = student

    async def read(self, ctx: ToolContext, args: LearningHistoryInput) -> dict[str, Any]:
        from sqlalchemy import select

        from app.models.teaching_runtime import LearningTurn
        from app.services.learning_evidence_snapshot import LearningEvidenceSnapshotService

        rows = (await self._db.execute(
            select(LearningTurn).where(
                LearningTurn.stu_id == self._student,
                LearningTurn.conversation_id == f"course:{self._student}:{args.course_id}",
                LearningTurn.deleted_at.is_(None),
            ).order_by(LearningTurn.created_at.desc()).limit(args.limit)
        )).scalars().all()
        turns = [{
            "turn_id": row.id,
            "revision": row.revision,
            "capability": str((row.input or {}).get("capability") or "tutor"),
            "message": str((row.input or {}).get("message") or "")[:120],
            "goal": str(((row.result or {}).get("teaching") or {}).get("goal", {}).get("text") or ""),
            "strategy": str((((row.result or {}).get("teaching") or {}).get("strategy") or {}).get("intent") or ""),
            "status": row.status,
            "artifacts": [{
                "type": str((item or {}).get("type") or ""),
                "status": str((item or {}).get("status") or ""),
                "source_refs": list((item or {}).get("source_refs") or [])[:8],
                "summary": str(((item or {}).get("data") or {}).get("summary") or "")[:160],
            } for item in ((row.result or {}).get("artifacts") or [])[:3]],
        } for row in rows]
        try:
            snapshot = await LearningEvidenceSnapshotService().build(
                self._db, self._student, args.course_id)
            payload = snapshot.model_dump(mode="json")
        except Exception:
            payload = {}
        return read_learning_history(payload, turns)


class ReviewDueInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    course_id: int = Field(ge=1)
    limit: int = Field(default=10, ge=1, le=20)


class ReviewDueOutput(BaseModel):
    model_config = ConfigDict(extra="allow")

    items: list[dict[str, Any]] = Field(default_factory=list)
    due: int = 0


class ExistingReviewDuePort:
    def __init__(self, db: Any, student: int):
        self._db = db
        self._student = student

    async def read(self, ctx: ToolContext, args: ReviewDueInput) -> dict[str, Any]:
        from app.services.consolidation_service import ReviewService

        due = await ReviewService().due_items(self._student, self._db, args.limit)
        items = list(due.get("items") or []) if isinstance(due, dict) else []
        return {"items": items[:args.limit], "due": len(items)}


class StudyPlanInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    course_id: int = Field(ge=1)


class StudyPlanOutput(BaseModel):
    model_config = ConfigDict(extra="allow")

    plans: list[dict[str, Any]] = Field(default_factory=list)


class ExistingStudyPlanPort:
    def __init__(self, db: Any, student: int):
        self._db = db
        self._student = student

    async def read(self, ctx: ToolContext, args: StudyPlanInput) -> dict[str, Any]:
        from app.services.learning_course_status_service import LearningStudyPlanService

        result = await LearningStudyPlanService().current(self._db, self._student, args.course_id)
        return result.model_dump(mode="json") if hasattr(result, "model_dump") else {"plans": []}


class FindReferenceAdapter:
    async def __call__(self, args: FindReferenceInput, ctx: ToolContext) -> dict[str, Any]:
        topic = public_query(args.query, args.section_code) if args.online != "never" else ""
        if args.kind == "exercise":
            if ctx.independent_check_active:
                return {"sources": [], "clarification": "独立验证期间暂不查外部练习。"}
            scope = topic_from_message(args.query)
            method = scope["method"]
            section = (args.section_code or scope["section_code"]
                       or {"bfs": "6.3", "circular_queue": "3.3"}.get(method, ""))
            exercises = [
                {**{name: row[name] for name in ReferenceSource.model_fields if name in row},
                 "original_title": row["title"], "guide": row.get("guide", "打开原站练习查看题面。")}
                for row in exercise_references(section, method)
            ]
            result = {"sources": [*exercises, *public_exercise_collections(args.section_code or "")]}
        else:
            result = find_reference(ReferenceInput(query=args.query, section_code=args.section_code))
            if topic and not result["sources"]:
                result = find_reference(ReferenceInput(query=topic, section_code=args.section_code))
        language = ("英文" if re.search(r"英文|英语", args.query) else
                    "中文" if re.search(r"中文|汉语", args.query) else None)
        local = [row for row in result["sources"] if not language or row.get("language") == language]
        result = {**result, "sources": local}
        curated = [row for row in local if row.get("kind", "topic") in ("topic", "exercise")]
        if (args.online == "never" or ctx.independent_check_active or args.online == "fallback" and curated):
            return result
        if not settings.TEACHING_RUNTIME_ONLINE_SEARCH_ENABLED:
            return {**result, "online_status": "disabled"}
        if topic:
            links, status = await discover(topic, language or "中文", args.kind, allow_other_language=language is None)
        elif args.kind == "reading" and language != "英文":
            links, status = await discover_by_public_title(args.query)
        else:
            return {**result, "online_status": "no_topic"}
        if links:
            known = {row["url"] for row in local}
            online = []
            for row in links:
                if row["url"] not in known and discoverable_link(row["url"]):
                    online.append(row)
                    known.add(row["url"])
            directories = [row for row in local if row.get("kind", "topic") not in ("topic", "exercise")]
            head = curated[:3] + online[:3]
            return {"sources": head + (curated[3:] + directories)[:6 - len(head)],
                    "online_status": status}
        return {**result, "online_status": status}


class LearningEvidenceAdapter:
    def __init__(self, port: LearningEvidencePort):
        self._port = port

    async def __call__(self, args: LearningEvidenceInput, ctx: ToolContext) -> dict[str, Any]:
        return await self._port.read(ctx, args)


class FindExerciseAdapter:
    async def __call__(self, args: ExerciseInput, ctx: ToolContext) -> dict[str, Any]:
        return find_exercise(args)


class DemonstrateMethodAdapter:
    async def __call__(self, args: MethodInput, ctx: ToolContext) -> dict[str, Any]:
        try:
            return build_visualization(args.method)
        except KeyError:
            raise ValueError("这个方法没有登记可核对的演示。") from None


class QuantitativeAdapter:
    async def __call__(self, args: QuantitativeInput, ctx: ToolContext) -> dict[str, Any]:
        return analyze(args)


class MaterialQuoteAdapter:
    def __init__(self, db, turn):
        self.db = db
        self.turn = turn

    async def __call__(self, args: MaterialQuoteInput, ctx: ToolContext) -> dict[str, Any]:
        selected = await read_chat_material(self.db, self.turn, allow_previous=True)
        if selected is None:
            raise ValueError("本对话还没有可核对的附件摘录。")
        return verify_quotes(args, *selected)


class OpenReviewAdapter:
    def __init__(self, db, turn):
        self.db = db
        self.turn = turn

    async def __call__(self, args: OpenReviewInput, ctx: ToolContext) -> dict[str, Any]:
        message = str((self.turn.input or {}).get("message") or "")
        sources = [(self.turn.id, message)]
        if self.turn.conversation_id.startswith("chat-") and re.search(r"上面|上一条|上一轮|刚才", message):
            previous = await self.db.scalar(select(LearningTurn).where(
                LearningTurn.stu_id == self.turn.stu_id,
                LearningTurn.conversation_id == self.turn.conversation_id,
                LearningTurn.revision < self.turn.revision,
                LearningTurn.deleted_at.is_(None),
            ).order_by(LearningTurn.revision.desc()).limit(1))
            if previous is not None:
                sources.append((previous.id, str((previous.input or {}).get("message") or "")))
        material = await read_chat_material(
            self.db, self.turn, allow_previous=any(term in message for term in ("附件", "原文", "材料")),
        )
        if material is not None:
            source_turn, excerpt = material
            sources.append((source_turn, excerpt["text"]))
        return open_review(args, sources)


class SimulateExampleAdapter:
    async def __call__(self, args: ExampleInput, ctx: ToolContext) -> dict[str, Any]:
        return simulate_example(args)


async def present_process(args: ProcessDemo, ctx: ToolContext) -> dict[str, Any]:
    return args.model_dump(mode="json")


class CompareTraceAdapter:
    async def __call__(self, args: TraceInput, ctx: ToolContext) -> dict[str, Any]:
        # P4 的 BFS 检查点按“起点入队=1、每次扩展=下一步”的节点口径；
        # 旧工作台仍可直接调用 compare_trace 使用默认 event 口径。
        if args.algorithm == "bfs" and args.step_mode == "event":
            args = args.model_copy(update={"step_mode": "expansion"})
        return compare_trace(args)


class ReadVisibleSourceAdapter:
    def __init__(self, port: ReadVisibleSourcePort):
        self._port = port

    async def __call__(self, args: ReadVisibleSourceInput, ctx: ToolContext) -> dict[str, Any]:
        return await self._port.read(ctx, args)


class ResumableRunsAdapter:
    def __init__(self, port: ResumableRunsPort):
        self._port = port

    async def __call__(self, args: ResumableRunsInput, ctx: ToolContext) -> dict[str, Any]:
        return await self._port.read(ctx, args)


class PortAdapter:
    """通用异步端口适配器；输入/输出由 ToolDefinition 的模型收口。"""

    def __init__(self, port):
        self._port = port

    async def __call__(self, args: BaseModel, ctx: ToolContext) -> dict[str, Any]:
        return await self._port.read(ctx, args)


FIND_REFERENCE = ToolDefinition(
    name="find_reference",
    version="1.0.0",
    description="优先查数据结构资料目录，也可以在线发现教材和练习的原站入口。",
    scope=ToolScope.PUBLIC_CATALOG,
    input_model=FindReferenceInput,
    output_model=FindReferenceOutput,
    read_only=True,
    guard_policy=GuardPolicy.ALLOW_DURING_INDEPENDENT_CHECK,
    timeout_seconds=8.0,
)

FIND_EXERCISE = ToolDefinition(
    name="find_exercise",
    version="1.0.0",
    description="按小节和方法读取已核对来源的外部练习题型；只读。",
    scope=ToolScope.PUBLIC_CATALOG,
    input_model=ExerciseInput,
    output_model=ExerciseOutput,
    read_only=True,
    guard_policy=GuardPolicy.DENY_DURING_INDEPENDENT_CHECK,
    timeout_seconds=5.0,
)

SIMULATE_EXAMPLE = ToolDefinition(
    name="simulate_example",
    version="1.0.0",
    description="确定性演算图、二叉树、栈、普通队列、循环队列、单链表、数组、哈夫曼和 KMP 匹配；只读、不计分。",
    scope=ToolScope.PUBLIC_CATALOG,
    input_model=ExampleInput,
    output_model=ExampleOutput,
    read_only=True,
    guard_policy=GuardPolicy.DENY_DURING_INDEPENDENT_CHECK,
    timeout_seconds=8.0,
)

DEMONSTRATE_METHOD = ToolDefinition(
    name="demonstrate_method",
    version="1.0.0",
    description="按已登记的课程方法演示可复算的固定例子。",
    scope=ToolScope.PUBLIC_CATALOG,
    input_model=MethodInput,
    output_model=MethodOutput,
    read_only=True,
    guard_policy=GuardPolicy.DENY_DURING_INDEPENDENT_CHECK,
    timeout_seconds=8.0,
)

DEMONSTRATE_PROCESS = ToolDefinition(
    name="demonstrate_process",
    version="1.0.0",
    description="将结构化算法步骤和状态渲染成可逐步浏览的生成示意。",
    scope=ToolScope.PUBLIC_CATALOG,
    input_model=ProcessDemo,
    output_model=ProcessDemo,
    read_only=True,
    guard_policy=GuardPolicy.DENY_DURING_INDEPENDENT_CHECK,
    timeout_seconds=3.0,
)

ANALYZE_QUANTITATIVE = ToolDefinition(
    name="analyze_quantitative",
    version="1.0.0",
    description="精确复算算式、核对有限单变量有理式和定义域，或换算同一物理量的单位并统计观测值。",
    scope=ToolScope.PUBLIC_CATALOG,
    input_model=QuantitativeInput,
    output_model=QuantitativeOutput,
    read_only=True,
    guard_policy=GuardPolicy.DENY_DURING_INDEPENDENT_CHECK,
    timeout_seconds=5.0,
)

VERIFY_MATERIAL_QUOTES = ToolDefinition(
    name="verify_material_quotes",
    version="1.0.0",
    description="逐字核对同会话附件摘录的引文，返回摘录行号和出现次数。",
    scope=ToolScope.CURRENT_STUDENT_COURSE,
    input_model=MaterialQuoteInput,
    output_model=MaterialQuoteOutput,
    read_only=True,
    requires_student=True,
    requires_course=True,
    guard_policy=GuardPolicy.DENY_DURING_INDEPENDENT_CHECK,
    timeout_seconds=5.0,
)

REVIEW_OPEN_ANSWER = ToolDefinition(
    name="review_open_answer",
    version="1.0.0",
    description="根据学生作答原话保存开放题的逐项反馈和待复核记录。",
    scope=ToolScope.CURRENT_STUDENT_COURSE,
    input_model=OpenReviewInput,
    output_model=OpenReviewOutput,
    read_only=True,
    requires_student=True,
    requires_course=True,
    guard_policy=GuardPolicy.DENY_DURING_INDEPENDENT_CHECK,
    timeout_seconds=5.0,
)

COMPARE_TRACE = ToolDefinition(
    name="compare_trace",
    version="1.0.0",
    description="按学生已记录的步号/队列/队列下标/栈/已访问核对 BFS、循环队列或二叉树中序；只核对已记录步骤，不补造过程。",
    scope=ToolScope.PUBLIC_CATALOG,
    input_model=TraceInput,
    output_model=TraceCompareOutput,
    read_only=True,
    guard_policy=GuardPolicy.DENY_DURING_INDEPENDENT_CHECK,
    timeout_seconds=8.0,
)

READ_LEARNING_EVIDENCE = ToolDefinition(
    name="read_learning_evidence",
    version="1.0.0",
    description="读取本人指定课程小节的错答证据、卡点与学习进度；不返回题面或标准答案。",
    scope=ToolScope.CURRENT_STUDENT_COURSE,
    input_model=LearningEvidenceInput,
    output_model=LearningEvidenceOutput,
    read_only=True,
    requires_student=True,
    requires_course=True,
    requires_personalization=True,
    guard_policy=GuardPolicy.ALLOW_DURING_INDEPENDENT_CHECK,
    timeout_seconds=10.0,
)

READ_VISIBLE_SOURCE = ToolDefinition(
    name="read_visible_source",
    version="1.0.0",
    description="读取本人当前课程小节的可见教材摘录；不返回题面、答案或未授权资料。",
    scope=ToolScope.CURRENT_STUDENT_COURSE,
    input_model=ReadVisibleSourceInput,
    output_model=ReadVisibleSourceOutput,
    read_only=True,
    requires_student=True,
    requires_course=True,
    guard_policy=GuardPolicy.ALLOW_DURING_INDEPENDENT_CHECK,
    timeout_seconds=10.0,
)

READ_FACT_CARD = ToolDefinition(
    name="read_fact_card",
    version="1.0.0",
    description="按课程规范概念名读取课程事实卡（前提、复杂度、步骤、不变量、常见错误）和逐字课程讲义证据；只读，不替代课程讲义原文，也不代表出版教材。",
    scope=ToolScope.CURRENT_STUDENT_COURSE,
    input_model=FactCardInput,
    output_model=FactCardOutput,
    read_only=True,
    requires_student=True,
    requires_course=True,
    guard_policy=GuardPolicy.DENY_DURING_INDEPENDENT_CHECK,
    timeout_seconds=10.0,
)

LIST_RESUMABLE_RUNS = ToolDefinition(
    name="list_resumable_runs",
    version="1.0.0",
    description="查询本人课程可续接的任务；只读，不返回题目或答案。",
    scope=ToolScope.CURRENT_STUDENT_COURSE,
    input_model=ResumableRunsInput,
    output_model=ResumableRunsOutput,
    read_only=True,
    requires_student=True,
    requires_course=True,
    requires_personalization=True,
    guard_policy=GuardPolicy.ALLOW_DURING_INDEPENDENT_CHECK,
    timeout_seconds=10.0,
)

READ_LEARNING_HISTORY = ToolDefinition(
    name="read_learning_history",
    version="1.0.0",
    description="读取本人最近会话摘要、薄弱概念和教学备注；只读，不跨账号。",
    scope=ToolScope.CURRENT_STUDENT_COURSE,
    input_model=LearningHistoryInput,
    output_model=LearningHistoryOutput,
    read_only=True,
    requires_student=True,
    requires_course=True,
    requires_personalization=True,
    guard_policy=GuardPolicy.ALLOW_DURING_INDEPENDENT_CHECK,
    timeout_seconds=10.0,
)

READ_REVIEW_DUE = ToolDefinition(
    name="read_review_due",
    version="1.0.0",
    description="读取本人到期复习项；只读，复用现有 SM-2 队列，不建第二套队列。",
    scope=ToolScope.CURRENT_STUDENT_COURSE,
    input_model=ReviewDueInput,
    output_model=ReviewDueOutput,
    read_only=True,
    requires_student=True,
    requires_course=True,
    requires_personalization=True,
    guard_policy=GuardPolicy.DENY_DURING_INDEPENDENT_CHECK,
    timeout_seconds=10.0,
)

READ_STUDY_PLAN = ToolDefinition(
    name="read_study_plan",
    version="1.0.0",
    description="读取本人当前学习路线草案/确认状态；只读，不创建任务。",
    scope=ToolScope.CURRENT_STUDENT_COURSE,
    input_model=StudyPlanInput,
    output_model=StudyPlanOutput,
    read_only=True,
    requires_student=True,
    requires_course=True,
    requires_personalization=True,
    guard_policy=GuardPolicy.ALLOW_DURING_INDEPENDENT_CHECK,
    timeout_seconds=10.0,
)


def build_executor(evidence_port: LearningEvidencePort) -> ToolExecutor:
    definitions: dict[str, tuple[ToolDefinition, ToolAdapter]] = {
        FIND_REFERENCE.name: (FIND_REFERENCE, FindReferenceAdapter()),
        READ_LEARNING_EVIDENCE.name: (READ_LEARNING_EVIDENCE, LearningEvidenceAdapter(evidence_port)),
    }
    return ToolExecutor(definitions)


def build_readonly_executor(
    evidence_port: LearningEvidencePort,
    source_port: ReadVisibleSourcePort | None = None,
    resumable_port: ResumableRunsPort | None = None,
    history_port: Any | None = None,
    review_port: Any | None = None,
    study_plan_port: Any | None = None,
    material_quote_adapter: ToolAdapter | None = None,
    open_review_adapter: ToolAdapter | None = None,
    fact_card_port: FactCardPort | None = None,
) -> ToolExecutor:
    """P3 生产只读目录：所有动作共用同一执行器、授权和错误分型。"""
    definitions: dict[str, tuple[ToolDefinition, ToolAdapter]] = {
        FIND_REFERENCE.name: (FIND_REFERENCE, FindReferenceAdapter()),
        FIND_EXERCISE.name: (FIND_EXERCISE, FindExerciseAdapter()),
        SIMULATE_EXAMPLE.name: (SIMULATE_EXAMPLE, SimulateExampleAdapter()),
        DEMONSTRATE_METHOD.name: (DEMONSTRATE_METHOD, DemonstrateMethodAdapter()),
        DEMONSTRATE_PROCESS.name: (DEMONSTRATE_PROCESS, present_process),
        ANALYZE_QUANTITATIVE.name: (ANALYZE_QUANTITATIVE, QuantitativeAdapter()),
        COMPARE_TRACE.name: (COMPARE_TRACE, CompareTraceAdapter()),
        READ_LEARNING_EVIDENCE.name: (READ_LEARNING_EVIDENCE, LearningEvidenceAdapter(evidence_port)),
    }
    if source_port is not None:
        definitions[READ_VISIBLE_SOURCE.name] = (READ_VISIBLE_SOURCE, ReadVisibleSourceAdapter(source_port))
    if resumable_port is not None:
        definitions[LIST_RESUMABLE_RUNS.name] = (LIST_RESUMABLE_RUNS, ResumableRunsAdapter(resumable_port))
    if history_port is not None:
        definitions[READ_LEARNING_HISTORY.name] = (READ_LEARNING_HISTORY, PortAdapter(history_port))
    if review_port is not None:
        definitions[READ_REVIEW_DUE.name] = (READ_REVIEW_DUE, PortAdapter(review_port))
    if study_plan_port is not None:
        definitions[READ_STUDY_PLAN.name] = (READ_STUDY_PLAN, PortAdapter(study_plan_port))
    if fact_card_port is not None:
        definitions[READ_FACT_CARD.name] = (READ_FACT_CARD, FactCardAdapter(fact_card_port))
    if material_quote_adapter is not None:
        definitions[VERIFY_MATERIAL_QUOTES.name] = (VERIFY_MATERIAL_QUOTES, material_quote_adapter)
    if open_review_adapter is not None:
        definitions[REVIEW_OPEN_ANSWER.name] = (REVIEW_OPEN_ANSWER, open_review_adapter)
    return ToolExecutor(definitions)
