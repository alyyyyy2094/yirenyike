"""MCP 与内部 Agent 共用的工具注册、作用域和答案边界。"""
from dataclasses import dataclass
import inspect

from fastapi import HTTPException
from sqlalchemy import or_, select

from app.models.learning_run import LearningActivity, LearningAttempt, LearningRun
from app.models.consolidation import UserPreference
from app.schemas.learning_target import ResolveTarget
from app.services.learning_internal_tools import INTERNAL_TOOLS
from app.services.learning_run_service import LearningRunService
from app.services.learning_target_service import LearningTargetService
from app.services.learning_tool_service import TOOLS
from app.services.teaching_runtime.policy import allows_during_independent_check
from app.services.tool_specs import TOOL_SPECS


async def resolve_learning_target(args, db, student):
    result = await LearningTargetService().resolve(db, student, args)
    # 目标选择只公开已有候选及就绪情况；不含题目答案，不创建任务。
    return result.model_dump(mode="json")


@dataclass(frozen=True)
class LearningTool:
    name: str
    description: str
    schema: type
    execute: object
    scope: str
    purpose: str

    def manifest(self, assistant=False, binding=None):
        schema = self.schema.model_json_schema()
        if binding:
            for field in ("course_id", "section_uid"):
                if field in schema.get("properties", {}):
                    schema["properties"][field] = dict(const=binding[field])
            if "node_uid" in schema.get("properties", {}):
                schema["properties"]["node_uid"] = dict(type="string", enum=binding["node_uids"])
                if self.name == "resolve_learning_target":
                    schema["required"] = list(dict.fromkeys([*schema.get("required", []), "node_uid"]))
        if assistant and self.name == "simulate_example":
            schema["properties"]["mode"] = dict(type="string", const="practice", default="practice")
            schema["required"] = list(dict.fromkeys([*schema.get("required", []), "mode"]))
            schema["properties"].pop("prediction", None)
        required = {"find_reference": ["sources"], "find_exercise": ["exercises"],
                    "simulate_example": ["algorithm", "description"], "read_learning_evidence": ["course_id", "status"],
                    "read_learning_memory": ["course_id", "found"],
                    "list_resumable_runs": ["course_id", "runs"], "resolve_learning_target": ["status", "candidates"]}
        return dict(name=self.name, description=self.description, inputSchema=schema,
                    outputSchema=dict(type="object", required=required.get(self.name, []), additionalProperties=True),
                    annotations=dict(readOnlyHint=True, destructiveHint=False, openWorldHint=False),
                    _meta=dict(scope=self.scope, authentication="current_student", purpose=self.purpose,
                               output="structuredContent 或显式工具错误；不授予业务写权限"))


def _learning_tool(name: str, schema: type, execute: object) -> LearningTool:
    spec = TOOL_SPECS[name]
    return LearningTool(name, spec.assistant_description or spec.catalog_description,
                        schema, execute, spec.scope, spec.purpose)


REGISTRY = {
    **{name: _learning_tool(name, schema, run) for name, (_desc, schema, run) in TOOLS.items()},
    **{name: _learning_tool(name, schema, run) for name, (_desc, schema, run) in INTERNAL_TOOLS.items()},
    "resolve_learning_target": _learning_tool("resolve_learning_target", ResolveTarget, resolve_learning_target),
}


async def guard_independent(db, student, course_id=None, *, exposed_only=False):
    query = select(LearningActivity.id).join(LearningRun, LearningRun.id == LearningActivity.run_id).outerjoin(
        LearningAttempt, LearningAttempt.activity_id == LearningActivity.id).where(
        LearningRun.stu_id == student, LearningActivity.stu_id == student,
        LearningRun.status.in_(("active", "paused")), LearningActivity.mode == "independent_check",
        LearningActivity.status.in_(("pending", "in_progress")),
        or_(LearningAttempt.id.is_(None), LearningAttempt.assisted.is_(False), LearningAttempt.assisted.is_(None)))
    if exposed_only:
        query = query.where(LearningAttempt.status == "open")
    # 只保护当前活动，不阻断任务里尚未轮到的后续验证题。
    first = (await db.scalars(select(LearningRun).where(
        LearningRun.stu_id == student, LearningRun.status.in_(("active", "paused")),
        *([LearningRun.course_id == course_id] if course_id else [])))).all()
    for run in first:
        current = await db.scalar(select(LearningActivity.id).where(
            LearningActivity.run_id == run.id, LearningActivity.status.in_(("pending", "in_progress"))
        ).order_by(LearningActivity.position).limit(1))
        if current and await db.scalar(query.where(LearningActivity.id == current).limit(1)):
            raise HTTPException(409, "当前是未受助的独立验证，请先完成作答，或在原任务确认求助后再用 Agent。")


async def execute_tool(name, arguments, db, student, binding=None):
    tool = REGISTRY.get(name)
    if tool is None:
        raise HTTPException(422, "未注册的学习工具")
    args = tool.schema.model_validate(arguments)
    if name in ("read_learning_evidence", "read_learning_memory", "list_resumable_runs",
                "resolve_learning_target"):
        preference = await db.get(UserPreference, student)
        if preference is not None and preference.personalization is False:
            raise HTTPException(403, "个性化已关闭，不能向 Agent 提供本人学习记录")
    if binding:
        if getattr(args, "course_id", binding["course_id"]) != binding["course_id"]:
            raise HTTPException(403, "工具调用超出本次课程范围")
        if getattr(args, "section_uid", binding["section_uid"]) != binding["section_uid"]:
            raise HTTPException(403, "工具调用超出本次小节范围")
        if getattr(args, "node_uid", None) not in (None, *binding["node_uids"]):
            raise HTTPException(403, "工具调用超出已授权节点范围")
        if name == "resolve_learning_target" and args.node_uid is None:
            raise HTTPException(403, "委托解析目标必须明确使用授权节点 UID")
        if name == "simulate_example" and (arguments.get("prediction") is not None or arguments.get("mode") != "practice"):
            raise HTTPException(403, "工具委托只提供未作答的检查题，预测需使用本人作答入口")
    if not allows_during_independent_check(name):
        await guard_independent(db, student, binding["course_id"] if binding else None)
    if name == "list_resumable_runs" and binding:
        return await tool.execute(args, db, student, allowed_node_uids=binding["node_uids"])
    value = tool.execute(args, db, student) if inspect.iscoroutinefunction(tool.execute) else tool.execute(args)
    return await value if inspect.isawaitable(value) else value
