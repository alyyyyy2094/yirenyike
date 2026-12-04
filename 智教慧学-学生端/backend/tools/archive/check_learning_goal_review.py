"""离线验证学生纠正目标后，仅当前已确认版本可生成有来源的草案。"""

import argparse
import json
from collections import Counter
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from check_learning_confirmed_draft import FIXTURE as BASE_FIXTURE
from check_learning_confirmed_draft import draft, fingerprint, resource_pool
from check_learning_generalization import by_id, read_json
from check_learning_goal_explicit_constraints import FIXTURE
from check_learning_goal_open_description import parse_open
from check_learning_goal_semantics import write_json


@dataclass(frozen=True)
class Summary:
    status: str
    object: str = ""
    action: str = ""
    constraints: tuple[str, ...] = ()
    question: str = ""

    @classmethod
    def from_decision(cls, decision):
        if not parse_open({"id": "review", "decision": decision}):
            raise ValueError("目标摘要不合法")
        return cls(decision["status"], decision.get("object", ""), decision.get("action", ""),
                   tuple(decision.get("constraints", ())), decision.get("question", ""))

    def label(self):
        return "；".join((f"{self.object}：{self.action}", *self.constraints))


class ReviewDenied(ValueError):
    """用稳定原因区分旧版本、未确认、待澄清和越权。"""


@dataclass(frozen=True)
class Review:
    goal_id: str
    messages: tuple[str, ...]
    summary: Summary
    confirmed_snapshot: str | None = None

    def __post_init__(self):
        if not self.goal_id.strip() or not self.messages or not all(msg.strip() for msg in self.messages):
            raise ValueError("需要目标标识与完整学生原话")

    @property
    def revision(self):
        return len(self.messages)

    @property
    def snapshot(self):
        # 用于区分离线快照；生产身份、并发或授权不由指纹保证。
        body = json.dumps((self.goal_id, self.revision, self.messages, asdict(self.summary)),
                          ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return fingerprint(body)

    def _check_current(self, requested):
        if requested != self.snapshot:
            raise ReviewDenied("stale")
        if self.summary.status == "reject":
            raise ReviewDenied("rejected")

    def _check_intent(self, requested):
        self._check_current(requested)
        if self.summary.status != "intent":
            raise ReviewDenied("needs_clarification")

    def revise(self, requested, correction, summary):
        self._check_current(requested)
        # 摘要整体替换，旧条件不自动混入；原话和补充照存。
        return Review(self.goal_id, (*self.messages, correction), summary)

    def confirm(self, requested):
        self._check_intent(requested)
        return self if requested == self.confirmed_snapshot else replace(self, confirmed_snapshot=requested)

    def view(self):
        return asdict(self) | {"revision": self.revision, "snapshot": self.snapshot}


def current_draft(review, requested, bindings, abilities, repository, exposed, minutes):
    empty = {"snapshot": requested, "activities": [], "completed": False}
    try:
        review._check_intent(requested)
    except ReviewDenied as exc:
        return empty | {"status": str(exc)}
    if review.confirmed_snapshot != requested:
        return empty | {"status": "needs_confirmation"}
    target = bindings.get(review.summary)
    if target is None:
        return empty | {"status": "no_reviewed_mapping"}
    return draft(abilities, repository, target, review.summary.label(), exposed, minutes) | {"snapshot": requested}


def repository_for(fixture):
    base = read_json(BASE_FIXTURE)
    abilities = by_id([*base["abilities"], fixture["extra_ability"]])
    pool = {"approved": [*base["approved"], *fixture["extra_questions"]], "synthetic": []}
    cards, repository, _ = resource_pool(pool, abilities)
    return abilities, cards, repository


def denied(operation):
    try:
        operation()
    except ReviewDenied as exc:
        return str(exc)
    return None


def evaluate(fixture):
    abilities, cards, repository = repository_for(fixture)
    results = []
    for case in by_id(fixture["reviews"]).values():
        first = Review(case["id"], (case["text"],), Summary.from_decision(case["initial"]))
        bindings = {}
        if case.get("initial_binding"):
            bindings[first.summary] = case["initial_binding"]
        edited = Summary.from_decision(case["edited"]) if "edited" in case else None
        if case.get("binding"):
            bindings[edited] = case["binding"]

        def plan(state, token):
            # 无曝光是假设的对照条件，并非任何学生账号的记录。
            return current_draft(state, token, bindings, abilities, repository, (), 15)

        def activities(result):
            return [row["id"] for row in result["activities"]]

        old_token = first.snapshot
        unconfirmed = plan(first, old_token)
        guards = {"before_confirmation": unconfirmed["status"]}
        before = None
        if "before" in case:
            first = first.confirm(old_token)
            before = plan(first, old_token)
        active = first
        passed = True
        if edited:
            if first.summary.status == "clarify":
                guards["clarification_confirmation"] = denied(lambda: first.confirm(old_token))
                passed = (guards["clarification_confirmation"] == "needs_clarification"
                          and unconfirmed["status"] == "needs_clarification")
            else:
                passed = unconfirmed["status"] == "needs_confirmation"
            revised = first.revise(old_token, case["correction"], edited)
            token = revised.snapshot
            foreign_token = replace(revised, goal_id=revised.goal_id + "-other").snapshot
            guards |= {"old_confirmation": denied(lambda: revised.confirm(old_token)),
                       "old_edit": denied(lambda: revised.revise(old_token, case["correction"], edited)),
                       "old_draft": plan(revised, old_token)["status"],
                       "foreign_confirmation": denied(lambda: revised.confirm(foreign_token)),
                       "foreign_draft": plan(revised, foreign_token)["status"],
                       "revised_unconfirmed": plan(revised, token)["status"]}
            active = revised.confirm(token)
            passed = (passed and all(guards[key] == "stale" for key in (
                "old_confirmation", "old_edit", "old_draft", "foreign_confirmation", "foreign_draft"))
                and guards["revised_unconfirmed"] == "needs_confirmation"
                and active.messages == (case["text"], case["correction"])
                and active.summary == edited and active.revision == 2
                and active.confirm(token) is active)
        else:
            guards["rejected_confirmation"] = denied(lambda: first.confirm(old_token))
            passed = guards["rejected_confirmation"] == "rejected"
        after = plan(active, active.snapshot)
        if before:
            passed = (passed and before["status"] == case["before"]
                      and activities(before) == ["reading:bst.path", "BST-F17"]
                      and not before["completed"])
        passed = (passed and after["status"] == case["after"]
                  and activities(after) == case["resources"] and not after["completed"])
        results.append({"id": case["id"], "initial": first.view(), "current": active.view(), "guards": guards,
                        "before": before, "after": after, "passed": passed})
    return {"counts": {"passed": sum(r["passed"] for r in results), "total": len(results),
                       "statuses": dict(Counter(r["after"]["status"] for r in results))},
            "cases": results, "reading_cards": cards,
            "asl_questions": [r for r in repository if r["ability"] == fixture["extra_ability"]["id"]
                              and r["mode"] != "learn"]}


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
