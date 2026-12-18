"""MCP 与内部 Agent 共用的工具注册、作用域和答案边界。

元数据统一来自 `tool_specs.py`；助手和 P4 都通过
`teaching_runtime.executor.ToolExecutor` 执行，输入 Schema 与业务适配器
按入口保留，避免把 P4 的教学上下文强加给工作台 MCP。
"""
from dataclasses import dataclass
import inspect
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import or_, select

from app.models.learning_run import LearningActivity, LearningAttempt, LearningRun
from app.models.consolidation import UserPreference
from app.schemas.learning_target import ResolveTarget
from app.services.learning_internal_tools import INTERNAL_TOOLS
from app.services.learning_run_service import LearningRunService
from app.services.learning_target_service import LearningTargetService
from app.services.subject_adapters import subject_for_course_name
from app.services.learning_tool_service import TOOLS
from app.services.teaching_runtime.catalog import (
    FIND_EXERCISE,
    FIND_REFERENCE,
    LIST_RESUMABLE_RUNS,
    READ_LEARNING_EVIDENCE,
    SIMULATE_EXAMPLE,
)
from app.services.teaching_runtime.contracts import (
    ErrorCategory,
    ErrorCode,
    GuardPolicy,
    ToolCall,
    ToolContext,
    ToolDefinition,
    ToolResult,
    ToolScope,
)
from app.services.teaching_runtime.executor import ToolExecutor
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
                    "list_resumable_runs": ["course_id", "runs"], "resolve_learning_target": ["status", "candidates"],
                    "trace_prerequisite_gap": ["course_id", "status", "gaps", "decision", "writes_mastery"]}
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


class AssistantToolOutput(BaseModel):
    """助手工具输出是既有 JSON 投影；只做对象级校验，不改变字段。"""

    model_config = ConfigDict(extra="allow")


def _assistant_access_check(definition: ToolDefinition, arguments: dict, ctx: ToolContext):
    """助手入口的额外范围检查；P4 不共享这些入口特有约束。"""
    if ctx.course_id is not None:
        if (arguments.get("node_uid") is not None and not ctx.node_uids
                and definition.name != "trace_prerequisite_gap"):
            return (ErrorCode.FORBIDDEN_SCOPE, ErrorCategory.PERMISSION,
                    "工具调用超出已授权节点范围", "action")
        if definition.name == "resolve_learning_target" and not arguments.get("node_uid"):
            return (ErrorCode.FORBIDDEN_SCOPE, ErrorCategory.PERMISSION,
                    "委托解析目标必须明确使用授权节点 UID", "action")
        if definition.name == "simulate_example" and (
                arguments.get("prediction") is not None or arguments.get("mode") != "practice"):
            return (ErrorCode.FORBIDDEN_SCOPE, ErrorCategory.PERMISSION,
                    "工具委托只提供未作答的检查题，预测需使用本人作答入口", "action")
    return None


def _assistant_adapter(tool: LearningTool, db, student, binding):
    async def adapter(args, ctx: ToolContext) -> dict:
        if tool.name == "list_resumable_runs" and binding:
            return await tool.execute(args, db, student, allowed_node_uids=binding["node_uids"])
        if inspect.iscoroutinefunction(tool.execute):
            return await tool.execute(args, db, student)
        value = tool.execute(args)
        return await value if inspect.isawaitable(value) else value

    return adapter


SHARED_ASSISTANT_DEFINITIONS: dict[str, ToolDefinition] = {
    item.name: item for item in (
        FIND_EXERCISE, FIND_REFERENCE, LIST_RESUMABLE_RUNS, READ_LEARNING_EVIDENCE,
        SIMULATE_EXAMPLE,
    )
}


def _assistant_definition(tool: LearningTool) -> ToolDefinition:
    shared = SHARED_ASSISTANT_DEFINITIONS.get(tool.name)
    if shared is not None:
        # 同一 ToolDefinition 同时供助手/P4 使用；输入模型是两面的公共超集。
        return shared
    spec = TOOL_SPECS[tool.name]
    return ToolDefinition(
        name=tool.name, version=spec.version, description=tool.description,
        scope=ToolScope(spec.scope), input_model=tool.schema, output_model=AssistantToolOutput,
        read_only=True,
        requires_student=spec.scope == ToolScope.CURRENT_STUDENT_COURSE.value,
        requires_course=spec.requires_course,
        requires_personalization=spec.requires_personalization,
        guard_policy=(GuardPolicy.ALLOW_DURING_INDEPENDENT_CHECK
                      if spec.allow_during_independent_check
                      else GuardPolicy.DENY_DURING_INDEPENDENT_CHECK),
        timeout_seconds=spec.timeout_seconds,
    )


