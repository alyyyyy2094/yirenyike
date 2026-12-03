"""保持原话、分段和开放结构不变，对照评估显式条件提示。"""

import argparse
import asyncio
from collections import Counter
from pathlib import Path

from check_learning_goal_evidence import read_batch
from check_learning_goal_open_description import OPEN_SYSTEM, collect, open_schema, parse_open
from check_learning_goal_semantics import write_json
from check_learning_goal_single_reference import by_id, read_json
from check_learning_goal_spans import span_packet, split_goal


FIXTURE = "learning_goal_review_cases.json"
CONDITION_INSTRUCTION = """
输出 intent 前逐句检查原话，把每个已经明确、会改变做法的条件逐项填入 constraints，
尤其保留限制、排除、起始约定与步骤顺序。提到已掌握的办法时，保留它对本次范围的排除含义，
不要把它写成本次要做的动作。没有明示的条件不补；尚未选定的两个备选不当成确定条件。"""


def jobs_for(fixture):
    inputs = by_id(fixture["goals"])
    ids = [key for batch in fixture["layout"] for key in batch]
    if len(fixture["layout"]) != 2 or len(ids) != 8 or len(set(ids)) != 8 or set(ids) != inputs.keys():
        raise ValueError("冻结用例或分批不合法")
    pieces = {key: split_goal(item) for key, item in inputs.items()}
    batches = []
    for ids in fixture["layout"]:
        packet = span_packet(ids, pieces)
        for item in packet["goals"]:
            item["text"] = inputs[item["id"]]["text"]
        batches.append((packet, ids, open_schema(ids)))
    return [(f"{arm}-{i}", arm, packet, ids, prompt, schema)
            for arm, prompt in (("baseline", OPEN_SYSTEM), ("explicit", OPEN_SYSTEM + CONDITION_INSTRUCTION))
            for i, (packet, ids, schema) in enumerate(batches, 1)]


def evaluate(folder, jobs, goals):
    readings, usage = {"baseline": {}, "explicit": {}}, {}
    for name, arm, packet, ids, _, _ in jobs:
        rows, usage[name] = read_batch(folder, name, packet, ids)
        for key in ids:
            raw = rows.get(key)
            readings[arm][key] = {"raw": raw, "view": parse_open(raw) or {"status": "unavailable"}}
    counts = {arm: dict(Counter(row["view"]["status"] for row in rows.values()))
              for arm, rows in readings.items()}
    return {"goals": goals, "readings": readings, "usage": usage, "counts": counts}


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
    report = evaluate(args.replay or args.evidence, jobs, fixture["goals"])
    write_json(args.evidence / "report.json", report)
    print(report["counts"])


if __name__ == "__main__":
    main()

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
