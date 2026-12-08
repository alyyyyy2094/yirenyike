"""统一 LLM 客户端 — 一个 deep module，所有 LLM 调用的唯一入口

Interface:
    chat(messages, temperature, profile?, tools?, response_format?) -> ChatResponse
    stream(messages, temperature, profile?, tools?, tool_choice?) -> AsyncIterator[dict]

Caller 只需要知道：传入消息，选择 profile（默认 remote）。
内部实现隐藏了：HTTP 客户端管理、auth header 注入、重试、超时、错误处理。
"""

import asyncio
import json
import logging
import re
import ssl
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

import httpx

from app.engines.llm.profiles import ModelProfile, remote_profile

logger = logging.getLogger(__name__)

_shared_client: httpx.AsyncClient | None = None


async def init_shared_http_client() -> None:
    global _shared_client
    if _shared_client is not None:
        return
    _shared_client = httpx.AsyncClient(
        trust_env=False,
        limits=httpx.Limits(max_connections=100, max_keepalive_connections=20),
    )


async def close_shared_http_client() -> None:
    global _shared_client
    client, _shared_client = _shared_client, None
    if client is not None:
        await client.aclose()


def reset_shared_http_client() -> None:
    """测试使用；丢弃引用但不关闭（由测试自行断言/关闭）。"""
    global _shared_client
    _shared_client = None


@asynccontextmanager
async def _client_scope():
    if _shared_client is not None:
        yield _shared_client
        return
    async with httpx.AsyncClient(trust_env=False) as client:
        yield client


@dataclass
class ToolCall:
    """LLM 返回的工具调用请求"""
    id: str
    name: str
    arguments: dict


@dataclass
class ChatResponse:
    """LLM 对话响应 — 可能是纯文本或工具调用请求"""
    content: str | None = None
    tool_calls: list[ToolCall] | None = None


# DeepSeek models occasionally emit internal DSML markers in streaming output,
# e.g. "<｜｜DSML｜｜tool_calls>", "<｜｜DSML｜｜invoke ...>". These are not
# intended for end users and should be stripped.
_DSML_RE = re.compile(r"<\|?\|?DSML\|?\|?>.*?(?=<\|?\|?DSML\|?\|?>|$)", re.DOTALL)
_DSML_TAG_RE = re.compile(r"<\|?\|?DSML\|?\|?[^>]*>")


def _strip_dsml(text: str) -> str:
    """Remove DeepSeek internal DSML markers from streaming content."""
    # Remove full DSML blocks (tag + content until next tag or end)
    text = _DSML_RE.sub("", text)
    # Remove any remaining standalone tags
    text = _DSML_TAG_RE.sub("", text)
    return text


