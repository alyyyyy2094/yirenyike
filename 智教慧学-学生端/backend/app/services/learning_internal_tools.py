"""面向学习工作台 MCP 的本人只读业务工具。"""
from typing import Annotated

from pydantic import Field

from app.schemas.learning_run import PositiveId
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
}
