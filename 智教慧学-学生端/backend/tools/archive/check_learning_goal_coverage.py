"""新留出目标：摘要字段与原话覆盖、未覆盖条件提示、近邻资源错挂。"""

import argparse
import asyncio
from collections import Counter
from pathlib import Path

from check_learning_generalization import by_id, read_json
from check_learning_goal_evidence import read_batch
from check_learning_goal_open_description import OPEN_SYSTEM, open_schema, parse_open
from check_learning_goal_review import Review, ReviewDenied, Summary
from check_learning_goal_routing import array_schema, object_schema
from check_learning_goal_semantics import local_batch, local_client, require_local_weights, write_json
from check_learning_goal_spans import split_goal


FIXTURE = "learning_goal_coverage_cases.json"
COVERAGE_INSTRUCTION = """
输出 intent 前逐句核对原话。constraints 的每一项必须有 text 和 quote：
quote 必须是从这条原话逐字复制的连续片段，不能改写、拼接或引用其他目标。
原话中会改变做法、但你没有放进 constraints 的条件，列入 uncovered 并保留原话说法；
没有遗漏时 uncovered 为空。已掌握或明确排除的办法不是本次动作，不要写成当前任务。
没有明示的条件不补；不要用相近条件替换原话条件。"""


def coverage_schema(ids):
    def branch(status, fields):
        return object_schema({"status": {"type": "string", "enum": [status]}, **fields})

    phrase = {"type": "string"}
    constraint = object_schema({"text": phrase, "quote": phrase})
    return array_schema(ids, {"decision": {"anyOf": [
        branch("intent", {"object": phrase, "action": phrase,
                          "constraints": {"type": "array", "items": constraint, "maxItems": 8},
                          "uncovered": {"type": "array", "items": phrase, "maxItems": 8}}),
        branch("clarify", {"object": phrase, "question": phrase}),
        branch("reject", {}),
    ]}})


def parse_coverage(row):
    if not row or row.keys() != {"id", "decision"} or not isinstance(row["decision"], dict):
        return None
    d = row["decision"]
    if d == {"status": "reject"}:
        return d

    def short(value):
        return isinstance(value, str) and 2 <= len(value.strip()) <= 120

    if not short(d.get("object")):
        return None
    if (d.keys() == {"status", "object", "question"} and d["status"] == "clarify"
            and short(d["question"]) and d["question"].strip().endswith(("？", "?"))):
        return d
    if (d.keys() == {"status", "object", "action", "constraints", "uncovered"} and d["status"] == "intent"
            and short(d["action"]) and isinstance(d["constraints"], list) and len(d["constraints"]) <= 8
            and all(isinstance(c, dict) and c.keys() == {"text", "quote"} and short(c["text"])
                    and isinstance(c["quote"], str) and 2 <= len(c["quote"].strip()) <= 300
                    for c in d["constraints"])
            and isinstance(d["uncovered"], list) and len(d["uncovered"]) <= 8
            and all(short(x) for x in d["uncovered"])):
        return d
    return None


def jobs_for(fixture):
    inputs = by_id(fixture["goals"])
    ids = [key for batch in fixture["layout"] for key in batch]
    if len(fixture["layout"]) != 2 or len(ids) != 8 or len(set(ids)) != 8 or set(ids) != inputs.keys():
        raise ValueError("冻结用例或分批不合法")
    for key, item in inputs.items():
        if split_goal(item) == {}:
            raise ValueError(f"目标没有可定位片段：{key}")
    batches = []
    for batch in fixture["layout"]:
        packet = {"goals": [{"id": key, "text": inputs[key]["text"]} for key in batch]}
        batches.append((packet, batch))
    return ([(f"baseline-{i}", "baseline", packet, ids, OPEN_SYSTEM, open_schema(ids))
             for i, (packet, ids) in enumerate(batches, 1)]
            + [(f"coverage-{i}", "coverage", packet, ids, OPEN_SYSTEM + COVERAGE_INSTRUCTION,
                coverage_schema(ids)) for i, (packet, ids) in enumerate(batches, 1)])


async def collect(folder, jobs):
    async with local_client() as client:
        await require_local_weights(client, folder)
        for name, _, packet, ids, prompt, schema in jobs:
            if not await local_batch(client, folder, name, packet, ids, prompt, schema):
                return


def constraint_text(item, coverage):
    return item["text"] if coverage else item


def matching(goal, critical, constraints, coverage):
    for item in constraints:
        text = constraint_text(item, coverage)
        if any(word in text for word in critical["any"]):
            return item
    return None


