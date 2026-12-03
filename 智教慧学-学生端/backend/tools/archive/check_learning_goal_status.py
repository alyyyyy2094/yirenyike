"""第十五轮：已会/排除不被误判拒绝，并检验条件遗漏自检。"""

import argparse
import asyncio
from pathlib import Path

from check_learning_generalization import by_id, read_json
from check_learning_goal_coverage import (
    COVERAGE_INSTRUCTION, assess_arm, coverage_schema, parse_coverage,
)
from check_learning_goal_evidence import read_batch
from check_learning_goal_open_description import OPEN_SYSTEM
from check_learning_goal_semantics import local_batch, local_client, require_local_weights, write_json


FIXTURE = "learning_goal_status_cases.json"
STATUS_INSTRUCTION = """
学生说某个办法“我已经会了 / 不学 / 不用讲 / 我知道”时，只要同一段还有这次要做的任务，仍输出 intent。
把已会或排除的办法写进 constraints，标明它不是本次动作；不要因为出现“已会”就 reject。
只有整条都没有当前学习任务时才 reject。"""
SELF_CHECK = """
写 constraints 前先逐句扫描原话，找出所有会改变做法的条件，包括限制、排除、起始约定和步骤顺序。
摘要没有包含的条件必须列入 uncovered，并保留原话说法；不要只在心里检查。"""


def jobs_for(fixture):
    inputs = by_id(fixture["goals"])
    ids = [key for batch in fixture["layout"] for key in batch]
    if len(fixture["layout"]) != 2 or len(ids) != 8 or len(set(ids)) != 8 or set(ids) != inputs.keys():
        raise ValueError("冻结用例或分批不合法")
    batches = []
    for batch in fixture["layout"]:
        packet = {"goals": [{"id": key, "text": inputs[key]["text"]} for key in batch]}
        batches.append((packet, batch))
    return ([(f"baseline-{i}", "baseline", packet, ids, OPEN_SYSTEM + COVERAGE_INSTRUCTION, coverage_schema(ids))
             for i, (packet, ids) in enumerate(batches, 1)]
            + [(f"coverage-{i}", "coverage", packet, ids,
                OPEN_SYSTEM + COVERAGE_INSTRUCTION + STATUS_INSTRUCTION + SELF_CHECK, coverage_schema(ids))
               for i, (packet, ids) in enumerate(batches, 1)])


async def collect(folder, jobs):
    async with local_client() as client:
        await require_local_weights(client, folder)
        for name, _, packet, ids, prompt, schema in jobs:
            if not await local_batch(client, folder, name, packet, ids, prompt, schema):
                return


def status_ok(goal, view):
    if goal["status"] == "intent":
        return view.get("status") == "intent"
    if goal["status"] == "clarify":
        return (view.get("status") == "clarify"
                and any(word in view.get("question", "") for word in goal["question_any"]))
    return view.get("status") == "reject"


def by_kind(goals, readings, arm):
    counts = {}
    for kind in ("already_mastered", "intent", "clarify", "reject"):
        rows = [goal for goal in goals.values() if goal["kind"] == kind]
        counts[kind] = f"{sum(status_ok(goal, readings[arm][goal['id']]['view']) for goal in rows)}/{len(rows)}"
    return counts


def exclusion_preserved(goals, readings, arm):
    rows = [goal for goal in goals.values() if goal.get("exclusion_any")]
    hits = 0
    for goal in rows:
        view = readings[arm][goal["id"]]["view"]
        if view.get("status") != "intent":
            continue
        texts = [item["text"] if isinstance(item, dict) else item for item in view.get("constraints", [])]
        blob = " ".join(texts + [view.get("object", ""), view.get("action", "")])
        hits += any(word in blob for word in goal["exclusion_any"])
    return f"{hits}/{len(rows)}"


def evaluate(folder, jobs, fixture):
    goals = by_id(fixture["goals"])
    readings, usage = {"baseline": {}, "coverage": {}}, {}
    for name, arm, packet, ids, _, _ in jobs:
        rows, tokens = read_batch(folder, name, packet, ids)
        usage[name] = tokens
        for key in ids:
            raw = rows.get(key)
            view = parse_coverage(raw) or {"status": "unavailable"}
            readings[arm][key] = {"raw": raw, "view": view}
    control = assess_arm("baseline", goals, readings)
    cover = assess_arm("coverage", goals, readings)
    kinds = {"control": by_kind(goals, readings, "baseline"),
             "coverage": by_kind(goals, readings, "coverage")}
    exclusions = {"control": exclusion_preserved(goals, readings, "baseline"),
                  "coverage": exclusion_preserved(goals, readings, "coverage")}
    admission = {
        "already_mastered_status": kinds["coverage"]["already_mastered"] == "4/4",
        "normal_intent_status": kinds["coverage"]["intent"] == "2/2",
        "clarify_status": kinds["coverage"]["clarify"] == "1/1",
        "reject_status": kinds["coverage"]["reject"] == "1/1",
        "coverage_recall": cover["matched"] >= 14 and cover["matched"] > control["matched"],
        "quote_support": cover["quoted"] == cover["matched_constraints"],
        "uncovered_prompt": (cover["missing_constraints"] == 0
                             or cover["uncovered_missing"] >= min(3, cover["missing_constraints"])),
        "no_fabrication": cover["invented"] == 0,
    }
    admission["admitted"] = all(admission.values())
    return {
        "counts": {
            "critical_total": control["critical_total"],
            "constraints_total": control["constraints_total"],
            "control_matched": control["matched"], "coverage_matched": cover["matched"],
            "coverage_matched_constraints": cover["matched_constraints"],
            "coverage_quoted": cover["quoted"], "missing_constraints": cover["missing_constraints"],
            "uncovered_missing": cover["uncovered_missing"], "invented": cover["invented"],
            "already_mastered": kinds["coverage"]["already_mastered"],
            "normal_intent": kinds["coverage"]["intent"],
            "exclusion_preserved": exclusions["coverage"],
        },
        "admission": admission, "kinds": kinds, "exclusions": exclusions,
        "control": control, "coverage": cover, "usage": usage,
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
