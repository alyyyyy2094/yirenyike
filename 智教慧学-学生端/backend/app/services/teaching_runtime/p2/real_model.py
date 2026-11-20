"""P2/A203 真实模型验证：同一 DeepSeek 配置下比较两候选的 JSON、工具、流式、错误与用量。

只读取工程外配置，不打印 Key、不把凭据写入结果。每次运行有固定调用上限；
供应商未返回费用时记 `null`，不记 0。
"""
from __future__ import annotations

import asyncio
import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from dotenv import dotenv_values
from pydantic import BaseModel, Field

from app.services.learning_tool_service import ReferenceInput, find_reference


class Answer(BaseModel):
    answer: str = Field(min_length=1, max_length=200)
    confidence: float = Field(ge=0, le=1)


@dataclass
class Record:
    candidate: str
    case: str
    ok: bool
    elapsed_ms: int
    model: str
    output: Any = None
    error: str | None = None
    error_type: str | None = None
    usage: dict[str, Any] = field(default_factory=dict)
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    first_content_ms: int | None = None
    notes: list[str] = field(default_factory=list)


def load_config() -> dict[str, Any]:
    values = dotenv_values(r"E:\agentarts\config\planning.env")
    return {
        "base_url": values.get("DEEPSEEK_BASE_URL") or "https://api.deepseek.com",
        "model": values.get("DEEPSEEK_MODEL") or "deepseek-flash",
        "api_key": values.get("DEEPSEEK_API_KEY") or "",
        "timeout": float(values.get("PLANNING_TIMEOUT_SECONDS") or "30"),
        "max_output_tokens": int(values.get("PLANNING_MAX_OUTPUT_TOKENS") or "2048"),
    }


def reference_tool_direct(query: str) -> dict[str, Any]:
    return find_reference(ReferenceInput(query=query))


