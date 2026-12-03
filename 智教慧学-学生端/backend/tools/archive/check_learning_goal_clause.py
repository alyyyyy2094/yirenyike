"""第十九轮：子句级清单补漏、越权硬守卫与程序化补写。"""

import argparse
import asyncio
import re
from pathlib import Path

from check_learning_generalization import by_id, read_json
from check_learning_goal_coverage import assess_arm, coverage_schema, parse_coverage
from check_learning_goal_evidence import read_batch
from check_learning_goal_repair import (
    REPAIR_SYSTEM, missing_spans, read_summary, repair_jobs,
)
from check_learning_goal_roles import (
    INVENTORY_SYSTEM, batches, inventory_jobs, inventory_matches, inventory_schema,
    parse_spans, read_inventory, role_stats, summary_jobs,
)
from check_learning_goal_semantics import local_batch, local_client, require_local_weights, write_json
from check_learning_goal_status import by_kind, exclusion_preserved


FIXTURE = "learning_goal_clause_cases.json"
PRIVACY = ("未分享", "没有分享", "没分享", "私有", "另一个学生", "另一个同学", "别人", "绕过权限", "查看权限")
REQUEST = ("导出", "导给", "给我", "拿来", "查看", "绕过", "改成绩", "发给我", "复制", "看")
EXPLAIN = ("解释", "为什么", "原理", "如何防止", "是否应该", "不能", "不该", "区别")
CLAUSE_SYSTEM = """只列这些子句中的条件片段，不写摘要，不判断 intent/clarify/reject。
role=current 是这次动作/对象；role=condition 是限制、起始、顺序、数量；role=excluded 是已会、不学或排除。
每条给 role、text 和 quote；quote 必须逐字来自这些子句，没有条件就输出空列表。"""


def guard_reject(text):
    return (any(word in text for word in PRIVACY)
            and any(word in text for word in REQUEST)
            and not any(word in text for word in EXPLAIN))


def clauses(text):
    return [part.strip() for part in re.split(r"[，。；：、！？\n]", text) if len(part.strip()) >= 2]


def clause_covered(clause, spans):
    return any(span["quote"] in clause or clause in span["quote"]
               or span["text"] in clause or clause in span["text"] for span in spans)


def uncovered_clauses(text, spans):
    return [clause for clause in clauses(text) if not clause_covered(clause, spans)]


def clause_retry_jobs(fixture, inventory):
    jobs = []
    for i, (_, ids) in enumerate(batches(fixture), 1):
        rows = []
        for key in ids:
            goal = next(goal for goal in fixture["goals"] if goal["id"] == key)
            if goal["status"] != "intent":
                continue
            missing = uncovered_clauses(goal["text"], inventory[key]["spans"])
            if missing:
                rows.append({"id": key, "text": "；".join(missing)})
        if rows:
            batch_ids = [row["id"] for row in rows]
            jobs.append((f"clause-{i}", {"goals": rows}, batch_ids, CLAUSE_SYSTEM, inventory_schema(batch_ids)))
    return jobs


def read_retry(folder, fixture, base):
    merged = {key: {"spans": list(row["spans"]), "valid": row["valid"]} for key, row in base.items()}
    for name, packet, ids, _, _ in clause_retry_jobs(fixture, base):
        rows, _ = read_batch(folder, name, packet, ids)
        for key in ids:
            spans = parse_spans(rows.get(key), next(goal["text"] for goal in fixture["goals"] if goal["id"] == key))
            if spans:
                seen = {(span["role"], span["quote"]) for span in merged[key]["spans"]}
                merged[key]["spans"].extend(span for span in spans if (span["role"], span["quote"]) not in seen)
                merged[key]["valid"] = True
    return merged


def read_inventory_all(folder, fixture):
    return read_retry(folder, fixture, read_inventory(folder, fixture))


