"""在模型委托前投影本轮实际可用的回合上下文。"""
from __future__ import annotations

import json
import re
from typing import Any

from app.services.learning_interactive_examples import spoken_change
from app.services.learning_tool_topics import topic_from_message
from app.services.teaching_runtime.context_budget import estimate_tokens
from app.services.teaching_runtime.p4.state import TeachingState
from app.services.learning_method_visuals import method_example_parameters
from app.services.tool_specs import TOOL_SPECS

VERSION = "workbench-context/1.0.0"
REFERENCE_REQUEST = re.compile(
    r"刚才|上一步|上一轮|之前|原(?:图|题|算例|数组)|同一|沿用|这个|那[个张道]|^为什么|^怎么|^再|^继续|^如果"
)
REFERENCE_TYPES = {"simulate_example", "demonstrate_method", "demonstrate_process", "example_comparison", "licensed_example"}
_PARAMETERS = (
    "algorithm", "values", "edges", "weighted_edges", "start", "target_vertex", "neighbor_order", "path_method",
    "floyd_view", "directed", "pivot_index", "partition_scheme", "capacity", "operations", "stack_operations",
    "weights", "target", "pattern", "root", "children", "tree_variant", "payload",
)
_DYNAMIC_KEYS = re.compile(r"^[a-zA-Z0-9\u4e00-\u9fff_-]{1,32}$")
_SAFE_PAYLOAD_KEYS = {"lists", "queries", "commands", "keys", "rows", "columns"}
_PRIVATE_KEYS = {"answer", "expected", "expected_answer", "correct", "solution", "explanation", "prediction"}


def _small_value(value: Any, depth: int = 0) -> Any:
    if type(value) in {bool, int, float}:
        return value
    if isinstance(value, str):
        return value[:64]
    if depth < 3 and isinstance(value, (list, tuple)):
        return [_small_value(item, depth + 1) for item in value[:12]]
    if depth < 3 and isinstance(value, dict):
        return {key: _small_value(item, depth + 1) for key, item in list(value.items())[:12]
                if isinstance(key, str) and _DYNAMIC_KEYS.fullmatch(key) and key.casefold() not in _PRIVATE_KEYS}
    return None