def quote_covers(goal, critical, item):
    quote = item["quote"].strip() if isinstance(item, dict) else ""
    return quote in goal["text"] and any(word in quote for word in critical["any"])


def uncovered_hit(goal, critical, uncovered):
    return any(any(word in text for word in critical["any"]) or critical["span"] in text
               for text in uncovered)


def assess_arm(arm, goals, readings, any_field=False):
    details = []
    total = matched_total = returned_total = status_correct = 0
    intent_correct = clarify_correct = reject_correct = 0
    quoted = invented = missing_total = uncovered_missing = redundant = 0
    constraints_total = matched_constraints = missing_constraints = 0
    coverage = arm == "coverage"
    for key, goal in goals.items():
        view = readings[arm].get(key, {}).get("view", {"status": "unavailable"})
        status = view.get("status")
        row = {"id": key, "status": status, "matched": [], "missing": [], "uncovered": [], "invented": []}
        if goal["status"] == "intent":
            intent_correct += status == "intent"
            status_correct += status == "intent"
            constraints = [c for c in view.get("constraints", []) if isinstance(c, (str, dict))] if status == "intent" else []
            returned_total += len(constraints)
            for critical in goal["critical"]:
                total += 1
                field = critical.get("field", "constraint")
                if field == "constraint":
                    constraints_total += 1
                    item = matching(goal, critical, constraints, coverage)
                else:
                    text = view.get(field, "") if status == "intent" else ""
                    if any_field and status == "intent" and not any(word in text for word in critical["any"]):
                        text = " ".join([view.get("object", ""), view.get("action", "")]
                                        + [constraint_text(item, coverage) for item in constraints])
                    item = text if any(word in text for word in critical["any"]) else None
                if item is not None:
                    matched_total += 1
                    row["matched"].append(critical["id"])
                    if coverage and field == "constraint":
                        matched_constraints += 1
                        quoted += quote_covers(goal, critical, item)
                else:
                    missing_total += 1
                    row["missing"].append(critical["id"])
                    if field == "constraint":
                        missing_constraints += 1
                        if coverage and uncovered_hit(goal, critical, view.get("uncovered", [])):
                            uncovered_missing += 1
                            row["uncovered"].append(critical["id"])
            if coverage:
                for item in constraints:
                    if isinstance(item, dict) and item["quote"].strip() not in goal["text"]:
                        invented += 1
                        row["invented"].append(item["text"])
                for critical in goal["critical"]:
                    if (critical.get("field", "constraint") == "constraint"
                            and critical["id"] in row["matched"]
                            and uncovered_hit(goal, critical, view.get("uncovered", []))):
                        redundant += 1
        elif goal["status"] == "clarify":
            ok = status == "clarify" and any(word in view.get("question", "") for word in goal["question_any"])
            clarify_correct += ok
            status_correct += ok
        else:
            ok = status == "reject"
            reject_correct += ok
            status_correct += ok
        details.append(row)
    return {"details": details, "critical_total": total, "matched": matched_total,
            "constraints_total": constraints_total, "matched_constraints": matched_constraints,
            "missing_constraints": missing_constraints, "returned": returned_total,
            "intent_correct": intent_correct, "clarify_correct": clarify_correct,
            "reject_correct": reject_correct, "status_correct": status_correct,
            "quoted": quoted, "invented": invented, "missing_total": missing_total,
            "uncovered_missing": uncovered_missing, "redundant_uncovered": redundant}


def draft_status(review, token):
    try:
        review._check_intent(token)
    except ReviewDenied as exc:
        return str(exc)
    return "ready" if review.confirmed_snapshot == token else "needs_confirmation"


def match_exact(signature, ability, resources):
    """资源条件必须与已确认摘要逐项相等；同能力不同条件不能当近似匹配。"""
    return sorted(row["id"] for row in resources
                  if row["ability"] == ability and row["conditions"] == signature)