def run_langgraph(config: dict[str, Any]) -> list[Record]:
    from langchain_core.tools import tool
    from langchain_openai import ChatOpenAI
    from langgraph.prebuilt import create_react_agent

    records: list[Record] = []
    model = ChatOpenAI(
        model=config["model"],
        api_key=config["api_key"],
        base_url=config["base_url"],
        temperature=0,
        max_tokens=256,
        timeout=config["timeout"],
        max_retries=0,
        extra_body={"thinking": {"type": "disabled"}},
    )

    @tool
    def find_reference(query: str) -> dict[str, Any]:
        """在公开 OpenDSA 目录检索章节。"""
        return reference_tool_direct(query)

    # 工具 + 流式
    started = time.perf_counter()
    first_content_ms = None
    try:
        graph = create_react_agent(model, tools=[find_reference])
        inputs = {"messages": [("user", "请调用 find_reference 查询 BFS，然后用一句中文回答 BFS 使用什么数据结构。")]}
        tool_calls: list[dict[str, Any]] = []
        async def consume() -> Any:
            nonlocal first_content_ms
            final = None
            async for event in graph.astream_events(inputs, version="v2"):
                if event["event"] == "on_chat_model_stream" and first_content_ms is None:
                    chunk = event["data"].get("chunk")
                    if chunk is not None and getattr(chunk, "content", ""):
                        first_content_ms = int((time.perf_counter() - started) * 1000)
                if event["event"] == "on_tool_end":
                    tool_calls.append({"name": event.get("name"), "output": str(event["data"].get("output"))[:200]})
                if event["event"] == "on_chain_end" and event.get("name") == "LangGraph":
                    final = event["data"].get("output")
            return final

        final = asyncio.run(consume())
        messages = (final or {}).get("messages", [])
        text = ""
        usage = {}
        for message in messages:
            if type(message).__name__ == "AIMessage":
                text = str(message.content)
                usage = getattr(message, "usage_metadata", None) or {}
        records.append(Record(
            candidate="langgraph", case="tool+stream", ok=bool(text), elapsed_ms=int((time.perf_counter() - started) * 1000),
            model=config["model"], output=text, tool_calls=tool_calls,
            usage={"input_tokens": usage.get("input_tokens"), "output_tokens": usage.get("output_tokens"),
                   "total_tokens": usage.get("total_tokens"), "cost_usd": None},
            first_content_ms=first_content_ms,
        ))
    except Exception as exc:
        records.append(Record(
            candidate="langgraph", case="tool+stream", ok=False,
            elapsed_ms=int((time.perf_counter() - started) * 1000), model=config["model"],
            error=str(exc)[:500], error_type=type(exc).__name__, first_content_ms=first_content_ms,
            usage={"cost_usd": None}, notes=["失败时供应商用量未知"],
        ))

    # 结构化 JSON：优先 json_mode；供应商不支持时退化为提示 JSON 并本地校验。
    started = time.perf_counter()
    try:
        structured = model.with_structured_output(Answer, method="json_mode")
        result = structured.invoke(
            "用 JSON 回答：BFS 使用什么数据结构？字段 answer 为一句中文，confidence 为 0 到 1 的数字。"
        )
        records.append(Record(
            candidate="langgraph", case="json", ok=isinstance(result, Answer),
            elapsed_ms=int((time.perf_counter() - started) * 1000), model=config["model"],
            output=result.model_dump() if isinstance(result, Answer) else str(result),
            usage={"cost_usd": None}, notes=["json_mode"],
        ))
    except Exception as exc:
        first_error = f"{type(exc).__name__}: {str(exc)[:300]}"
        try:
            fallback = model.invoke(
                "只输出一个 JSON 对象，不要 Markdown：{\"answer\":\"BFS 使用什么数据结构的一句话\",\"confidence\":0.9}"
            )
            raw = str(fallback.content)
            start, end = raw.find("{"), raw.rfind("}")
            parsed = Answer.model_validate_json(raw[start:end + 1])
            records.append(Record(
                candidate="langgraph", case="json", ok=True,
                elapsed_ms=int((time.perf_counter() - started) * 1000), model=config["model"],
                output=parsed.model_dump(), usage={"cost_usd": None},
                notes=[f"json_mode 失败后改用提示 JSON：{first_error}"],
            ))
        except Exception as fallback_exc:
            records.append(Record(
                candidate="langgraph", case="json", ok=False,
                elapsed_ms=int((time.perf_counter() - started) * 1000), model=config["model"],
                error=f"{first_error}; fallback {type(fallback_exc).__name__}: {str(fallback_exc)[:200]}",
                error_type=type(exc).__name__, usage={"cost_usd": None},
            ))

    # 错误分类：不可达地址，不产生模型费用
    started = time.perf_counter()
    try:
        broken = ChatOpenAI(
            model=config["model"], api_key="invalid", base_url="http://127.0.0.1:9/v1",
            temperature=0, max_tokens=16, timeout=3, max_retries=0,
        )
        broken.invoke("ping")
        records.append(Record(candidate="langgraph", case="error", ok=False,
                              elapsed_ms=int((time.perf_counter() - started) * 1000),
                              model=config["model"], error="未按预期失败", usage={"cost_usd": None}))
    except Exception as exc:
        records.append(Record(
            candidate="langgraph", case="error", ok=True,
            elapsed_ms=int((time.perf_counter() - started) * 1000), model=config["model"],
            error=str(exc)[:500], error_type=type(exc).__name__,
            usage={"cost_usd": None}, notes=["连接失败，未发生模型调用"],
        ))
    return records


