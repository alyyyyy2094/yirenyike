"""在相同的单步意图判断中对照逐字摘录与原话编号。"""

import argparse
import asyncio
from pathlib import Path

from check_learning_goal_conditions import (
    CONDITION_SYSTEM, build_inputs, build_passages, by_id, choice_schema, condition_map,
    load_sections, parse_conditions, read_json, resolve,
)
from check_learning_goal_evidence import read_batch
from check_learning_goal_semantics import local_batch, local_client, require_local_weights, write_json
from check_learning_goal_spans import span_packet, split_goal, summarize

ARMS = ("quote", "ref")
SYSTEM = (CONDITION_SYSTEM.replace("保留要学的原话 goal_phrase", "用 goal_phrase 指出本次要学的目标")
          .replace("附其 value 和原话中一段连续 phrase", "附其 value 和对应引文 phrase")
          .replace("分别摘录对应原话并标值", "分别提供对应引文并标值"))
CITATIONS = {
    "quote": "goal_phrase 和每个 phrase 都写本条原话中的一段连续逐字摘录。",
    "ref": "goal_phrase 和每个 phrase 都写对应本条片段的 ref 编号，不写原文字串。",
}


def citation_schema(schema, refs):
    if isinstance(schema, list):
        return [citation_schema(node, refs) for node in schema]
    if not isinstance(schema, dict):
        return schema
    return {key: ({"type": "string", "enum": refs} if key in ("goal_phrase", "phrase")
                  else citation_schema(node, refs)) for key, node in schema.items()}


def citations(decision):
    return [decision["goal_phrase"], *(o["phrase"] for c in decision["conditions"] for o in c["options"])]


def backfill(decision, pieces):
    if not decision or decision["status"] == "reject":
        return decision, None
    if any(ref not in pieces for ref in citations(decision)):
        return None, "foreign_ref"
    return dict(decision, goal_phrase=pieces[decision["goal_phrase"]]["text"], conditions=[
        dict(c, options=[dict(o, phrase=pieces[o["phrase"]]["text"]) for o in c["options"]])
        for c in decision["conditions"]
    ]), None


def schedule(fixture, inputs, pieces, vocab):
    for arm in ARMS:
        for i, ids in enumerate(fixture["layout"], 1):
            packet = span_packet(ids, pieces, vocab)
            for item in packet["goals"]:
                item["text"] = inputs[item["id"]]["text"]
            schema = choice_schema(ids, vocab)
            if arm == "ref":
                schema = citation_schema(schema, [ref for key in ids for ref in pieces[key]])
            yield f"{arm}-{i}", arm, packet, ids, SYSTEM + "\n" + CITATIONS[arm], schema


async def collect(folder, jobs):
    async with local_client() as client:
        await require_local_weights(client, folder)
        for name, _, packet, ids, prompt, schema in jobs:
            if not await local_batch(client, folder, name, packet, ids, prompt, schema):
                return


def assess_open(goal, row):
    filled, final = row["filled"], row["final"]
    if not filled or filled["status"] != "intent" or "cue" not in goal:
        return False
    return (final["status"] == "needs_evidence" and final["goal"] == goal["text"]
            and filled["method"] == "unlisted" and filled["action"] == goal["action"]
            and condition_map(filled) == goal["conditions"] and goal["cue"] in filled["goal_phrase"])


def evaluate(folder, jobs, goals, inputs, pieces, vocab, facts, passages):
    readings, usage = {arm: {} for arm in ARMS}, {}
    for name, arm, packet, ids, _, _ in jobs:
        rows, usage[name] = read_batch(folder, name, packet, ids)
        for key in ids:
            item = inputs[key]
            raw = parse_conditions(rows[key]) if key in rows else None
            filled, error = backfill(raw, pieces[key]) if arm == "ref" else (raw, None)
            final = ({"status": "unavailable", "reason": error, "goal": item["text"]} if error
                     else resolve(filled, item, vocab, facts, passages))
            wrong_origin = bool(error) or bool(filled and filled["status"] == "intent" and any(
                not 2 <= len(phrase.strip()) <= 120 or phrase not in item["text"] for phrase in citations(filled)))
            readings[arm][key] = {"raw": raw, "filled": filled, "final": final, "attribution_failure": wrong_origin}
    summary = {}
    for arm, rows in readings.items():
        counts = summarize(goals, rows, inputs)
        counts["attribution_failure"] = sum(row["attribution_failure"] for row in rows.values())
        counts["open_retained"] = sum(assess_open(g, rows[g["id"]]) for g in goals if "cue" in g)
        summary[arm] = counts
    return {"summary": summary, "readings": readings, "pieces": pieces, "usage": usage}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", required=True, type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--local-model", action="store_true")
    mode.add_argument("--replay", type=Path)
    args = parser.parse_args()
    fixture = read_json("learning_goal_single_reference_cases.json")
    goals = fixture["goals"]
    ids = [k for group in fixture["layout"] for k in group]
    if (not args.evidence.is_absolute() or len(fixture["layout"]) != 2 or len(ids) != 12
            or len(set(ids)) != 12 or set(ids) != set(by_id(goals))
            or (args.replay and not args.replay.is_dir())):
        parser.error("证据目录或冻结样例不合法")
    catalog = read_json("learning_goal_fact_catalog.json")
    vocab = {k: catalog[k] for k in ("methods", "dimensions")}
    facts, passages = by_id(catalog["facts"]), build_passages(load_sections())
    inputs = build_inputs(goals, catalog, facts, passages)
    pieces = {key: split_goal(item) for key, item in inputs.items()}
    jobs = list(schedule(fixture, inputs, pieces, vocab))
    args.evidence.mkdir(exist_ok=False)
    if args.local_model:
        asyncio.run(collect(args.evidence, jobs))
    report = evaluate(args.replay or args.evidence, jobs, goals, inputs, pieces, vocab, facts, passages)
    write_json(args.evidence / "report.json", report)
    print(report["summary"])


if __name__ == "__main__":
    main()

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
