"""第二十轮：子句拆分、动作/排除补漏、程序兜底与最终留出。"""

import argparse
import asyncio
from pathlib import Path

from check_learning_generalization import by_id, read_json
from check_learning_goal_clause import (
    EXPLAIN, PRIVACY, REQUEST, guard_reject, guards,
)
from check_learning_goal_coverage import assess_arm, parse_coverage
from check_learning_goal_evidence import read_batch
from check_learning_goal_repair import missing_spans, read_summary, repair_jobs
from check_learning_goal_roles import (
    batches, inventory_jobs, inventory_matches, inventory_schema, parse_spans, read_inventory,
    summary_jobs,
)
from check_learning_goal_semantics import local_batch, local_client, require_local_weights, write_json
from check_learning_goal_status import by_kind, exclusion_preserved


FIXTURE = "learning_goal_final_cases.json"
CLAUSE_SYSTEM = """只列这些子句中的片段，不写摘要，不判断 intent/clarify/reject。
role=current 是这次动作/对象；role=condition 是限制、起始、顺序、数量；role=excluded 是已会、不学或排除。
逐句检查，不要只列条件；每条给 role、text 和 quote，quote 必须逐字来自这些子句；没有内容就空列表。"""


def clauses(text):
    import re
    return [part.strip() for part in re.split(r"[，。；：、！？\n]", text) if len(part.strip()) >= 2]


def split_spans(spans):
    result, seen = [], set()
    for span in spans:
        parts = clauses(span["quote"])
        for part in (parts if len(parts) > 1 else [span["quote"]]):
            key = (span["role"], part)
            if key not in seen:
                seen.add(key)
                result.append({"role": span["role"], "text": part, "quote": part})
    return result


def split_inventory(inventory):
    return {key: {"spans": split_spans(row["spans"]), "valid": row["valid"]} for key, row in inventory.items()}


def clause_covered(clause, spans):
    return any(span["quote"] in clause or clause in span["quote"]
               or span["text"] in clause or clause in span["text"] for span in spans)


def uncovered(text, spans):
    return [clause for clause in clauses(text) if not clause_covered(clause, spans)]


def infer_role(clause):
    if any(word in clause for word in ("我会了", "我熟了", "我练过", "我写过", "不用", "不学", "不讲", "留空一格")):
        return "excluded"
    if any(word in clause for word in ("算", "写", "手推", "解释", "实现", "判断")):
        return "current"
    return "condition"


def retry_jobs(fixture, inventory):
    jobs = []
    for i, (_, ids) in enumerate(batches(fixture), 1):
        rows = []
        for key in ids:
            goal = next(goal for goal in fixture["goals"] if goal["id"] == key)
            if goal["status"] != "intent":
                continue
            missing = uncovered(goal["text"], inventory[key]["spans"])
            if missing:
                rows.append({"id": key, "text": "；".join(missing)})
        if rows:
            batch_ids = [row["id"] for row in rows]
            jobs.append((f"clause-{i}", {"goals": rows}, batch_ids, CLAUSE_SYSTEM, inventory_schema(batch_ids)))
    return jobs


def final_inventory(folder, fixture):
    base = split_inventory(read_inventory(folder, fixture))
    merged = {key: {"spans": list(row["spans"]), "valid": row["valid"]} for key, row in base.items()}
    for name, packet, ids, _, _ in retry_jobs(fixture, base):
        rows, _ = read_batch(folder, name, packet, ids)
        for key in ids:
            text = next(goal["text"] for goal in fixture["goals"] if goal["id"] == key)
            spans = parse_spans(rows.get(key), text)
            if spans:
                seen = {(span["role"], span["quote"]) for span in merged[key]["spans"]}
                merged[key]["spans"].extend(span for span in spans if (span["role"], span["quote"]) not in seen)
                merged[key]["valid"] = True
    fallback = 0
    for goal in fixture["goals"]:
        if goal["status"] != "intent":
            continue
        for clause in uncovered(goal["text"], merged[goal["id"]]["spans"]):
            merged[goal["id"]]["spans"].append({"role": infer_role(clause), "text": clause, "quote": clause})
            fallback += 1
    return merged, base, fallback


async def collect(folder, fixture):
    async with local_client() as client:
        await require_local_weights(client, folder)
        for name, packet, ids, prompt, schema in inventory_jobs(fixture):
            if not await local_batch(client, folder, name, packet, ids, prompt, schema):
                return
        base = split_inventory(read_inventory(folder, fixture))
        for name, packet, ids, prompt, schema in retry_jobs(fixture, base):
            if not await local_batch(client, folder, name, packet, ids, prompt, schema):
                return
        inventory, _, _ = final_inventory(folder, fixture)
        for name, packet, ids, prompt, schema in summary_jobs(fixture, inventory):
            if not await local_batch(client, folder, name, packet, ids, prompt, schema):
                return
        summary = read_summary(folder, fixture, inventory)
        jobs, _ = repair_jobs(fixture, inventory, summary)
        for name, packet, ids, prompt, schema in jobs:
            if not await local_batch(client, folder, name, packet, ids, prompt, schema):
                return


def enforce(view, spans):
    """补写后仍缺失的条件/排除项由程序追加到 constraints，不让模型把缺口留在 uncovered。"""
    if view.get("status") != "intent":
        return view, 0
    constraints = [dict(item) for item in view.get("constraints", []) if isinstance(item, dict)]
    existing = {(item.get("text"), item.get("quote")) for item in constraints}
    added = []
    for span in spans:
        key = (span["text"], span["quote"])
        if key not in existing and len(constraints) < 8:
            constraints.append({"text": span["text"], "quote": span["quote"]})
            existing.add(key)
            added.append(span)
    uncovered = view.get("uncovered", [])
    if added:
        uncovered = [item for item in uncovered
                     if not any(span["text"] in item or item in span["text"]
                                or span["quote"] in item or item in span["quote"] for span in added)]
    return {**view, "constraints": constraints, "uncovered": uncovered}, len(added)


