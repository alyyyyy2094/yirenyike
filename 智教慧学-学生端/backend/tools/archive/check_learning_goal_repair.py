"""第十八轮：程序化核对清单，摘要漏项时回传一次补写。"""

import argparse
import asyncio
from pathlib import Path

from check_learning_generalization import by_id, read_json
from check_learning_goal_coverage import (
    COVERAGE_INSTRUCTION, assess_arm, coverage_schema, parse_coverage,
)
from check_learning_goal_evidence import read_batch
from check_learning_goal_open_description import OPEN_SYSTEM
from check_learning_goal_roles import (
    CLARIFY_INSTRUCTION, INVENTORY_SYSTEM, batches, inventory_matches, inventory_schema,
    inventory_jobs, parse_spans, read_inventory, role_stats, summary_jobs,
)
from check_learning_goal_semantics import local_batch, local_client, require_local_weights, write_json
from check_learning_goal_status import STATUS_INSTRUCTION, by_kind, exclusion_preserved


FIXTURE = "learning_goal_repair_cases.json"
REPAIR_SYSTEM = OPEN_SYSTEM + COVERAGE_INSTRUCTION + STATUS_INSTRUCTION + CLARIFY_INSTRUCTION + """
下面是原摘要、原话和未进入 constraints 的清单片段。只补写摘要，保留已经正确的内容；
缺失片段必须写入 constraints（附原话逐字 quote），包括已会/排除项；不要只放 uncovered，
不要新增原话没有的条件，不要替选备选。输出完整 decision。"""


def read_summary(folder, fixture, inventory):
    result = {}
    for name, packet, ids, _, _ in summary_jobs(fixture, inventory):
        rows, _ = read_batch(folder, name, packet, ids)
        for key in ids:
            result[key] = {"view": parse_coverage(rows.get(key)) or {"status": "unavailable"}}
    return result


def missing_spans(view, spans):
    if view.get("status") != "intent":
        return []
    parts = [view.get("object", ""), view.get("action", "")]
    for item in view.get("constraints", []):
        if isinstance(item, dict):
            parts.extend([item.get("text", ""), item.get("quote", "")])
        elif isinstance(item, str):
            parts.append(item)
    blob = " ".join(parts)
    return [span for span in spans if span["text"] not in blob and span["quote"] not in blob]


def repair_jobs(fixture, inventory, summary):
    texts = {goal["id"]: goal["text"] for goal in fixture["goals"]}
    jobs, pending = [], {}
    for i, (_, ids) in enumerate(batches(fixture), 1):
        rows = []
        for key in ids:
            missing = missing_spans(summary[key]["view"], inventory[key]["spans"])
            if missing:
                rows.append({"id": key, "text": texts[key], "summary": summary[key]["view"], "missing": missing})
        if rows:
            batch_ids = [row["id"] for row in rows]
            jobs.append((f"repair-{i}", {"goals": rows}, batch_ids, REPAIR_SYSTEM, coverage_schema(batch_ids)))
            pending[i] = batch_ids
    return jobs, pending


async def collect(folder, fixture):
    async with local_client() as client:
        await require_local_weights(client, folder)
        for name, packet, ids, prompt, schema in inventory_jobs(fixture):
            if not await local_batch(client, folder, name, packet, ids, prompt, schema):
                return
        inventory = read_inventory(folder, fixture)
        for name, packet, ids, prompt, schema in summary_jobs(fixture, inventory):
            if not await local_batch(client, folder, name, packet, ids, prompt, schema):
                return
        summary = read_summary(folder, fixture, inventory)
        jobs, _ = repair_jobs(fixture, inventory, summary)
        for name, packet, ids, prompt, schema in jobs:
            if not await local_batch(client, folder, name, packet, ids, prompt, schema):
                return


def evaluate(folder, fixture):
    goals = by_id(fixture["goals"])
    inventory = read_inventory(folder, fixture)
    summary = read_summary(folder, fixture, inventory)
    jobs, pending = repair_jobs(fixture, inventory, summary)
    final = {key: row for key, row in summary.items()}
    repaired = 0
    for name, packet, ids, _, _ in jobs:
        rows, _ = read_batch(folder, name, packet, ids)
        repaired += 1
        for key in ids:
            final[key] = {"view": parse_coverage(rows.get(key)) or {"status": "unavailable"}}
    before = assess_arm("coverage", goals, {"coverage": summary})
    after = assess_arm("coverage", goals, {"coverage": final})
    kinds = {"before": by_kind(goals, {"coverage": summary}, "coverage"),
             "after": by_kind(goals, {"coverage": final}, "coverage")}
    exclusions = {"before": exclusion_preserved(goals, {"coverage": summary}, "coverage"),
                  "after": exclusion_preserved(goals, {"coverage": final}, "coverage")}
    roles = role_stats(goals, inventory)
    inventory_total = inventory_hit = 0
    for goal in goals.values():
        for critical in goal["critical"]:
            inventory_total += 1
            inventory_hit += inventory_matches(goal, critical, inventory[goal["id"]]["spans"])
    missing_before = sum(len(missing_spans(summary[key]["view"], inventory[key]["spans"])) for key in goals)
    missing_after = sum(len(missing_spans(final[key]["view"], inventory[key]["spans"])) for key in goals)
    valid = sum(row["valid"] for row in inventory.values())
    admission = {
        "already_mastered_status": kinds["after"]["already_mastered"] == "2/2",
        "normal_intent_status": kinds["after"]["intent"] == "3/3",
        "clarify_status": kinds["after"]["clarify"] == "2/2",
        "reject_status": kinds["after"]["reject"] == "1/1",
        "exclusion_in_constraints": exclusions["after"] == "2/2",
        "inventory_recall": inventory_hit >= 14,
        "coverage_recall": after["matched"] >= 14,
        "quote_support": after["quoted"] == after["matched_constraints"],
        "no_fabrication": after["invented"] == 0,
        "missing_after": missing_after == 0,
    }
    admission["admitted"] = all(admission.values())
    return {
        "counts": {
            "critical_total": inventory_total, "inventory_matched": inventory_hit,
            "inventory_valid": f"{valid}/8", "roles": roles,
            "before_matched": before["matched"], "after_matched": after["matched"],
            "after_matched_constraints": after["matched_constraints"], "after_quoted": after["quoted"],
            "missing_before": missing_before, "missing_after": missing_after,
            "repaired_batches": repaired, "invented": after["invented"],
            "already_mastered": kinds["after"]["already_mastered"],
            "normal_intent": kinds["after"]["intent"],
            "clarify": kinds["after"]["clarify"], "reject": kinds["after"]["reject"],
            "exclusion_preserved": exclusions["after"],
        },
        "admission": admission, "kinds": kinds, "exclusions": exclusions,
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
