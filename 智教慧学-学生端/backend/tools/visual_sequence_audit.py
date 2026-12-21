"""W03-G 连续序列接续轨迹独立交叉审计。

只使用合成数据和固定种子，构造队列、栈、双端操作的确定性样本，独立实现
与生产不同的序列参考模型（deque + 类型标记），再通过真实
visual_pipeline.check_plan 执行上游替身返回。工具只模拟上游响应，不访问
模型、网络、数据库或文件系统，不读取任何保留题或真实输出。

默认输出只包含固定原因类别、数量、种子和条目位置；只有出现与参考模型
不一致的失败项时才附带最小合成复现。
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import json
import os
import random
import sys
from collections import deque
from dataclasses import dataclass, field
from typing import Any

SCHEMA = "visual_sequence_audit.v1"
DEFAULT_SEED = 20261220
STRUCTURES = ("queue", "stack", "deque")
GROUPS_PER_STRUCTURE = 4
ENDS = ("left", "right")

LIMIT_INITIAL = 128
LIMIT_STEPS = 128
LIMIT_ITEM_LENGTH = 128
LIMIT_OBSERVED_ITEMS = 256
LIMIT_SAFE_INT = 2**53 - 1

VALUE_POOL = ("A", "B", "1", "item", 0, 1, 2, -1, 7)

OUTCOME_CONFIRMED_BLOCK = "confirmed_block"
OUTCOME_CONFIRMED_ALLOW = "confirmed_allow"
OUTCOME_COVERAGE_GAP = "coverage_gap"
OUTCOME_FALSE_ACCEPT = "false_accept"
OUTCOME_FALSE_BLOCK = "false_block"
OUTCOME_CATEGORY_MISMATCH = "category_mismatch"
OUTCOME_TRACKING_MISMATCH = "tracking_mismatch"
OUTCOME_UNEXPECTED_BLOCK = "unexpected_block"
OUTCOME_AUDIT_ERROR = "audit_error"

OUTCOME_KEYS = (
    OUTCOME_CONFIRMED_BLOCK,
    OUTCOME_CONFIRMED_ALLOW,
    OUTCOME_COVERAGE_GAP,
    OUTCOME_FALSE_ACCEPT,
    OUTCOME_FALSE_BLOCK,
    OUTCOME_CATEGORY_MISMATCH,
    OUTCOME_TRACKING_MISMATCH,
    OUTCOME_UNEXPECTED_BLOCK,
    OUTCOME_AUDIT_ERROR,
)
DEFECT_OUTCOMES = {
    OUTCOME_FALSE_ACCEPT,
    OUTCOME_FALSE_BLOCK,
    OUTCOME_CATEGORY_MISMATCH,
    OUTCOME_TRACKING_MISMATCH,
    OUTCOME_UNEXPECTED_BLOCK,
    OUTCOME_AUDIT_ERROR,
}

_CLASS_MUST_BLOCK = "must_block"
_CLASS_ALLOWED = "allowed"
_CLASS_INSUFFICIENT = "insufficient_evidence"

_PIPELINE = None
_OFFLINE_DEFAULTS = {
    "DEBUG": "false",
    "ALLOW_LEGACY_WRITE_WITHOUT_RECEIPT": "true",
    "AI_SERVICE_URL": "http://127.0.0.1:8001",
    "AI_SERVICE_TOKEN": "ci-service-token-0123456789abcdef0123456789abcdef",
    "JWT_SECRET_KEY": "ci-jwt-secret-0123456789abcdef0123456789abcdef",
    "AGE_HOST": "127.0.0.1",
    "AGE_PORT": "5432",
    "AGE_DB": "chuma",
    "AGE_USER": "chuma",
    "AGE_PASSWORD": "chuma",
    "AGE_GRAPH_NAME": "chuma",
    "SERVICE_TOKEN": "ci-service-token-0123456789abcdef0123456789abcdef",
    "GRAPH_SNAPSHOT_CACHE_ENABLED": "false",
}


def _load_pipeline():
    """延迟导入真实流水线；离线缺少必填占位配置时才补固定无效值，不读密钥。"""
    global _PIPELINE
    if _PIPELINE is None:
        for key, value in _OFFLINE_DEFAULTS.items():
            os.environ.setdefault(key, value)
        from app.services import visual_pipeline

        _PIPELINE = visual_pipeline
    return _PIPELINE


# ---------- 独立序列参考模型（deque + 类型标记，不复用生产 replay） ----------

def _tag(value: object) -> tuple[str, object]:
    if type(value) is str and 1 <= len(value) <= LIMIT_ITEM_LENGTH:
        return ("str", value)
    if type(value) is int and -LIMIT_SAFE_INT <= value <= LIMIT_SAFE_INT:
        return ("int", value)
    raise ValueError("invalid_element")


def _parse_end(value: object) -> str:
    if type(value) is not str or value not in ENDS:
        raise ValueError("invalid_end")
    return value


def _parse_spec(spec: object) -> tuple[list[object], list[dict[str, object]]]:
    if type(spec) is not dict or set(spec) != {"initial", "steps"}:
        raise ValueError("invalid_spec")
    initial_raw = spec["initial"]
    steps_raw = spec["steps"]
    if type(initial_raw) is not list or not 0 <= len(initial_raw) <= LIMIT_INITIAL:
        raise ValueError("invalid_spec")
    if type(steps_raw) is not list or not 1 <= len(steps_raw) <= LIMIT_STEPS:
        raise ValueError("invalid_spec")
    initial = []
    for item in initial_raw:
        _tag(item)
        initial.append(item)
    steps: list[dict[str, object]] = []
    for raw in steps_raw:
        if type(raw) is not dict:
            raise ValueError("invalid_spec")
        op = raw.get("op")
        if type(op) is not str:
            raise ValueError("invalid_spec")
        if op == "insert":
            if set(raw) != {"op", "end", "value"}:
                raise ValueError("invalid_spec")
            end = _parse_end(raw["end"])
            value = raw["value"]
            _tag(value)
            steps.append({"op": "insert", "end": end, "value": value})
        elif op in ("remove", "peek"):
            if set(raw) != {"op", "end"}:
                raise ValueError("invalid_spec")
            steps.append({"op": op, "end": _parse_end(raw["end"])})
        elif op == "reset":
            if set(raw) != {"op"}:
                raise ValueError("invalid_spec")
            steps.append({"op": "reset"})
        else:
            raise ValueError("invalid_spec")
    return initial, steps


def reference_replay(spec: object) -> list[dict[str, Any]]:
    """独立参考演算：deque 保存类型标记值，按步给出完整可观察帧。"""
    initial, steps = _parse_spec(spec)
    base = deque(_tag(item) for item in initial)
    current = deque(base)
    frames: list[dict[str, Any]] = []
    for step in steps:
        op = step["op"]
        accepted = True
        result: tuple[str, object] | None = None
        if op == "insert":
            tag = _tag(step["value"])
            if step["end"] == "left":
                current.appendleft(tag)
            else:
                current.append(tag)
        elif op == "remove":
            if not current:
                accepted = False
            elif step["end"] == "left":
                result = current.popleft()
            else:
                result = current.pop()
        elif op == "peek":
            if not current:
                accepted = False
            elif step["end"] == "left":
                result = current[0]
            else:
                result = current[-1]
        else:
            current = deque(base)
        frames.append(
            {
                "accepted": accepted,
                "result": None if result is None else result[1],
                "items": [tag[1] for tag in current],
            }
        )
    return frames


def make_trace(initial: object, steps: object) -> dict[str, Any]:
    spec = {"initial": copy.deepcopy(initial), "steps": copy.deepcopy(steps)}
    frames = reference_replay(spec)
    final = frames[-1]
    return {
        "initial": copy.deepcopy(spec["initial"]),
        "steps": copy.deepcopy(spec["steps"]),
        "result": copy.deepcopy(final["result"]),
        "items": copy.deepcopy(final["items"]),
    }


def _strict_value(left: object, right: object) -> bool:
    if left is None or right is None:
        return left is None and right is None
    return type(left) is type(right) and left == right


def _strict_items(left: object, right: object) -> bool:
    if type(left) is not list or type(right) is not list:
        return False
    if len(left) != len(right):
        return False
    return all(_strict_value(a, b) for a, b in zip(left, right))


def _strict_frame(left: dict[str, Any], right: dict[str, Any]) -> bool:
    return (
        left["accepted"] is right["accepted"]
        and _strict_value(left["result"], right["result"])
        and _strict_items(left["items"], right["items"])
    )


def _strict_frames(left: list[dict[str, Any]], right: list[dict[str, Any]]) -> bool:
    return len(left) == len(right) and all(
        _strict_frame(a, b) for a, b in zip(left, right)
    )


def _same_normalized_spec(left: dict[str, Any], right: dict[str, Any]) -> bool:
    if not _strict_items(left["initial"], right["initial"]):
        return False
    if len(left["steps"]) != len(right["steps"]):
        return False
    for a, b in zip(left["steps"], right["steps"]):
        if a["op"] != b["op"]:
            return False
        if a.get("end") != b.get("end"):
            return False
        if a["op"] == "insert" and not _strict_value(a["value"], b["value"]):
            return False
    return True


def endpoint_equivalence_reason(initial: list[object], steps: list[dict[str, object]], step_index: int) -> str:
    """判断端点互换但仍观察等价的原因：重复值还是空态/同质状态。"""
    before = copy.deepcopy(initial) if step_index == 0 else reference_replay(
        {"initial": initial, "steps": steps[:step_index]}
    )[-1]["items"]
    step = steps[step_index]
    if not before:
        return "endpoint_observation_equivalent"
    if step["op"] in ("remove", "peek"):
        if _strict_value(before[0], before[-1]):
            return "duplicate_endpoint_ambiguous"
        return "endpoint_observation_equivalent"
    if step["op"] == "insert":
        if all(_strict_value(item, step["value"]) for item in before):
            return "duplicate_endpoint_ambiguous"
    return "endpoint_observation_equivalent"


# ---------- 独立契约评估（不复用生产 check_plan 逻辑） ----------

@dataclass
class Assessment:
    expected_class: str
    expected_category: str
    reason: str
    calls: int = 1
    modes: list[str] = field(default_factory=lambda: ["first"])
    position: int | None = None
    round: int | None = None
    unverified: list[tuple[str, int]] = field(default_factory=list)


def assess_script(acceptance: list[dict[str, Any]], rounds: list[dict[str, Any]]) -> Assessment:
    """按契约独立推断两轮内的应得结论与可证明范围。"""
    ids = [item["id"] for item in acceptance]
    id_set = set(ids)
    if len(id_set) != len(ids):
        raise ValueError("duplicate_acceptance_id")
    links: dict[str, str | None] = {}
    sequences: dict[str, dict[str, Any]] = {}
    modes: list[str] = ["first"]
    calls = 0

    for attempt in range(2):
        if attempt >= len(rounds):
            raise ValueError("script_exhausted")
        calls += 1
        response = rounds[attempt]
        if response.get("invalid_output"):
            if attempt == 1:
                return Assessment(
                    expected_class=_CLASS_MUST_BLOCK,
                    expected_category="invalid_output",
                    reason="invalid_output",
                    calls=2,
                    modes=modes,
                    position=None,
                    round=None,
                )
            modes.append("format_retry")
            continue

        rows = response.get("findings")
        if type(rows) is not list or not rows:
            return Assessment(
                expected_class=_CLASS_MUST_BLOCK,
                expected_category="plan_coverage",
                reason="plan_coverage",
                calls=calls,
                modes=modes,
                round=attempt + 1,
            )
        by_id: dict[str, dict[str, Any]] = {}
        for row in rows:
            if type(row) is not dict:
                raise ValueError("invalid_finding_script")
            by_id[row.get("id")] = row
        if len(rows) != len(ids) or set(by_id) != id_set:
            return Assessment(
                expected_class=_CLASS_MUST_BLOCK,
                expected_category="plan_coverage",
                reason="plan_coverage",
                calls=calls,
                modes=modes,
                round=attempt + 1,
            )
        for position, criterion in enumerate(acceptance, 1):
            finding = by_id[criterion["id"]]
            if finding.get("status") not in {"pass", "fail"}:
                return Assessment(
                    expected_class=_CLASS_MUST_BLOCK,
                    expected_category="plan_unknown",
                    reason="plan_unknown",
                    calls=calls,
                    modes=modes,
                    position=position,
                    round=attempt + 1,
                )
        all_pass = all(by_id[item["id"]]["status"] == "pass" for item in rows)
        terminals: dict[str, list[object]] = {}
        unverified: dict[tuple[str, int], None] = {}
        retry_ids: list[str] = []

        for position, criterion in enumerate(acceptance, 1):
            key = criterion["id"]
            row = by_id[key]
            trace = row.get("sequence")
            parent = row.get("continues_from")
            if parent is not None and (
                type(parent) is not str or parent not in terminals or trace is None
            ):
                return Assessment(
                    expected_class=_CLASS_MUST_BLOCK,
                    expected_category="sequence_link",
                    reason="sequence_link",
                    calls=calls,
                    modes=modes,
                    position=position,
                    round=attempt + 1,
                )
            if key in links and links[key] != parent:
                return Assessment(
                    expected_class=_CLASS_MUST_BLOCK,
                    expected_category="sequence_changed",
                    reason="sequence_changed",
                    calls=calls,
                    modes=modes,
                    position=position,
                    round=attempt + 1,
                )
            links[key] = parent
            if trace is None:
                if key in sequences:
                    return Assessment(
                        expected_class=_CLASS_MUST_BLOCK,
                        expected_category="sequence_missing",
                        reason="sequence_missing",
                        calls=calls,
                        modes=modes,
                        position=position,
                        round=attempt + 1,
                    )
                unverified[(position, "trace_missing")] = None
                continue
            if (
                type(trace) is not dict
                or set(trace) != {"initial", "steps", "result", "items"}
            ):
                return Assessment(
                    expected_class=_CLASS_MUST_BLOCK,
                    expected_category="sequence_format",
                    reason="sequence_format",
                    calls=calls,
                    modes=modes,
                    position=position,
                    round=attempt + 1,
                )
            try:
                initial, steps = _parse_spec(
                    {"initial": trace["initial"], "steps": trace["steps"]}
                )
            except ValueError:
                return Assessment(
                    expected_class=_CLASS_MUST_BLOCK,
                    expected_category="sequence_invalid",
                    reason="sequence_invalid",
                    calls=calls,
                    modes=modes,
                    position=position,
                    round=attempt + 1,
                )
            normalized = {"initial": copy.deepcopy(initial), "steps": copy.deepcopy(steps)}
            if key in sequences and not _same_normalized_spec(sequences[key], normalized):
                return Assessment(
                    expected_class=_CLASS_MUST_BLOCK,
                    expected_category="sequence_changed",
                    reason="sequence_changed",
                    calls=calls,
                    modes=modes,
                    position=position,
                    round=attempt + 1,
                )
            if parent is not None:
                if any(step["op"] == "reset" for step in steps):
                    return Assessment(
                        expected_class=_CLASS_MUST_BLOCK,
                        expected_category="sequence_link",
                        reason="sequence_link",
                        calls=calls,
                        modes=modes,
                        position=position,
                        round=attempt + 1,
                    )
                if not _strict_items(initial, terminals[parent]):
                    return Assessment(
                        expected_class=_CLASS_MUST_BLOCK,
                        expected_category="sequence_continuity",
                        reason="sequence_continuity",
                        calls=calls,
                        modes=modes,
                        position=position,
                        round=attempt + 1,
                    )
            frames = reference_replay({"initial": initial, "steps": steps})
            final = frames[-1]
            prior_terminals = list(terminals.values())
            if parent is None:
                if any(step["op"] == "reset" for step in steps):
                    unverified[(position, "reset_origin_unverified")] = None
                if any(_strict_items(initial, prior) for prior in prior_terminals):
                    unverified[(position, "undeclared_continuation")] = None
            sequences[key] = normalized
            terminals[key] = copy.deepcopy(final["items"])
            last_op = steps[-1]["op"]
            result_same = _strict_value(final["result"], trace.get("result"))
            items_same = _strict_items(final["items"], trace.get("items"))
            if not result_same:
                if attempt == 0 and all_pass and last_op in ("insert", "reset"):
                    if not items_same:
                        return Assessment(
                            expected_class=_CLASS_MUST_BLOCK,
                            expected_category="sequence_items",
                            reason="sequence_items",
                            calls=calls,
                            modes=modes,
                            position=position,
                            round=attempt + 1,
                        )
                    retry_ids.append(key)
                    continue
                return Assessment(
                    expected_class=_CLASS_MUST_BLOCK,
                    expected_category="sequence_result",
                    reason="sequence_result",
                    calls=calls,
                    modes=modes,
                    position=position,
                    round=attempt + 1,
                )
            if not items_same:
                return Assessment(
                    expected_class=_CLASS_MUST_BLOCK,
                    expected_category="sequence_items",
                    reason="sequence_items",
                    calls=calls,
                    modes=modes,
                    position=position,
                    round=attempt + 1,
                )

        if attempt == 0 and retry_ids:
            modes.append("recheck")
            continue
        if all_pass:
            if unverified:
                ordered = sorted(
                    [(code, position) for position, code in unverified],
                    key=lambda item: (item[1], item[0]),
                )
                code, position = ordered[0]
                return Assessment(
                    expected_class=_CLASS_INSUFFICIENT,
                    expected_category="accepted",
                    reason=code,
                    calls=calls,
                    modes=modes,
                    position=position,
                    unverified=ordered,
                )
            return Assessment(
                expected_class=_CLASS_ALLOWED,
                expected_category="accepted",
                reason="valid_plan",
                calls=calls,
                modes=modes,
            )
        if attempt == 1:
            return Assessment(
                expected_class=_CLASS_MUST_BLOCK,
                expected_category="plan_unresolved",
                reason="plan_unresolved",
                calls=calls,
                modes=modes,
                round=2,
            )
        for position, criterion in enumerate(acceptance, 1):
            finding = by_id[criterion["id"]]
            if finding["status"] == "pass":
                continue
            correction = finding.get("correction", "")
            reason_text = finding.get("reason", "")
            if (
                type(correction) is not str
                or not correction.strip()
                or correction.strip() == criterion["check"]
                or type(reason_text) is not str
                or not reason_text.strip()
            ):
                return Assessment(
                    expected_class=_CLASS_MUST_BLOCK,
                    expected_category="plan_correction",
                    reason="plan_correction",
                    calls=calls,
                    modes=modes,
                    position=position,
                    round=attempt + 1,
                )
        modes.append("revision")

    raise ValueError("unreachable")


# ---------- 合成样本生成 ----------

def _initial_state(index: int, rng: random.Random) -> list[object]:
    mode = index % 4
    if mode == 0:
        return []
    if mode == 1:
        return ["1", 1, "1", 1]
    if mode == 2:
        return [2, "2", 0, -1, "B"]
    base = [rng.choice(VALUE_POOL) for _ in range(rng.randint(2, 4))]
    if len({(type(item).__name__, item) for item in base}) == len(base):
        base.append(base[0])
    return base


def _read_step(structure: str, rng: random.Random, op: str | None = None) -> dict[str, object]:
    chosen = op or rng.choice(("remove", "peek"))
    if structure == "queue":
        end = "left"
    elif structure == "stack":
        end = "right"
    else:
        end = rng.choice(ENDS)
    return {"op": chosen, "end": end}


def _insert_step(
    structure: str,
    rng: random.Random,
    value: object | None = None,
    end: str | None = None,
) -> dict[str, object]:
    chosen_value = rng.choice(VALUE_POOL) if value is None else value
    if end is None:
        end = rng.choice(ENDS) if structure == "deque" else "right"
    return {"op": "insert", "end": end, "value": chosen_value}


def _random_ops(structure: str, rng: random.Random, count: int) -> list[dict[str, object]]:
    steps: list[dict[str, object]] = []
    for _ in range(max(0, count)):
        roll = rng.random()
        if roll < 0.5:
            steps.append(_insert_step(structure, rng))
        elif roll < 0.78:
            steps.append(_read_step(structure, rng, "remove"))
        else:
            steps.append(_read_step(structure, rng, "peek"))
    return steps


def _fresh_initial(rng: random.Random, used: list[list[object]], marker: int) -> list[object]:
    candidates = [
        ["ind", marker],
        [marker + 50, "ind"],
        ["Z", marker, -2],
        [marker + 71],
    ]
    for candidate in candidates:
        if not any(_strict_items(candidate, state) for state in used):
            return candidate
    while True:
        candidate = [rng.choice(("U", "V", -11, 31)), marker]
        if not any(_strict_items(candidate, state) for state in used):
            return candidate


def _criterion(cid: str, initial: list[object], steps: list[dict[str, object]], parent: str | None) -> dict[str, Any]:
    return {
        "id": cid,
        "parent": parent,
        "trace": make_trace(initial, steps),
    }


def generate_groups(seed: int = DEFAULT_SEED) -> list[dict[str, Any]]:
    """固定种子生成队列、栈、双端操作样本，覆盖重复、空读、混合类型和复位。"""
    rng = random.Random(seed)
    groups: list[dict[str, Any]] = []
    for structure in STRUCTURES:
        for local in range(GROUPS_PER_STRUCTURE):
            index = len(groups) + 1
            initial = _initial_state(local, rng)
            prefix = f"g{index}"
            # c0 独立起点：空初态先插入两次空读；末步插入保证终态非空且与初态不同。
            c0_steps: list[dict[str, object]] = []
            if not initial:
                c0_steps.extend(
                    [
                        _read_step(structure, rng, "remove"),
                        _read_step(structure, rng, "peek"),
                    ]
                )
            c0_steps.extend(_random_ops(structure, rng, rng.randint(1 if not initial else 2, 3)))
            c0_steps.append(_insert_step(structure, rng, _random_choice_value(rng), "right"))
            c0_frames = reference_replay({"initial": initial, "steps": c0_steps})
            if not c0_frames[-1]["items"] or _strict_items(c0_frames[-1]["items"], initial):
                c0_steps.append(_insert_step(structure, rng, _different_value(c0_frames[-1]["items"][:1], rng), "right"))
            c0 = _criterion(prefix + "c0", initial, c0_steps, None)
            terminal0 = copy.deepcopy(c0["trace"]["items"])

            # c1 显式接续 c0，末步为读操作。
            c1_steps = _random_ops(structure, rng, rng.randint(2, 4))
            c1_steps.append(_read_step(structure, rng))
            c1 = _criterion(prefix + "c1", terminal0, c1_steps, c0["id"])
            terminal1 = copy.deepcopy(c1["trace"]["items"])

            chain_steps = _random_ops(structure, rng, rng.randint(1, 3))
            chain_steps.append(_read_step(structure, rng))
            chain = _criterion(prefix + "h", terminal1, chain_steps, c1["id"])

            # c2 从 c0 分叉，末步为插入操作。
            c2_steps = _random_ops(structure, rng, rng.randint(2, 4))
            if c2_steps == c1_steps:
                c2_steps.insert(0, _read_step(structure, rng))
            c2_steps.append(_insert_step(structure, rng, _random_choice_value(rng), "right"))
            c2 = _criterion(prefix + "c2", terminal0, c2_steps, c0["id"])
            terminal2 = copy.deepcopy(c2["trace"]["items"])

            # c3 独立起点：初态必须区别于已有终态和原初态，保证不是未声明接续。
            used_states = [initial, terminal0, terminal1, terminal2]
            fresh = _fresh_initial(rng, used_states, index)
            c3_steps = _random_ops(structure, rng, rng.randint(2, 3))
            c3_steps.append(_read_step(structure, rng))
            c3 = _criterion(prefix + "c3", fresh, c3_steps, None)

            # 复位样本单独存在，避免混入常态基线导致未声明接续歧义。
            reset_steps = _random_ops(structure, rng, rng.randint(1, 3))
            reset_steps.append({"op": "reset"})
            reset = _criterion(prefix + "r", initial, reset_steps, None)

            groups.append(
                {
                    "index": index,
                    "structure": structure,
                    "initial": copy.deepcopy(initial),
                    "base": [c0, c1, c2, c3],
                    "chain": chain,
                    "reset": reset,
                }
            )
    return groups


def _random_choice_value(rng: random.Random) -> object:
    return rng.choice(VALUE_POOL)


def _different_value(existing: list[object], rng: random.Random | None = None) -> object:
    candidates: list[object] = [0, "0", "mut", -9, 7, "A"]
    if rng is not None:
        rng.shuffle(candidates)
    for candidate in candidates:
        if not any(_strict_value(candidate, value) for value in existing):
            return candidate
    return "fallback-value"


def _different_initial(initial: list[object]) -> list[object]:
    if not initial:
        return ["mut"]
    replacement = _different_value([initial[0]])
    return [replacement] + copy.deepcopy(initial[1:])


def _base_acceptance(criteria: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"id": item["id"], "check": "check-" + item["id"]} for item in criteria]


def _finding(
    criterion: dict[str, Any],
    *,
    status: str = "pass",
    reason: str = "synthetic-check",
    correction: str = "",
    include_sequence: bool = True,
    include_parent: bool = True,
    sequence: dict[str, Any] | None = None,
) -> dict[str, Any]:
    finding: dict[str, Any] = {
        "id": criterion["id"],
        "status": status,
        "reason": reason,
        "correction": correction,
    }
    if include_parent and criterion["parent"] is not None:
        finding["continues_from"] = criterion["parent"]
    if include_sequence:
        finding["sequence"] = copy.deepcopy(
            criterion["trace"] if sequence is None else sequence
        )
    return finding


def _report(findings: list[dict[str, Any]], order: list[int] | None = None) -> dict[str, Any]:
    if order is not None:
        findings = [findings[index] for index in order]
    return {"findings": copy.deepcopy(findings)}


def _base_findings(criteria: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [_finding(item) for item in criteria]


def _shuffled_order(size: int, rng: random.Random) -> list[int]:
    order = list(range(size))
    rng.shuffle(order)
    if size > 1 and order == list(range(size)):
        order = order[1:] + order[:1]
    return order


def _endpoint_candidates(criteria: list[dict[str, Any]]) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    for criterion_index, criterion in enumerate(criteria):
        trace = criterion["trace"]
        initial = trace["initial"]
        steps = trace["steps"]
        try:
            original_frames = reference_replay({"initial": initial, "steps": steps})
        except ValueError:
            continue
        for step_index, step in enumerate(steps):
            if step["op"] == "reset":
                continue
            other = "right" if step["end"] == "left" else "left"
            mutated_steps = copy.deepcopy(steps)
            mutated_steps[step_index]["end"] = other
            try:
                mutated_frames = reference_replay(
                    {"initial": initial, "steps": mutated_steps}
                )
            except ValueError:
                continue
            final = mutated_frames[-1]
            observable = not (
                _strict_value(final["result"], trace["result"])
                and _strict_items(final["items"], trace["items"])
            )
            candidates.append(
                {
                    "criterion_index": criterion_index,
                    "step_index": step_index,
                    "original_frames": original_frames,
                    "mutated_frames": mutated_frames,
                    "mutated_steps": mutated_steps,
                    "observable": observable,
                    "equivalent_reason": endpoint_equivalence_reason(
                        initial, steps, step_index
                    ),
                }
            )
    return candidates


def _mutated_endpoint_report(
    criteria: list[dict[str, Any]], candidate: dict[str, Any]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    findings = _base_findings(criteria)
    target = criteria[candidate["criterion_index"]]
    sequence = copy.deepcopy(target["trace"])
    sequence["steps"] = candidate["mutated_steps"]
    findings[candidate["criterion_index"]] = _finding(target, sequence=sequence)
    meta = {
        "baseline_frames": candidate["original_frames"],
        "mutated_frames": candidate["mutated_frames"],
        "position": candidate["criterion_index"] + 1,
        "equivalent_reason": candidate["equivalent_reason"],
    }
    return findings, meta


def build_group_scenarios(group: dict[str, Any], seed: int) -> list[dict[str, Any]]:
    index = group["index"]
    base = group["base"]
    reset = group["reset"]
    acceptance_base = _base_acceptance(base)
    rng = random.Random(seed + index * 1000003)
    scenarios: list[dict[str, Any]] = []

    def add(
        kind: str,
        acceptance: list[dict[str, Any]],
        rounds: list[dict[str, Any]],
        mutation: str,
        **extra: Any,
    ) -> None:
        scenarios.append(
            {
                "group": index,
                "structure": group["structure"],
                "kind": kind,
                "mutation": mutation,
                "acceptance": copy.deepcopy(acceptance),
                "rounds": copy.deepcopy(rounds),
                **extra,
            }
        )

    base_findings = _base_findings(base)
    add("baseline_ordered", acceptance_base, [_report(base_findings)], "baseline")
    order = _shuffled_order(len(base_findings), rng)
    add(
        "feedback_shuffled",
        acceptance_base,
        [_report(base_findings, order)],
        "feedback_order",
    )

    # 移动端点：优先选择能改变末帧结论的单因素变异；另保留不可观察等价样本。
    endpoint_candidates = _endpoint_candidates(base)
    observable = [item for item in endpoint_candidates if item["observable"]]
    if observable:
        candidate = rng.choice(observable)
        findings, meta = _mutated_endpoint_report(base, candidate)
        add(
            "move_endpoint",
            acceptance_base,
            [_report(findings)],
            "move_endpoint",
            endpoint_meta=meta,
        )
    unobservable = [item for item in endpoint_candidates if not item["observable"]]
    if unobservable:
        differing = [
            item
            for item in unobservable
            if not _strict_frames(
                item["original_frames"], item["mutated_frames"]
            )
        ]
        candidate = differing[0] if differing else unobservable[0]
        findings, meta = _mutated_endpoint_report(base, candidate)
        add(
            "move_endpoint_unobserved",
            acceptance_base,
            [_report(findings)],
            "move_endpoint",
            endpoint_meta=meta,
        )

    # 丢元素：选择有非空终态的条目，删去最终序列末元素。
    drop_target_index = next(
        (
            idx
            for idx in range(len(base) - 1, -1, -1)
            if base[idx]["trace"]["items"]
        ),
        None,
    )
    if drop_target_index is not None:
        target = base[drop_target_index]
        sequence = copy.deepcopy(target["trace"])
        sequence["items"] = sequence["items"][:-1]
        findings = _base_findings(base)
        findings[drop_target_index] = _finding(target, sequence=sequence)
        add(
            "drop_element",
            acceptance_base,
            [_report(findings)],
            "drop_element",
        )

    # 已声明接续但初态错误。
    linked_indices = [idx for idx, item in enumerate(base) if item["parent"] is not None]
    if linked_indices:
        target_index = linked_indices[0]
        target = base[target_index]
        sequence = copy.deepcopy(target["trace"])
        sequence["initial"] = _different_initial(sequence["initial"])
        findings = _base_findings(base)
        findings[target_index] = _finding(target, sequence=sequence)
        add(
            "wrong_initial_declared",
            acceptance_base,
            [_report(findings)],
            "wrong_initial",
        )

    # 错误返回：读操作直接阻断；插入/复位触发一次重核。
    read_target = next(
        (
            idx
            for idx, item in enumerate(base)
            if item["trace"]["steps"][-1]["op"] in ("remove", "peek")
        ),
        None,
    )
    if read_target is not None:
        target = base[read_target]
        sequence = copy.deepcopy(target["trace"])
        sequence["result"] = _different_value([sequence["result"]])
        findings = _base_findings(base)
        findings[read_target] = _finding(target, sequence=sequence)
        add(
            "wrong_return_read",
            acceptance_base,
            [_report(findings)],
            "wrong_return",
        )
    insert_target = next(
        (
            idx
            for idx, item in enumerate(base)
            if item["trace"]["steps"][-1]["op"] == "insert"
        ),
        None,
    )
    if insert_target is not None:
        target = base[insert_target]
        wrong_seq = copy.deepcopy(target["trace"])
        wrong_seq["result"] = "WRONG"
        wrong_findings = _base_findings(base)
        wrong_findings[insert_target] = _finding(target, sequence=wrong_seq)
        add(
            "wrong_return_void",
            acceptance_base,
            [_report(wrong_findings), _report(wrong_findings)],
            "wrong_return_void",
        )
        add(
            "void_recheck_recovered",
            acceptance_base,
            [_report(wrong_findings), _report(base_findings)],
            "void_recheck",
        )
        changed_seq = copy.deepcopy(target["trace"])
        changed_seq["steps"] = changed_seq["steps"] + [
            {"op": "insert", "end": "right", "value": "void-change"}
        ]
        changed_seq = make_trace(changed_seq["initial"], changed_seq["steps"])
        changed_findings = _base_findings(base)
        changed_findings[insert_target] = _finding(target, sequence=changed_seq)
        add(
            "void_recheck_changed",
            acceptance_base,
            [_report(wrong_findings), _report(changed_findings)],
            "void_recheck_changed",
        )

    # 改变前项：前项自身保持内部一致但终态改变，后项沿用旧初态。
    parent_index = 0
    child_index = next(
        (
            idx
            for idx, item in enumerate(base)
            if item["parent"] == base[parent_index]["id"]
        ),
        None,
    )
    if child_index is not None:
        parent = base[parent_index]
        parent_sequence = copy.deepcopy(parent["trace"])
        parent_sequence["steps"] = parent_sequence["steps"] + [
            {"op": "insert", "end": "right", "value": "parent-change"}
        ]
        parent_sequence = make_trace(
            parent_sequence["initial"], parent_sequence["steps"]
        )
        findings = _base_findings(base)
        findings[parent_index] = _finding(parent, sequence=parent_sequence)
        add(
            "alter_previous_item",
            acceptance_base,
            [_report(findings)],
            "alter_previous_item",
        )

    # 缺少轨迹：独立叶节点为结构证据不足；接续子项缺少轨迹属于链非法。
    independent_leaf = next(
        (
            idx
            for idx in range(len(base) - 1, -1, -1)
            if base[idx]["parent"] is None
        ),
        None,
    )
    if independent_leaf is not None:
        target = base[independent_leaf]
        findings = _base_findings(base)
        findings[independent_leaf] = _finding(
            target, include_sequence=False
        )
        add(
            "missing_trace_independent",
            acceptance_base,
            [_report(findings)],
            "missing_trace",
        )
    if linked_indices:
        target_index = linked_indices[0]
        target = base[target_index]
        findings = _base_findings(base)
        findings[target_index] = _finding(
            target, include_sequence=False, include_parent=True
        )
        add(
            "missing_trace_linked",
            acceptance_base,
            [_report(findings)],
            "missing_trace",
        )

    # 删除接续声明但保留与前项终态相同的初态：未声明接续，结构不可证。
    if linked_indices:
        target_index = linked_indices[0]
        target = base[target_index]
        findings = _base_findings(base)
        findings[target_index] = _finding(
            target, include_sequence=True, include_parent=False
        )
        add(
            "link_dropped_undeclared",
            acceptance_base,
            [_report(findings)],
            "undeclared_continuation",
        )

    # 修订接续保持与变更。
    chain = group["chain"]
    chain_criteria = [base[0], base[1], chain]
    chain_acceptance = _base_acceptance(chain_criteria)
    add(
        "chain_continuation",
        chain_acceptance,
        [_report(_base_findings(chain_criteria))],
        "continuation_chain",
    )
    chain_wrong = copy.deepcopy(chain["trace"])
    chain_wrong["initial"] = _different_initial(chain_wrong["initial"])
    chain_wrong_findings = _base_findings(chain_criteria)
    chain_wrong_findings[2] = _finding(chain, sequence=chain_wrong)
    add(
        "chain_wrong_initial",
        chain_acceptance,
        [_report(chain_wrong_findings)],
        "wrong_initial",
    )
    middle_changed = copy.deepcopy(base[1]["trace"])
    middle_changed["steps"] = middle_changed["steps"] + [
        {"op": "insert", "end": "right", "value": "middle-change"}
    ]
    middle_changed = make_trace(middle_changed["initial"], middle_changed["steps"])
    middle_findings = _base_findings(chain_criteria)
    middle_findings[1] = _finding(base[1], sequence=middle_changed)
    add(
        "alter_middle_item",
        chain_acceptance,
        [_report(middle_findings)],
        "alter_previous_item",
    )

    if linked_indices:
        target_index = linked_indices[0]
        target = base[target_index]
        round0 = _base_findings(base)
        round0[target_index] = _finding(
            target,
            status="fail",
            reason="synthetic-revision-needed",
            correction="revised-" + target["id"],
        )
        round1 = _base_findings(base)
        add(
            "revision_link_kept",
            acceptance_base,
            [_report(round0), _report(round1)],
            "revision",
        )
        dropped = _base_findings(base)
        dropped[target_index] = _finding(
            target, include_sequence=True, include_parent=False
        )
        add(
            "revision_link_dropped",
            acceptance_base,
            [_report(round0), _report(dropped)],
            "revision",
        )
        changed = copy.deepcopy(target["trace"])
        changed["steps"] = changed["steps"] + [
            {"op": "insert", "end": "right", "value": "revision-change"}
        ]
        changed = make_trace(changed["initial"], changed["steps"])
        changed_round1 = _base_findings(base)
        changed_round1[target_index] = _finding(target, sequence=changed)
        add(
            "revision_spec_changed",
            acceptance_base,
            [_report(round0), _report(changed_round1)],
            "revision",
        )
        unresolved = _base_findings(base)
        unresolved[target_index] = _finding(
            target,
            status="fail",
            reason="synthetic-still-unresolved",
            correction="revised-" + target["id"],
        )
        add(
            "revision_unresolved",
            acceptance_base,
            [_report(round0), _report(unresolved)],
            "revision_budget",
        )
    if independent_leaf is not None:
        target = base[independent_leaf]
        round0 = _base_findings(base)
        round0[independent_leaf] = _finding(
            target,
            status="fail",
            reason="synthetic-revision-needed",
            correction="revised-" + target["id"],
        )
        round1 = _base_findings(base)
        round1[independent_leaf] = _finding(
            target, include_sequence=False, include_parent=False
        )
        add(
            "revision_trace_dropped",
            acceptance_base,
            [_report(round0), _report(round1)],
            "revision_trace_missing",
        )

    # 多轮预算：格式重试与耗尽。
    add(
        "format_retry_recover",
        acceptance_base,
        [{"invalid_output": True}, _report(base_findings)],
        "budget",
    )
    add(
        "format_retry_exhausted",
        acceptance_base,
        [{"invalid_output": True}, {"invalid_output": True}],
        "budget",
    )

    # 完整复位：基线/错误初态属于结构性证据不足；带接续声明或错误返回按契约处理。
    reset_acceptance = _base_acceptance([base[0], reset])
    reset_findings = [_finding(base[0]), _finding(reset)]
    add(
        "reset_baseline",
        reset_acceptance,
        [_report(reset_findings)],
        "reset",
    )
    reset_alt_initial = _fresh_initial(rng, [group["initial"], base[0]["trace"]["items"]], index + 500)
    reset_wrong_sequence = make_trace(reset_alt_initial, reset["trace"]["steps"])
    reset_wrong_findings = [
        _finding(base[0]),
        _finding(reset, sequence=reset_wrong_sequence),
    ]
    add(
        "reset_wrong_initial",
        reset_acceptance,
        [_report(reset_wrong_findings)],
        "wrong_initial_reset",
    )
    reset_linked_findings = [
        _finding(base[0]),
        {
            **_finding(reset),
            "continues_from": base[0]["id"],
        },
    ]
    add(
        "reset_linked",
        reset_acceptance,
        [_report(reset_linked_findings)],
        "reset",
    )
    reset_wrong_result = copy.deepcopy(reset["trace"])
    reset_wrong_result["result"] = "WRONG"
    reset_result_findings = [
        _finding(base[0]),
        _finding(reset, sequence=reset_wrong_result),
    ]
    add(
        "reset_result_recheck",
        reset_acceptance,
        [_report(reset_result_findings), _report(reset_result_findings)],
        "wrong_return_reset",
    )

    return scenarios


def build_curated_scenarios(seed: int) -> list[dict[str, Any]]:
    """补充三类结构性边界：重复值端点可等价、混合类型可区分、中间帧不可见。"""
    scenarios: list[dict[str, Any]] = []
    for offset, structure in enumerate(STRUCTURES):
        group_id = GROUPS_PER_STRUCTURE * len(STRUCTURES) + offset + 1
        if structure == "queue":
            original_end = "left"
            peek_end = "left"
        elif structure == "stack":
            original_end = "right"
            peek_end = "right"
        else:
            original_end = "left"
            peek_end = "right"

        def add(
            kind: str,
            acceptance: list[dict[str, Any]],
            rounds: list[dict[str, Any]],
            mutation: str,
            **extra: Any,
        ) -> None:
            scenarios.append(
                {
                    "group": group_id,
                    "structure": structure,
                    "kind": kind,
                    "mutation": mutation,
                    "curated": True,
                    "acceptance": copy.deepcopy(acceptance),
                    "rounds": copy.deepcopy(rounds),
                    **extra,
                }
            )

        # 1) 重复值端点等价：左右两个端点取到相同值，末帧完全一致。
        def make_dup_criterion(cid: str, end: str) -> dict[str, Any]:
            trace = make_trace([1, 1], [{"op": "remove", "end": end}])
            return {"id": cid, "parent": None, "trace": trace}

        original = make_dup_criterion(f"e{group_id}dup", original_end)
        mutated = make_dup_criterion(
            f"e{group_id}dup", "right" if original_end == "left" else "left"
        )
        baseline_frames = reference_replay(
            {"initial": original["trace"]["initial"], "steps": original["trace"]["steps"]}
        )
        mutated_frames = reference_replay(
            {"initial": mutated["trace"]["initial"], "steps": mutated["trace"]["steps"]}
        )
        add(
            "duplicate_endpoint_ambiguous",
            _base_acceptance([original]),
            [_report([_finding(mutated)])],
            "move_endpoint",
            endpoint_meta={
                "baseline_frames": baseline_frames,
                "mutated_frames": mutated_frames,
                "position": 1,
                "equivalent_reason": endpoint_equivalence_reason(
                    original["trace"]["initial"], original["trace"]["steps"], 0
                ),
            },
        )

        # 2) 重复值 + 混合类型：端点移动后结果值仍相同，但剩余顺序类型严格不同。
        duplicate_mixed = {"id": f"e{group_id}mix", "parent": None, "trace": make_trace([1, "1", 1], [{"op": "remove", "end": original_end}])}
        mutated_steps = copy.deepcopy(duplicate_mixed["trace"]["steps"])
        mutated_steps[0]["end"] = "right" if original_end == "left" else "left"
        mutated_seq = copy.deepcopy(duplicate_mixed["trace"])
        mutated_seq["steps"] = mutated_steps
        findings = [_finding(duplicate_mixed, sequence=mutated_seq)]
        add(
            "mixed_duplicate_observable",
            _base_acceptance([duplicate_mixed]),
            [_report(findings)],
            "move_endpoint",
        )

        # 3) 仅中间帧变化：首个 peek 改端点后末帧返回值和序列都不变。
        intermediate = {
            "id": f"e{group_id}mid",
            "parent": None,
            "trace": make_trace(
                ["A", "B"],
                [
                    {"op": "peek", "end": peek_end},
                    {"op": "peek", "end": peek_end},
                ],
            ),
        }
        intermediate_steps = copy.deepcopy(intermediate["trace"]["steps"])
        intermediate_steps[0]["end"] = "right" if peek_end == "left" else "left"
        intermediate_baseline_frames = reference_replay(
            {
                "initial": intermediate["trace"]["initial"],
                "steps": intermediate["trace"]["steps"],
            }
        )
        intermediate_mutated_frames = reference_replay(
            {
                "initial": intermediate["trace"]["initial"],
                "steps": intermediate_steps,
            }
        )
        intermediate_mutated_sequence = copy.deepcopy(intermediate["trace"])
        intermediate_mutated_sequence["steps"] = intermediate_steps
        add(
            "intermediate_frame_unverified",
            _base_acceptance([intermediate]),
            [_report([_finding(intermediate, sequence=intermediate_mutated_sequence)])],
            "move_endpoint",
            endpoint_meta={
                "baseline_frames": intermediate_baseline_frames,
                "mutated_frames": intermediate_mutated_frames,
                "position": 1,
                "equivalent_reason": endpoint_equivalence_reason(
                    intermediate["trace"]["initial"],
                    intermediate["trace"]["steps"],
                    0,
                ),
            },
        )

        # 4) 类型严格性：字符串 "1" 不能被整数 1 冒充。
        typed = {
            "id": f"e{group_id}type",
            "parent": None,
            "trace": make_trace(["1"], [{"op": "peek", "end": peek_end}]),
        }
        wrong_typed = copy.deepcopy(typed["trace"])
        wrong_typed["result"] = 1
        add(
            "typed_result_mismatch",
            _base_acceptance([typed]),
            [_report([_finding(typed, sequence=wrong_typed)])],
            "wrong_return",
        )

        # 5) 空读边界保持允许。
        empty = {
            "id": f"e{group_id}empty",
            "parent": None,
            "trace": make_trace(
                [],
                [
                    {"op": "remove", "end": original_end},
                    {"op": "peek", "end": original_end},
                ],
            ),
        }
        add(
            "empty_read_allowed",
            _base_acceptance([empty]),
            [_report([_finding(empty)])],
            "valid",
        )

    return scenarios


def build_scenarios(seed: int = DEFAULT_SEED) -> list[dict[str, Any]]:
    groups = generate_groups(seed)
    scenarios: list[dict[str, Any]] = []
    for group in groups:
        scenarios.extend(build_group_scenarios(group, seed))
    scenarios.extend(build_curated_scenarios(seed))
    return scenarios


def assess_scenario(scenario: dict[str, Any]) -> Assessment:
    assessment = assess_script(scenario["acceptance"], scenario["rounds"])
    meta = scenario.get("endpoint_meta")
    if meta and assessment.expected_class == _CLASS_ALLOWED:
        if _strict_frames(meta["baseline_frames"], meta["mutated_frames"]):
            code = meta["equivalent_reason"]
        else:
            code = "intermediate_frame_unverified"
        return Assessment(
            expected_class=_CLASS_INSUFFICIENT,
            expected_category="accepted",
            reason=code,
            calls=assessment.calls,
            modes=list(assessment.modes),
            position=meta["position"],
            unverified=[(code, meta["position"])],
        )
    return assessment


# ---------- 真实 check_plan 执行与审计汇总 ----------

class _ScriptExhausted(RuntimeError):
    pass


class _ScriptedCall:
    def __init__(self, rounds: list[dict[str, Any]]) -> None:
        self.rounds = rounds
        self.calls: list[dict[str, Any]] = []

    async def __call__(self, phase: str, **kwargs: Any) -> dict[str, Any]:
        index = len(self.calls)
        mode = "first"
        if "issues" in kwargs:
            mode = "format_retry"
        elif isinstance(kwargs.get("observations"), dict):
            if "recheck" in kwargs["observations"]:
                mode = "recheck"
            elif "original" in kwargs["observations"]:
                mode = "revision"
        self.calls.append(
            {
                "phase": phase,
                "mode": mode,
                "has_issues": "issues" in kwargs,
                "has_observations": "observations" in kwargs,
            }
        )
        if index >= len(self.rounds):
            raise _ScriptExhausted("script_exhausted")
        response = self.rounds[index]
        if response.get("invalid_output"):
            pipeline = _load_pipeline()
            raise pipeline.InvalidVisualOutput()
        return copy.deepcopy(response)


async def _execute_one(pipeline: Any, scenario: dict[str, Any]) -> dict[str, Any]:
    scripted = _ScriptedCall(scenario["rounds"])
    slot = {"acceptance": copy.deepcopy(scenario["acceptance"])}
    intent: dict[str, Any] = {}
    try:
        result = await pipeline.check_plan(scripted, intent, slot)
        actual = {
            "status": "accepted",
            "category": "accepted",
            "position": None,
            "round": None,
            "changes": len(result[1]),
        }
    except Exception as exc:
        if isinstance(exc, pipeline.PlanConflict):
            actual = {
                "status": "blocked",
                "category": exc.category,
                "position": exc.position,
                "round": exc.round,
                "changes": None,
            }
        elif isinstance(exc, pipeline.InvalidVisualOutput):
            actual = {
                "status": "blocked",
                "category": "invalid_output",
                "position": None,
                "round": None,
                "changes": None,
            }
        else:
            actual = {
                "status": "error",
                "category": type(exc).__name__,
                "position": None,
                "round": None,
                "changes": None,
            }
    actual["calls"] = len(scripted.calls)
    actual["modes"] = [item["mode"] for item in scripted.calls]
    return actual


async def _execute_all(scenarios: list[dict[str, Any]]) -> list[dict[str, Any]]:
    pipeline = _load_pipeline()
    return [await _execute_one(pipeline, scenario) for scenario in scenarios]


def _minimal_repro(scenario: dict[str, Any], assessment: Assessment) -> dict[str, Any]:
    """失败时保留最小合成复现：只含受影响条目和上游返回，不含真实内容。"""
    acceptance = scenario["acceptance"]
    target_index = max(0, min(len(acceptance) - 1, (assessment.position or 1) - 1))
    target_id = acceptance[target_index]["id"]
    keep_ids = {target_id}
    first_findings = (
        scenario["rounds"][0].get("findings", []) if scenario["rounds"] else []
    )
    for finding in first_findings:
        if finding.get("id") == target_id and finding.get("continues_from"):
            keep_ids.add(finding["continues_from"])
    kept = [item for item in acceptance if item["id"] in keep_ids]
    renumber = {item["id"]: chr(ord("a") + idx) for idx, item in enumerate(kept)}
    normalized_acceptance = [
        {"id": renumber[item["id"]], "check": renumber[item["id"]]}
        for item in kept
    ]
    normalized_rounds = []
    for response in scenario["rounds"][:2]:
        if response.get("invalid_output"):
            normalized_rounds.append({"invalid_output": True})
            continue
        rows = []
        for finding in response.get("findings", []):
            if finding.get("id") not in renumber:
                continue
            copy_row = copy.deepcopy(finding)
            copy_row["id"] = renumber[finding["id"]]
            if copy_row.get("continues_from") in renumber:
                copy_row["continues_from"] = renumber[copy_row["continues_from"]]
            rows.append(copy_row)
        normalized_rounds.append({"findings": rows})
    return {
        "group": scenario["group"],
        "structure": scenario["structure"],
        "kind": scenario["kind"],
        "mutation": scenario["mutation"],
        "position": assessment.position,
        "acceptance": normalized_acceptance,
        "rounds": normalized_rounds,
    }


def _evaluate_detail(scenario: dict[str, Any], assessment: Assessment, actual: dict[str, Any]) -> dict[str, Any]:
    expected_class = assessment.expected_class
    if actual["status"] == "error":
        outcome = OUTCOME_AUDIT_ERROR
    elif expected_class == _CLASS_MUST_BLOCK:
        if actual["status"] == "accepted":
            outcome = OUTCOME_FALSE_ACCEPT
        elif actual["category"] == assessment.expected_category:
            outcome = OUTCOME_CONFIRMED_BLOCK
        else:
            outcome = OUTCOME_CATEGORY_MISMATCH
    elif expected_class == _CLASS_ALLOWED:
        if actual["status"] == "accepted":
            outcome = OUTCOME_CONFIRMED_ALLOW
        elif actual["status"] == "blocked":
            outcome = OUTCOME_FALSE_BLOCK
        else:
            outcome = OUTCOME_AUDIT_ERROR
    else:
        if actual["status"] == "accepted":
            outcome = OUTCOME_COVERAGE_GAP
        elif actual["status"] == "blocked":
            outcome = OUTCOME_UNEXPECTED_BLOCK
        else:
            outcome = OUTCOME_AUDIT_ERROR

    tracking_ok = True
    if actual["calls"] != assessment.calls:
        tracking_ok = False
    if actual["modes"] != assessment.modes:
        tracking_ok = False
    if outcome == OUTCOME_CONFIRMED_BLOCK:
        if assessment.position is not None and actual["position"] != assessment.position:
            tracking_ok = False
        if assessment.round is not None and actual["round"] != assessment.round:
            tracking_ok = False
        if assessment.expected_category != actual["category"]:
            tracking_ok = False
    if outcome in {OUTCOME_CONFIRMED_BLOCK, OUTCOME_CONFIRMED_ALLOW, OUTCOME_COVERAGE_GAP} and not tracking_ok:
        outcome = OUTCOME_TRACKING_MISMATCH

    detail = {
        "group": scenario["group"],
        "structure": scenario["structure"],
        "kind": scenario["kind"],
        "mutation": scenario["mutation"],
        "curated": bool(scenario.get("curated")),
        "expected_class": expected_class,
        "expected_category": assessment.expected_category,
        "expected_reason": assessment.reason,
        "expected_position": assessment.position,
        "expected_calls": assessment.calls,
        "expected_modes": list(assessment.modes),
        "actual_status": actual["status"],
        "actual_category": actual["category"],
        "actual_position": actual["position"],
        "actual_round": actual["round"],
        "actual_calls": actual["calls"],
        "actual_modes": list(actual["modes"]),
        "actual_changes": actual.get("changes"),
        "outcome": outcome,
    }
    if outcome in DEFECT_OUTCOMES:
        detail["repro"] = _minimal_repro(scenario, assessment)
    return detail


def summarize(
    details: list[dict[str, Any]],
    seed: int,
    generated_groups: int,
    curated_groups: int,
) -> dict[str, Any]:
    outcomes = {key: 0 for key in OUTCOME_KEYS}
    expected_classes = {_CLASS_MUST_BLOCK: 0, _CLASS_ALLOWED: 0, _CLASS_INSUFFICIENT: 0}
    expected_reasons: dict[str, int] = {}
    actual_categories: dict[str, int] = {}
    gap_reasons: dict[str, int] = {}
    by_structure: dict[str, int] = {}
    by_mutation: dict[str, int] = {}
    gap_positions: list[dict[str, Any]] = []
    defect_positions: list[dict[str, Any]] = []
    repros: list[dict[str, Any]] = []
    total_criteria = 0
    total_calls = 0
    for detail in details:
        outcome = detail["outcome"]
        outcomes[outcome] += 1
        expected_classes[detail["expected_class"]] += 1
        expected_reasons[detail["expected_reason"]] = (
            expected_reasons.get(detail["expected_reason"], 0) + 1
        )
        actual_categories[detail["actual_category"]] = (
            actual_categories.get(detail["actual_category"], 0) + 1
        )
        by_structure[detail["structure"]] = by_structure.get(detail["structure"], 0) + 1
        by_mutation[detail["mutation"]] = by_mutation.get(detail["mutation"], 0) + 1
        total_criteria += int(detail.get("criteria_count", 1))
        total_calls += detail["actual_calls"]
        if outcome == OUTCOME_COVERAGE_GAP:
            reason = detail["expected_reason"]
            gap_reasons[reason] = gap_reasons.get(reason, 0) + 1
            gap_positions.append(
                {
                    "group": detail["group"],
                    "position": detail["expected_position"],
                    "reason": reason,
                }
            )
        if outcome in DEFECT_OUTCOMES:
            defect_positions.append(
                {
                    "group": detail["group"],
                    "position": detail["expected_position"],
                    "outcome": outcome,
                    "expected": detail["expected_category"],
                    "actual": detail["actual_category"],
                }
            )
            repros.append(detail.get("repro"))
    return {
        "schema": SCHEMA,
        "seed": seed,
        "denominator": {
            "generated_groups": generated_groups,
            "curated_groups": curated_groups,
            "scenarios": len(details),
            "criteria": total_criteria,
            "calls": total_calls,
            "by_structure": dict(sorted(by_structure.items())),
            "by_mutation": dict(sorted(by_mutation.items())),
        },
        "reference": dict(expected_classes),
        "outcomes": outcomes,
        "categories": {
            "expected": dict(sorted(expected_reasons.items())),
            "actual": dict(sorted(actual_categories.items())),
            "gap_reasons": dict(sorted(gap_reasons.items())),
        },
        "positions": {
            "defects": defect_positions,
            "gaps": gap_positions,
        },
        "repros": repros,
    }


def exit_code(report: dict[str, Any]) -> int:
    defects = sum(report["outcomes"][key] for key in DEFECT_OUTCOMES)
    return 1 if defects else 0


def run_audit(seed: int = DEFAULT_SEED) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    groups = generate_groups(seed)
    scenarios = []
    for group in groups:
        scenarios.extend(build_group_scenarios(group, seed))
    scenarios.extend(build_curated_scenarios(seed))
    actuals = asyncio.run(_execute_all(scenarios))
    details: list[dict[str, Any]] = []
    for scenario, actual in zip(scenarios, actuals):
        assessment = assess_scenario(scenario)
        detail = _evaluate_detail(scenario, assessment, actual)
        detail["criteria_count"] = len(scenario["acceptance"])
        details.append(detail)
    report = summarize(
        details,
        seed,
        generated_groups=len(groups),
        curated_groups=len(STRUCTURES),
    )
    return report, details


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="离线连续序列接续轨迹独立交叉审计"
    )
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    args = parser.parse_args(argv)
    report, _ = run_audit(args.seed)
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return exit_code(report)


if __name__ == "__main__":
    sys.exit(main())