class LLMClient:
    """统一 LLM 调用客户端

    Usage:
        llm = LLMClient()
        answer = await llm.chat([{"role": "user", "content": "什么是银行家算法？"}])

        # 流式输出
        async for chunk in llm.stream(messages):
            print(chunk, end="")
    """

    def __init__(self, default_profile: ModelProfile | None = None):
        self._default_profile = default_profile

    def _get_profile(self, profile: ModelProfile | None) -> ModelProfile:
        if profile is not None:
            return profile
        if self._default_profile is not None:
            return self._default_profile
        return remote_profile()

    async def chat(
        self,
        messages: list[dict],
        temperature: float = 0.7,
        profile: ModelProfile | None = None,
        tools: list[dict] | None = None,
        response_format: dict | None = None,
    ) -> ChatResponse:
        """发送对话请求，返回 ChatResponse（含 tool_calls 或 content）

        Args:
            response_format: OpenAI 兼容的 response_format 参数，
                例如 {'type': 'json_object'} 强制 JSON 输出。
        """
        p = self._get_profile(profile)
        for attempt in range(p.max_retries + 1):
            try:
                # trust_env=False：绕过系统代理（Windows 代理软件会 TLS 劫持 api.deepseek.com）
                async with _client_scope() as client:
                    payload: dict = {
                        "model": p.model_name,
                        "messages": messages,
                        "temperature": temperature,
                    }
                    if tools:
                        payload["tools"] = tools
                        payload["tool_choice"] = "auto"
                    if response_format:
                        payload["response_format"] = response_format

                    response = await client.post(
                        f"{p.base_url}/chat/completions",
                        headers=p.auth_headers,
                        json=payload,
                        timeout=p.timeout,
                    )
                    response.raise_for_status()
                    choice = response.json()["choices"][0]
                    msg = choice.get("message", {})

                    tool_calls = None
                    if msg.get("tool_calls"):
                        try:
                            tool_calls = [
                                ToolCall(
                                    id=tc["id"],
                                    name=tc["function"]["name"],
                                    arguments=json.loads(tc["function"]["arguments"]),
                                )
                                for tc in msg["tool_calls"]
                            ]
                        except (json.JSONDecodeError, KeyError) as e:
                            logger.warning(f"Malformed tool_call from LLM: {e}")
                            return ChatResponse(
                                content="工具调用参数格式错误，请重试",
                                tool_calls=None,
                            )

                    content = msg.get("content")

                    # HTTP 200 但 content 为空（推理型模型只输出 reasoning_content 等）
                    # 视为瞬时失败而非成功：重试，避免上游把空响应当作可解析内容。
                    if not content and tool_calls is None:
                        reason = (msg.get("reasoning_content") or "").strip()
                        logger.warning(
                            "LLM returned empty content (attempt %d/%d)%s",
                            attempt + 1,
                            p.max_retries + 1,
                            f", reasoning: {reason[:200]}" if reason else "",
                        )
                        if attempt < p.max_retries:
                            continue
                        raise RuntimeError(
                            "LLM returned empty content after all retries"
                        )

                    return ChatResponse(
                        content=content,
                        tool_calls=tool_calls,
                    )
            except (httpx.HTTPStatusError, httpx.ConnectError, httpx.TimeoutException) as exc:
                if attempt == p.max_retries:
                    logger.exception("LLM chat failed after retries")
                    status = getattr(getattr(exc, "response", None), "status_code", None)
                    code = f"LLM_HTTP_{status}" if status else "LLM_NETWORK"
                    raise RuntimeError(code) from exc
                continue
        raise RuntimeError("unreachable")

    async def stream(
        self,
        messages: list[dict],
        temperature: float = 0.7,
        profile: ModelProfile | None = None,
        tools: list[dict] | None = None,
        tool_choice: str | None = None,
        max_tokens: int | None = None,
    ) -> AsyncIterator[dict]:
        """流式输出 — 逐 chunk 返回 text/reasoning，或累积 tool_calls

        Args:
            tool_choice: 传递给 API 的 tool_choice 值（如 "none"）。仅在 tools
                非空时生效；为 None 时默认 "auto"（允许模型自行决定是否调用工具）。
            max_tokens: 输出长度硬上限；None 表示不限制（不在请求中携带该字段）。

        Yields dict with keys:
            - content: str       — 正式回答内容
            - reasoning: str     — 思考过程（可能为空）
            - tool_calls: list   — 完整的 tool_calls 列表（流结束时，如有）
        """
        p = self._get_profile(profile)
        # 连接期瞬时错误（本机代理切换/TLS 劫持/超时）在尚未输出任何内容前
        # 静默重试（与 chat() 同规格）；已开始输出后无法安全重试，走兜底提示
        for attempt in range(p.max_retries + 1):
            yielded = False
            try:
                # trust_env=False：绕过系统代理（同 chat()，防 TLS 劫持）
                async with _client_scope() as client:
                    payload: dict = {
                        "model": p.model_name,
                        "messages": messages,
                        "temperature": temperature,
                        "stream": True,
                    }
                    if max_tokens is not None:
                        payload["max_tokens"] = max_tokens
                    if tools:
                        payload["tools"] = tools
                        payload["tool_choice"] = tool_choice if tool_choice is not None else "auto"

                    logger.debug("Sending LLM request to: %s/chat/completions", p.base_url)

                    async with client.stream(
                        "POST",
                        f"{p.base_url}/chat/completions",
                        headers=p.auth_headers,
                        json=payload,
                        timeout=p.timeout,
                    ) as response:
                        response.raise_for_status()

                        # Accumulate tool_calls across chunks
                        tool_call_accum: dict[int, dict] = {}
                        has_any_tool_calls = False

                        async for line in response.aiter_lines():
                            if not line.startswith("data: "):
                                continue
                            data = line[6:]
                            if data.strip() == "[DONE]":
                                break
                            try:
                                chunk = json.loads(data)
                                delta = chunk["choices"][0].get("delta", {})

                                # Handle tool_calls streaming
                                if delta.get("tool_calls"):
                                    has_any_tool_calls = True
                                    for tc in delta["tool_calls"]:
                                        idx = tc.get("index", 0)
                                        if idx not in tool_call_accum:
                                            tool_call_accum[idx] = {
                                                "id": "", "name": "", "arguments": ""
                                            }
                                        if "id" in tc and tc["id"]:
                                            tool_call_accum[idx]["id"] = tc["id"]
                                        if tc.get("function", {}).get("name"):
                                            tool_call_accum[idx]["name"] = tc["function"]["name"]
                                        if tc.get("function", {}).get("arguments"):
                                            tool_call_accum[idx]["arguments"] += tc["function"]["arguments"]

                                content = delta.get("content", "")
                                reasoning = delta.get("reasoning_content", "")
                                # Filter out DeepSeek internal DSML markers
                                if content:
                                    content = _strip_dsml(content)
                                if content or reasoning:
                                    yielded = True
                                    yield {"content": content, "reasoning": reasoning}
                            except (json.JSONDecodeError, KeyError, IndexError):
                                continue

                        # Yield accumulated tool_calls at end of stream
                        if has_any_tool_calls and tool_call_accum:
                            parsed = []
                            for idx in sorted(tool_call_accum.keys()):
                                tc = tool_call_accum[idx]
                                try:
                                    parsed.append({
                                        "id": tc["id"],
                                        "name": tc["name"],
                                        "arguments": json.loads(tc["arguments"]) if tc["arguments"] else {},
                                    })
                                except json.JSONDecodeError:
                                    parsed.append({
                                        "id": tc["id"],
                                        "name": tc["name"],
                                        "arguments": {},
                                    })
                            yield {"tool_calls": parsed}
                return
            except (httpx.ConnectError, httpx.TimeoutException, ssl.SSLError):
                if not yielded and attempt < p.max_retries:
                    logger.exception(
                        "LLM stream connection error (attempt %d/%d)",
                        attempt + 1, p.max_retries + 1,
                    )
                    # 小退避穿过本机代理的短时劫持窗口，而非无间隔连发
                    await asyncio.sleep(0.5 * (attempt + 1))
                    continue
                logger.exception("LLM stream failed after retries")
                yield {"content": "⚠️ 大模型服务网络暂时不可用（错误码 LLM_NETWORK）", "reasoning": ""}
            except httpx.HTTPStatusError as e:
                logger.exception("LLM stream HTTP failure status=%s", e.response.status_code)
                # 状态码错误不重试：continue 会重新发请求并重复输出错误帧。
                yield {
                    "content": f"⚠️ 大模型服务暂时不可用（错误码 LLM_HTTP_{e.response.status_code}）",
                    "reasoning": "",
                }
                return
            except Exception:
                logger.exception("LLM stream internal failure")
                yield {"content": "⚠️ 大模型服务内部错误（错误码 LLM_INTERNAL）", "reasoning": ""}
                return
