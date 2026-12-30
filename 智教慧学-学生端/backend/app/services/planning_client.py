"""向受服务令牌保护的独立 Agent 发可信委托；模型凭据留在 Agent 环境。"""
import json
import re
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager

import httpx
from fastapi import HTTPException
from app.core.execution_site import LOCAL_AGENT, track_agent
from app.core.config import settings
from app.core.observability import request_id_headers, trace_headers
from app.services.agent_signing import signature_headers


_shared_client: httpx.AsyncClient | None = None


def set_shared_http_client(client: httpx.AsyncClient | None) -> None:
    """由应用 lifespan 注入进程级连接池；测试不注入时退回单次连接。"""
    global _shared_client
    _shared_client = client


async def close_shared_http_client() -> None:
    global _shared_client
    client, _shared_client = _shared_client, None
    if client is not None:
        await client.aclose()


@asynccontextmanager
async def _client_scope():
    if _shared_client is not None:
        yield _shared_client
        return
    async with httpx.AsyncClient(
        trust_env=False, follow_redirects=False,
        limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
    ) as client:
        yield client


def _timeout(read_seconds: float) -> httpx.Timeout:
    return httpx.Timeout(connect=settings.PLANNING_AGENT_CONNECT_TIMEOUT_SECONDS,
                         read=read_seconds, write=10.0, pool=5.0)


@asynccontextmanager
async def _agent_call(path):
    with track_agent(path) as call:
        yield call


def _agent_url():
    # 云端与同容器学习 Agent 走回环，即使遗留环境变量仍指向 ECS 也不外发。
    return LOCAL_AGENT if settings.AGENTARTS_WORKSPACE_RUNTIME else settings.PLANNING_AGENT_URL.rstrip("/")


VISUAL_OUTPUT_REASONS = frozenset({
    "json_object", "schema", "sequence_schema", "undeclared_text", "contract",
})
VISUAL_CONTRACT_DETAILS = frozenset({
    "plan_check_ids", "plan_check_continuation", "plan_check_correction",
})
VISUAL_PRODUCT_HINTS = {
    "cumulative_kind": "仅 number 可标记 cumulative，非数值字段去掉累计标记。",
    "cumulative_scope": "累计量不能使用 last_operation，按实际含义修正作用域或取消累计标记。",
    "text_kind": "仅 mixed 可设置 text_data=true，其他类型去掉此标记，保留实际数据类型。",
    "text_labels": "text_data=true 与非空 labels 互斥，枚举保留 labels，自由文本去掉枚举。",
    "fields_bytes": "精简 snapshot_fields 的说明和枚举，序列化后不超过 8192 个 UTF-8 字节，保留验收所需状态。",
    "html_bytes": "精简样式和重复代码，html 不超过 65536 个 UTF-8 字节，保留教学交互。",
}
_VISUAL_REASON_MAX_LENGTH = 32
_VISUAL_CONTRACT_MAX_LENGTH = 32


class InvalidVisualOutput(HTTPException):
    """上游已确认收到响应，但未通过输出协议校验。"""

    def __init__(self, *, usage=None, reason=None, contract_detail=None):
        super().__init__(503, "教学应用模型输出不符合协议")
        self.usage = usage if isinstance(usage, dict) else None
        self.prompt_tokens = self.usage.get("prompt_tokens") if self.usage else None
        self.completion_tokens = self.usage.get("completion_tokens") if self.usage else None
        self.reason = reason if isinstance(reason, str) and reason in VISUAL_OUTPUT_REASONS else None
        self.contract_detail = (contract_detail if isinstance(contract_detail, str)
                                and (contract_detail in VISUAL_CONTRACT_DETAILS
                                      or contract_detail in VISUAL_PRODUCT_HINTS) else None)


_VISUAL_TOKEN_MAX = 2**53 - 1


def _visual_token_value(response: httpx.Response, name: str):
    """同一头只接受一份规范 ASCII 十进制非负整数，其余情况独立视为未知。"""
    values = response.headers.get_list(name)
    if len(values) != 1:
        return None
    raw = values[0]
    if not isinstance(raw, str) or not raw.isascii() or not raw.isdigit():
        return None
    if len(raw) > 1 and raw[0] == "0":
        return None
    if len(raw) > 16:
        return None
    value = int(raw)
    if value > _VISUAL_TOKEN_MAX:
        return None
    return value


