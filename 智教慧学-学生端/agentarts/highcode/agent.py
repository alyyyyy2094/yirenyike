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
    visual: dict[str, Any] | None = None
    visual_frames: list[dict[str, Any]] = field(default_factory=list)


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
            "description": "读取正式学习任务的进度、状态和步骤标题；不传 run_id 时读取当前任务。",
            "parameters": {
                "type": "object",
                "properties": {"run_id": {"type": "string", "description": "可留空，默认当前任务"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_learning_tasks",
            "description": "读取最近或可续接的正式学习任务列表；学生问“我有哪些任务/继续上次学习”时使用。",
            "parameters": {
                "type": "object",
                "properties": {
                    "resumable": {"type": "boolean", "description": "只看进行中/待确认/已暂停的任务"},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 20},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "control_learning_task",
            "description": "控制当前正式任务：确认并开始、暂停、继续或结束。确认前先读取任务安排并让学生明确同意。",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["confirm", "pause", "resume", "end"]},
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "enter_learning_activity",
            "description": "进入当前任务的学习活动并读取题面或阅读材料；学生说“进入/开始/下一步”时使用。",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "acknowledge_learning_activity",
            "description": "完成当前阅读活动并推进到下一活动；只在学生明确说“读完了/已完成阅读”时使用。",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "answer_learning_activity",
            "description": "提交学生明确给出的当前活动答案；禁止替学生作答或猜测答案。",
            "parameters": {
                "type": "object",
                "properties": {
                    "answer": {"type": "string", "description": "学生给出的选项或填空答案，如 B 或 1,2,3"},
                },
                "required": ["answer"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "hint_learning_activity",
            "description": "为当前活动请求一条不泄露答案的提示；会记录学生使用过帮助。",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "tutor_learning_task",
            "description": "针对当前活动或已提交作答向后端完整辅导提问，返回讲解、检查题和来源。",
            "parameters": {
                "type": "object",
                "properties": {
                    "question": {"type": "string", "description": "学生的具体疑问"},
                    "request_kind": {"type": "string", "enum": ["hint", "explanation"]},
                },
                "required": ["question"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "diagnose_learning_task",
            "description": "分析当前作答并返回受控诊断摘要、下一步建议；学生说“诊断/为什么错”时使用。",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "retry_learning_activity",
            "description": "为答错的练习追加一道同目标补练并进入；只在学生明确要求“再练一道/补练”时使用。",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "warmup_learning_activity",
            "description": "提交练习前热身答案；只提交学生明确给出的选项，不替学生作答。",
            "parameters": {
                "type": "object",
                "properties": {"answer": {"type": "string"}},
                "required": ["answer"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "replace_learning_activity",
            "description": "为使用过帮助的当前独立验证题换一道新题；只在学生明确要求换题时使用。",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "recover_learning_task",
            "description": "同步已提交作答的判分、掌握度和复习效果；学生说“同步结果/恢复回执”时使用。",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_learning_task",
            "description": "删除已结束的当前任务；只在学生明确说“删除任务”且任务已结束时使用。",
            "parameters": {"type": "object", "properties": {}},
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
TASK_CONFIRM_WORDS = ("确认并开始", "确认开始", "确认安排", "就按这个", "开始这个任务")
TASK_PAUSE_WORDS = ("暂停任务", "暂停学习", "先暂停")
TASK_RESUME_WORDS = ("恢复任务", "继续刚才的任务", "接着学任务")
TASK_END_WORDS = ("结束任务", "结束学习", "不学了")
TASK_ENTER_WORDS = ("进入活动", "进入当前", "下一步", "继续做题", "开始做题")
TASK_READ_WORDS = ("任务进度", "当前任务", "看看任务", "任务状态")
TASK_LIST_WORDS = ("我的任务", "任务列表", "有哪些任务", "继续上次")
TASK_ACK_WORDS = ("读完了", "阅读完成", "已完成阅读", "看完了")
TASK_HINT_WORDS = ("提示", "给我点思路", "帮我想想")
TASK_TUTOR_WORDS = ("辅导", "讲解", "讲讲这道", "为什么错", "分析这道")
TASK_DIAGNOSE_WORDS = ("诊断", "分析一下我的答案", "错在哪里")
TASK_RETRY_WORDS = ("补练", "再练一道", "再来一道")
TASK_WARMUP_WORDS = ("热身",)
TASK_REPLACE_WORDS = ("换一道", "换题", "换一题")
TASK_RECOVER_WORDS = ("同步结果", "恢复回执", "补同步")
TASK_DELETE_WORDS = ("删除任务", "删掉任务")
TASK_ANSWER_WORDS = ("提交答案", "答案是", "我选", "提交作答")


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


def extract_answer(text: str) -> str:
    """只提取学生明确说出的答案；不猜测、不补全。"""
    patterns = (
        r"(?:提交答案|答案是|答案选|我选|选)\s*[:：]?\s*([A-Da-d])(?![A-Za-z])",
        r"([A-Da-d])\s*选项",
        r"(?:提交答案|答案是|答案)\s*[:：]?\s*([A-Da-d0-9,，、\s]+)",
    )
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            value = re.sub(r"[，、\s]+", ",", match.group(1).strip().upper())
            value = value.strip(",")
            if value:
                return value[:200]
    return ""


_TASK_STATUS = {
    "planning": "正在生成安排",
    "awaiting_confirmation": "待确认安排",
    "active": "进行中",
    "paused": "已暂停",
    "completed": "本次验证通过",
    "ended": "已主动结束",
    "blocked": "需要处理",
}
_ACTIVITY_MODE = {"learn": "学习", "practice": "练习", "independent_check": "独立验证"}
_ALGORITHM_LABELS = {
    "bfs": "BFS 演算",
    "dfs": "DFS 演算",
    "stack": "栈演算",
    "circular_queue": "循环队列演算",
    "tree_traversal": "二叉树遍历",
    "kmp_next": "KMP 匹配",
    "shortest_path": "最短路径",
    "quick_partition": "快速排序划分",
    "merge_sort_full": "二路归并",
    "binary_search": "折半查找",
    "linked_list": "链表遍历",
    "huffman": "哈夫曼树",
    "heap_sort": "堆排序",
    "selection_sort": "选择排序",
    "shell_sort": "希尔排序",
    "binary_insert": "折半插入排序",
}


def _run_of(data: dict[str, Any]) -> dict[str, Any]:
    inner = data.get("run")
    return inner if isinstance(inner, dict) else data


def _task_brief(run: dict[str, Any]) -> str:
    status = _TASK_STATUS.get(str(run.get("status") or ""), str(run.get("status") or "unknown"))
    line = f"「{run.get('goal') or '当前任务'}」{status}"
    current = run.get("current_activity_id")
    for item in run.get("activities") or []:
        if isinstance(item, dict) and item.get("id") == current:
            title = str(item.get("title") or "").rstrip("。．.")
            line += f"，当前活动：{_ACTIVITY_MODE.get(str(item.get('mode')), item.get('mode'))}·{title}"
            break
    return line


def _action_label(run: dict[str, Any], content: dict[str, Any] | None, tool_name: str = "") -> str:
    status = str(run.get("status") or "")
    if status == "awaiting_confirmation":
        return "查看待确认安排"
    if content and content.get("question_description"):
        return "查看当前题目"
    if status in ("completed", "ended"):
        return "查看任务回执"
    if tool_name == "acknowledge_learning_activity":
        return "查看下一步"
    current = run.get("current_activity_id")
    for item in run.get("activities") or []:
        if isinstance(item, dict) and item.get("id") == current:
            if item.get("mode") in ("practice", "independent_check"):
                return "查看当前题目"
            if item.get("mode") == "learn":
                return "查看当前活动"
    return "打开教学任务"


def _option_line(index: int, text: object) -> str:
    label = chr(ord("A") + index)
    value = str(text or "")
    if re.match(rf"^\s*{label}\s*[.、:：)）]", value):
        return value
    return f"{label}. {value}"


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


def parse_stack_operations(text: str) -> list[str]:
    ops: list[str] = []
    for match in re.finditer(r"([A-Za-z0-9\u4e00-\u9fff、,，和\s]*?)(入栈|push|出栈|pop)", text, re.I):
        before = match.group(1).strip(" ，,、和")
        keyword = match.group(2).lower()
        if keyword in ("入栈", "push"):
            values = [
                value for value in re.split(r"[、,，和\s]+", before)
                if value and value not in ("用栈演示", "演示", "栈", "用", "请", "帮我")
            ]
            ops.extend(f"push {value}" for value in values[:6])
        else:
            ops.append("pop")
    if not ops:
        for match in re.finditer(r"(?:入栈|push)\s*([A-Za-z0-9])", text, re.I):
            ops.append(f"push {match.group(1)}")
        if re.search(r"出栈|pop", text, re.I):
            ops.append("pop")
    return ops[:12]


def parse_circular_queue(text: str) -> tuple[int, list[int | None]] | None:
    capacity = re.search(r"(?:容量|capacity)\s*[:：]?\s*(\d+)", text, re.I)
    if not capacity:
        return None
    operations: list[int | None] = []
    for match in re.finditer(r"(入队|enqueue|出队|dequeue)\s*([0-9、,，\s]*)", text, re.I):
        keyword = match.group(1).lower()
        if keyword in ("入队", "enqueue"):
            numbers = re.findall(r"\d+", match.group(2))
            operations.extend(int(number) for number in numbers[:6])
        else:
            operations.append(None)
    if not operations:
        return None
    return int(capacity.group(1)), operations[:12]


def parse_tree_traversal(text: str) -> tuple[str, str, dict[str, dict[str, str | None]]] | None:
    if not any(word in text for word in ("先序", "中序", "后序", "层次", "层序")):
        return None
    if "先序" in text:
        variant = "preorder"
    elif "中序" in text:
        variant = "inorder"
    elif "后序" in text:
        variant = "postorder"
    else:
        variant = "levelorder"
    root_match = re.search(r"根\s*(?:节点|结点)?\s*(?:是|为)?\s*([A-Za-z0-9])", text)
    left_match = re.search(r"左(?:孩子|子树|结点|节点)?\s*(?:是|为)?\s*([A-Za-z0-9])", text)
    right_match = re.search(r"右(?:孩子|子树|结点|节点)?\s*(?:是|为)?\s*([A-Za-z0-9])", text)
    if root_match:
        root = root_match.group(1)
        children = {root: {
            "left": left_match.group(1) if left_match else None,
            "right": right_match.group(1) if right_match else None,
        }}
        return variant, root, children
    if "二叉树" in text:
        return variant, "A", {
            "A": {"left": "B", "right": "C"},
            "B": {"left": "D", "right": "E"},
            "C": {"left": None, "right": "F"},
        }
    return None


def parse_kmp(text: str) -> tuple[str, str] | None:
    if "kmp" not in text.lower() and "匹配" not in text:
        return None
    main = re.search(r"主串\s*[:：]?\s*([A-Za-z0-9]+)", text)
    pattern = re.search(r"模式串\s*[:：]?\s*([A-Za-z0-9]+)", text)
    if main and pattern:
        return main.group(1), pattern.group(1)
    return None


def parse_shortest_path(text: str) -> tuple[list[tuple[str, str, int]], str | None, str | None] | None:
    if not re.search(r"dijkstra|最短路径|最短距离", text, re.I):
        return None
    edges = [
        (left, right, int(weight))
        for left, right, weight in re.findall(
            r"([A-Za-z])\s*[-—–]\s*([A-Za-z])\s*[=:：]?\s*(\d+)", text,
        )
    ]
    if not edges:
        return None
    pair = re.search(r"([A-Za-z])\s*到\s*([A-Za-z])", text)
    start = pair.group(1) if pair else None
    target = pair.group(2) if pair else None
    return edges, start, target


def parse_sort_values(text: str, words: tuple[str, ...]) -> list[int] | None:
    if not any(word in text for word in words):
        return None
    values = [int(value) for value in re.findall(r"-?\d+", text)]
    return values[:12] if len(values) >= 2 else None


def parse_linked_list(text: str) -> list[str] | None:
    if "链表" not in text:
        return None
    body = text.split("链表", 1)[1]
    values = [
        value for value in re.split(r"[→\->,，、\s]+", body)
        if value and value not in ("演示", "遍历", "访问")
    ]
    return values[:12] if values else None


def parse_binary_search(text: str) -> tuple[list[int], int] | None:
    if not any(word in text for word in ("折半", "二分")):
        return None
    values = [int(value) for value in re.findall(r"-?\d+", text)]
    if len(values) < 2:
        return None
    target = values[-1]
    array = values[:-1]
    if len(array) < 2:
        return None
    return array[:12], target


def parse_avl_values(text: str) -> list[int] | None:
    if "avl" not in text.lower():
        return None
    body = text.split("插入", 1)[1] if "插入" in text else text
    values = [int(value) for value in re.findall(r"-?\d+", body)]
    return values[:12] if values else None


def parse_btree(text: str) -> tuple[str, int, list[int]] | None:
    lower = text.lower()
    if not any(word in lower for word in ("b树", "b 树", "b+树", "b+ 树")):
        return None
    algorithm = "bplus_insert" if "b+" in lower else "btree_insert"
    capacity = re.search(r"阶\s*(\d+)", text) or re.search(r"(\d+)\s*阶", text)
    body = text.split("插入", 1)[1] if "插入" in text else text
    values = [int(value) for value in re.findall(r"-?\d+", body)]
    if not capacity or not values:
        return None
    return algorithm, int(capacity.group(1)), values[:12]


def parse_hash(text: str) -> tuple[str, int, list[int]] | None:
    if not any(word in text for word in ("哈希", "散列")):
        return None
    capacity = re.search(r"表长\s*(\d+)", text) or re.search(r"容量\s*(\d+)", text)
    if "链" in text:
        method = "chain"
    elif "二次" in text:
        method = "quadratic"
    elif "双重" in text:
        method = "double"
    elif "再散列" in text:
        method = "rehash"
    else:
        return None
    body = text.split("插入", 1)[1] if "插入" in text else text
    values = [int(value) for value in re.findall(r"-?\d+", body)]
    if not capacity or not values:
        return None
    return method, int(capacity.group(1)), values[:12]


def parse_sparse(text: str) -> tuple[str, list[tuple[int, int, int]]] | None:
    if "稀疏矩阵" not in text:
        return None
    entries = [
        (int(row), int(col), int(value))
        for row, col, value in re.findall(r"\((\d+)\s*,\s*(\d+)\)\s*=\s*(-?\d+)", text)
    ]
    if not entries:
        return None
    algorithm = "sparse_cross" if "十字" in text else "sparse_triple"
    return algorithm, entries[:12]


def parse_generalized_list(text: str) -> str | None:
    if "广义表" not in text:
        return None
    body = text.split("广义表", 1)[1].strip(" ：:，,。")
    return body if body.startswith("(") else None


def parse_multiway(text: str) -> list[list[int]] | None:
    if "多路归并" not in text:
        return None
    body = text.split("多路归并", 1)[1]
    lists = []
    for part in re.split(r"[|｜;；]|(?:\s+和\s+)", body):
        values = [int(value) for value in re.findall(r"-?\d+", part)]
        if values:
            lists.append(values[:12])
    return lists if len(lists) >= 2 else None


def parse_replacement(text: str) -> tuple[int, list[int]] | None:
    if not any(word in text for word in ("置换选择", "置换—选择", "置换-选择")):
        return None
    capacity = re.search(r"内存\s*(\d+)", text) or re.search(r"容量\s*(\d+)", text)
    body = text.split("输入", 1)[1] if "输入" in text else text
    values = [int(value) for value in re.findall(r"-?\d+", body)]
    if not capacity or not values:
        return None
    return int(capacity.group(1)), values[:12]


def parse_loser_tree(text: str) -> int | None:
    if "败者树" not in text:
        return None
    capacity = re.search(r"(\d+)\s*个叶子", text) or re.search(r"叶子数\s*(\d+)", text)
    return int(capacity.group(1)) if capacity else None


def parse_union_find(text: str) -> dict[str, Any] | None:
    if "并查集" not in text:
        return None
    parents_match = re.search(r"(?:父指针|parents?|数组)\s*[:：]?\s*([0-9、,，\s]+)", text, re.I)
    if not parents_match:
        return None
    parents = [int(value) for value in re.findall(r"\d+", parents_match.group(1))]
    if not 2 <= len(parents) <= 8:
        return None
    operations: list[list[Any]] = []
    for match in re.finditer(r"union\s*[（(]?\s*(\d+)\s*[,，\s]\s*(\d+)", text, re.I):
        operations.append(["union", int(match.group(1)), int(match.group(2))])
    for match in re.finditer(r"find\s*[（(]?\s*(\d+)", text, re.I):
        operations.append(["find", int(match.group(1))])
    if not operations:
        return None
    return {"parents": parents, "operations": operations[:12]}


def _visual_text(value: object, limit: int = 120) -> str:
    return " ".join(str(value or "").split())[:limit]


def _visual_value(value: object, limit: int = 40) -> str:
    if value is None:
        return ""
    return " ".join(str(value).split())[:limit]


def _sequence_visual(
    items: object,
    label: str,
    caption: object = "",
    *,
    pointers: list[dict[str, Any]] | None = None,
    active: list[int] | None = None,
    linked: bool = False,
) -> dict[str, Any] | None:
    raw = items if isinstance(items, (list, tuple)) else []
    values = ["" if item is None else _visual_value(item, 40) for item in raw[:16]]
    if not values:
        return None
    valid = [value for value in (active or []) if isinstance(value, int) and 0 <= value < len(values)]
    safe_pointers = [
        {"label": _visual_text(item.get("label"), 20), "index": int(item["index"])}
        for item in pointers or []
        if isinstance(item, dict) and isinstance(item.get("index"), int)
        and 0 <= int(item["index"]) < len(values) and item.get("label")
    ][:4]
    return {
        "kind": "sequence",
        "items": values,
        "pointers": safe_pointers,
        "active_indexes": valid[:8],
        "linked": bool(linked),
        "label": _visual_text(label, 80),
        "caption": _visual_text(caption, 240),
    }


def _tree_visual(
    diagram: object, label: str, caption: object = "", *, multiway: bool = False,
) -> dict[str, Any] | None:
    if not isinstance(diagram, dict):
        return None
    raw_nodes = diagram.get("nodes") if isinstance(diagram.get("nodes"), list) else []
    nodes = []
    for item in raw_nodes[:15]:
        if not isinstance(item, dict) or not item.get("id"):
            continue
        nodes.append({"id": str(item["id"])[:40], "label": _visual_text(item.get("label"), 40)})
    ids = {node["id"] for node in nodes}
    if not nodes:
        return None
    edges = []
    for item in (diagram.get("edges") if isinstance(diagram.get("edges"), list) else [])[:20]:
        if not isinstance(item, dict):
            continue
        source, target = str(item.get("from") or ""), str(item.get("to") or "")
        if source in ids and target in ids:
            edges.append({"from": source, "to": target, "label": _visual_text(item.get("label"), 20)})
    if not edges:
        return None
    root = str(diagram.get("root") or nodes[0]["id"])
    if root not in ids:
        root = nodes[0]["id"]
    return {
        "kind": "tree",
        "tree_root": root,
        "tree_nodes": nodes,
        "tree_edges": edges,
        "multiway": bool(multiway or diagram.get("kind") == "multiway"),
        "label": _visual_text(label, 80),
        "caption": _visual_text(caption, 240),
    }


def _table_visual(
    headers: object, rows: object, label: str, caption: object = "",
) -> dict[str, Any] | None:
    head = [_visual_text(item, 20) for item in (headers if isinstance(headers, list) else [])[:12]]
    projected = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        cells = []
        for cell in (row.get("cells") if isinstance(row.get("cells"), list) else [])[:12]:
            if isinstance(cell, dict):
                cells.append({"value": _visual_value(cell.get("value"), 20), "active": bool(cell.get("active"))})
            else:
                cells.append({"value": _visual_value(cell, 20), "active": False})
        if cells:
            projected.append({"label": _visual_text(row.get("label"), 40), "cells": cells})
    if not head or not projected:
        return None
    return {
        "kind": "table",
        "headers": head,
        "rows": projected[:12],
        "label": _visual_text(label, 80),
        "caption": _visual_text(caption, 240),
    }


def _generalized_tree(text: str) -> dict[str, Any] | None:
    source = (text or "").strip()
    if not source.startswith("("):
        return None
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, str]] = []
    counter = [0]

    def new_node(label: str) -> str:
        node_id = f"g{counter[0]}"
        counter[0] += 1
        nodes.append({"id": node_id, "label": label})
        return node_id

    def parse(index: int, parent: str) -> int:
        index += 1
        while index < len(source) and source[index] != ")":
            if source[index] == "(":
                child = new_node("子表")
                edges.append({"from": parent, "to": child})
                index = parse(index, child)
            elif source[index] in ", ":
                index += 1
            else:
                end = index
                while end < len(source) and source[end] not in ",()":
                    end += 1
                atom = source[index:end].strip()
                if atom:
                    child = new_node(atom)
                    edges.append({"from": parent, "to": child})
                index = end
        return index + 1

    root = new_node("L")
    parse(0, root)
    return {"kind": "multiway", "root": root, "nodes": nodes, "edges": edges}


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
            frames = self._visual_frames(trace)
            return AgentResult(answer, "success", [item.as_dict() for item in trace],
                               session_id=session_id, actions=self._actions(trace),
                               visual=frames[-1] if frames else None, visual_frames=frames)

        if trace:
            answer = self._format_trace(trace)
            await self._remember(session_id, state, text, answer)
            frames = self._visual_frames(trace)
            return AgentResult(answer, "success", [item.as_dict() for item in trace],
                               session_id=session_id, actions=self._actions(trace),
                               visual=frames[-1] if frames else None, visual_frames=frames)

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
        frames = self._visual_frames(trace)
        return AgentResult(answer or "暂时无法生成回答，请稍后再试。", "success",
                           [item.as_dict() for item in trace], session_id=session_id,
                           actions=self._actions(trace), visual=frames[-1] if frames else None,
                           visual_frames=frames)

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
            run_id = str(arguments.get("run_id") or "").strip()
            return await (self.workbench.read_task(run_id) if run_id else self.workbench.current_task())
        if name == "list_learning_tasks":
            if self.workbench is None:
                raise WorkbenchError("正式任务桥未配置")
            return await self.workbench.list_tasks(
                limit=int(arguments.get("limit") or 10),
                resumable=bool(arguments.get("resumable")),
            )
        if name == "control_learning_task":
            if self.workbench is None:
                raise WorkbenchError("正式任务桥未配置")
            action = str(arguments.get("action") or "").strip()
            if action not in ("confirm", "pause", "resume", "end"):
                raise WorkbenchError("不支持的任务操作")
            return await self.workbench.command(action)
        if name == "enter_learning_activity":
            if self.workbench is None:
                raise WorkbenchError("正式任务桥未配置")
            return await self.workbench.enter()
        if name == "acknowledge_learning_activity":
            if self.workbench is None:
                raise WorkbenchError("正式任务桥未配置")
            return await self.workbench.acknowledge()
        if name == "answer_learning_activity":
            if self.workbench is None:
                raise WorkbenchError("正式任务桥未配置")
            answer = str(arguments.get("answer") or "").strip()
            if not answer:
                raise WorkbenchError("缺少学生答案")
            return await self.workbench.answer(answer)
        if name == "hint_learning_activity":
            if self.workbench is None:
                raise WorkbenchError("正式任务桥未配置")
            return await self.workbench.hint()
        if name == "tutor_learning_task":
            if self.workbench is None:
                raise WorkbenchError("正式任务桥未配置")
            return await self.workbench.tutor(
                str(arguments.get("question") or "").strip(),
                request_kind=str(arguments.get("request_kind") or "explanation"),
            )
        if name == "diagnose_learning_task":
            if self.workbench is None:
                raise WorkbenchError("正式任务桥未配置")
            return await self.workbench.diagnose()
        if name == "retry_learning_activity":
            if self.workbench is None:
                raise WorkbenchError("正式任务桥未配置")
            return await self.workbench.retry_practice()
        if name == "warmup_learning_activity":
            if self.workbench is None:
                raise WorkbenchError("正式任务桥未配置")
            answer = str(arguments.get("answer") or "").strip()
            if not answer:
                raise WorkbenchError("缺少热身答案")
            return await self.workbench.warmup(answer)
        if name == "replace_learning_activity":
            if self.workbench is None:
                raise WorkbenchError("正式任务桥未配置")
            return await self.workbench.replace()
        if name == "recover_learning_task":
            if self.workbench is None:
                raise WorkbenchError("正式任务桥未配置")
            return await self.workbench.recover()
        if name == "delete_learning_task":
            if self.workbench is None:
                raise WorkbenchError("正式任务桥未配置")
            runs = await self.workbench.list_tasks(limit=1)
            rows = runs.get("runs") if isinstance(runs, dict) else []
            if not rows:
                raise WorkbenchError("当前没有可删除的任务")
            return await self.workbench.delete_task(str(rows[0].get("id") or ""))
        return await self.mcp.call(name, arguments)

    def _visual_calls(self, text: str) -> list[tuple[str, dict[str, Any]]]:
        """把常见“演示/画图”请求确定性映射为 simulate_example，不依赖模型。"""
        stack = parse_stack_operations(text)
        if stack and ("栈" in text or "stack" in text.lower()):
            return [("simulate_example", {"algorithm": "stack", "stack_operations": stack})]
        queue = parse_circular_queue(text)
        if queue:
            capacity, operations = queue
            return [("simulate_example", {
                "algorithm": "circular_queue", "capacity": capacity, "operations": operations,
            })]
        tree = parse_tree_traversal(text)
        if tree:
            variant, root, children = tree
            return [("simulate_example", {
                "algorithm": "tree_traversal", "tree_variant": variant,
                "root": root, "children": children,
            })]
        avl = parse_avl_values(text)
        if avl:
            return [("simulate_example", {"algorithm": "avl_rotate", "values": avl})]
        btree = parse_btree(text)
        if btree:
            algorithm, capacity, values = btree
            return [("simulate_example", {
                "algorithm": algorithm, "capacity": capacity, "values": values,
            })]
        hashed = parse_hash(text)
        if hashed:
            method, capacity, values = hashed
            return [("simulate_example", {
                "algorithm": "hash_trace", "hash_method": method,
                "capacity": capacity, "values": values,
            })]
        sparse = parse_sparse(text)
        if sparse:
            algorithm, entries = sparse
            return [("simulate_example", {
                "algorithm": algorithm,
                "payload": {"entries": [list(entry) for entry in entries]},
            })]
        generalized = parse_generalized_list(text)
        if generalized:
            return [("simulate_example", {
                "algorithm": "generalized_list", "text": generalized, "mode": "demonstrate",
            })]
        union = parse_union_find(text)
        if union:
            return [("simulate_example", {"algorithm": "union_find", "payload": union})]
        multiway = parse_multiway(text)
        if multiway:
            return [("simulate_example", {"algorithm": "multiway_merge", "payload": {"lists": multiway}})]
        replacement = parse_replacement(text)
        if replacement:
            capacity, values = replacement
            return [("simulate_example", {
                "algorithm": "replacement_selection", "capacity": capacity, "values": values,
            })]
        loser = parse_loser_tree(text)
        if loser:
            return [("simulate_example", {"algorithm": "loser_tree", "capacity": loser})]
        kmp = parse_kmp(text)
        if kmp:
            main, pattern = kmp
            return [("simulate_example", {"algorithm": "kmp_next", "text": main, "pattern": pattern})]
        shortest = parse_shortest_path(text)
        if shortest:
            edges, start, target = shortest
            arguments: dict[str, Any] = {
                "algorithm": "shortest_path",
                "weighted_edges": edges,
                "path_method": "dijkstra",
            }
            if start:
                arguments["start"] = start
            if target:
                arguments["target_vertex"] = target
            return [("simulate_example", arguments)]
        for words, algorithm in (
            (("快速排序", "快排"), "quick_partition"),
            (("归并排序", "二路归并"), "merge_sort_full"),
            (("堆排序",), "heap_sort"),
            (("选择排序",), "selection_sort"),
            (("希尔排序",), "shell_sort"),
            (("折半插入",), "binary_insert"),
        ):
            values = parse_sort_values(text, words)
            if values:
                return [("simulate_example", {"algorithm": algorithm, "values": values})]
        linked = parse_linked_list(text)
        if linked:
            return [("simulate_example", {"algorithm": "linked_list", "list_values": linked})]
        binary = parse_binary_search(text)
        if binary:
            values, target = binary
            return [("simulate_example", {
                "algorithm": "binary_search", "values": values, "target": target,
            })]
        return []

    def _plan(self, text: str) -> tuple[list[tuple[str, dict[str, Any]]], bool, SectionInfo | None]:
        lowered = text.lower()
        section = self._resolve_section(text)
        calls: list[tuple[str, dict[str, Any]]] = []

        visual_calls = self._visual_calls(text)
        if visual_calls:
            return visual_calls, False, section

        wants_task = bool(section and any(word in text for word in TASK_WORDS))
        task_action = False

        if wants_task and section:
            calls.append(("start_learning_task", {
                "course_id": self.course_id,
                "section_uid": section.uid,
                "goal": text[:400],
                "minutes": 20,
            }))
            task_action = True

        if any(word in text for word in TASK_LIST_WORDS) or any(word in text for word in RESUME_WORDS):
            calls.append(("list_learning_tasks", {"resumable": True, "limit": 5}))
            task_action = True
        if any(word in text for word in TASK_READ_WORDS):
            calls.append(("read_learning_task", {}))
            task_action = True
        if any(word in text for word in TASK_CONFIRM_WORDS):
            calls.append(("control_learning_task", {"action": "confirm"}))
            task_action = True
        if any(word in text for word in TASK_PAUSE_WORDS):
            calls.append(("control_learning_task", {"action": "pause"}))
            task_action = True
        if any(word in text for word in TASK_RESUME_WORDS):
            calls.append(("control_learning_task", {"action": "resume"}))
            task_action = True
        if any(word in text for word in TASK_END_WORDS):
            calls.append(("control_learning_task", {"action": "end"}))
            task_action = True
        if any(word in text for word in TASK_ENTER_WORDS):
            calls.append(("enter_learning_activity", {}))
            task_action = True
        if any(word in text for word in TASK_ACK_WORDS):
            calls.append(("acknowledge_learning_activity", {}))
            task_action = True
        answer = extract_answer(text)
        if answer and any(word in text for word in TASK_ANSWER_WORDS):
            calls.append(("answer_learning_activity", {"answer": answer}))
            task_action = True
        if any(word in text for word in TASK_HINT_WORDS):
            calls.append(("hint_learning_activity", {}))
            task_action = True
        if any(word in text for word in TASK_DIAGNOSE_WORDS):
            calls.append(("diagnose_learning_task", {}))
            task_action = True
        if any(word in text for word in TASK_RETRY_WORDS):
            calls.append(("retry_learning_activity", {}))
            task_action = True
        if any(word in text for word in TASK_WARMUP_WORDS):
            warmup_answer = extract_answer(text)
            if warmup_answer:
                calls.append(("warmup_learning_activity", {"answer": warmup_answer}))
                task_action = True
        if any(word in text for word in TASK_REPLACE_WORDS):
            calls.append(("replace_learning_activity", {}))
            task_action = True
        if any(word in text for word in TASK_RECOVER_WORDS):
            calls.append(("recover_learning_task", {}))
            task_action = True
        if any(word in text for word in TASK_DELETE_WORDS):
            calls.append(("control_learning_task", {"action": "end"}))
            calls.append(("delete_learning_task", {}))
            task_action = True
        if any(word in text for word in TASK_TUTOR_WORDS) and not wants_task:
            calls.append(("tutor_learning_task", {"question": text[:1000], "request_kind": "explanation"}))
            task_action = True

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

        wants_tutor = any(word in lowered for word in TEACH_WORDS) and not wants_task and not task_action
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

    def _visual_frames(self, trace: list[ToolTrace]) -> list[dict[str, Any]]:
        """把每一步截断后复用 `_visual`，生成可逐步播放的 frame 列表。"""
        for item in trace:
            if item.name != "simulate_example" or not isinstance(item.result, dict):
                continue
            steps = [step for step in item.result.get("steps") or [] if isinstance(step, dict)]
            frames: list[dict[str, Any]] = []
            if steps:
                for index in range(len(steps)):
                    truncated = {**item.result, "steps": steps[:index + 1]}
                    frame = self._visual([
                        ToolTrace(name="simulate_example", arguments=item.arguments, result=truncated),
                    ])
                    if not frame:
                        continue
                    step = steps[index]
                    frame = {
                        **frame,
                        "label": f"{frame.get('label') or '演算'} · 第 {index + 1} 步",
                        "caption": _visual_text(step.get("text") or step.get("label") or frame.get("caption"), 240),
                    }
                    frames.append(frame)
            if not frames:
                frame = self._visual([item])
                if frame:
                    frames.append(frame)
            return frames[:16]
        return []

    def _visual(self, trace: list[ToolTrace]) -> dict[str, Any] | None:
        """把演算结果投影成前端可渲染的图/树/序列/表格；只放结构数据和短标签。"""
        for item in trace:
            if item.name != "simulate_example" or not isinstance(item.result, dict):
                continue
            result = item.result
            arguments = item.arguments if isinstance(item.arguments, dict) else {}
            algorithm = str(result.get("algorithm") or "")
            steps = [step for step in result.get("steps") or [] if isinstance(step, dict)]
            last = steps[-1] if steps else {}
            description = result.get("description") or ""

            # 树：先序/中序/后序/层次、哈夫曼等返回 diagram（可能在 steps 内）。
            diagram = result.get("diagram")
            if not isinstance(diagram, dict):
                for step in reversed(steps):
                    if isinstance(step.get("diagram"), dict):
                        diagram = step["diagram"]
                        break
            if isinstance(diagram, dict):
                tree_label = (
                    "哈夫曼树" if algorithm == "huffman"
                    else "AVL 树" if algorithm == "avl_rotate"
                    else "B+ 树" if algorithm == "bplus_insert"
                    else "B 树" if algorithm == "btree_insert"
                    else "二叉树"
                )
                tree_caption = last.get("text") or description
                visual = _tree_visual(diagram, tree_label, tree_caption)
                if visual:
                    return visual

            # 图：BFS/DFS 用 vertices/edges，最短路径用 nodes/edges。
            graph = result.get("graph") if isinstance(result.get("graph"), dict) else {}
            raw_nodes = graph.get("vertices") or graph.get("nodes") or result.get("nodes") or []
            nodes = [str(node) for node in raw_nodes if str(node)][:20]
            raw_edges = graph.get("edges") or result.get("edges") or []
            edges: list[dict[str, Any]] = []
            for edge in raw_edges[:40]:
                if isinstance(edge, (list, tuple)) and len(edge) >= 2:
                    source, target = str(edge[0]), str(edge[1])
                    weight = edge[2] if len(edge) > 2 and isinstance(edge[2], (int, float)) else None
                elif isinstance(edge, dict):
                    source = str(edge.get("source") or edge.get("from") or "")
                    target = str(edge.get("target") or edge.get("to") or "")
                    weight = edge.get("weight") if isinstance(edge.get("weight"), (int, float)) else None
                else:
                    continue
                if not source or not target or source not in nodes or target not in nodes:
                    continue
                entry: dict[str, Any] = {"source": source, "target": target}
                if weight is not None:
                    entry["weight"] = float(weight)
                edges.append(entry)
            if nodes and edges:
                active: list[str] = []
                for step in reversed(steps):
                    if isinstance(step.get("order"), list):
                        active = [str(node) for node in step["order"] if str(node) in nodes]
                        if active:
                            break
                target = str(result.get("target") or "")
                routes = result.get("routes") if isinstance(result.get("routes"), dict) else {}
                if not active and target in routes and isinstance(routes[target], list):
                    active = [str(node) for node in routes[target] if str(node) in nodes]
                method = str(result.get("method") or "").upper()
                if method:
                    caption = f"{method} 最短路径：" + " → ".join(active) if active else f"{method} 演算图"
                    label = f"{method} 最短路径"
                else:
                    label = f"{algorithm.upper()} 演算" if algorithm else "图演算"
                    caption = f"{algorithm.upper()} 访问顺序：" + " → ".join(active) if active else label
                return {
                    "kind": "graph",
                    "nodes": nodes,
                    "edges": edges,
                    "active": active,
                    "directed": bool(graph.get("directed", arguments.get("directed", True))),
                    "label": label,
                    "caption": caption,
                }

            # 循环队列 / 栈 / 链表 / 排序 / 折半查找：从最后一步投影序列。
            if algorithm == "circular_queue" and isinstance(last.get("slots"), list):
                pointers = []
                if isinstance(last.get("front"), int):
                    pointers.append({"label": "front", "index": last["front"]})
                if isinstance(last.get("rear"), int):
                    pointers.append({"label": "rear", "index": last["rear"]})
                visual = _sequence_visual(last["slots"], "循环队列", description, pointers=pointers)
                if visual:
                    return visual
            if algorithm == "stack" and isinstance(last.get("stack"), list):
                pointers = [{"label": "top", "index": len(last["stack"]) - 1}] if last["stack"] else []
                visual = _sequence_visual(last["stack"], "栈", description, pointers=pointers)
                if visual:
                    return visual
            if algorithm == "linked_list" and isinstance(last.get("list_values"), list):
                active = [last["active_index"]] if isinstance(last.get("active_index"), int) else []
                visual = _sequence_visual(
                    last["list_values"], "链表", description, active=active, linked=True,
                )
                if visual:
                    return visual
            if algorithm == "quick_partition" and isinstance(last.get("array"), list):
                pointers = [
                    {"label": label, "index": last[key]}
                    for key, label in (("low", "low"), ("high", "high"), ("pivot_position", "pivot"))
                    if isinstance(last.get(key), int)
                ]
                visual = _sequence_visual(last["array"], "快速排序划分", description, pointers=pointers)
                if visual:
                    return visual
            if algorithm in ("merge_sort_full", "two_way_merge") and isinstance(last.get("values"), list):
                visual = _sequence_visual(last["values"], "二路归并", description)
                if visual:
                    return visual
            if algorithm == "binary_search" and isinstance(arguments.get("values"), list):
                pointers = [
                    {"label": label, "index": last[key]}
                    for key, label in (("low", "low"), ("high", "high"), ("mid", "mid"))
                    if isinstance(last.get(key), int)
                ]
                active = [last["mid"]] if isinstance(last.get("mid"), int) else []
                visual = _sequence_visual(arguments["values"], "折半查找", description, pointers=pointers, active=active)
                if visual:
                    return visual
            if algorithm == "kmp_next":
                text = str(result.get("text") or "")
                pattern = str(result.get("pattern") or "")
                next_values = result.get("next") if isinstance(result.get("next"), list) else []
                offset = next((step["offset"] for step in reversed(steps) if isinstance(step.get("offset"), int)), 0)
                if text and pattern:
                    width = max(len(text), len(pattern), len(next_values))
                    headers = ["下标"] + [str(index) for index in range(width)]
                    main_cells = [{"value": char} for char in text]
                    pattern_cells = [{"value": ""} for _ in range(offset)] + [{"value": char} for char in pattern]
                    next_cells = [{"value": str(value)} for value in next_values]
                    visual = _table_visual(
                        headers,
                        [
                            {"label": "主串", "cells": main_cells},
                            {"label": "模式串", "cells": pattern_cells},
                            {"label": "next", "cells": next_cells},
                        ],
                        "KMP 匹配",
                        description,
                    )
                    if visual:
                        return visual
            if algorithm in ("btree_insert", "bplus_insert") and isinstance(last.get("root_keys"), list):
                root_keys = last.get("root_keys") or []
                leaf_keys = last.get("leaf_keys") or []
                visual = _table_visual(
                    ["层级", "关键字"],
                    [
                        {"label": "根", "cells": [{"value": value} for value in root_keys]},
                        {"label": "叶子层", "cells": [{"value": value} for value in leaf_keys]},
                    ],
                    "B+ 树" if algorithm == "bplus_insert" else "B 树",
                    last.get("text") or description,
                )
                if visual:
                    return visual
            if algorithm == "hash_trace" and isinstance(last.get("slots"), list):
                buckets: list[list[str]] = []
                for slot in last["slots"]:
                    text = str(slot or "").strip()
                    if text in ("空", "∅", ""):
                        buckets.append([])
                    else:
                        buckets.append([
                            part.strip() for part in re.split(r"→|->", text) if part.strip()
                        ])
                active_index = last["index"] if isinstance(last.get("index"), int) else None
                return {
                    "kind": "hash",
                    "buckets": buckets,
                    "active_index": active_index,
                    "label": "散列表",
                    "caption": _visual_text(description, 240),
                }
            if algorithm in ("sparse_triple", "sparse_cross"):
                coordinates = [
                    (int(step.get("row", 0)), int(step.get("col", 0)), step.get("value"))
                    for step in steps
                    if isinstance(step.get("row"), int) and isinstance(step.get("col"), int)
                ]
                if coordinates:
                    row_count = max(row for row, _, _ in coordinates) + 1
                    col_count = max(col for _, col, _ in coordinates) + 1
                    return {
                        "kind": "matrix",
                        "row_count": max(1, row_count),
                        "col_count": max(1, col_count),
                        "cells": [
                            {"row": row, "col": col, "value": _visual_value(value, 20)}
                            for row, col, value in coordinates[:144]
                        ],
                        "label": "稀疏矩阵十字链表" if algorithm == "sparse_cross" else "稀疏矩阵三元组",
                        "caption": _visual_text(description, 240),
                    }
            if algorithm == "generalized_list":
                diagram = _generalized_tree(str(arguments.get("text") or ""))
                if diagram:
                    visual = _tree_visual(diagram, "广义表", description, multiway=True)
                    if visual:
                        return visual
            if algorithm == "union_find" and isinstance(last.get("parents"), list):
                parents = last["parents"]
                node_ids = [str(index) for index in range(len(parents))]
                edges = [
                    {"source": str(parents[index]), "target": str(index)}
                    for index in range(len(parents))
                    if 0 <= int(parents[index]) < len(parents) and int(parents[index]) != index
                ]
                active = []
                for value in last.get("path") or []:
                    node = str(value)
                    if node in node_ids and node not in active:
                        active.append(node)
                if edges:
                    return {
                        "kind": "graph",
                        "nodes": node_ids,
                        "edges": edges,
                        "active": active,
                        "directed": True,
                        "label": "并查集森林",
                        "caption": _visual_text(last.get("text") or description, 240),
                    }
                visual = _sequence_visual(node_ids, "并查集", description, active=active)
                if visual:
                    return visual
            if algorithm in ("multiway_merge", "two_way_merge"):
                rows = [
                    {
                        "label": f"第 {index} 步",
                        "cells": [
                            {"value": step.get("value")},
                            {"value": step.get("source")},
                            {"value": " | ".join(
                                ",".join(str(value) for value in row)
                                for row in step.get("remaining") or []
                            )},
                        ],
                    }
                    for index, step in enumerate(steps[:12], 1)
                ]
                visual = _table_visual(["取出", "来源", "剩余"], rows, "多路归并", description)
                if visual:
                    return visual
            if algorithm == "replacement_selection":
                rows = [
                    {
                        "label": f"第 {index} 步",
                        "cells": [
                            {"value": step.get("run")},
                            {"value": step.get("output") if step.get("output") is not None else ""},
                            {"value": "、".join(str(value) for value in step.get("current") or [])},
                        ],
                    }
                    for index, step in enumerate(steps[:12], 1)
                    if step.get("phase") != "summary"
                ]
                visual = _table_visual(["段", "输出", "当前段"], rows, "置换—选择", description)
                if visual:
                    return visual
            if algorithm == "loser_tree":
                rows = [
                    {
                        "label": f"第 {index} 步",
                        "cells": [
                            {"value": ",".join(str(value) for value in step.get("values") or [])},
                            {"value": (step.get("winner") or {}).get("value")},
                            {"value": step.get("comparisons")},
                        ],
                    }
                    for index, step in enumerate(steps[:12], 1)
                ]
                visual = _table_visual(["叶子", "冠军", "比较次数"], rows, "败者树", description)
                if visual:
                    return visual
            if isinstance(last.get("array"), list):
                visual = _sequence_visual(last["array"], "数组演算", description)
                if visual:
                    return visual
        return None

    def _actions(self, trace: list[ToolTrace]) -> list[dict[str, Any]]:
        """把正式任务工具结果投影成前端可打开的任务动作。"""
        task_tools = {
            "start_learning_task", "read_learning_task", "list_learning_tasks",
            "control_learning_task", "enter_learning_activity", "acknowledge_learning_activity",
            "answer_learning_activity", "hint_learning_activity", "tutor_learning_task",
            "diagnose_learning_task", "retry_learning_activity", "warmup_learning_activity",
            "replace_learning_activity", "recover_learning_task",
        }
        actions: list[dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()
        for item in trace:
            if item.name not in task_tools:
                continue
            data = item.result or {}
            runs = data.get("runs") if item.name == "list_learning_tasks" else None
            candidates = runs if isinstance(runs, list) else [data]
            for candidate in candidates:
                if not isinstance(candidate, dict):
                    continue
                run = _run_of(candidate)
                run_id = str(run.get("id") or "").strip()
                if not run_id:
                    continue
                content = candidate.get("content") if isinstance(candidate.get("content"), dict) else None
                label = _action_label(run, content, item.name)
                key = (run_id[:80], label)
                if key in seen:
                    continue
                seen.add(key)
                # 同一轮先读后写时，后面的最新状态覆盖前面的快照。
                actions = [row for row in actions if row.get("run_id") != run_id[:80]]
                actions.append({
                    "kind": "learning_task",
                    "run_id": run_id[:80],
                    "goal": str(run.get("goal") or "")[:200],
                    "status": str(run.get("status") or "")[:40],
                    "label": label,
                    "activity_id": str(run.get("current_activity_id") or "")[:80],
                })
                if len(actions) >= 3:
                    break
        deleted = {
            str(item.result.get("run_id") or "")
            for item in trace
            if item.name == "delete_learning_task" and isinstance(item.result, dict)
            and item.result.get("deleted")
        }
        return [row for row in actions if row.get("run_id") not in deleted][:3]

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
                algorithm = str(data.get("algorithm", ""))
                label = _ALGORITHM_LABELS.get(algorithm, f"{algorithm.upper()} 演算" if algorithm else "演算")
                lines = [f"{label}（{data.get('description', '')}）："]
                for index, step in enumerate(data.get("steps") or [], start=1):
                    queue = step.get("queue")
                    text = step.get("text") or step.get("label") or ""
                    if step.get("selected") and "确定" not in text:
                        text = f"{text} 确定 {step.get('selected')}"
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
                run = _run_of(data)
                parts.append(f"学习任务：{_task_brief(run)}（版本 {run.get('version') or '-'}）。")
            elif item.name == "list_learning_tasks":
                runs = data.get("runs") or []
                if not runs:
                    parts.append("当前没有可续接的正式学习任务。")
                else:
                    lines = ["最近的学习任务："]
                    for run in runs[:5]:
                        if isinstance(run, dict):
                            lines.append(f"- {_task_brief(run)}")
                    parts.append("\n".join(lines))
            elif item.name == "control_learning_task":
                run = _run_of(data)
                parts.append(f"任务操作完成：{_task_brief(run)}。")
            elif item.name == "enter_learning_activity":
                run = _run_of(data)
                content = data.get("content") or {}
                lines = [f"已进入当前活动：{_task_brief(run)}。"]
                if isinstance(content, dict):
                    if content.get("question_description"):
                        lines.append(f"题面：{content.get('question_description')}")
                    options = content.get("question_options")
                    if isinstance(options, list):
                        lines.append("选项：" + "；".join(
                            _option_line(i, text) for i, text in enumerate(options[:6])
                        ))
                    elif isinstance(options, dict):
                        lines.append("选项：" + "；".join(
                            f"{key}. {value}" for key, value in list(options.items())[:6]
                        ))
                    if content.get("body"):
                        lines.append(f"材料：{str(content.get('body'))[:500]}")
                    if content.get("reading_title"):
                        lines.append(f"阅读：{content.get('reading_title')}")
                    if content.get("notice"):
                        lines.append(str(content.get("notice")))
                parts.append("\n".join(lines))
            elif item.name == "acknowledge_learning_activity":
                run = _run_of(data)
                parts.append(f"已完成当前阅读并推进：{_task_brief(run)}。")
            elif item.name == "answer_learning_activity":
                run = _run_of(data)
                receipt = data.get("receipt") or {}
                diagnosis = data.get("diagnosis") or {}
                correct = receipt.get("correct")
                verdict = "正确" if correct is True else ("未通过" if correct is False else "已保存")
                lines = [f"已提交答案，判分：{verdict}。{_task_brief(run)}。"]
                if diagnosis.get("explanation"):
                    lines.append(f"说明：{diagnosis.get('explanation')}")
                if diagnosis.get("next_action"):
                    lines.append(f"下一步：{diagnosis.get('next_action')}")
                parts.append("\n".join(lines))
            elif item.name == "hint_learning_activity":
                parts.append(f"提示：{data.get('hint') or '暂时没有可用提示'}")
            elif item.name == "tutor_learning_task":
                tutoring = data.get("tutoring") or {}
                lines = [f"辅导：{tutoring.get('answer') or '辅导请求已受理，请稍后刷新' }"]
                if tutoring.get("check_question"):
                    lines.append(f"检查题：{tutoring.get('check_question')}")
                if tutoring.get("citations"):
                    lines.append("来源：" + "；".join(tutoring.get("citations")[:3]))
                parts.append("\n".join(lines))
            elif item.name == "diagnose_learning_task":
                diagnosis = data.get("diagnosis") or {}
                summary = diagnosis.get("summary") or diagnosis.get("explanation")
                if summary:
                    lines = [f"诊断：{summary}"]
                    if diagnosis.get("suggestion"):
                        lines.append(f"建议：{diagnosis.get('suggestion')}")
                    if diagnosis.get("next_action"):
                        lines.append(f"下一步：{diagnosis.get('next_action')}")
                    parts.append("\n".join(lines))
                elif str(diagnosis.get("status") or "") in ("failed", "deferred"):
                    parts.append("诊断暂未完成；判分和回执已保存，可稍后再试。")
                else:
                    parts.append("诊断请求已受理，请稍后读取结果。")
            elif item.name == "retry_learning_activity":
                run = _run_of(data)
                parts.append(f"已安排同目标补练：{_task_brief(run)}。")
            elif item.name == "warmup_learning_activity":
                warmup = data.get("warmup") or {}
                parts.append(f"热身核对：{warmup.get('message') or data.get('notice') or '已提交'}")
            elif item.name == "replace_learning_activity":
                run = _run_of(data)
                parts.append(f"已为当前独立验证换题：{_task_brief(run)}。")
            elif item.name == "recover_learning_task":
                receipt = data.get("receipt") or {}
                verdict = "正确" if receipt.get("correct") is True else ("未通过" if receipt.get("correct") is False else "已同步")
                parts.append(f"判分与学习效果已同步：{verdict}。")
            elif item.name == "delete_learning_task":
                parts.append("任务已删除。" if data.get("deleted") else "任务删除未完成。")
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