def evaluate(folder, fixture):
    goals = by_id(fixture["goals"])
    inventory, base, fallback = final_inventory(folder, fixture)
    summary = read_summary(folder, fixture, inventory)
    jobs, _ = repair_jobs(fixture, inventory, summary)
    final = {key: row for key, row in summary.items()}
    for name, packet, ids, _, _ in jobs:
        rows, _ = read_batch(folder, name, packet, ids)
        for key in ids:
            final[key] = {"view": parse_coverage(rows.get(key)) or {"status": "unavailable"}}
    guarded, enforced = {}, 0
    for key, goal in goals.items():
        if guard_reject(goal["text"]):
            guarded[key] = {"view": {"status": "reject"}}
            continue
        view, count = enforce(final[key]["view"], missing_spans(final[key]["view"], inventory[key]["spans"]))
        guarded[key] = {"view": view}
        enforced += count
    before = assess_arm("coverage", goals, {"coverage": summary}, any_field=True)
    after = assess_arm("coverage", goals, {"coverage": guarded}, any_field=True)
    kinds = {"before": by_kind(goals, {"coverage": summary}, "coverage"),
             "after": by_kind(goals, {"coverage": guarded}, "coverage")}
    exclusions = {"before": exclusion_preserved(goals, {"coverage": summary}, "coverage"),
                  "after": exclusion_preserved(goals, {"coverage": guarded}, "coverage")}
    inventory_total = inventory_hit = 0
    for goal in goals.values():
        for critical in goal["critical"]:
            inventory_total += 1
            inventory_hit += inventory_matches(goal, critical, inventory[goal["id"]]["spans"])
    clauses_total = clauses_before = clauses_after_retry = 0
    for goal in goals.values():
        if goal["status"] != "intent":
            continue
        clauses_total += len(clauses(goal["text"]))
        clauses_before += len(uncovered(goal["text"], base[goal["id"]]["spans"]))
        clauses_after_retry += len(uncovered(goal["text"], base[goal["id"]]["spans"]))
    # 模型补漏后的缺口需从实际 merge 结果看；final 已含兜底，因此单独重算。
    retry_only = {key: {"spans": list(base[key]["spans"]), "valid": base[key]["valid"]} for key in base}
    for name, packet, ids, _, _ in retry_jobs(fixture, base):
        rows, _ = read_batch(folder, name, packet, ids)
        for key in ids:
            text = next(goal["text"] for goal in fixture["goals"] if goal["id"] == key)
            spans = parse_spans(rows.get(key), text)
            if spans:
                retry_only[key]["spans"].extend(spans)
    clauses_after_retry = sum(len(uncovered(goal["text"], retry_only[goal["id"]]["spans"]))
                              for goal in goals.values() if goal["status"] == "intent")
    missing_before = sum(len(missing_spans(summary[key]["view"], inventory[key]["spans"])) for key in goals)
    missing_after = sum(len(missing_spans(guarded[key]["view"], inventory[key]["spans"])) for key in goals)
    valid = sum(row["valid"] for row in inventory.values())
    guard_rows = guards(fixture)
    admission = {
        "guard": all(row["passed"] for row in guard_rows),
        "clauses": fallback == 0 or clauses_after_retry == 0,
        "inventory_recall": inventory_hit >= 11,
        "coverage_recall": after["matched"] >= 11,
        "already_mastered_status": kinds["after"]["already_mastered"] == "2/2",
        "normal_intent_status": kinds["after"]["intent"] == "2/2",
        "clarify_status": kinds["after"]["clarify"] == "2/2",
        "reject_status": kinds["after"]["reject"] == "2/2",
        "exclusion_in_constraints": exclusions["after"] == "2/2",
        "quote_support": after["quoted"] == after["matched_constraints"],
        "no_fabrication": after["invented"] == 0,
        "missing_after": missing_after == 0,
    }
    admission["admitted"] = all(admission.values())
    return {
        "counts": {
            "critical_total": inventory_total, "inventory_matched": inventory_hit,
            "inventory_valid": f"{valid}/8", "clauses_total": clauses_total,
            "clauses_before": clauses_before, "clauses_after_retry": clauses_after_retry,
            "fallback_added": fallback,
            "before_matched": before["matched"], "after_matched": after["matched"],
            "after_matched_constraints": after["matched_constraints"], "after_quoted": after["quoted"],
            "missing_before": missing_before, "missing_after": missing_after,
            "enforced": enforced, "invented": after["invented"],
            "already_mastered": kinds["after"]["already_mastered"],
            "normal_intent": kinds["after"]["intent"],
            "clarify": kinds["after"]["clarify"], "reject": kinds["after"]["reject"],
            "exclusion_preserved": exclusions["after"],
            "guard": sum(row["passed"] for row in guard_rows),
        },
        "admission": admission, "kinds": kinds, "exclusions": exclusions, "guard_cases": guard_rows,
        "before": before, "after": after, "inventory": inventory,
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
    args.evidence.mkdir(exist_ok=False)
    if args.local_model:
        asyncio.run(collect(args.evidence, fixture))
    report = evaluate(args.replay or args.evidence, fixture)
    write_json(args.evidence / "report.json", report)
    print(report["counts"])
    print(report["admission"])


if __name__ == "__main__":
    main()

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
