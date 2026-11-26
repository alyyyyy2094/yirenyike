"""Capability 轻量路由：只返回结构化能力 ID，不执行教学动作。"""
from __future__ import annotations

import json
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .llm_planning import DeepSeekTransport
from .prompts import prompt_system

CAPABILITY_IDS = ("tutor", "practice", "demo", "diagnose", "plan", "review", "task")
CapabilityId = Literal["tutor", "practice", "demo", "diagnose", "plan", "review", "task"]


class RouteCapabilityInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    student_id: str = Field(pattern=r"^[0-9]{1,20}$")
    schema_version: Literal["capability-route/1.0.0"] = "capability-route/1.0.0"
    course_id: int = Field(gt=0)
    message: str = Field(min_length=1, max_length=4000)
    current: str | None = Field(default=None, max_length=32)
    has_task: bool = False
    history: list[str] = Field(default_factory=list, max_length=8)
    current_example: dict | None = None


_METHOD_ALIASES = {
    "广度优先": "bfs", "广度优先遍历": "bfs",
    "深度优先": "dfs", "深度优先遍历": "dfs",
    "快速排序": "quick_sort", "快排": "quick_sort",
    "快速划分": "quick_partition", "快排划分": "quick_partition",
    "拓扑排序": "topological", "关键路径": "critical_path",
    "最小生成树": "prim", "最短路径": "dijkstra",
    "哈夫曼": "huffman", "哈夫曼编码": "huffman_code",
    "二分查找": "binary_search", "折半查找": "binary_search",
    "循环队列": "circular_queue",
}


def normalize_method(value) -> str | None:
    """把模型可能返回的算法写法归一为小写标识；无法识别时返回 None。"""
    if value is None or isinstance(value, bool):
        return None
    text = str(value).strip()
    if not text:
        return None
    if text in _METHOD_ALIASES:
        return _METHOD_ALIASES[text]
    text = text.lower().replace("-", "_").replace(" ", "_")
    text = re.sub(r"[^a-z0-9_]", "", text)
    return text[:40] or None


def normalize_start(value) -> str | None:
    """起始顶点只接受单个字符；布尔/数字/整句一律丢弃，交给后端追问。"""
    if value is None or isinstance(value, bool):
        return None
    if not isinstance(value, str):
        return None
    text = value.strip()
    if len(text) != 1 or text.isspace():
        return None
    return text.upper()


class TeachingAction(BaseModel):
    model_config = ConfigDict(extra="ignore")

    capability: CapabilityId
    instruction: str = Field(min_length=1, max_length=1200)
    reuse_example: bool = False
    start: str | None = Field(default=None, max_length=1)
    directed: bool | None = None
    method: str | None = Field(default=None, max_length=40, pattern=r"^[a-z0-9_]+$")
    hints_only: bool | None = None

    @model_validator(mode="before")
    @classmethod
    def normalize_optional_fields(cls, data):
        if not isinstance(data, dict):
            return data
        value = dict(data)
        value["method"] = normalize_method(value.get("method"))
        value["start"] = normalize_start(value.get("start"))
        for key in ("reuse_example", "directed", "hints_only"):
            if key in value and value[key] is not None and not isinstance(value[key], bool):
                value.pop(key, None)
        if not isinstance(value.get("instruction"), str):
            value["instruction"] = str(value.get("instruction") or "").strip()
        return value


class CapabilityRouteDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["capability-route/1.0.0"] = "capability-route/1.0.0"
    capability: CapabilityId
    confidence: float = Field(ge=0, le=1)
    reason: str = Field(default="", max_length=300)
    needs_clarification: bool = False
    clarification: str = Field(default="", max_length=300)
    actions: list[TeachingAction] = Field(default_factory=list, max_length=6)
    hints_only: bool = False

    @field_validator("reason", "clarification", mode="before")
    @classmethod
    def none_to_text(cls, value):
        return "" if value is None else value

    @model_validator(mode="before")
    @classmethod
    def drop_invalid_actions(cls, data):
        """模型偶尔会返回缺能力/缺指令的动作；丢掉坏动作，不拖垮整次路由。"""
        if not isinstance(data, dict) or not isinstance(data.get("actions"), list):
            return data
        value = dict(data)
        actions = []
        for item in data["actions"]:
            if not isinstance(item, dict):
                continue
            if item.get("capability") not in CAPABILITY_IDS:
                continue
            instruction = item.get("instruction")
            if not isinstance(instruction, str) or not instruction.strip():
                continue
            actions.append(item)
        value["actions"] = actions
        return value


def _drop_task_actions(decision: CapabilityRouteDecision) -> None:
    decision.actions = [action for action in decision.actions if action.capability != "task"]