def _build_assistant_executor(db, student, binding) -> ToolExecutor:
    definitions = {
        name: (_assistant_definition(tool), _assistant_adapter(tool, db, student, binding))
        for name, tool in REGISTRY.items()
    }
    return ToolExecutor(definitions, access_checks=(_assistant_access_check,))


_ASSISTANT_HTTP_STATUS: dict[ErrorCode, tuple[int, str | None]] = {
    ErrorCode.TOOL_NOT_FOUND: (422, "未注册的学习工具"),
    ErrorCode.SCHEMA_VERSION_UNSUPPORTED: (422, "工具版本不在本次授权范围内"),
    ErrorCode.TOOL_INPUT_INVALID: (422, "模型工具参数不符合已注册契约"),
    ErrorCode.AUTH_REQUIRED: (403, None),
    ErrorCode.FORBIDDEN_SCOPE: (403, None),
    ErrorCode.PERSONALIZATION_DISABLED: (403, "个性化已关闭，不能向 Agent 提供本人学习记录"),
    ErrorCode.INDEPENDENT_CHECK_PROTECTED: (409, None),
    ErrorCode.NOT_FOUND: (404, None),
    ErrorCode.DOMAIN_RULE_VIOLATION: (422, None),
    ErrorCode.TOOL_TIMEOUT: (503, "工具执行超时，请稍后重试"),
    ErrorCode.TOOL_OUTPUT_INVALID: (503, "工具输出不符合合同"),
    ErrorCode.MODEL_UNAVAILABLE: (503, None),
    ErrorCode.WRITE_NOT_ENABLED: (403, "工具未启用写入"),
    ErrorCode.INTERNAL: (500, "工具执行失败"),
}


def _assistant_http_error(result: ToolResult, *, independent_check_active: bool = False) -> HTTPException:
    if result.error is None:
        return HTTPException(500, "工具执行失败")
    if result.error.code == ErrorCode.INDEPENDENT_CHECK_PROTECTED and independent_check_active:
        return HTTPException(
            409, "当前是未受助的独立验证，请先完成作答，或在原任务确认求助后再用 Agent。",
        )
    if result.error.code == ErrorCode.TOOL_INPUT_INVALID and not result.error.model_correctable:
        # Schema 校验失败用统一文案；业务适配器主动抛出的 422 保留原 detail。
        return HTTPException(422, result.error.message)
    status, message = _ASSISTANT_HTTP_STATUS.get(result.error.code, (500, "工具执行失败"))
    return HTTPException(status, message or result.error.message)


async def execute_tool(name, arguments, db, student, binding=None):
    tool = REGISTRY.get(name)
    if tool is None:
        raise HTTPException(422, "未注册的学习工具")
    # 全课程 MCP 入口不带小节委托时，用参数里的 course_id 构造最小上下文；
    # 需要节点白名单的工具（如 resolve_learning_target）仍应走小节委托。
    if binding is None and isinstance(arguments.get("course_id"), int):
        binding = {
            "course_id": int(arguments["course_id"]),
            "course_name": "",
            "section_uid": arguments.get("section_uid"),
            "node_uids": (),
            "subject_id": "data_structures",
        }
    spec = TOOL_SPECS[name]
    if spec.requires_personalization:
        preference = await db.get(UserPreference, student)
        if preference is not None and preference.personalization is False:
            raise HTTPException(403, "个性化已关闭，不能向 Agent 提供本人学习记录")
    independent_check_active = False
    if not allows_during_independent_check(name):
        try:
            await guard_independent(db, student, binding["course_id"] if binding else None)
        except HTTPException as exc:
            if exc.status_code != 409:
                raise
            independent_check_active = True
    subject_id = (
        str(binding.get("subject_id") or subject_for_course_name(binding.get("course_name")))
        if binding else "data_structures"
    )
    ctx = ToolContext(
        student_id=student,
        course_id=binding["course_id"] if binding else None,
        subject_id=subject_id,
        section_uid=binding["section_uid"] if binding else None,
        node_uids=tuple(binding.get("node_uids") or ()) if binding else (),
        independent_check_active=independent_check_active,
    )
    executor = _build_assistant_executor(db, student, binding)
    call = ToolCall(
        tool_call_id=f"assistant-{uuid4().hex[:16]}",
        name=name,
        version=spec.version,
        arguments=arguments,
    )
    result = await executor.execute(call, ctx)
    if result.ok:
        return result.data
    raise _assistant_http_error(result, independent_check_active=independent_check_active)
