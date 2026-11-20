"""P3 单步模型决策适配：模型只选一个只读动作，执行与授权仍在 backend。

复用 agents `:8081` 的 `/workspace/step`，不把模型 Key 带入 backend，也不让
模型直接提交正式命令。P4 再扩展教学策略；P3 只接受读证据、读来源、复算、
追问和结束。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.services.planning_client import PlanningClient


@dataclass(frozen=True)
class ModelStepDecision:
    kind: str
    tool: str | None = None
    arguments: dict[str, Any] = field(default_factory=dict)
    wait_kind: str | None = None
    prompt: str = ""
    binding: dict[str, Any] = field(default_factory=dict)
    wait_payload: dict[str, Any] = field(default_factory=dict)
    text: str = ""
    message: str = ""
    error_code: str | None = None


_CLARIFY_PROMPTS = {
    "checkpoint": "请补充你记录的中间步骤（带步号）。",
    "start": "请补充演算起点。",
    "graph": "请补充无向边表。",
    "step_counting": "请说明你的计步方式。",
    "capacity": "请补充循环队列容量。",
    "operations": "请补充操作序列。",
    "root": "请补充二叉树根节点。",
    "tree": "请补充左右孩子关系。",
    "question": "请说明你希望我核对的具体目标。",
}


class ModelStepClient:
    """把现有副驾单步决策投影成 P3 只读运行时动作。"""

    def __init__(self, client: PlanningClient | None = None):
        self.client = client or PlanningClient()

    async def decide(
        self,
        *,
        student: int,
        course_id: int,
        message: str,
        command: dict[str, Any] | None = None,
    ) -> ModelStepDecision:
        command = command or {}
        arguments = dict(command.get("arguments") or {})
        raw = await self.client.workspace_step(student, {
            "role": "tutoring",
            "messages": [message[:4000] or "请根据当前课程给出一个只读下一步。"],
            "tools": ["attempt", "sources"],
            "observations": [{
                "runtime": "teaching-runtime/p3",
                "course_id": course_id,
                "explicit_tool": command.get("kind"),
            }],
        })
        decision = raw.get("decision") if isinstance(raw, dict) else None
        if not isinstance(decision, dict):
            raise ValueError("模型步没有返回结构化决策")
        action = str(decision.get("action") or "")
        model_args = decision.get("args") if isinstance(decision.get("args"), dict) else {}
        reply = str(decision.get("reply") or "")[:2000]
        if action == "sources":
            query = str(model_args.get("query") or message).strip()[:120]
            if not query:
                return self._clarify("question")
            return ModelStepDecision(kind="tool", tool="find_reference", arguments={"query": query})
        if action == "attempt":
            section_uid = arguments.get("section_uid") or model_args.get("section_uid")
            if not section_uid:
                return self._clarify("question")
            return ModelStepDecision(
                kind="tool", tool="read_learning_evidence",
                arguments={"course_id": course_id, "section_uid": str(section_uid)},
            )
        if action == "trace":
            algorithm = model_args.get("algorithm")
            if algorithm == "tree_inorder":
                return ModelStepDecision(
                    kind="finish",
                    text="P3 只读骨架暂不接入二叉树中序演算；请在对话工作台使用该试点。",
                )
            if algorithm not in ("bfs", "circular_queue", "huffman"):
                return self._clarify("question")
            allowed = {
                key: value for key, value in model_args.items()
                if key in {"algorithm", "weights", "edges", "start", "capacity", "operations",
                           "mode", "prediction", "comparison", "challenge"}
            }
            return ModelStepDecision(kind="tool", tool="simulate_example", arguments=allowed)
        if action == "clarify":
            reason = str(model_args.get("reason") or "question")
            return self._clarify(reason)
        if action == "finish":
            return ModelStepDecision(kind="finish", text=reply or "本轮已结束。")
        if action == "formal":
            return ModelStepDecision(
                kind="finish",
                text="P3 只读骨架不提交正式学习命令；正式任务仍请从对话工作台原入口继续。",
            )
        return ModelStepDecision(
            kind="finish",
            text=reply or "这个请求暂不在 P3 只读骨架的支持范围内。",
        )

    @staticmethod
    def _clarify(reason: str) -> ModelStepDecision:
        prompt = _CLARIFY_PROMPTS.get(reason, _CLARIFY_PROMPTS["question"])
        return ModelStepDecision(
            kind="wait", wait_kind="clarification", prompt=prompt,
            binding={"reason": reason}, wait_payload={"reason": reason},
        )