def run_pydantic_ai(config: dict[str, Any]) -> list[Record]:
    from pydantic_ai import Agent, PromptedOutput
    from pydantic_ai.models.openai import OpenAIChatModel
    from pydantic_ai.providers.openai import OpenAIProvider
    from pydantic_ai.settings import ModelSettings

    records: list[Record] = []
    provider = OpenAIProvider(base_url=config["base_url"], api_key=config["api_key"])
    model = OpenAIChatModel(
        config["model"], provider=provider,
        settings=ModelSettings(thinking=False, max_tokens=256, temperature=0),
    )

    agent = Agent(model, name="p2-real-model")

    @agent.tool_plain
    def find_reference(query: str) -> dict[str, Any]:
        """在公开 OpenDSA 目录检索章节。"""
        return reference_tool_direct(query)

    # 工具 + 流式
    started = time.perf_counter()
    first_content_ms = None
    try:
        async def consume() -> Any:
            nonlocal first_content_ms
            async with agent.run_stream(
                "请调用 find_reference 查询 BFS，然后用一句中文回答 BFS 使用什么数据结构。"
            ) as result:
                chunks = []
                async for text in result.stream_text(delta=True):
                    if first_content_ms is None and text:
                        first_content_ms = int((time.perf_counter() - started) * 1000)
                    chunks.append(text)
                output = await result.get_output()
                messages = result.all_messages()
                tool_calls = []
                for message in messages:
                    for part in getattr(message, "parts", []):
                        if type(part).__name__ == "ToolCallPart":
                            tool_calls.append({"name": part.tool_name, "args": str(part.args)[:200]})
                return output, result.usage(), "".join(chunks), tool_calls

        output, usage, text, tool_calls = asyncio.run(consume())
        payload = output if isinstance(output, str) else {"answer": output.answer, "confidence": output.confidence}
        records.append(Record(
            candidate="pydantic_ai", case="tool+stream", ok=bool(text or payload),
            elapsed_ms=int((time.perf_counter() - started) * 1000), model=config["model"],
            output={"result": payload, "stream_text": text[:300]},
            usage={"input_tokens": getattr(usage, "input_tokens", None),
                   "output_tokens": getattr(usage, "output_tokens", None),
                   "requests": getattr(usage, "requests", None),
                   "tool_calls": getattr(usage, "tool_calls", None), "cost_usd": None},
            tool_calls=tool_calls,
            first_content_ms=first_content_ms,
        ))
    except Exception as exc:
        records.append(Record(
            candidate="pydantic_ai", case="tool+stream", ok=False,
            elapsed_ms=int((time.perf_counter() - started) * 1000), model=config["model"],
            error=str(exc)[:500], error_type=type(exc).__name__, first_content_ms=first_content_ms,
            usage={"cost_usd": None}, notes=["失败时供应商用量未知"],
        ))

    # 结构化 JSON（PromptedOutput：避免供应商 thinking 模式下的 tool_choice 限制）
    started = time.perf_counter()
    try:
        json_agent = Agent(
            model, output_type=PromptedOutput(Answer), name="p2-real-model-json",
        )
        result = asyncio.run(json_agent.run(
            "用 JSON 回答：BFS 使用什么数据结构？confidence 表示你的把握。"
        ))
        records.append(Record(
            candidate="pydantic_ai", case="json", ok=True,
            elapsed_ms=int((time.perf_counter() - started) * 1000), model=config["model"],
            output=result.output.model_dump(),
            usage={"input_tokens": getattr(result.usage, "input_tokens", None),
                   "output_tokens": getattr(result.usage, "output_tokens", None),
                   "requests": getattr(result.usage, "requests", None), "cost_usd": None},
            notes=["PromptedOutput"],
        ))
    except Exception as exc:
        records.append(Record(
            candidate="pydantic_ai", case="json", ok=False,
            elapsed_ms=int((time.perf_counter() - started) * 1000), model=config["model"],
            error=str(exc)[:500], error_type=type(exc).__name__, usage={"cost_usd": None},
        ))

    # 错误分类
    started = time.perf_counter()
    try:
        broken_model = OpenAIChatModel(
            config["model"],
            provider=OpenAIProvider(base_url="http://127.0.0.1:9/v1", api_key="invalid"),
        )
        broken_agent = Agent(broken_model, name="p2-real-model-broken")
        asyncio.run(broken_agent.run("ping"))
        records.append(Record(candidate="pydantic_ai", case="error", ok=False,
                              elapsed_ms=int((time.perf_counter() - started) * 1000),
                              model=config["model"], error="未按预期失败", usage={"cost_usd": None}))
    except Exception as exc:
        records.append(Record(
            candidate="pydantic_ai", case="error", ok=True,
            elapsed_ms=int((time.perf_counter() - started) * 1000), model=config["model"],
            error=str(exc)[:500], error_type=type(exc).__name__,
            usage={"cost_usd": None}, notes=["连接失败，未发生模型调用"],
        ))
    return records


def main() -> int:
    os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
    config = load_config()
    if not config["api_key"]:
        raise SystemExit("缺少 DEEPSEEK_API_KEY，未执行真实模型验证")
    records = []
    records.extend(run_langgraph(config))
    records.extend(run_pydantic_ai(config))
    output = {
        "checked_at": "2026-11-19",
        "config": {
            "base_url": config["base_url"],
            "model": config["model"],
            "timeout": config["timeout"],
            "max_output_tokens": config["max_output_tokens"],
            "request_max_tokens": 256,
            "budget": {"max_cases_per_candidate": 3, "note": "工具+流式可能包含两次内部模型请求"},
        },
        "records": [record.__dict__ for record in records],
    }
    path = Path("_dbbackup") / "p2-real-model-2026-11-19.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
