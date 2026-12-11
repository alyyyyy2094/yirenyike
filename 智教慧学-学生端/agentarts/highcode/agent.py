# -*- coding: utf-8 -*-
"""高代码教学 Agent：确定性工具优先，完整小节辅导走 backend 全量 Agent。"""
from __future__ import annotations

import json
import os
import re
import uuid
from dataclasses import dataclass, field
from typing import Any

import httpx

from mcp_client import MCPClient, MCPError
from prompts import SECTION_NAMES, SECTION_UIDS, SYSTEM_PROMPT


@dataclass
class ToolTrace:
    name: str
    arguments: dict[str, Any]
    result: dict[str, Any] | None = None
    error: str = ""

    def as_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"name": self.name, "arguments": self.arguments}
        if self.error:
            data["error"] = self.error
        elif self.result is not None:
            data["result"] = self.result
        return data


@dataclass
class AgentResult:
    text: str
    status: str = "success"
    tool_calls: list[dict[str, Any]] = field(default_factory=list)


class ModelClient:
    def __init__(self, base_url: str, api_key: str, model: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self._client = httpx.AsyncClient(timeout=60.0, trust_env=False)

    async def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.2,
            "max_tokens": 900,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        response = await self._client.post(
            f"{self.base_url}/chat/completions",
            json=payload,
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
        )
        response.raise_for_status()
        data = response.json()
        choices = data.get("choices") or []
        if not choices:
            raise RuntimeError("模型没有返回 choices")
        return choices[0].get("message") or {}

    async def close(self) -> None:
        await self._client.aclose()


TOOL_DEFS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "read_learning_evidence",
            "description": "读取当前学生指定课程小节的学习证据：掌握度、作答、错题、待复习、卡点。",
            "parameters": {
                "type": "object",
                "properties": {
                    "course_id": {"type": "integer", "description": "课程 ID，演示课程为 1"},
                    "section_uid": {"type": "string", "description": "小节 UID，必须使用系统提示中的对照表"},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 10},
                },
                "required": ["course_id", "section_uid"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "simulate_example",
            "description": "确定性演算 BFS/DFS 等过程，返回逐步队列/访问顺序；必须原样采用返回步骤。",
            "parameters": {
                "type": "object",
                "properties": {
                    "algorithm": {"type": "string", "enum": ["bfs", "dfs"]},
                    "edges": {
                        "type": "array",
                        "items": {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 2},
                        "minItems": 1,
                        "maxItems": 12,
                    },
                    "start": {"type": "string"},
                    "directed": {"type": "boolean"},
                },
                "required": ["algorithm", "edges", "start"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "find_exercise",
            "description": "按小节和方法查找已核对来源的外部练习题型。",
            "parameters": {
                "type": "object",
                "properties": {
                    "section_code": {"type": "string", "description": "小节号，如 6.3"},
                    "method": {"type": "string", "description": "方法名，可空"},
                },
                "required": ["section_code"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "find_reference",
            "description": "在数据结构公开资料目录中按主题与小节检索教材/拓展来源。",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "section_code": {"type": "string", "description": "可选，如 6.3"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_resumable_runs",
            "description": "查询当前学生指定课程可续接的学习任务。",
            "parameters": {
                "type": "object",
                "properties": {
                    "course_id": {"type": "integer"},
                    "node_uid": {"type": "string", "description": "可选，按目标节点过滤"},
                },
                "required": ["course_id"],
            },
        },
    },
]

TOOL_NAMES = {item["function"]["name"] for item in TOOL_DEFS}

EVIDENCE_WORDS = ("证据", "掌握度", "错题", "待复习", "复习数", "作答", "卡点")
SIMULATE_WORDS = ("bfs", "广度优先", "dfs", "深度优先", "演算", "演示", "队列变化")
EXERCISE_WORDS = ("练习", "题目", "做题", "习题")
REFERENCE_WORDS = ("来源", "教材", "引用", "出处", "拓展")
RESUME_WORDS = ("续接", "继续任务", "未完成任务", "可续")


def detect_section(text: str) -> tuple[str, str, str] | None:
    for code, (name, uid) in SECTION_UIDS.items():
        if code in text:
            return code, name, uid
    for name, code in SECTION_NAMES.items():
        if name in text:
            uid = SECTION_UIDS[code][1]
            return code, name, uid
    return None


def _to_letter(value: str) -> str:
    value = value.strip()
    if value.isdigit():
        index = int(value)
        if 1 <= index <= 26:
            return chr(ord("A") + index - 1)
    return value.upper() if value.isalpha() and len(value) == 1 else value


def parse_graph(text: str) -> tuple[list[list[str]], str | None]:
    normalized = (
        text.replace("—", "-")
        .replace("–", "-")
        .replace("→", "-")
        .replace("~", "-")
    )
    edges: list[list[str]] = []
    seen: set[tuple[str, str]] = set()
    for left_raw, right_raw in re.findall(
        r"([A-Za-z0-9\u4e00-\u9fff])\s*-\s*([A-Za-z0-9\u4e00-\u9fff])", normalized
    ):
        left, right = _to_letter(left_raw), _to_letter(right_raw)
        if len(left) != 1 or len(right) != 1 or left == right:
            continue
        key = tuple(sorted((left, right)))
        if key in seen:
            continue
        seen.add(key)
        edges.append([left, right])
    start = None
    match = re.search(r"从\s*([A-Za-z0-9\u4e00-\u9fff])\s*出发", text)
    if match:
        start = _to_letter(match.group(1))
    if start is None and edges:
        start = edges[0][0]
    if not edges or start is None:
        return [], None
    return edges, start


class TeachingAgent:
    def __init__(
        self,
        mcp_url: str,
        mcp_token: str,
        model_base_url: str,
        model_api_key: str,
        model_name: str,
        tutor_url: str = "",
        backend_url: str = "",
        backend_token: str = "",
    ) -> None:
        self.mcp = MCPClient(mcp_url, mcp_token)
        self.model = ModelClient(model_base_url, model_api_key, model_name)
        self.tutor_url = tutor_url.rstrip("/")
        self.backend_url = backend_url.rstrip("/")
        self.backend_token = backend_token
        self._backend = httpx.AsyncClient(timeout=120.0, trust_env=False)
        self.sessions: dict[str, list[dict[str, Any]]] = {}

    async def run(self, message: str, session_id: str = "") -> AgentResult:
        text = (message or "").strip()
        if not text:
            return AgentResult("请告诉我想了解哪个小节、哪道题，或要演算的图。", "error")

        pre_calls = self._pre_route(text)
        trace: list[ToolTrace] = []
        if pre_calls:
            for name, arguments in pre_calls:
                item = ToolTrace(name=name, arguments=arguments)
                try:
                    item.result = await self.mcp.call(name, arguments)
                except Exception as exc:  # noqa: BLE001
                    item.error = str(exc)
                trace.append(item)
            answer = self._format_trace(trace)
            self._remember(session_id, text, answer)
            return AgentResult(answer, "success", [item.as_dict() for item in trace])

        tutor = await self._tutor(text)
        if tutor:
            self._remember(session_id, text, tutor)
            return AgentResult(
                tutor,
                "success",
                [{"name": "backend.section_tutor", "arguments": {"course_id": 1, "question": text}}],
            )

        if not self.model.api_key:
            answer = "这个问题需要先确认小节。可问 2.3 单链表、3.2 栈的应用、6.3 图的遍历、6.4 最小生成树、7.2 线性表上的查找，或直接给出要演算的图。"
            self._remember(session_id, text, answer)
            return AgentResult(answer, "success", [])

        history = self.sessions.get(session_id, []) if session_id else []
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            *history,
            {"role": "user", "content": text},
        ]
        reply = await self.model.chat(messages, tools=TOOL_DEFS)
        for _ in range(3):
            calls = reply.get("tool_calls") or []
            if not calls:
                break
            messages.append(reply)
            for call in calls:
                function = call.get("function") or {}
                name = str(function.get("name") or "")
                raw_arguments = function.get("arguments") or "{}"
                try:
                    arguments = json.loads(raw_arguments) if isinstance(raw_arguments, str) else dict(raw_arguments)
                except (TypeError, ValueError):
                    arguments = {}
                item = ToolTrace(name=name, arguments=arguments)
                if name not in TOOL_NAMES:
                    item.error = f"未授权的工具：{name}"
                else:
                    try:
                        item.result = await self.mcp.call(name, arguments)
                    except (MCPError, httpx.HTTPError, RuntimeError) as exc:
                        item.error = str(exc)
                    except Exception as exc:  # noqa: BLE001
                        item.error = str(exc)
                trace.append(item)
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.get("id") or name,
                        "content": _brief(item),
                    }
                )
            reply = await self.model.chat(messages, tools=TOOL_DEFS)
        answer = (reply.get("content") or "").strip() or self._format_trace(trace)
        self._remember(session_id, text, answer)
        return AgentResult(answer or "暂时无法生成回答，请稍后再试。", "success", [item.as_dict() for item in trace])

    async def _tutor(self, text: str) -> str:
        if not self.tutor_url and not (self.backend_url and self.backend_token):
            return ""
        section = detect_section(text)
        if section is None and any(word in text.lower() for word in ("bfs", "dfs", "图", "遍历")):
            section = ("6.3", "图的遍历", SECTION_UIDS["6.3"][1])
        if section is None:
            return ""
        body = {
            "request_id": str(uuid.uuid4()),
            "course_id": 1,
            "section_uid": section[2],
            "question": text,
            "intent": "question",
        }
        url = self.tutor_url or f"{self.backend_url}/api/learning/sections/tutor"
        headers = {"Content-Type": "application/json"}
        if not self.tutor_url and self.backend_token:
            headers["Authorization"] = f"Bearer {self.backend_token}"
        try:
            response = await self._backend.post(url, json=body, headers=headers)
            response.raise_for_status()
            data = response.json()
        except Exception:  # noqa: BLE001
            return ""
        answer = str(data.get("answer") or data.get("message") or "").strip()
        if not answer:
            return ""
        parts = [answer]
        focus = str(data.get("focus") or "").strip()
        if focus:
            parts.append(f"重点：{focus}")
        check = str(data.get("check_question") or "").strip()
        if check:
            parts.append(f"检查题：{check}")
        citations = data.get("citations") or []
        if isinstance(citations, list) and citations:
            title = str((citations[0] or {}).get("title") or "").strip()
            if title:
                parts.append(f"来源：{title}")
        return "\n\n".join(parts)[:2000]

    def _pre_route(self, text: str) -> list[tuple[str, dict[str, Any]]]:
        lowered = text.lower()
        section = detect_section(text)
        calls: list[tuple[str, dict[str, Any]]] = []

        if any(word in lowered for word in EVIDENCE_WORDS):
            code, name, uid = section or ("6.3", "图的遍历", SECTION_UIDS["6.3"][1])
            calls.append(("read_learning_evidence", {"course_id": 1, "section_uid": uid, "limit": 5}))

        if any(word in lowered for word in SIMULATE_WORDS):
            edges, start = parse_graph(text)
            if edges and start:
                algorithm = "dfs" if ("dfs" in lowered or "深度优先" in text) else "bfs"
                calls.append(
                    (
                        "simulate_example",
                        {"algorithm": algorithm, "edges": edges, "start": start, "directed": False},
                    )
                )

        if any(word in lowered for word in EXERCISE_WORDS) and not any(word in lowered for word in EVIDENCE_WORDS):
            code = section[0] if section else "6.3"
            calls.append(("find_exercise", {"section_code": code}))

        if any(word in lowered for word in REFERENCE_WORDS) and not any(word in lowered for word in EVIDENCE_WORDS):
            arguments: dict[str, Any] = {"query": text[:120]}
            if section:
                arguments["section_code"] = section[0]
            calls.append(("find_reference", arguments))

        if any(word in lowered for word in RESUME_WORDS):
            calls.append(("list_resumable_runs", {"course_id": 1}))

        return calls

    def _format_trace(self, trace: list[ToolTrace]) -> str:
        parts: list[str] = []
        for item in trace:
            if item.error:
                parts.append(f"{item.name} 不可用：{item.error}")
                continue
            data = item.result or {}
            if item.name == "read_learning_evidence" and "evidence" in data:
                evidence = data.get("evidence") or {}
                readiness = data.get("readiness") or {}
                lines = [
                    f"{data.get('section_name') or '本节'} 学习证据：",
                    f"- 掌握度：{evidence.get('mastery_degree')}；作答 {evidence.get('answered')} 次，正确 {evidence.get('correct')} 次，错题 {evidence.get('wrong_count')} 道；待复习 {evidence.get('review_due')} 项。",
                ]
                if evidence.get("open_stuck"):
                    lines.append(f"- 开放卡点：{evidence.get('open_stuck')} 个。")
                if readiness.get("can_practice"):
                    lines.append(f"- 可练习：{readiness.get('practice_questions')} 道；可验证：{'是' if readiness.get('can_verify') else '否'}。")
                parts.append("\n".join(lines))
            elif item.name == "simulate_example" and data.get("steps"):
                lines = [f"{str(data.get('algorithm', '')).upper()} 演算（{data.get('description', '')}）："]
                for index, step in enumerate(data.get("steps") or [], start=1):
                    queue = step.get("queue")
                    text = step.get("text") or ""
                    suffix = f" 队列：{queue}" if queue is not None else ""
                    lines.append(f"{index}. {text}{suffix}")
                parts.append("\n".join(lines))
            elif item.name == "find_exercise":
                exercises = data.get("exercises") or []
                titles = [str(x.get("title") or x.get("name") or "") for x in exercises[:5] if isinstance(x, dict)]
                parts.append("练习题：" + ("；".join(t for t in titles if t) or "暂无已核对练习"))
            elif item.name == "find_reference":
                sources = data.get("sources") or []
                titles = [str(x.get("title") or x.get("name") or "") for x in sources[:5] if isinstance(x, dict)]
                parts.append("来源：" + ("；".join(t for t in titles if t) or "暂无命中"))
            elif item.name == "list_resumable_runs":
                runs = data.get("runs") or []
                parts.append(f"可续接任务：{len(runs)} 个" if runs else "当前没有可续接任务。")
            else:
                parts.append(json.dumps(data, ensure_ascii=False)[:800])
        return "\n\n".join(parts) or "工具没有返回可用结果。"

    def _remember(self, session_id: str, question: str, answer: str) -> None:
        if not session_id:
            return
        history = [*self.sessions.get(session_id, []), {"role": "user", "content": question}, {"role": "assistant", "content": answer}]
        self.sessions[session_id] = history[-12:]
        if len(self.sessions) > 100:
            self.sessions.pop(next(iter(self.sessions)))

    async def close(self) -> None:
        await self.mcp.close()
        await self.model.close()
        await self._backend.aclose()


def _brief(item: ToolTrace) -> str:
    if item.error:
        return f"工具错误：{item.error}"
    payload = item.result or {}
    try:
        text = json.dumps(payload, ensure_ascii=False)
    except (TypeError, ValueError):
        text = str(payload)
    return text[:5000]


def build_agent() -> TeachingAgent:
    return TeachingAgent(
        mcp_url=os.environ.get("MCP_URL", "").strip(),
        mcp_token=os.environ.get("MCP_TOKEN", "").strip(),
        model_base_url=os.environ.get("MODEL_BASE_URL", "https://api.deepseek.com").strip(),
        model_api_key=os.environ.get("MODEL_API_KEY", "").strip(),
        model_name=os.environ.get("MODEL_NAME", "deepseek-chat").strip(),
        tutor_url=os.environ.get("TUTOR_URL", "").strip(),
        backend_url=os.environ.get("BACKEND_URL", "").strip(),
        backend_token=os.environ.get("BACKEND_TOKEN", "").strip(),
    )