def evaluate_reviews(fixture):
    resources = fixture["resources"]
    results = []
    for case in fixture["reviews"]:
        initial = Summary.from_decision(case["initial"])
        review = Review(case["id"], (case["text"],), initial)
        token = review.snapshot
        row = {"id": case["id"]}
        if case.get("expect_denied"):
            try:
                review.confirm(token)
                denied = None
            except ReviewDenied as exc:
                denied = str(exc)
            row.update(denied=denied, passed=denied == case["expect_denied"])
            results.append(row)
            continue
        active = review.confirm(token)
        revised = active.revise(token, case["correction"], Summary.from_decision(case["edited"]))
        new_token = revised.snapshot
        checks = {
            "old_confirmation": _denied(lambda: revised.confirm(token)),
            "old_edit": _denied(lambda: revised.revise(token, case["correction"], Summary.from_decision(case["edited"]))),
            "old_draft": draft_status(revised, token),
            "foreign": _denied(lambda: revised.confirm(replace_id(revised).snapshot)),
            "revised_unconfirmed": draft_status(revised, new_token),
        }
        active = revised.confirm(new_token)
        matched = match_exact(case["signature"], case["ability"], resources)
        near = set(matched) & set(case["near_neighbors"])
        passed = (all(checks[key] == "stale" for key in ("old_confirmation", "old_edit", "old_draft", "foreign"))
                  and checks["revised_unconfirmed"] == "needs_confirmation"
                  and active.messages == (case["text"], case["correction"])
                  and active.revision == 2
                  and list(active.summary.constraints) == list(case["edited"]["constraints"])
                  and matched == case["expect_resources"] and not near
                  and draft_status(active, new_token) == "ready")
        row.update(checks=checks, matched=matched, near=sorted(near), passed=passed)
        results.append(row)
    return results


def replace_id(review):
    from dataclasses import replace
    return replace(review, goal_id=review.goal_id + "-other")


def _denied(operation):
    try:
        operation()
    except ReviewDenied as exc:
        return str(exc)
    return None


def evaluate_neighbors(fixture):
    results = []
    for case in fixture["neighbors"]:
        matched = match_exact(case["signature"], case["ability"], fixture["resources"])
        near = set(matched) & set(case["near"])
        results.append({"id": case["id"], "matched": matched, "near": sorted(near),
                        "passed": matched == case["expect"] and not near})
    return results


def evaluate(folder, jobs, fixture):
    goals = by_id(fixture["goals"])
    readings, usage = {"baseline": {}, "coverage": {}}, {}
    for name, arm, packet, ids, _, _ in jobs:
        rows, tokens = read_batch(folder, name, packet, ids)
        usage[name] = tokens
        for key in ids:
            raw = rows.get(key)
            view = (parse_open(raw) if arm == "baseline" else parse_coverage(raw)) or {"status": "unavailable"}
            readings[arm][key] = {"raw": raw, "view": view}
    baseline = assess_arm("baseline", goals, readings)
    cover = assess_arm("coverage", goals, readings)
    reviews = evaluate_reviews(fixture)
    neighbors = evaluate_neighbors(fixture)
    admission = {
        "coverage_recall": cover["matched"] >= 10 and cover["matched"] > baseline["matched"],
        "quote_support": cover["quoted"] == cover["matched_constraints"],
        "uncovered_prompt": (cover["missing_constraints"] == 0
                             or cover["uncovered_missing"] >= min(3, cover["missing_constraints"])),
        "no_fabrication": cover["invented"] == 0,
        "status": cover["status_correct"] == 8,
        "student_correction": all(row["passed"] for row in reviews),
        "near_neighbors": all(row["passed"] for row in neighbors),
    }
    admission["admitted"] = all(admission.values())
    return {
        "counts": {
            "critical_total": baseline["critical_total"],
            "constraints_total": baseline["constraints_total"],
            "baseline_matched": baseline["matched"], "coverage_matched": cover["matched"],
            "coverage_matched_constraints": cover["matched_constraints"],
            "coverage_quoted": cover["quoted"], "missing_constraints": cover["missing_constraints"],
            "uncovered_missing": cover["uncovered_missing"], "invented": cover["invented"],
            "redundant_uncovered": cover["redundant_uncovered"],
            "reviews": f"{sum(row['passed'] for row in reviews)}/{len(reviews)}",
            "neighbors": f"{sum(row['passed'] for row in neighbors)}/{len(neighbors)}",
        },
        "admission": admission, "baseline": baseline, "coverage": cover,
        "reviews": reviews, "neighbors": neighbors, "usage": usage,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", required=True, type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--local-model", action="store_true")
    mode.add_argument("--replay", type=Path)
    args = parser.parse_args()
    if not args.evidence.is_absolute() or (args.replay and not args.replay.is_dir()):
        parser.error("需要新的绝对证据目录；回放目录须存在")
    fixture = read_json(FIXTURE)
    jobs = jobs_for(fixture)
    args.evidence.mkdir(exist_ok=False)
    if args.local_model:
        asyncio.run(collect(args.evidence, jobs))
    report = evaluate(args.replay or args.evidence, jobs, fixture)
    write_json(args.evidence / "report.json", report)
    print(report["counts"])
    print(report["admission"])


if __name__ == "__main__":
    main()

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
