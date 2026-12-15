"""P4 教学策略注册表。

策略声明“为什么此刻这样做”，不是固定流程；协调者仍按证据和观测选择。
这里只做允许动作/最低证据的静态校验，不产生第二个决策循环。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.services.teaching_runtime.p4.actions import consecutive_misses
from app.services.teaching_runtime.p4.decisions import TeachingDecision
from app.services.teaching_runtime.p4.state import TeachingStrategyAttempt
from app.services.tool_specs import TOOL_SPECS


@dataclass(frozen=True)
class StrategySpec:
    intent: str
    label: str
    allowed_kinds: tuple[str, ...]
    requires_evidence: bool = False
    allowed_tools: tuple[str, ...] = ()
    allowed_experts: tuple[str, ...] = ()
    note: str = ""


STRATEGIES: dict[str, StrategySpec] = {
    "clarify": StrategySpec(
        "clarify", "澄清", ("wait", "respond", "refuse"), False, (), (),
        "目标、条件或题目信息不足时先问清楚；越权/无法执行的请求可明确拒绝。",
    ),
    "explain": StrategySpec(
        "explain", "解释", ("respond", "tool", "expert", "propose", "finish"), False,
        ("read_visible_source", "read_fact_card", "find_reference", "read_learning_evidence",
         "read_learning_history", "read_learning_memory", "verify_material_quotes",
         "review_open_answer", "demonstrate_process"), ("tutoring",),
        "用可见来源解释概念；没有小节或来源时仍可做通用概念解释，但不得伪造掌握或来源。",
    ),
    "predict": StrategySpec(
        "predict", "预测", ("wait", "tool", "expert", "respond", "finish"), True,
        ("read_learning_evidence", "simulate_example", "compare_trace"), (),
        "先让学生预测下一步/状态，再根据回答调整。",
    ),
    "contrast": StrategySpec(
        "contrast", "对照", ("respond", "tool", "expert", "propose", "finish"), True,
        ("read_visible_source", "read_fact_card", "find_reference", "simulate_example", "compare_trace"), ("tutoring",),
        "对照两种方法或两个条件，暴露差异。",
    ),
    "recalculate": StrategySpec(
        "recalculate", "复算", ("tool", "respond", "propose", "finish", "wait"), False,
        ("simulate_example", "compare_trace", "analyze_quantitative"), (),
        "有完整输入时用确定性演算；缺输入时先追问，不凭模型口算。",
    ),
    "prerequisite": StrategySpec(
        "prerequisite", "补先修", ("tool", "expert", "propose", "wait", "finish"), True,
        ("read_learning_evidence", "read_visible_source", "read_fact_card", "find_reference",
         "read_learning_history", "read_learning_memory", "read_study_plan",
         "trace_prerequisite_gap"), ("diagnosis", "planning"),
        "证据指向先修缺口时，先补先修而不是继续当前难点。",
    ),
    "practice": StrategySpec(
        "practice", "练习", ("tool", "propose", "wait", "finish"), True,
        ("find_exercise", "simulate_example", "read_review_due"), (),
        "只提供不计分检查，不冒充独立验证。",
    ),
    "reflect": StrategySpec(
        "reflect", "反思", ("wait", "respond", "finish"), True, (), (),
        "让学生用自己的话解释，不代替学生作答。",
    ),
    "verify": StrategySpec(
        "verify", "验证建议", ("propose", "respond", "finish", "tool"), True,
        ("read_learning_evidence", "find_exercise", "list_resumable_runs",
         "read_learning_history", "read_learning_memory", "read_review_due", "read_study_plan"), ("planning",),
        "P4 只提出验证建议，不创建任务、不判分。",
    ),
    "finish": StrategySpec(
        "finish", "收尾", ("finish", "respond"), False, (), (),
        "当前可做的只读步骤完成，给出已核实结果与缺口。",
    ),
}

ACTION_CATALOG: dict[str, dict[str, str]] = {
    name: {"description": spec.action_description, "arguments": spec.arguments}
    for name, spec in TOOL_SPECS.items() if "p4" in spec.surfaces
}

EXPERT_CATALOG: dict[str, dict[str, object]] = {
    "planning": {
        "description": "目标/范围不清时提出资源与下一步建议；不创建任务。",
        "purposes": ["resolve_target", "propose_next_step"],
    },
    "diagnosis": {
        "description": "有已提交错答焦点时提出暂定错因与待核验能力；不写掌握度。",
        "purposes": ["explain_recent_error", "propose_verification"],
        "requires_focus_attempt": True,
    },
    "tutoring": {
        "description": "基于当前小节可见来源解释、提示或补充讲解；受答案权限约束。",
        "purposes": ["explain_concept", "hint_current_activity", "explain_submitted_attempt"],
    },
}


def validate_strategy(decision: TeachingDecision, *, evidence_count: int) -> None:
    spec = STRATEGIES.get(decision.strategy)
    if spec is None:
        raise ValueError("未知教学策略")
    if decision.kind not in spec.allowed_kinds:
        raise ValueError(f"策略 {decision.strategy} 不允许动作 {decision.kind}")
    evidence_tools = {"read_learning_evidence", "read_visible_source", "read_fact_card", "find_reference"}
    collecting = (decision.kind == "tool" and decision.action is not None
                  and decision.action.name in evidence_tools)
    if spec.requires_evidence and evidence_count <= 0 and not decision.evidence_refs and not collecting:
        raise ValueError(f"策略 {decision.strategy} 需要至少一条证据；可先用只读取证工具")
    if decision.kind == "tool" and decision.action is not None:
        if spec.allowed_tools and decision.action.name not in spec.allowed_tools:
            raise ValueError(f"策略 {decision.strategy} 不允许工具 {decision.action.name}")
    if decision.kind == "expert" and decision.expert is not None:
        if spec.allowed_experts and decision.expert.role not in spec.allowed_experts:
            raise ValueError(f"策略 {decision.strategy} 不允许专家 {decision.expert.role}")


def available_actions() -> list[dict[str, str]]:
    return [
        {"name": name, "description": item["description"], "arguments": item["arguments"]}
        for name, item in ACTION_CATALOG.items()
    ]


def available_experts() -> list[dict[str, object]]:
    return [
        {"role": role, "description": item["description"], "purposes": item["purposes"]}
        for role, item in EXPERT_CATALOG.items()
    ]


def recommend_scaffold(*, current_strategy: str, hint_rung: int, independent_check: bool,
                       learner_card: dict[str, Any] | None = None,
                       strategy_attempts: list[TeachingStrategyAttempt] | None = None,
                       focus: str = "") -> dict[str, Any]:
    """给协调者的支架建议；只建议上限，不能替代独立验证。

    规则保持可解释：独立验证封顶；薄弱节点优先对照/示例；提示已经较高时
    才升级到讲解；受助比例偏高时减少提示、增加独立尝试。连续新错答会
    建议换教学动作，而不是只加提示。
    """
    rung = max(0, min(5, int(hint_rung or 0)))
    misses = consecutive_misses(list(strategy_attempts or []), focus=focus)
    if independent_check:
        return {
            "recommended_strategy": "verify",
            "scaffold_level": rung,
            "hint_rung": rung,
            "max_hint_rung": 2,
            "answer_policy": "hints_only",
            "next_action": "independent_transfer",
            "next_action_reason": "当前有未提交的独立验证，只收束到独立作答。",
            "fade_rule": "独立验证期间不升级到完整解；学生独立通过后结束。",
            "rationale": "当前有未提交的独立验证，优先守住独立完成。",
        }
    card = learner_card or {}
    weak_nodes = card.get("weak_nodes") or []
    weak = weak_nodes[0] if weak_nodes and isinstance(weak_nodes[0], dict) else None
    if weak is not None and float(weak.get("mastery_degree") or 0) < 1.5:
        recommended = "contrast"
        max_rung = 3
        rationale = f"最近薄弱点是 {weak.get('node_name', '当前知识点')}，先用对照/例子建立区别。"
    elif rung >= 3:
        recommended = "explain"
        max_rung = 5
        rationale = "同一难点已连续给出较高提示，先用完整讲解加迁移题收口。"
    elif rung == 0:
        recommended = "predict" if current_strategy in ("clarify", "explain") else current_strategy
        max_rung = 3
        rationale = "先让学生尝试或预测，避免一上来就替学生做。"
    else:
        recommended = "explain"
        max_rung = 4
        rationale = "学生已有尝试，给最小必要提示并观察是否接住。"
    assisted = card.get("hint_assisted_rate")
    if isinstance(assisted, (int, float)) and assisted >= 0.5:
        max_rung = max(1, max_rung - 1)
        recommended = "practice"
        rationale += " 受助作答比例偏高，优先独立尝试并减少提示。"
    prefs = card.get("preferences") if isinstance(card.get("preferences"), dict) else {}
    answer_policy = "full"
    if prefs.get("answer_policy") == "hints_only":
        answer_policy = "hints_only"
        max_rung = min(max_rung, 2)
        rationale += " 学生选择只看提示，不给完整解。"
    if prefs.get("examples_first") and recommended in ("explain", "predict"):
        recommended = "contrast"
        rationale += " 学生偏好例子优先，先用对照/示例。"
    if prefs.get("strictness") == "socratic" and recommended == "explain" and max_rung < 3:
        recommended = "predict"
        rationale += " 学生偏好引导式，先让其预测。"
    if prefs.get("pace") == "fast":
        max_rung = max(1, max_rung - 1)
    reflection = card.get("last_reflection") if isinstance(card.get("last_reflection"), dict) else None
    if reflection and reflection.get("phase") in ("during", "after") and int(reflection.get("score") or 0) < 2:
        recommended = "reflect"
        rationale += " 上次反思缺少可执行信息，先用一句复述/卡点把学习过程说清楚。"
    next_action = "continue_hint"
    next_reason = "还没有新的可验证错答，继续最小提示。"
    if misses >= 3:
        recommended = "prerequisite"
        max_rung = min(max_rung, 3)
        next_action = "prerequisite"
        next_reason = "同一差异连续出现三次，先补一个先修操作。"
        rationale += " 连续新错答未收敛，先补先修而不是继续加提示。"
    elif misses == 2:
        recommended = "contrast"
        next_action = "short_example" if focus in {"scan", "hole", "pivot", "fifo", "discovery"} else "contrast_rule"
        next_reason = "同一差异再次出现，换一个更短或更易混的对照。"
        rationale += " 同一差异连续出现，改用对照/短例。"
    elif misses == 1 and focus == "orientation":
        next_action = "check_orientation"
        next_reason = "首次差异可能来自队列书写方向，先核对记录方向。"
    return {
        "recommended_strategy": recommended,
        "scaffold_level": rung,
        "hint_rung": rung,
        "max_hint_rung": max_rung,
        "answer_policy": answer_policy,
        "next_action": next_action,
        "next_action_reason": next_reason,
        "fade_rule": "学生接住提示（独立说出关键区别或做对下一步）后回到 rung 0；没有新尝试不升级。",
        "rationale": rationale,
    }
