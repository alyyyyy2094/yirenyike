"""助手与 P4 共用 ToolExecutor 核心的行为回归。"""
import asyncio
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from pydantic import BaseModel

from app.services.learning_tool_registry import (
    REGISTRY,
    _assistant_http_error,
    _build_assistant_executor,
    execute_tool,
)
from app.services.teaching_runtime.contracts import (
    ErrorCategory,
    ErrorCode,
    ToolCall,
    ToolContext,
    ToolDefinition,
    ToolError,
    ToolResult,
    ToolScope,
)
from app.services.teaching_runtime.executor import ToolExecutor
from app.services.tool_specs import TOOL_SPECS


class _ValueInput(BaseModel):
    value: int = 1


def test_assistant_executor_uses_shared_tool_executor():
    executor = _build_assistant_executor(
        AsyncMock(), 1, {"course_id": 1, "section_uid": "section-1", "node_uids": []},
    )
    assert isinstance(executor, ToolExecutor)
    assert executor.names == tuple(sorted(REGISTRY))


def test_assistant_find_reference_runs_through_shared_executor():
    async def run():
        value = await execute_tool("find_reference", {"query": "BFS"}, AsyncMock(), 1)
        assert value["sources"]
        assert any(row["url"].endswith("/GraphTraversal.html") for row in value["sources"])

    asyncio.run(run())


def test_assistant_input_error_is_mapped_to_http_422():
    async def run():
        with pytest.raises(HTTPException) as error:
            await execute_tool("find_reference", {}, AsyncMock(), 1)
        assert error.value.status_code == 422
        assert "参数" in str(error.value.detail)

    asyncio.run(run())


def test_assistant_simulate_example_rejects_prediction(monkeypatch):
    monkeypatch.setattr("app.services.learning_tool_registry.guard_independent", AsyncMock())

    async def run():
        with pytest.raises(HTTPException) as error:
            await execute_tool(
                "simulate_example",
                {"algorithm": "bfs", "edges": [["A", "B"]], "start": "A",
                 "mode": "practice", "prediction": "B"},
                AsyncMock(), 1,
                {"course_id": 1, "section_uid": "section-1", "node_uids": []},
            )
        assert error.value.status_code == 403
        assert "预测" in str(error.value.detail)

    asyncio.run(run())


def test_assistant_resolve_target_requires_authorized_node(monkeypatch):
    monkeypatch.setattr("app.services.learning_tool_registry.guard_independent", AsyncMock())

    async def run():
        with pytest.raises(HTTPException) as error:
            await execute_tool(
                "resolve_learning_target",
                {"course_id": 1, "goal": "学习 BFS"},
                AsyncMock(), 1,
                {"course_id": 1, "section_uid": "section-1", "node_uids": []},
            )
        assert error.value.status_code == 403
        assert "节点" in str(error.value.detail)

    asyncio.run(run())


def test_assistant_target_spec_requires_personalization():
    assert TOOL_SPECS["resolve_learning_target"].requires_personalization is True


def test_shared_executor_access_check_hook_can_deny():
    async def handler(args, ctx):
        return {"value": args.value}

    definition = ToolDefinition(
        name="guarded", version="1.0.0", description="测试",
        scope=ToolScope.PUBLIC_CATALOG,
        input_model=_ValueInput, output_model=_ValueInput,
    )

    def deny(definition, arguments, ctx):
        return (ErrorCode.FORBIDDEN_SCOPE, ErrorCategory.PERMISSION, "阻止执行", "action")

    executor = ToolExecutor({"guarded": (definition, handler)}, access_checks=(deny,))

    async def run():
        result = await executor.execute(
            ToolCall(tool_call_id="c1", name="guarded", version="1.0.0", arguments={"value": 1}),
            ToolContext(),
        )
        assert result.ok is False
        assert result.error.code == ErrorCode.FORBIDDEN_SCOPE
        assert result.error.message == "阻止执行"

    asyncio.run(run())


def test_assistant_conflict_keeps_adapter_detail_unless_independent_check():
    result = ToolResult(
        tool_call_id="c1", name="resolve_learning_target", version="1.0.0",
        ok=False, read_only=True,
        error=ToolError(
            code=ErrorCode.INDEPENDENT_CHECK_PROTECTED,
            category=ErrorCategory.PERMISSION,
            message="目标节点身份已变化，请重新确认目标",
        ),
    )
    conflict = _assistant_http_error(result)
    assert conflict.status_code == 409
    assert "目标节点身份已变化" in str(conflict.detail)

    independent = _assistant_http_error(result, independent_check_active=True)
    assert independent.status_code == 409
    assert "未受助的独立验证" in str(independent.detail)