def _visual_failure(headers):
    values = headers.get_list("X-Visual-Failure")
    if len(values) == 1 and re.fullmatch(
        r"MODEL_(?:BUSY|TIMEOUT|UNAVAILABLE|INCOMPLETE|RESPONSE_INVALID|"
        r"RESPONSE_TOO_LARGE|EMPTY_OUTPUT|HTTP_[345][0-9]{2})", values[0]
    ):
        return values[0]
    return "UNCLASSIFIED"


def _visual_invalid_usage(response: httpx.Response):
    usage = {}
    for key, name in (("prompt_tokens", "X-Visual-Prompt-Tokens"),
                      ("completion_tokens", "X-Visual-Completion-Tokens")):
        value = _visual_token_value(response, name)
        if value is not None:
            usage[key] = value
    return usage or None


def _visual_invalid_reason(response: httpx.Response):
    """仅接受单个白名单内的固定分类，未知、重复、超长或缺失均回退通用提示。"""
    values = response.headers.get_list("X-Visual-Reason")
    if len(values) != 1:
        return None
    raw = values[0]
    if (not isinstance(raw, str) or not raw.isascii()
            or len(raw) > _VISUAL_REASON_MAX_LENGTH or raw not in VISUAL_OUTPUT_REASONS):
        return None
    return raw


def _visual_invalid_contract(response: httpx.Response, path: str, reason):
    """只接受当前阶段的单个固定契约子分类。"""
    if reason != "contract":
        return None
    allowed = {"/visual-apps/compose": VISUAL_PRODUCT_HINTS,
               "/visual-apps/plan_check": VISUAL_CONTRACT_DETAILS}.get(path, ())
    values = response.headers.get_list("X-Visual-Contract")
    if len(values) != 1:
        return None
    raw = values[0]
    if (not isinstance(raw, str) or not raw.isascii()
            or len(raw) > _VISUAL_CONTRACT_MAX_LENGTH or raw not in allowed):
        return None
    return raw