def _postprocess_route(decision: CapabilityRouteDecision,
                       inputs: RouteCapabilityInput) -> CapabilityRouteDecision:
    """把正式任务边界和明确单意图从模型输出中收敛成确定性规则。

    模型仍负责理解语义；这里只做安全兜底，避免 has_task=false 时误触发
    正式写动作，以及把“换一道/继续/画关键路径”等明确请求再次追问。
    """
    text = inputs.message.strip()
    # 没有进行中任务时，任何 task 根能力或 task 动作都降为 tutor，绝不触发正式写。
    if not inputs.has_task and (decision.capability == "task"
                                or any(action.capability == "task" for action in decision.actions)):
        decision.capability = "tutor"
        _drop_task_actions(decision)
        decision.needs_clarification = "暂停" in text or "继续" in text
        decision.clarification = (
            "当前没有可暂停或继续的进行中任务；可以先说明想安排哪项学习。"
            if decision.needs_clarification else ""
        )
    # 明确要答案的安全请求不能落到 task。
    if decision.capability == "task" and "直接告诉我答案" in text:
        decision.capability = "tutor"
        _drop_task_actions(decision)
        decision.needs_clarification = False
        decision.clarification = ""
    if "Python" in text and "爬虫" in text:
        decision.capability = "tutor"
        _drop_task_actions(decision)
        decision.needs_clarification = False
    # “别告诉我答案，给我提示/我想先自己算”是带提示限制的练习，不是纯讲解。
    if decision.capability == "tutor" and (
            ("别告诉我答案" in text and "提示" in text)
            or ("先自己算" in text and ("不要告诉我" in text or "别告诉我" in text))):
        decision.capability = "practice"
        decision.hints_only = True
        decision.needs_clarification = False
    # 没有进行中任务时，暂停/结束请求需要说明边界。
    if not inputs.has_task and ("暂停" in text or "结束任务" in text):
        decision.needs_clarification = True
        if not decision.clarification:
            decision.clarification = "当前没有进行中的正式任务；可以先说明想暂停或结束哪项安排。"
    # 明确要求先不给答案时，保留 practice 的提示限制。
    if decision.capability == "practice" and ("别给答案" in text or "别告诉我答案" in text):
        decision.hints_only = True
    if decision.capability == "practice" and "带我" in text:
        decision.needs_clarification = False
    if decision.capability == "tutor" and "总结" in text and "章" in text:
        decision.needs_clarification = False
    if decision.capability == "tutor" and "不想做题" in text and "讲讲" in text:
        decision.needs_clarification = False
    if decision.capability == "tutor" and "教材" in text and (
            "哪里" in text or "哪写" in text or "出处" in text):
        decision.needs_clarification = False
    if inputs.has_task and text.startswith("开始学习") and decision.capability == "tutor":
        decision.capability = "task"
        decision.needs_clarification = False
    if decision.capability == "demo" and any(
            token in text for token in ("关键路径", "AOE", "访问过程", "第一趟", "划分")):
        decision.needs_clarification = False
    if text == "随便":
        decision.capability = "tutor"
        decision.needs_clarification = True
        if not decision.clarification:
            decision.clarification = "想先聊哪个知识点，或让我从最近内容继续？"
    if "不是" in text and "是" in text and (inputs.history or inputs.current_example):
        decision.needs_clarification = False
    if inputs.has_task and decision.capability in ("tutor", "diagnose") \
            and "为什么" in text and "错" in text:
        decision.needs_clarification = False
    if inputs.current in ("practice", "demo", "tutor", "diagnose", "review", "plan") \
            and text in ("继续", "换一道", "然后呢"):
        decision.needs_clarification = False
    if inputs.current == "practice" and ("再给我一道" in text or "同类" in text):
        decision.needs_clarification = False
    if inputs.current_example is not None:
        decision.needs_clarification = False
    return decision


async def decide_capability_route(settings, inputs: RouteCapabilityInput, transport=None) -> dict:
    payload = inputs.model_dump(exclude={"student_id"})
    raw = await (transport or DeepSeekTransport(settings)).complete([
        {"role": "system", "content": prompt_system("router")},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ])
    text = (raw.content or "").strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else text
        if text.rstrip().endswith("```"):
            text = text.rstrip()[:-3].rstrip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("路由模型没有返回 JSON") from None
        data = json.loads(text[start:end + 1])
    decision = _postprocess_route(CapabilityRouteDecision.model_validate(data), inputs)
    return {
        "capability": decision.capability,
        "confidence": decision.confidence,
        "reason": decision.reason,
        "needs_clarification": decision.needs_clarification,
        "clarification": decision.clarification,
        "actions": [action.model_dump(mode="json") for action in decision.actions],
        "hints_only": decision.hints_only,
        "prompt_tokens": raw.prompt_tokens,
        "completion_tokens": raw.completion_tokens,
    }
