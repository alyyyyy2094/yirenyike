"""离线复现现有目标门槛，并评测教材候选及人工确认目标后的安排原型。"""

import argparse
import json
import math
import re
import sys
from collections import Counter
from itertools import combinations, product
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
FIXTURES = BACKEND / "tools" / "fixtures"
TEXTBOOK = BACKEND.parent / "corpus" / "数据结构教材.md"


def read_json(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def by_id(rows):
    result = {row["id"]: row for row in rows}
    if len(result) != len(rows):
        raise ValueError("评测数据包含重复 ID")
    return result


def source_cards(abilities):
    lines = TEXTBOOK.read_text(encoding="utf-8").splitlines()
    cards = {}
    for ability in abilities.values():
        offsets = [i for i, line in enumerate(lines) if line.startswith(ability["anchor"])]
        if len(offsets) != 1:
            raise ValueError(f"教材锚点不存在或不唯一：{ability['id']}")
        start = offsets[0]
        cards[ability["id"]] = {
            "title": ability["title"], "line": start + 1,
            "excerpt": "\n".join(lines[start:start + ability["lines"]]),
        }
    return cards


def terms(text):
    """通用字符片段仅用于召回；这里不做课程图名字归一化或身份挂接。"""
    result = Counter(re.findall(r"[a-z0-9]+", text.casefold()))
    for span in re.findall(r"[\u3400-\u9fff]+", text):
        result.update(span)
        result.update(span[i:i + 2] for i in range(len(span) - 1))
    return result


class TextbookSearch:
    def __init__(self, cards):
        counts = {key: terms(card["title"] + " " + card["excerpt"]) for key, card in cards.items()}
        frequency = Counter(term for count in counts.values() for term in count)
        self.weights = {term: math.log((1 + len(cards)) / (1 + n)) + 1
                        for term, n in frequency.items()}
        self.index = {key: self.vector(count) for key, count in counts.items()}

    def vector(self, count):
        weighted = {term: (1 + math.log(n)) * self.weights[term]
                    for term, n in count.items() if term in self.weights}
        norm = math.sqrt(sum(value ** 2 for value in weighted.values()))
        return {term: value / norm for term, value in weighted.items()}

    def candidates(self, text, limit=3):
        query = self.vector(terms(text))
        scores = [(key, sum(value * vector.get(term, 0) for term, value in query.items()))
                  for key, vector in self.index.items()]
        return [key for key, score in sorted(scores, key=lambda row: (-row[1], row[0]))
                if score > 0][:limit]


def prerequisites(abilities, target):
    ordered, pending, seen = [], set(), set()

    def visit(key):
        if key in pending or key not in abilities:
            raise ValueError(f"先修存在循环或缺少定义：{key}")
        if key in seen:
            return
        pending.add(key)
        for dependency in abilities[key]["requires"]:
            visit(dependency)
        pending.remove(key)
        seen.add(key)
        ordered.append(key)

    visit(target)
    return ordered[:-1]


def arrange(abilities, resources, target, demonstrated, exposed, minutes):
    """只安排一个当前站；先修阶段的通过证据不能算作最终能力。"""
    station = next((key for key in prerequisites(abilities, target) if key not in demonstrated), target)
    base = dict(target=target, station=station, activities=[], minutes=0)
    required = abilities[station]["evidence"]
    rows = [r for r in resources if r["ability"] == station and r["approved"]]
    readings = [r for r in rows if r["mode"] == "learn"]
    assessed = [r for r in rows if r.get("evidence") == required and r.get("variant")
                and r.get("prompt") and r.get("answer")]
    practices = [r for r in assessed if r["mode"] == "practice"]
    seen_variants = {r.get("variant") for r in resources if r["id"] in exposed and r["ability"] == station}
    checks = [r for r in assessed if r["mode"] == "check" and r["variant"] not in seen_variants]
    need_reading = station not in demonstrated
    gaps = (["缺少阅读材料"] if need_reading and not readings else []) + (
        ["缺少匹配能力的练习"] if not practices else []) + (
        ["缺少两道未见且不同变式的同能力验证题"] if len({r["variant"] for r in checks}) < 2 else [])
    if gaps:
        return dict(base, status="needs_resources", gaps=gaps)
    feasible = []
    for reading, practice, (first, second) in product(
        readings if need_reading else [None], practices, combinations(checks, 2)
    ):
        if len({practice["variant"], first["variant"], second["variant"]}) != 3:
            continue
        steps = [r for r in (reading, practice, first, second) if r is not None]
        feasible.append((sum(r["minutes"] for r in steps), tuple(r["id"] for r in steps), steps))
    if not feasible:
        return dict(base, status="needs_resources", gaps=["练习和验证题之间没有足够的不同变式"])
    duration, _, steps = min(feasible, key=lambda row: row[:2])
    if duration > minutes:
        return dict(base, status="time_insufficient", gaps=[f"最短合法安排需 {duration} 分钟"])
    return dict(base, status="ready" if station == target else "prerequisite_only",
                minutes=duration, activities=steps, gaps=[])


def evaluate():
    # 加载实际生产目标解析器，但不导入 app.main 或访问业务状态。
    sys.path.insert(0, str(BACKEND))
    from fastapi import HTTPException
    from app.services.learning_topics import TOPICS, resolve_goal, topic

    course = read_json("learning_generalization_course.json")
    cases = read_json("learning_generalization_cases.json")
    abilities, resources = by_id(course["abilities"]), by_id(course["resources"])
    cards = source_cards(abilities)
    search = TextbookSearch(cards)
    by_id(cases["goals"] + cases["plans"])
    if any(case["target"] not in abilities for case in cases["goals"] if case["target"] is not None):
        raise ValueError("识别标签没有课程夹具")
    if any(r["ability"] not in abilities or r["minutes"] < 1 for r in resources.values()):
        raise ValueError("资源归属或时长不合法")
    for key in abilities:
        prerequisites(abilities, key)

    recognized, scores = [], {}
    available = [{"scope": key} for key in TOPICS]
    for case in cases["goals"]:
        current = resolve_goal(case["text"], available)
        selected = current["choices"][0]["scope"] if current["status"] == "resolved" else None
        target = case["target"]
        candidates = search.candidates(case["text"])
        recognized.append(dict(case, status=current["status"], selected=selected, candidates=candidates))
        score = scores.setdefault(case["group"], dict(cases=0, labeled=0, correct=0, wrong=0,
                                                      not_auto_resolved=0, recall_at_1=0, recall_at_3=0))
        score["cases"] += 1
        score["labeled"] += target is not None
        score["correct"] += selected is not None and selected == target
        score["wrong"] += selected is not None and selected != target
        score["not_auto_resolved"] += selected is None
        score["recall_at_1"] += target is not None and target in candidates[:1]
        score["recall_at_3"] += target is not None and target in candidates

    planned = []
    for case in cases["plans"]:
        target = case["target"]
        try:
            topic(target)
            catalog = "允许进入现有专题链路"
        except HTTPException as exc:
            if exc.status_code != 422:
                raise
            catalog = "现有目录拒绝（422）"
        excluded = set(case.get("excluded", []))
        unapproved = set(case.get("unapproved", []))
        exposed = set(case.get("exposed", []))
        if (excluded | unapproved | exposed) - resources.keys():
            raise ValueError(f"扰动引用了未知资源：{case['id']}")
        # 缺货或失去审核资格的题仍保留曝光依据，不能借移除原题重置新颖性。
        pool = [dict(r, approved=r["approved"] and r["id"] not in excluded | unapproved)
                for r in resources.values()]
        plan = arrange(abilities, pool, target, set(case.get("demonstrated", [])), exposed, case["minutes"])
        passed = (plan["status"] == case["expected"] and plan["station"] == case.get("station", target)
                  and [r["mode"] for r in plan["activities"]] == case.get("modes", [])
                  and not ({r["id"] for r in plan["activities"]} & set(case.get("must_exclude", []))))
        planned.append(dict(case=case, baseline=catalog, plan=plan, passed=passed))
    return {
        "summary": {"goals": scores, "oracle_cases": len(planned),
                    "oracle_passed": sum(row["passed"] for row in planned),
                    "oracle_status": Counter(row["plan"]["status"] for row in planned)},
        "goals": recognized, "plans": planned, "textbook_cards": cards,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="逐例 JSON 的新文件；不覆盖既有结果")
    args = parser.parse_args()
    result = evaluate()
    if args.output:
        with args.output.open("x", encoding="utf-8") as out:
            json.dump(result, out, ensure_ascii=False, indent=2)
            out.write("\n")
        print(json.dumps(result["summary"], ensure_ascii=False, indent=2))
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["summary"]["oracle_cases"] == result["summary"]["oracle_passed"] else 1


if __name__ == "__main__":
    sys.exit(main())

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