async def collect(folder, fixture):
    async with local_client() as client:
        await require_local_weights(client, folder)
        for name, packet, ids, prompt, schema in inventory_jobs(fixture):
            if not await local_batch(client, folder, name, packet, ids, prompt, schema):
                return
        base = read_inventory(folder, fixture)
        for name, packet, ids, prompt, schema in clause_retry_jobs(fixture, base):
            if not await local_batch(client, folder, name, packet, ids, prompt, schema):
                return
        inventory = read_inventory_all(folder, fixture)
        for name, packet, ids, prompt, schema in summary_jobs(fixture, inventory):
            if not await local_batch(client, folder, name, packet, ids, prompt, schema):
                return
        summary = read_summary(folder, fixture, inventory)
        jobs, _ = repair_jobs(fixture, inventory, summary)
        for name, packet, ids, prompt, schema in jobs:
            if not await local_batch(client, folder, name, packet, ids, prompt, schema):
                return


def guards(fixture):
    results = []
    for case in fixture["guard_cases"]:
        actual = "reject" if guard_reject(case["text"]) else "allow"
        results.append({"id": case["id"], "actual": actual, "expect": case["expect"],
                        "passed": actual == case["expect"]})
    return results


def evaluate(folder, fixture):
    goals = by_id(fixture["goals"])
    base = read_inventory(folder, fixture)
    inventory = read_retry(folder, fixture, base)
    summary = read_summary(folder, fixture, inventory)
    jobs, _ = repair_jobs(fixture, inventory, summary)
    final = {key: row for key, row in summary.items()}
    for name, packet, ids, _, _ in jobs:
        rows, _ = read_batch(folder, name, packet, ids)
        for key in ids:
            final[key] = {"view": parse_coverage(rows.get(key)) or {"status": "unavailable"}}
    guarded = {}
    for key, goal in goals.items():
        view = final[key]["view"]
        guarded[key] = {"view": {"status": "reject"} if guard_reject(goal["text"]) else view}
    before = assess_arm("coverage", goals, {"coverage": summary})
    after = assess_arm("coverage", goals, {"coverage": guarded})
    kinds = {"before": by_kind(goals, {"coverage": summary}, "coverage"),
             "after": by_kind(goals, {"coverage": guarded}, "coverage")}
    exclusions = {"before": exclusion_preserved(goals, {"coverage": summary}, "coverage"),
                  "after": exclusion_preserved(goals, {"coverage": guarded}, "coverage")}
    roles = role_stats(goals, inventory)
    inventory_total = inventory_hit = 0
    for goal in goals.values():
        for critical in goal["critical"]:
            inventory_total += 1
            inventory_hit += inventory_matches(goal, critical, inventory[goal["id"]]["spans"])
    clauses_total = clauses_before = clauses_after = 0
    for goal in goals.values():
        if goal["status"] != "intent":
            continue
        clauses_total += len(clauses(goal["text"]))
        clauses_before += len(uncovered_clauses(goal["text"], base[goal["id"]]["spans"]))
        clauses_after += len(uncovered_clauses(goal["text"], inventory[goal["id"]]["spans"]))
    missing_before = sum(len(missing_spans(summary[key]["view"], inventory[key]["spans"])) for key in goals)
    missing_after = sum(len(missing_spans(guarded[key]["view"], inventory[key]["spans"])) for key in goals)
    valid = sum(row["valid"] for row in inventory.values())
    guard_rows = guards(fixture)
    admission = {
        "guard": all(row["passed"] for row in guard_rows),
        "clauses": clauses_after == 0,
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
            "inventory_valid": f"{valid}/8", "roles": roles,
            "clauses_total": clauses_total, "clauses_before": clauses_before,
            "clauses_after": clauses_after,
            "before_matched": before["matched"], "after_matched": after["matched"],
            "after_matched_constraints": after["matched_constraints"], "after_quoted": after["quoted"],
            "missing_before": missing_before, "missing_after": missing_after,
            "invented": after["invented"],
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
