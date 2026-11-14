"""教学能力与现有任务规则的绑定；图谱小节仍是资源和执行的锚点。"""
from __future__ import annotations

from dataclasses import dataclass
import re

from fastapi import HTTPException

from app.schemas.learning_goal import GoalCapabilityStep, GoalMaterialAnchor
from app.services.learning_capabilities import capability_for_section
from app.services.learning_goal_focus import METHOD_NAMES
from app.services.learning_focus_rules import FOREST_CAPABILITY, SHORTEST_CAPABILITY
from app.services.learning_verification_rules import has_verification_rule, method_rule_id, rule_meta


@dataclass(frozen=True)
class FocusCapability:
    capability_id: str
    label: str
    sources: tuple[tuple[str, str], ...]
    version: str = "v1"


FOCUS_BY_SECTION = {
    "5.5": FocusCapability(FOREST_CAPABILITY, "一般树与森林遍历",
                            (("5.5", "forest"), ("5.3", "tree_orders"))),
    "6.5": FocusCapability(SHORTEST_CAPABILITY, "用 BFS 求无权图最短路径",
                            (("6.5", "unweighted"), ("6.3", "bfs"))),
}
FOCUS_BY_ID = {item.capability_id: item for item in FOCUS_BY_SECTION.values()}
PILOT_SECTIONS = frozenset({"5.3", "5.5", "6.3", "6.5"})
METHOD_IDS = {
    "bfs": "graph.bfs.traverse",
    "preorder": "tree.binary.preorder.trace",
    "inorder": "tree.binary.inorder.trace",
    "postorder": "tree.binary.postorder.trace",
    "levelorder": "tree.binary.levelorder.trace",
}
EXCERPTS = {
    "forest": re.compile(r"\*\*遍历对应关系\*\*[^。]*。"),
    "tree_orders": re.compile(r"- \*\*(?:先序|中序|后序)遍历\*\*[^；。\n]*[；。]"),
    "unweighted": re.compile(r"无权图的单源最短路径[^。]*。"),
}


def select_excerpt(text: str, key: str) -> str:
    pattern = EXCERPTS.get(key)
    if pattern:
        return "\n".join(match.group() for match in pattern.finditer(text))
    from app.services.learning_general_resources import reading_excerpt
    return reading_excerpt(text, key)


def freeze_step(index, section: dict, plan, *, action_option_id: str | None = None) -> GoalCapabilityStep | None:
    """旧确认不升级；仅为开关覆盖且已有审核来源的步骤生成快照。"""
    mode = plan.capability_mode
    name = section["name"]
    code = name.split(" ", 1)[0]
    if mode == "off" or mode == "pilot" and code not in PILOT_SECTIONS:
        return None
    base = capability_for_section(name)
    if not base or not base.reviewed:
        raise HTTPException(409, "小节没有可核对的能力描述")
    method = plan.method
    version = base.version
    focus = FOCUS_BY_ID.get(plan.focus_capability or "")
    if focus:
        if focus.sources[0][0] != code or method:
            raise HTTPException(409, "细目标与已确认小节不一致")
        from app.services.learning_goal_scope import _section_by_code
        anchors = []
        for offset, (source_code, excerpt) in enumerate(focus.sources):
            source = _section_by_code(index, source_code)
            if source and source.get("uid") and source["uid"] not in excluded_materials(index, plan):
                anchors.append(GoalMaterialAnchor(
                    section_uid=source["uid"], section_name=source["name"], excerpt=excerpt,
                    role="related" if offset else "primary",
                ))
        if not anchors or anchors[0].role != "primary":
            raise HTTPException(409, "缺少当前课程中的主教材")
        identity, label, rule = focus.capability_id, focus.label, None
        version = focus.version
        if mode == "course" and not plan.verification_gap:
            rule = rule_meta(identity)[0]
            version = "v2"
    else:
        anchors = [GoalMaterialAnchor(section_uid=section["uid"], section_name=name, excerpt=method)]
        identity = METHOD_IDS.get(method, f"{base.capability_id}:{method}") if method else base.capability_id
        label = METHOD_NAMES[method] if method else base.action
        rule = (method_rule_id(base.capability_id, method) if method else
                rule_meta(base.capability_id)[0] if has_verification_rule(base.capability_id) else None)
    return GoalCapabilityStep(
        capability_id=identity, version=version, label=label, section_uid=section["uid"],
        method=method, rule_id=rule, materials=anchors, action_option_id=action_option_id, node_uid=plan.node_uid,
    )


def excluded_materials(index, plan) -> set[str]:
    from app.services.learning_goal_plan import _excluded_section_uids
    return _excluded_section_uids(index, {ref.uid: ref for ref in plan.excluded})


def evidence_key(step: GoalCapabilityStep) -> tuple:
    return step.capability_id, step.version, step.section_uid, step.method, step.rule_id, step.reading_only


def matching_evidence(run, step: GoalCapabilityStep) -> bool:
    """只承认完全相同的能力/版本/规则；旧任务留在旧统计口径。"""
    saved = (run.planning_input or {}).get("goal_capability")
    if not saved:
        return False
    return tuple(saved.get(key) for key in (
        "capability_id", "version", "section_uid", "method", "rule_id", "reading_only",
    )) == evidence_key(step)
