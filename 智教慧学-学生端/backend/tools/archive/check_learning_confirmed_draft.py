"""用已确认目标离线核对阅读、练习及可独立验证的草案。"""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from check_learning_generalization import BACKEND, TEXTBOOK, arrange, by_id, read_json, source_cards
from check_learning_goal_semantics import write_json

FIXTURE = "learning_goal_open_draft_cases.json"
PACK = "content/bst-foundation-drafts.json"


def fingerprint(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def resource_pool(fixture, abilities):
    cards = source_cards(abilities)
    for key, card in cards.items():
        card.update(source=TEXTBOOK.relative_to(BACKEND.parent).as_posix(), sha256=fingerprint(card["excerpt"]))
        card["fingerprint_matches"] = card["sha256"] == abilities[key]["sha256"]
        card["usable"] = abilities[key]["usable"] and card["fingerprint_matches"]
    readings = [{"id": f"reading:{key}", "ability": key, "mode": "learn", "minutes": 3,
                 "approved": card["usable"], "review": "repository_review_for_eval", "reading": card}
                for key, card in cards.items()]
    pack = json.loads((BACKEND.parent / PACK).read_text(encoding="utf-8"))
    if pack["status"] != "approved_by_user":
        raise ValueError("预览题包不在已确认状态")
    confirmed = by_id([dict(row, id=row["draft_id"]) for row in pack["items"]])
    questions = []
    for configured in fixture["approved"]:
        q = confirmed[configured["id"]]
        questions.append(dict(configured, approved=True, review="user_confirmed_repository_preview",
                              source=PACK, prompt=q["question_description"], options=q["question_options"],
                              answer=q["question_answer"], explanation=q["question_explanation"]))
    synthetic = [dict(row, approved=not row.get("archived"), review="synthetic_for_rule_evaluation")
                 for row in fixture["synthetic"]]
    by_id(readings + questions + synthetic)
    return cards, readings + questions, synthetic


def draft(abilities, pool, target, confirmed, exposed, minutes, demonstrated=()):
    if not confirmed.strip() or type(minutes) is not int or minutes < 1:
        raise ValueError("需要明确目标和正整数分钟预算")
    if any(type(row["minutes"]) is not int or row["minutes"] < 1 for row in pool):
        raise ValueError("资源时长无效")
    if exposed is not None and set(exposed) - {r["id"] for r in pool}:
        raise ValueError("无法核对曝光身份")

    eligible = [dict(r, approved=False) if exposed is None and r["mode"] == "check" else r for r in pool]
    full = arrange(abilities, eligible, target, set(demonstrated), set(exposed or ()), minutes)
    base = {"goal": confirmed, "target": target, "station": full["station"], "budget_minutes": minutes,
            "completed": False, "effect": "offline_draft"}
    if full["status"] in ("ready", "prerequisite_only"):
        status = "verification_ready" if full["status"] == "ready" else "prerequisite_only"
        return base | {"status": status, "activities": full["activities"], "minutes": full["minutes"], "gaps": []}

    station = full["station"]
    rows = [r for r in eligible if r["ability"] == station and r["approved"]]
    order = lambda r: (r["minutes"], r["id"])
    reading = min((r for r in rows if r["mode"] == "learn"), default=None, key=order)
    practice = min((r for r in rows if r["mode"] == "practice" and r.get("evidence") == abilities[station]["evidence"]
                    and r.get("variant") and r.get("prompt") and r.get("answer")), default=None, key=order)
    activities, used = [], 0
    needs_reading = station not in demonstrated
    if needs_reading and reading and reading["minutes"] <= minutes:
        activities.append(reading)
        used = reading["minutes"]
    can_practice = not needs_reading or bool(activities)
    if can_practice and practice and used + practice["minutes"] <= minutes:
        activities.append(practice)
        used += practice["minutes"]
    elif not activities and reading and reading["minutes"] <= minutes:
        activities.append(reading)
        used = reading["minutes"]

    gaps = list(full["gaps"])
    if exposed is None:
        gaps.append("曝光记录未知，不能安排独立验证")
    if needs_reading and reading and reading["minutes"] > minutes:
        gaps.append("本次时间不足以完成阅读")
    elif can_practice and practice and all(r["mode"] != "practice" for r in activities):
        gaps.append("本次剩余时间不足以完成练习")
    status = ("blocked" if not activities else
              "practice_only" if any(r["mode"] == "practice" for r in activities) else "reading_only")
    return base | {"status": status, "activities": activities, "minutes": used, "gaps": gaps}


def evaluate(fixture):
    abilities = by_id(fixture["abilities"])
    cards, repository, synthetic = resource_pool(fixture, abilities)
    cases = []
    for case in fixture["plans"]:
        if case["pool"] not in ("repository", "synthetic"):
            raise ValueError("未知资源范围")
        pool = repository if case["pool"] == "repository" else repository + synthetic
        excluded = set(case.get("excluded", ()))
        if excluded - {r["id"] for r in pool}:
            raise ValueError("排除项没有对应资源")
        selected = [dict(r, approved=False) if r["id"] in excluded else r for r in pool]
        plan = draft(abilities, selected, case["target"], case["confirmed"], case["exposed"], case["minutes"])
        passed = (plan["status"] == case["expect"]
                  and [r["mode"] for r in plan["activities"]] == case["modes"]
                  and plan["minutes"] <= case["minutes"] and not plan["completed"])
        cases.append({"case": case, "draft": plan, "passed": passed})
    return {"counts": {"passed": sum(row["passed"] for row in cases), "total": len(cases),
                       "statuses": dict(Counter(row["draft"]["status"] for row in cases))},
            "cases": cases, "reading_cards": cards}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", required=True, type=Path)
    args = parser.parse_args()
    if not args.evidence.is_absolute():
        parser.error("需要新的绝对证据目录")
    report = evaluate(read_json(FIXTURE))
    args.evidence.mkdir(exist_ok=False)
    write_json(args.evidence / "report.json", report)
    print(report["counts"])
    return 0 if report["counts"]["passed"] == report["counts"]["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
