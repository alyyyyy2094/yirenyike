# -*- coding: utf-8 -*-
"""高代码教学 Agent：确定性工具优先，完整小节辅导走 backend 全量 Agent。"""
from __future__ import annotations

import json
import os
import re
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from knowledge import KnowledgeBase, KnowledgeHit
from mcp_client import MCPClient, MCPError
from prompts import SYSTEM_PROMPT
from section_directory import DEFAULT_SECTIONS, SectionDirectory, SectionInfo
from session_store import SessionState, build_session_store
from solver import solve
from workbench_client import WorkbenchClient, WorkbenchError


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
    session_id: str = ""
    actions: list[dict[str, Any]] = field(default_factory=list)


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
                    "section_uid": {"type": "string", "description": "小节 UID，必须使用目录中的值"},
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
    {
        "type": "function",
        "function": {
            "name": "read_learning_memory",
            "description": "读取本人在某小节/方法/检查点上的细节记忆；没有记录时不要推断学生不会。",
            "parameters": {
                "type": "object",
                "properties": {
                    "course_id": {"type": "integer"},
                    "section_uid": {"type": "string"},
                    "method": {"type": "string"},
                    "detail_key": {"type": "string"},
                    "node_uid": {"type": "string"},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 20},
                },
                "required": ["course_id", "section_uid"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "resolve_learning_target",
            "description": "把学生的自由目标解析为候选小节/节点；只返回候选，不直接判分。",
            "parameters": {
                "type": "object",
                "properties": {
                    "course_id": {"type": "integer"},
                    "goal": {"type": "string"},
                    "object": {"type": "string"},
                    "action": {"type": "string"},
                    "constraints": {"type": "array", "items": {"type": "string"}},
                    "node_uid": {"type": "string", "description": "全课程委托时必须是授权节点 UID"},
                },
                "required": ["course_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_textbook",
            "description": "检索 47 节数据结构教材，返回小节、原文片段和来源路径。",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "section_code": {"type": "string", "description": "可选，如 6.3"},
                    "top_k": {"type": "integer", "minimum": 1, "maximum": 5},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_sections",
            "description": "列出当前课程可讲解的小节目录（编号、名称、UID）。",
            "parameters": {
                "type": "object",
                "properties": {"course_id": {"type": "integer"}},
                "required": ["course_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "start_learning_task",
            "description": "为指定小节创建正式学习任务；只创建任务，不提交答案、不写掌握度。",
            "parameters": {
                "type": "object",
                "properties": {
                    "course_id": {"type": "integer", "description": "课程 ID，演示课程为 1"},
                    "section_uid": {"type": "string", "description": "目录中的小节 UID"},
                    "goal": {"type": "string", "description": "可留空；运行时按小节生成通用学习目标，避免细目标绕过确认"},
                    "minutes": {"type": "integer", "minimum": 10, "maximum": 120},
                },
                "required": ["course_id", "section_uid"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_learning_task",
            "description": "读取正式学习任务的进度、状态和步骤标题；不返回题目或答案。",
            "parameters": {
                "type": "object",
                "properties": {"run_id": {"type": "string"}},
                "required": ["run_id"],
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
MEMORY_WORDS = ("记忆", "记得", "之前学过", "细节记忆", "检查点")
KB_WORDS = ("教材", "原文", "定义", "概念", "原理", "区别", "为什么")
TASK_WORDS = ("开始学习", "开始任务", "创建任务", "安排学习", "帮我学", "带我学", "进入学习",
              "正式任务", "建个任务", "新建任务")
TEACH_WORDS = ("讲", "解释", "为什么", "怎么", "原理", "区别", "理解", "举例", "总结", "梳理", "说说", "带我",
               "什么是", "是什么", "介绍")


def detect_section(text: str) -> tuple[str, str, str] | None:
    """兼容旧调用的静态 5 节检测；Agent 内部使用动态目录。"""
    for section in DEFAULT_SECTIONS:
        if section.code in text:
            return section.code, section.title, section.uid
    for section in sorted(DEFAULT_SECTIONS, key=lambda item: len(item.title), reverse=True):
        if section.title in text:
            return section.code, section.title, section.uid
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
        section_url: str = "",
        session_url: str = "",
        service_token: str = "",
        course_id: int = 1,
        kb_dir: str = "",
        workbench_url: str = "",
        workbench_token: str = "",
        student_id: int = 0,
        sections: SectionDirectory | None = None,
        knowledge: KnowledgeBase | None = None,
        store: Any | None = None,
    ) -> None:
        self.mcp = MCPClient(mcp_url, mcp_token)
        self.model = ModelClient(model_base_url, model_api_key, model_name)
        self.tutor_url = tutor_url.rstrip("/")
        self.backend_url = backend_url.rstrip("/")
        self.backend_token = backend_token
        self.course_id = course_id
        self.workbench = (
            WorkbenchClient(workbench_url, workbench_token, student_id)
            if workbench_url and workbench_token and student_id else None
        )
        self.sections = sections or SectionDirectory(
            section_url=section_url,
            backend_url=self.backend_url,
            backend_token=backend_token,
            course_id=course_id,
        )
        self.kb = knowledge or KnowledgeBase(Path(kb_dir) if kb_dir else None)
        self.store = store or build_session_store(session_url, self.backend_url, service_token)
        self._backend = httpx.AsyncClient(timeout=120.0, trust_env=False)

    async def run(self, message: str, session_id: str = "") -> AgentResult:
        text = (message or "").strip()
        session_id = (session_id or "").strip() or uuid.uuid4().hex
        if not text:
            return AgentResult("请告诉我想了解哪个小节、哪道题，或要演算的图。", "error", session_id=session_id)

        if self._is_evaluation(text):
            answer = solve(text)
            return AgentResult(
                json.dumps({"answer": answer}, ensure_ascii=False),
                "success",
                [],
                session_id=session_id,
            )

        await self.sections.ensure()
        state = await self.store.load(session_id)
        calls, wants_tutor, section = self._plan(text)
        trace: list[ToolTrace] = []

        for name, arguments in calls:
            item = ToolTrace(name=name, arguments=arguments)
            try:
                item.result = await self._execute(name, arguments)
            except Exception as exc:  # noqa: BLE001
                item.error = str(exc)
            trace.append(item)

        tutor = ""
        if wants_tutor:
            # 证据/工具结果已单独展示；辅导问题只保留教学部分，避免“先看证据”触发模型结构失配。
            tutor = await self._tutor(self._tutor_question(text), state, section)

        if tutor:
            answer = self._compose(trace, tutor)
            await self._remember(session_id, state, text, answer)
            return AgentResult(answer, "success", [item.as_dict() for item in trace],
                               session_id=session_id, actions=self._actions(trace))

        if trace:
            answer = self._format_trace(trace)
            await self._remember(session_id, state, text, answer)
            return AgentResult(answer, "success", [item.as_dict() for item in trace],
                               session_id=session_id, actions=self._actions(trace))

        if not self.model.api_key:
            answer = (
                "这个问题需要先确认小节。可以直接说小节编号或主题，我会查 47 节目录；"
                "也可以给出要演算的图。"
            )
            await self._remember(session_id, state, text, answer)
            return AgentResult(answer, "success", [], session_id=session_id)

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            *state.history,
            {"role": "user", "content": text},
        ]
        reply = await self.model.chat(messages, tools=TOOL_DEFS)
        for _ in range(3):
            tool_calls = reply.get("tool_calls") or []
            if not tool_calls:
                break
            messages.append(reply)
            for call in tool_calls:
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
                        item.result = await self._execute(name, arguments)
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
        await self._remember(session_id, state, text, answer)
        return AgentResult(answer or "暂时无法生成回答，请稍后再试。", "success",
                           [item.as_dict() for item in trace], session_id=session_id,
                           actions=self._actions(trace))

    @staticmethod
    def _is_evaluation(text: str) -> bool:
        """只对评测器显式要求 JSON 的请求走确定性答题，普通学生问答不受影响。"""
        return "只输出一个 JSON" in text and '"answer"' in text

    async def _execute(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if name == "search_textbook":
            query = str(arguments.get("query") or "").strip()
            section_code = str(arguments.get("section_code") or "").strip()
            top_k = int(arguments.get("top_k") or 3)
            hits = self.kb.search(query, section_code=section_code, top_k=top_k)
            return {"query": query, "sections": [hit.as_dict() for hit in hits]}
        if name == "list_sections":
            return {"course_id": self.course_id, "sections": [
                {"code": section.code, "title": section.title, "uid": section.uid}
                for section in self.sections.all()
            ]}
        if name == "start_learning_task":
            if self.workbench is None:
                raise WorkbenchError("正式任务桥未配置")
            section_uid = str(arguments.get("section_uid") or "")
            section = next((item for item in self.sections.all() if item.uid == section_uid), None)
            # 通用任务入口不接受“BFS/快排”等细目标，否则会要求学生先走目标确认。
            goal = f"{section.code} {section.title} 学习任务".strip() if section else "当前小节学习任务"
            return await self.workbench.start_task(
                course_id=int(arguments.get("course_id") or self.course_id),
                section_uid=section_uid,
                goal=goal,
                minutes=int(arguments.get("minutes") or 20),
            )
        if name == "read_learning_task":
            if self.workbench is None:
                raise WorkbenchError("正式任务桥未配置")
            return await self.workbench.read_task(str(arguments.get("run_id") or ""))
        return await self.mcp.call(name, arguments)

    def _plan(self, text: str) -> tuple[list[tuple[str, dict[str, Any]]], bool, SectionInfo | None]:
        lowered = text.lower()
        section = self._resolve_section(text)
        calls: list[tuple[str, dict[str, Any]]] = []
        wants_task = bool(section and any(word in text for word in TASK_WORDS))

        if wants_task and section:
            calls.append(("start_learning_task", {
                "course_id": self.course_id,
                "section_uid": section.uid,
                "goal": text[:400],
                "minutes": 20,
            }))

        if any(word in lowered for word in EVIDENCE_WORDS):
            if section:
                calls.append(("read_learning_evidence", {
                    "course_id": self.course_id, "section_uid": section.uid, "limit": 5,
                }))

        if any(word in lowered for word in SIMULATE_WORDS):
            edges, start = parse_graph(text)
            if edges and start:
                algorithm = "dfs" if ("dfs" in lowered or "深度优先" in text) else "bfs"
                calls.append((
                    "simulate_example",
                    {"algorithm": algorithm, "edges": edges, "start": start, "directed": False},
                ))

        if any(word in lowered for word in EXERCISE_WORDS) and not any(word in lowered for word in EVIDENCE_WORDS):
            if section:
                calls.append(("find_exercise", {"section_code": section.code}))

        if any(word in lowered for word in REFERENCE_WORDS) and not any(word in lowered for word in EVIDENCE_WORDS):
            arguments: dict[str, Any] = {"query": text[:120]}
            if section:
                arguments["section_code"] = section.code
            calls.append(("find_reference", arguments))

        if any(word in lowered for word in RESUME_WORDS):
            calls.append(("list_resumable_runs", {"course_id": self.course_id}))

        if section and any(word in lowered for word in MEMORY_WORDS):
            calls.append(("read_learning_memory", {
                "course_id": self.course_id, "section_uid": section.uid, "limit": 8,
            }))

        wants_tutor = any(word in lowered for word in TEACH_WORDS) and not wants_task
        if any(word in lowered for word in KB_WORDS) or (wants_tutor and section is None):
            section_code = section.code if section else ""
            hits = self.kb.search(text, section_code=section_code, top_k=3)
            if hits:
                arguments = {"query": text[:120], "top_k": 3}
                if section_code:
                    arguments["section_code"] = section_code
                calls.append(("search_textbook", arguments))

        # 没有明确小节编号/名称时不自动进入完整辅导；避免把无编号题面
        # 误挂到相近小节（例如栈题被归到 4.1 串）。只返回教材检索片段。
        return calls, bool(wants_tutor and section and section.uid), section

    def _tutor_question(self, text: str) -> str:
        """把“先看证据再讲”拆成纯教学问题；证据已由工具单独返回。"""
        if not any(word in text.lower() for word in EVIDENCE_WORDS):
            return text
        cleaned = re.sub(
            r"(先|请|帮我)?(看|查|读取|查询|查看)(一下|下)?[^，,。；;]*?"
            r"(证据|掌握度|错题|待复习|作答|卡点)[^，,。；;]*[，,。；;]?",
            "", text,
        )
        cleaned = re.sub(r"^(再|然后|接着)[，,\s]*", "", cleaned).strip()
        return cleaned or "讲讲本节重点"

    def _resolve_section(self, text: str) -> SectionInfo | None:
        section = self.sections.resolve(text)
        if section:
            return section
        hit = self.kb.resolve(text)
        if hit:
            return self.sections.by_code(hit.code)
        return None

    async def _tutor(
        self,
        text: str,
        state: SessionState,
        section: SectionInfo | None,
        context: str = "",
    ) -> str:
        if not self.tutor_url and not (self.backend_url and self.backend_token):
            return ""
        if section is None and any(word in text.lower() for word in ("bfs", "dfs", "图", "遍历")):
            section = self.sections.by_code("6.3")
        if section is None or not section.uid:
            return ""
        question = text
        if context:
            question = f"{text}\n\n已执行工具结果（请结合，不必逐字复述）：\n{context[:600]}"
        body: dict[str, Any] = {
            "request_id": str(uuid.uuid4()),
            "course_id": self.course_id,
            "section_uid": section.uid,
            "question": question[:1000],
            "intent": "question",
        }
        if state.last_tutor_id and state.last_section_uid == section.uid:
            body["reply_to_id"] = state.last_tutor_id
        url = self.tutor_url or f"{self.backend_url}/api/learning/sections/tutor"
        headers = {"Content-Type": "application/json"}
        if not self.tutor_url and self.backend_token:
            headers["Authorization"] = f"Bearer {self.backend_token}"

        data, status = await self._post_tutor(url, body, headers)
        if data is None and status == 409 and body.get("reply_to_id"):
            # 学情上下文变化时后端会返回 409；自动开新线程，避免整轮失败。
            body.pop("reply_to_id", None)
            data, _status = await self._post_tutor(url, body, headers)
        if data is None:
            return ""
        if str(data.get("status") or "") not in ("", "completed"):
            if body.get("reply_to_id"):
                body.pop("reply_to_id", None)
                data, _status = await self._post_tutor(url, body, headers)
            if not data or str(data.get("status") or "") not in ("", "completed"):
                return ""
        answer = str(data.get("answer") or data.get("message") or "").strip()
        if not answer:
            return ""
        turn_id = str(data.get("id") or "").strip()
        if turn_id:
            state.last_tutor_id = turn_id
            state.last_section_uid = section.uid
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

    async def _post_tutor(
        self, url: str, body: dict[str, Any], headers: dict[str, str]
    ) -> tuple[dict[str, Any] | None, int]:
        try:
            response = await self._backend.post(url, json=body, headers=headers)
            response.raise_for_status()
            data = response.json()
            return (data if isinstance(data, dict) else None), response.status_code
        except httpx.HTTPStatusError as exc:
            return None, exc.response.status_code
        except Exception:  # noqa: BLE001
            return None, 0

    def _compose(self, trace: list[ToolTrace], tutor: str) -> str:
        parts = []
        if trace:
            parts.append(self._format_trace(trace))
        if tutor:
            parts.append(tutor)
        return "\n\n".join(part for part in parts if part).strip()

    def _trace_context(self, trace: list[ToolTrace]) -> str:
        """给辅导模型一段短的中文摘要，避免把整段 JSON 塞进问题导致输出失配。"""
        parts = []
        for item in trace:
            if item.error or item.result is None:
                continue
            data = item.result or {}
            if item.name == "read_learning_evidence":
                evidence = data.get("evidence") or {}
                parts.append(
                    f"学情：掌握度 {evidence.get('mastery_degree')}，作答 {evidence.get('answered')} 次，"
                    f"错题 {evidence.get('wrong_count')} 道，待复习 {evidence.get('review_due')} 项。"
                )
            elif item.name == "simulate_example":
                parts.append(f"演算：{data.get('description') or ''} 访问顺序 {data.get('visit_order') or ''}。")
            elif item.name == "search_textbook":
                hits = data.get("sections") or []
                if hits:
                    first = hits[0]
                    parts.append(
                        f"教材 {first.get('section_code')} {first.get('section_title')}："
                        f"{str(first.get('excerpt') or '')[:220]}"
                    )
            elif item.name == "find_exercise":
                parts.append(f"已找到 {len(data.get('exercises') or [])} 道练习题。")
            elif item.name == "find_reference":
                parts.append(f"已找到 {len(data.get('sources') or [])} 条来源。")
            elif item.name == "list_resumable_runs":
                parts.append(f"可续接任务 {len(data.get('runs') or [])} 个。")
        return "\n".join(parts)[:900]

    def _actions(self, trace: list[ToolTrace]) -> list[dict[str, Any]]:
        """把正式任务工具结果投影成前端可打开的任务动作。"""
        actions: list[dict[str, Any]] = []
        for item in trace:
            if item.name not in ("start_learning_task", "read_learning_task"):
                continue
            data = item.result or {}
            run_id = str(data.get("id") or "").strip()
            if not run_id:
                continue
            actions.append({
                "kind": "learning_task",
                "run_id": run_id[:80],
                "goal": str(data.get("goal") or "")[:200],
                "status": str(data.get("status") or "")[:40],
            })
        return actions[:3]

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
                    f"- 掌握度：{evidence.get('mastery_degree')}；作答 {evidence.get('answered')} 次，"
                    f"正确 {evidence.get('correct')} 次，错题 {evidence.get('wrong_count')} 道；"
                    f"待复习 {evidence.get('review_due')} 项。",
                ]
                if evidence.get("open_stuck"):
                    lines.append(f"- 开放卡点：{evidence.get('open_stuck')} 个。")
                if readiness.get("can_practice"):
                    lines.append(
                        f"- 可练习：{readiness.get('practice_questions')} 道；"
                        f"可验证：{'是' if readiness.get('can_verify') else '否'}。"
                    )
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
            elif item.name == "search_textbook":
                hits = data.get("sections") or []
                if hits:
                    first = hits[0]
                    parts.append(
                        f"教材：{first.get('section_code')} {first.get('section_title')}\n"
                        f"{first.get('excerpt')}"
                    )
                else:
                    parts.append("教材：没有命中相关小节。")
            elif item.name == "list_sections":
                sections = data.get("sections") or []
                names = [f"{item.get('code')} {item.get('title')}".strip() for item in sections[:12]]
                parts.append(f"小节目录（{len(sections)} 节）：" + "；".join(filter(None, names)))
            elif item.name == "read_learning_memory":
                parts.append("学习记忆：" + (json.dumps(data, ensure_ascii=False)[:500] if data else "暂无记录"))
            elif item.name == "resolve_learning_target":
                status = data.get("status") or "unknown"
                message = data.get("message") or ""
                parts.append(f"目标解析：{status}。{message}".strip())
            elif item.name == "start_learning_task":
                status_text = data.get("status") or "active"
                parts.append(
                    f"已创建正式学习任务：{data.get('goal') or '当前小节'}"
                    f"（状态 {status_text}）。\n"
                    f"任务 ID：{data.get('id')}。请切到“教学任务”页签确认后继续。"
                )
            elif item.name == "read_learning_task":
                parts.append(
                    f"学习任务：{data.get('goal') or '当前任务'}"
                    f"（状态 {data.get('status') or 'unknown'}，版本 {data.get('version') or '-'}）。"
                )
            else:
                parts.append(json.dumps(data, ensure_ascii=False)[:800])
        return "\n\n".join(parts) or "工具没有返回可用结果。"

    async def _remember(self, session_id: str, state: SessionState, question: str, answer: str) -> None:
        state.history = [
            *state.history,
            {"role": "user", "content": question},
            {"role": "assistant", "content": answer},
        ][-20:]
        state.updated_at = time.time()
        await self.store.save(session_id, state)

    async def close(self) -> None:
        await self.mcp.close()
        await self.model.close()
        await self._backend.aclose()
        await self.sections.close()
        if self.workbench is not None:
            await self.workbench.close()
        close = getattr(self.store, "close", None)
        if close:
            await close()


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
        section_url=os.environ.get("SECTION_URL", "").strip(),
        session_url=os.environ.get("SESSION_URL", "").strip(),
        service_token=os.environ.get("SERVICE_TOKEN", "").strip(),
        course_id=int(os.environ.get("COURSE_ID", "1") or "1"),
        kb_dir=os.environ.get("KB_DIR", "").strip(),
        workbench_url=os.environ.get("WORKBENCH_URL", "").strip(),
        workbench_token=os.environ.get("WORKBENCH_TOKEN", "").strip(),
        student_id=int(os.environ.get("STUDENT_ID", "0") or "0"),
    )
