"""面向学习工作台 MCP 的本人只读业务工具。"""
from typing import Annotated

from pydantic import Field

from app.core.config import settings

from app.schemas.learning_run import PositiveId
from app.services.kg_relations import PREREQ_RELATIONS, SOFT_PREREQUISITE_RELATIONS
from app.schemas.learning_section import DiagnoseSectionRequest
from app.services.learning_evidence_snapshot import LearningEvidenceSnapshotService
from app.services.learning_run_service import LearningRunService
from app.services.learning_section_service import LearningSectionService
from app.services.learning_tool_service import ToolInput


class ResumableRunsInput(ToolInput):
    model_config = {"extra": "forbid", "strict": True}

    course_id: PositiveId
    node_uid: Annotated[str, Field(min_length=1, max_length=160)] | None = None
    limit: Annotated[int, Field(ge=1, le=10)] = 5


class LearningMemoryInput(ToolInput):
    model_config = {"extra": "forbid", "strict": True}

    course_id: PositiveId
    section_uid: Annotated[str, Field(min_length=1, max_length=160)]
    method: Annotated[str, Field(min_length=1, max_length=40)] | None = None
    detail_key: Annotated[str, Field(min_length=1, max_length=120)] | None = None
    node_uid: Annotated[str, Field(min_length=1, max_length=160)] | None = None
    limit: Annotated[int, Field(ge=1, le=20)] = 8


class PrerequisiteGapInput(ToolInput):
    model_config = {"extra": "forbid", "strict": True}

    course_id: PositiveId
    node_uid: Annotated[str, Field(min_length=1, max_length=160)]
    section_uid: Annotated[str, Field(min_length=1, max_length=160)] | None = None
    focus: Annotated[str, Field(min_length=1, max_length=40)] | None = None
    step: Annotated[int, Field(ge=1, le=200)] | None = None
    field: Annotated[str, Field(min_length=1, max_length=40)] | None = None
    chosen: Annotated[str, Field(max_length=120)] | None = None
    expected: Annotated[str, Field(max_length=120)] | None = None
    max_depth: Annotated[int, Field(ge=1, le=3)] = 2


async def read_learning_evidence(args, db, student):
    diagnosis = await LearningSectionService().diagnose(db, student, args)
    snapshot = await LearningEvidenceSnapshotService().build(db, student, args.course_id)
    public = snapshot.model_dump(mode="json")
    public["diagnostics"] = [check for check in public["diagnostics"]
                             if check["section_uid"] == args.section_uid][:8]
    return {
        "course_id": args.course_id,
        "learner_evidence": public,
        **diagnosis.model_dump(mode="json", exclude={
            "tutoring": True,
            "recent_errors": {"__all__": {
                "question_description", "question_options", "student_answer",
                "correct_answer", "explanation", "source", "method",
            }},
        }),
    }


async def read_learning_memory(args, db, student):
    from app.services.learning_memory_lifecycle import LearningMemoryLifecycleService

    return await LearningMemoryLifecycleService().lookup(
        db, student, args.course_id, section_uid=args.section_uid,
        method=args.method, detail_key=args.detail_key,
        node_uid=args.node_uid, limit=args.limit,
    )


async def trace_prerequisite_gap(args, db, student):
    """只读先修诊断工具：P4 与助手 MCP 共用；不写掌握度、不发题。"""
    if settings.TEACHING_RUNTIME_PREREQUISITE_DIAGNOSIS == "off":
        return {
            "schema_version": "prerequisite-gap.v1",
            "course_id": args.course_id,
            "status": "disabled",
            "message": "先修诊断未开启。",
            "current": {
                "node_uid": args.node_uid, "node_name": None,
                "section_uid": args.section_uid, "focus": args.focus,
                "step": args.step, "field": args.field,
            },
            "gaps": [],
            "decision": {
                "recommended": "keep_current", "reason": "先修诊断未开启。",
                "current_action": "keep_current", "fallback": "继续当前教学动作。",
            },
            "graph": {},
            "writes_mastery": False,
            "limits": {
                "max_depth": args.max_depth,
                "trusted_edges_only": True,
                "unseen_is_not_weak": True,
                "hard_relations": sorted(PREREQ_RELATIONS),
                "soft_relations": sorted(SOFT_PREREQUISITE_RELATIONS),
            },
        }
    from app.services.prerequisite_gap_service import PrerequisiteGapRequest, PrerequisiteGapService

    return await PrerequisiteGapService().build(
        db, student, PrerequisiteGapRequest(**args.model_dump()),
    )


async def list_resumable_runs(args, db, student, allowed_node_uids=None):
    service = LearningRunService()
    course = await service._course(db, student, args.course_id)
    rows = await service.list_runs(
        db, student, resumable=True, course_id=args.course_id, kg_id=course.kg_id,
        node_uid=args.node_uid, node_uids=allowed_node_uids, limit=args.limit,
    )
    fields = ("id", "goal", "scope", "status", "phase", "version",
              "next_activity_mode", "independent_passed", "updated_at")
    return {"course_id": args.course_id, "runs": [
        {field: row[field] for field in fields} for row in rows
    ]}


INTERNAL_TOOLS = {
    "read_learning_evidence": (
        "读取当前学生指定课程小节的错答证据、卡点和学习进度。", DiagnoseSectionRequest, read_learning_evidence,
    ),
    "list_resumable_runs": (
        "查询当前学生指定课程可续接的任务，可按任务目标节点 UID 精确过滤。", ResumableRunsInput, list_resumable_runs,
    ),
    "read_learning_memory": (
        "按小节/方法/检查点读取本人在该坐标上的细节记忆；无记录时不推断学生不会。",
        LearningMemoryInput, read_learning_memory,
    ),
    "trace_prerequisite_gap": (
        "沿可信先修边回溯指定知识点的上游先修候选与本人掌握度；只读，不写掌握度、不发题。",
        PrerequisiteGapInput, trace_prerequisite_gap,
    ),
}
