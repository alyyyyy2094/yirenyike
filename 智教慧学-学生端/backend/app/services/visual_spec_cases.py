"""W14 固定控件路线：由教学规格确定单槽计划、浏览器动作与逐步断言。"""
from __future__ import annotations

import copy
from typing import Any

CONTROL_PROTOCOL = "w14_controls_v1"
MAX_BROWSER_CASE_STEPS = 24


def spec_plan(spec: dict, topic: str) -> dict:
    required_actions = []
    action_summary = []
    for action in spec["actions"]:
        name = action["name"]
        params = [p["name"] for p in action["params"]]
        action_summary.append(
            f"{name}(" + ",".join(params) + ")"
        )
        if params:
            arg_ids = "、".join(f"#w14_{name}_{param}" for param in params)
            required_actions.append(f"按钮 #w14_{name}，参数输入 {arg_ids}")
        else:
            required_actions.append(f"按钮 #w14_{name}，无参数")
    intention_text = (
        "按冻结题面与 W14 控件协议：#w14_<动作名> 为动作按钮，#w14_<动作名>_<参数名> 为参数输入框。"
        "动作：" + "、".join(action_summary)
    )
    intent = {
        "goal": topic, "required": ["实现冻结题面与可观察快照"],
        "excluded": [], "data_policy": "exact", "givens": [],
        "convention": intention_text, "assumptions": [], "supersedes": [],
    }
    slot = {
        "id": "w14_slot", "section_id": "main", "delivery": "canvas",
        "form": topic, "required_actions": required_actions,
        "acceptance": [{"id": "w14_accept", "check": "满足冻结规格与语义用例"}],
        "evidence_refs": [], "state_schema": "custom", "risk": "low",
    }
    plan = {"needed": True, "dominance": "ui", "slots": [slot], "clarification": ""}
    return {"intent": intent, "plan": plan}


def spec_cases(spec: dict, contract: dict, fixture_cases: dict, *, projection: dict | None = None) -> list[dict[str, Any]]:
    from app.services import visual_teaching_spec

    action_specs = {item["name"]: item for item in spec["actions"]}
    allowed = set(contract["allowed_expected_fields"])
    names = [item["name"] for item in contract["semantic_cases"]]
    cases: list[dict[str, Any]] = []
    for name in names:
        frozen = fixture_cases[name]
        actions = frozen if isinstance(frozen, list) else frozen["actions"]
        trace = visual_teaching_spec.evaluate_teaching_spec(spec, actions)
        checks = visual_teaching_spec.independent_property_checks(spec, trace)
        if not all(row["holds"] for row in checks):
            raise ValueError("语义用例回放不一致")
        steps: list[dict[str, Any]] = []
        for position, action in enumerate(actions):
            action_name = action["action"]
            if action_name not in action_specs:
                raise ValueError("语义动作未在规格声明")
            for param in action_specs[action_name]["params"]:
                key = param["name"]
                if key in action.get("args", {}):
                    steps.append({
                        "action": "fill",
                        "selector": f"#w14_{action_name}_{key}",
                        "value": str(action["args"][key]),
                    })
            click = {"action": "click", "selector": f"#w14_{action_name}"}
            # 正式规格按动作完成时机核对。末步保留原终态断言，历史投影实验沿用原口径。
            if projection is None and position < len(actions) - 1:
                observed = trace["steps"][position]["observables"]
                checkpoint = {key: copy.deepcopy(value) for key, value in observed.items() if key in allowed}
                if not checkpoint:
                    raise ValueError("语义中间步骤无可断言字段")
                click["expected"] = checkpoint
            steps.append(click)
        if not 1 <= len(steps) <= MAX_BROWSER_CASE_STEPS:
            raise ValueError("最小闭环浏览器步数超限")
        terminal = trace["terminal_state"]
        keys = projection[name] if projection is not None else None
        if keys is None:
            keys = [key for key in contract["allowed_expected_fields"]
                    if spec["observables"][key]["timing"] != "restore" or actions[-1]["action"] == "reset"]
        expected = {
            key: copy.deepcopy(terminal[key])
            for key in keys
            if key in allowed and key in terminal
        }
        if not expected:
            raise ValueError("语义用例无可断言字段")
        cases.append({"name": name, "steps": steps, "expected": expected})
    return cases