def public_parameters(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        return {}
    fields = {key: _small_value(data[key]) for key in _PARAMETERS if data.get(key) is not None and key != "payload"}
    if isinstance(payload := data.get("payload"), dict):
        fields["payload"] = {key: _small_value(item) for key, item in payload.items() if key in _SAFE_PAYLOAD_KEYS}
    return fields


def public_wait(data: Any, kind: str | None = None) -> dict[str, Any]:
    """只投影学生可见的等待问题和输入格式。"""
    if not isinstance(data, dict) or not (data or kind):
        return {}
    result = {key: str(data[key])[:limit] for key, limit in (
        ("prompt", 180), ("capability", 32), ("input_mode", 32),
    ) if data.get(key)}
    if kind or data.get("kind"):
        result["kind"] = str(kind or data["kind"])[:32]
    if isinstance(fields := data.get("expected_fields"), list):
        result["expected_fields"] = [key[:40] for key in fields[:6] if isinstance(key, str)]
    if isinstance(data.get("options"), list):
        result["option_count"] = len(data["options"])
    if isinstance(data.get("allow_free_text"), bool):
        result["allow_free_text"] = data["allow_free_text"]
    return result


def _references(rows, teaching: TeachingState, message: str):
    target = topic_from_message(message).get("algorithm") or teaching.topic.get("algorithm")
    for row in rows:
        scope = ((row.input or {}).get("task_context") or {})
        if (scope.get("run_id") or None) != teaching.run_id:
            continue
        if teaching.run_id and teaching.section_uid and scope.get("section_uid") != teaching.section_uid:
            continue
        for artifact in reversed((row.result or {}).get("artifacts") or []):
            if artifact.get("type") not in REFERENCE_TYPES or artifact.get("status") not in {"validated", "draft"}:
                continue
            data = artifact.get("data") or {}
            parameters = {}
            if artifact.get("status") == "validated":
                parameters = data.get("parameters") or (
                    method_example_parameters(data) if artifact["type"] == "demonstrate_method" else {}
                )
            algorithm = parameters.get("algorithm") or data.get("algorithm")
            if target and algorithm and target != algorithm and {target, algorithm} != {"bfs", "dfs"}:
                continue
            yield row, artifact, data, parameters


def example_reference(rows, teaching: TeachingState, message: str) -> tuple[dict, str]:
    """只用已校验的演示输入恢复执行；草稿只供模型理解引用。"""
    for _, artifact, data, parameters in _references(rows, teaching, message):
        if artifact.get("status") == "validated" and artifact["type"] in {"simulate_example", "demonstrate_method"}:
            presentation = data.get("presentation") or ("process" if data.get("process_steps") else data.get("diagram_type"))
            return parameters, str(presentation or "")
    return {}, ""


def public_reference(rows, teaching: TeachingState, message: str) -> dict[str, Any]:
    if not REFERENCE_REQUEST.search(message):
        return {}
    for row, artifact, data, parameters in _references(rows, teaching, message):
        reference = {"turn_id": row.id, "artifact_id": artifact.get("artifact_id"), "kind": artifact["type"],
                     "status": artifact["status"]}
        if parameters := public_parameters(parameters):
            reference["parameters"] = parameters
        if method := data.get("method") or parameters.get("algorithm") or data.get("algorithm"):
            reference["method"] = str(method)[:40]
        if presentation := data.get("presentation") or data.get("diagram_type"):
            reference["presentation"] = str(presentation)[:24]
        if (artifact["type"] == "simulate_example" and artifact["status"] == "validated"
                and parameters.get("algorithm") == "merge_sort_full" and presentation == "process"):
            split = next((frame for frame in data.get("process_steps", []) if frame.get("phase") == "split"), None)
            if split:
                reference["first_split"] = {side: _small_value(split[side]) for side in ("left", "right")}
        return reference
    return {}


def _evidence_details(data: dict, section_uid: str | None, method: str | None) -> dict:
    for item in data.get("diagnostics") or []:
        if not isinstance(item, dict) or not (section_uid and item.get("section_uid") == section_uid):
            continue
        latest = item.get("latest") or {}
        return {key: _small_value(value) for key, value in {
            "skill": item.get("label"), "status": item.get("status"), "assisted": latest.get("assisted"),
            "difference": latest.get("difference"), "independent_shapes": item.get("independent_shapes"),
        }.items() if value is not None}
    for fact in data.get("facts") or []:
        if not isinstance(fact, dict) or not (
            (method and fact.get("method") == method)
            or (section_uid and fact.get("ref") == f"section:{section_uid}")
        ):
            continue
        return {key: _small_value(fact[key]) for key in ("kind", "label", "count") if fact.get(key) is not None}
    return {}


def _knowledge(teaching: TeachingState, section_uid: str | None) -> list[dict]:
    result = []
    for evidence in reversed(teaching.evidence):
        if not evidence.visible_to_model or (evidence.run_id and evidence.run_id != teaching.run_id):
            continue
        if evidence.section_uid and evidence.section_uid != section_uid:
            continue
        if not (evidence.kind.startswith("learner.") or evidence.kind in {"submitted_attempt", "practice_feedback", "read_learning_memory"}):
            continue
        row = {"ref": evidence.id, "kind": evidence.kind, "summary": evidence.summary[:120],
               "certainty": "observation" if evidence.kind in {"learner.observation", "practice_feedback"} else "recorded"}
        if detail := _evidence_details(evidence.data, section_uid, teaching.topic.get("method")):
            row["detail"] = detail
        result.append(row)
        if len(result) >= 2:
            break
    return result


def _progress(state: dict, observation: dict, protected: bool) -> dict:
    progress = {"attempts": list(state.get("tool_activity") or [])[-3:]}
    pending = state.get("pending_actions") or []
    if pending:
        progress["remaining_actions"] = [
            {key: item[key] for key in ("step_id", "capability", "method") if item.get(key) is not None}
            for item in pending[:3]
        ]
    if observation.get("kind") in {"tool", "tool_error", "demo_mismatch", "expert", "practice_feedback"}:
        result = state.get("tool_result") or {}
        if observation.get("kind") in {"tool_error", "demo_mismatch"}:
            status = "failed"
        elif result.get("sources") and result.get("online_status") in {"empty", "unavailable", "disabled"}:
            status = "partial"
        elif result.get("found") is False or result.get("online_status") in {"empty", "unavailable", "disabled"}:
            status = "unavailable" if result.get("online_status") == "unavailable" else "empty"
        else:
            status = "ready"
        outcome = {"status": status, "kind": observation["kind"]}
        if not protected:
            outcome.update({key: _small_value(observation.get(key, result.get(key)))
                            for key in ("artifact_id", "algorithm", "source_count", "online_status", "fields")
                            if observation.get(key, result.get(key)) is not None})
        progress["last_result"] = outcome
    return {key: value for key, value in progress.items() if value}


def build_turn_context(
    *, state: dict, teaching: TeachingState, turn_input: dict, message: str, reference: dict,
    phase: str, observation: dict, remaining: dict, protected: bool,
    personalization: bool = False, section_uid: str | None = None,
) -> dict:
    action = state.get("current_action") or {}
    raw = str(action.get("source_message") or turn_input.get("message") or message)
    intent: dict[str, Any] = {"source": "student_message"}
    if raw != message:
        intent["original"] = raw[:320]
    if method := topic_from_message(raw).get("method"):
        intent["mentioned_method"] = method
    if teaching.topic:
        intent["prior_scope"] = {key: teaching.topic[key] for key in ("section_code", "method", "algorithm")
                                  if teaching.topic.get(key)}
    if action:
        intent["proposal"] = {key: _small_value(action[key]) for key in (
            "step_id", "capability", "method", "reuse_example", "hints_only",
        ) if action.get(key) is not None}
        intent["proposal_source"] = str(state.get("capability_source") or "runtime")[:24]
    context: dict[str, Any] = {"version": VERSION, "phase": phase, "intent": intent}
    if focus := turn_input.get("visual_focus"):
        allowed = ("base_turn_id", "artifact_id", "frame_id", "entity_ids", "graph_name",
                   "node_id", "node_name", "artifact_type", "algorithm")
        context["focus"] = {key: _small_value(focus[key]) for key in allowed
                            if isinstance(focus, dict) and focus.get(key) is not None}
    resume = state.get("resume") or {}
    wait = public_wait(resume.get("wait_payload") or turn_input.get("wait_payload"), turn_input.get("wait_kind"))
    if wait:
        wait["transition"] = "resume" if resume else "new_request"
        context["wait"] = wait
    if reference and not protected:
        reference = dict(reference)
        before = reference.get("parameters") or {}
        context["reference"] = reference
        changes = spoken_change(raw, before, comparison_only=False) if before else {}
        if changes:
            context["requested_changes"] = public_parameters(changes)
        if before and observation.get("kind") == "tool" and observation.get("name") == "simulate_example" and observation.get("ok") is True:
            actual = public_parameters(observation.get("arguments"))
            context["applied_changes"] = {key: value for key, value in actual.items() if value != before.get(key)}
        elif before and (planned := public_parameters((state.get("demo_expectation") or {}).get("parameters"))):
            context["planned_changes"] = {key: value for key, value in planned.items() if value != before.get(key)}
    if progress := _progress(state, observation, protected):
        context["progress"] = progress
    if personalization and not protected:
        if evidence := _knowledge(teaching, section_uid):
            context["learning_evidence"] = evidence
    if phase == "route":
        context["remaining"] = {key: remaining.get(key, 0) for key in ("model_calls", "tool_calls", "steps")}
    return context


def add_tool_outcomes(context: dict, actions: list[dict]) -> None:
    if actions:
        context["tool_outcomes"] = [
            {"name": name, "delivers": TOOL_SPECS[name].catalog_description[:72], "timeout_s": TOOL_SPECS[name].timeout_seconds}
            for action in actions if (name := action.get("name")) in TOOL_SPECS
        ][:8]


def bound_turn_context(context: dict, *, max_tokens: int = 640) -> dict:
    """附加投影超限时优先保留学生原话、等待和可核实的引用。"""
    result = {key: value for key, value in context.items() if value not in (None, {}, [])}
    dropped = []
    def fits() -> bool:
        serialized = json.dumps({**result, **({"dropped": dropped} if dropped else {})},
                                ensure_ascii=False, separators=(",", ":"))
        return estimate_tokens(serialized) <= max_tokens and len(serialized.encode()) <= 3000

    for path in ("tool_outcomes", "learning_evidence", "progress.attempts", "planned_changes", "applied_changes", "reference.parameters",
                 "progress.remaining_actions", "requested_changes", "reference", "progress", "intent.prior_scope",
                 "wait.prompt", "intent.original"):
        if fits():
            break
        parent, _, key = path.rpartition(".")
        if (container := result.get(parent) if parent else result) and key in container:
            container = dict(container)
            container.pop(key)
            if parent:
                result[parent] = container
            else:
                result = container
            dropped.append(path)
    if dropped:
        result["dropped"] = dropped
    return result