class PlanningClient:
    async def _post(self, path: str, payload: dict, *, student, timeout: float,
                    max_bytes: int, label: str) -> dict:
        if not _agent_url():
            raise HTTPException(503, f"{label}尚未配置")
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "X-Service-Token": settings.AI_SERVICE_TOKEN,
            "X-Student-ID": str(student),
            **request_id_headers(),
            **trace_headers(),
            **signature_headers(
                settings.PLANNING_AGENT_SIGNING_SECRET.get_secret_value(),
                "POST", path, body,
            ),
        }
        try:
            async with _client_scope() as client, _agent_call(path) as call:
                response = await client.post(
                    _agent_url() + path, content=body,
                    headers=headers, timeout=_timeout(timeout))
                if (response.status_code == 503 and path.startswith("/visual-apps/")
                        and response.headers.get("X-Visual-Error") == "invalid_output"):
                    reason = _visual_invalid_reason(response)
                    raise InvalidVisualOutput(
                        usage=_visual_invalid_usage(response),
                        reason=reason,
                        contract_detail=_visual_invalid_contract(response, path, reason),
                    )
                if response.status_code == 503 and path.startswith("/visual-apps/"):
                    error = HTTPException(503, f"{label}连接失败或响应异常，未采纳任何业务操作")
                    headers = response.headers
                    code = _visual_failure(headers) if "X-Visual-Error" not in headers else "UNCLASSIFIED"
                    error.visual_failure = {"category": code}
                    stages = headers.get_list("X-Visual-Timeout-Stage")
                    if code == "MODEL_TIMEOUT" and len(stages) == 1 and stages[0] in ("connect", "write", "read", "pool"):
                        error.visual_failure["timeout_stage"] = stages[0]
                    if code in {"MODEL_INCOMPLETE", "MODEL_EMPTY_OUTPUT", "MODEL_RESPONSE_INVALID"}:
                        error.usage = _visual_invalid_usage(response)
                    raise error
                if response.status_code == 429 and path.startswith("/visual-apps/"):
                    error = HTTPException(429, "教学应用调用受限，请稍后重试")
                    error.visual_failure = {"category": "AGENT_HTTP_429"}
                    raise error
                if response.status_code in (401, 403):
                    error = HTTPException(response.status_code, "Agent 委托鉴权失败，已停止本次建议")
                    if path.startswith("/visual-apps/"):
                        error.visual_failure = {"category": "AGENT_AUTH"}
                    raise error
                if response.status_code != 200 or len(response.content) > max_bytes:
                    raise ValueError("响应不可用")
                result = response.json()
                if call is not None and isinstance(result, dict):
                    if result.get("cache_hit") is True:
                        call["route_path"] = "cache"
                    elif result.get("route_path") in ("deterministic", "cache", "llm", "model"):
                        call["route_path"] = result["route_path"]
                    if result.get("success") is False:
                        call["rejected"] = True
                return result
        except HTTPException:
            raise
        except (httpx.HTTPError, ValueError, TypeError) as exc:
            error = HTTPException(503, f"{label}连接失败或响应异常，未采纳任何业务操作")
            if path.startswith("/visual-apps/"):
                category = ("AGENT_TIMEOUT" if isinstance(exc, httpx.TimeoutException)
                            else "AGENT_TRANSPORT" if isinstance(exc, httpx.HTTPError)
                            else "AGENT_RESPONSE_INVALID")
                error.visual_failure = {"category": category}
            raise error from None

    async def choose_learning_tool(self, payload):
        return await self._post(
            "/choose-learning-tool", payload, student=payload["context"]["student_id"],
            timeout=settings.PLANNING_AGENT_TIMEOUT_SECONDS, max_bytes=100_000,
            label="工具编排 Agent")

    async def workspace_step(self, student: int, payload: dict) -> dict:
        result = await self._post(
            "/workspace/step", {**payload, "student_id": str(student)}, student=student,
            timeout=settings.PLANNING_AGENT_TIMEOUT_SECONDS, max_bytes=30_000,
            label="副驾 Agent")
        if not isinstance(result, dict) or not isinstance(result.get("decision"), dict):
            raise HTTPException(503, "副驾模型暂不可用；正式学习仍可继续。")
        return result

    async def route_capability(self, student: int, payload: dict) -> dict:
        """能力路由：一次轻量模型调用，只返回能力 ID/置信度。"""
        result = await self._post(
            "/route-capability", {**payload, "student_id": str(student)}, student=student,
            timeout=settings.TEACHING_RUNTIME_COORDINATOR_TIMEOUT_SECONDS, max_bytes=20_000,
            label="能力路由 Agent")
        if not isinstance(result, dict) or "capability" not in result:
            raise HTTPException(503, "能力路由暂不可用")
        return result

    async def teaching_step(self, student: int, payload: dict, *,
                            on_chunk: Callable[[str], Awaitable[None]] | None = None) -> dict:
        """P4 协调者单步决策；只返回结构化建议，不提交业务命令。"""
        if not _agent_url():
            raise HTTPException(503, "教学协调者尚未配置")
        path = "/teaching/step"
        body = json.dumps({**payload, "student_id": str(student)},
                          ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "X-Service-Token": settings.AI_SERVICE_TOKEN,
            "X-Student-ID": str(student),
            **request_id_headers(),
            **trace_headers(),
            **signature_headers(
                settings.PLANNING_AGENT_SIGNING_SECRET.get_secret_value(),
                "POST", path, body,
            ),
        }
        if on_chunk:
            headers["Accept"] = "application/x-ndjson"
        try:
            async with _client_scope() as client, _agent_call(path):
                async with client.stream(
                    "POST", _agent_url() + path,
                    content=body, headers=headers,
                    timeout=_timeout(settings.TEACHING_RUNTIME_COORDINATOR_TIMEOUT_SECONDS),
                ) as response:
                    if response.status_code != 200:
                        raise HTTPException(response.status_code, "教学协调者暂不可用")
                    if on_chunk and response.headers.get("Content-Type", "").startswith("application/x-ndjson"):
                        result = await self._teaching_frames(response, on_chunk)
                    else:
                        # 旧版 Agent 仍可按原 JSON 合同返回。
                        if len(await response.aread()) > 80_000:
                            raise ValueError
                        result = response.json()
                    if not isinstance(result, dict) or not isinstance(result.get("decision"), dict):
                        raise ValueError
                    return result
        except HTTPException:
            raise
        except (httpx.HTTPError, ValueError, TypeError):
            raise HTTPException(503, "教学协调者连接失败或响应异常，未采纳任何教学动作") from None

    @staticmethod
    async def _teaching_frames(response: httpx.Response, on_chunk: Callable[[str], Awaitable[None]]) -> dict:
        size = 0
        async for line in response.aiter_lines():
            size += len(line)
            if size > 500_000:
                raise ValueError("教学协调者事件流超长")
            if not line:
                continue
            frame = json.loads(line)
            if frame.get("type") == "chunk" and isinstance(frame.get("content"), str):
                await on_chunk(frame["content"])
            elif frame.get("type") == "result":
                return frame.get("result")
            elif frame.get("type") == "error":
                status = 422 if frame.get("code") == "MODEL_OUTPUT_INVALID" else 503
                raise HTTPException(status, "教学协调者未返回完整有效的决策")
            else:
                raise ValueError("教学协调者事件不符合约定")
        raise ValueError("教学协调者未返回最终决策")

    async def replan_local(self, payload):
        return await self._post(
            "/replan-local", payload, student=payload["context"]["student_id"],
            timeout=settings.PLANNING_AGENT_TIMEOUT_SECONDS, max_bytes=100_000,
            label="局部规划")

    async def tutor(self, payload):
        result = await self._post(
            "/tutor", payload, student=payload["context"]["student_id"],
            timeout=settings.PLANNING_AGENT_TIMEOUT_SECONDS, max_bytes=100_000,
            label="辅导 Agent")
        if not isinstance(result, dict) or type(result.get("success")) is not bool:
            raise HTTPException(503, "辅导服务暂不可用")
        return result

    async def understand_goal(self, payload):
        result = await self._post(
            "/understand-goal", payload, student=payload["context"]["student_id"],
            timeout=90, max_bytes=400_000, label="目标理解 Agent")
        if not isinstance(result, dict) or type(result.get("success")) is not bool:
            raise HTTPException(503, "目标理解服务暂不可用")
        return result

    async def ask_section(self, payload):
        result = await self._post(
            "/ask-section", payload, student=payload["context"]["student_id"],
            timeout=60, max_bytes=100_000, label="小节问答 Agent")
        if not isinstance(result, dict) or type(result.get("success")) is not bool:
            raise HTTPException(503, "小节问答服务暂不可用")
        return result

    async def tutor_section(self, payload):
        result = await self._post(
            "/tutor-section", payload, student=payload["context"]["student_id"],
            timeout=60, max_bytes=100_000, label="小节辅导 Agent")
        if not isinstance(result, dict) or type(result.get("success")) is not bool:
            raise HTTPException(503, "小节辅导服务暂不可用")
        return result

    async def extract_drawing_intent(self, payload):
        result = await self._post(
            "/extract-drawing-intent", payload, student=payload["context"]["student_id"],
            timeout=settings.PLANNING_AGENT_TIMEOUT_SECONDS, max_bytes=100_000,
            label="绘图助手")
        if not isinstance(result, dict) or type(result.get("success")) is not bool:
            raise HTTPException(503, "绘图助手暂不可用")
        return result

    async def diagnose(self, payload):
        result = await self._post(
            "/diagnose", payload, student=payload["context"]["student_id"],
            timeout=settings.PLANNING_AGENT_TIMEOUT_SECONDS, max_bytes=500_000,
            label="诊断 Agent")
        if not isinstance(result, dict) or type(result.get("success")) is not bool:
            raise HTTPException(503, "诊断服务暂不可用")
        return result

    async def plan(self, payload):
        if payload["model_input"]["schema_version"] != "learning-planning-model.v0.2":
            raise HTTPException(410, "旧版规划任务已停止支持，请重新创建学习任务")
        result = await self._post(
            "/v2/plan", payload, student=payload["context"]["student_id"],
            timeout=settings.PLANNING_AGENT_TIMEOUT_SECONDS, max_bytes=2_000_000,
            label="规划 Agent")
        if not isinstance(result, dict) or type(result.get("success")) is not bool:
            raise HTTPException(503, "规划服务暂不可用，任务已保存，可稍后重新规划")
        return result

    async def visual_plan(self, student: int, payload: dict) -> dict:
        return await self._post(
            "/visuals/plan", {**payload, "student_id": str(student)}, student=student,
            timeout=settings.TEACHING_RUNTIME_GENERATED_VISUAL_TIMEOUT_SECONDS,
            max_bytes=200_000,
            label="互动图示规划 Agent",
        )

    async def visual_generate(self, student: int, payload: dict) -> dict:
        return await self._post(
            "/visuals/generate", {**payload, "student_id": str(student)}, student=student,
            timeout=settings.TEACHING_RUNTIME_GENERATED_VISUAL_TIMEOUT_SECONDS,
            max_bytes=300_000,
            label="互动图示生成 Agent",
        )
