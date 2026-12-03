"""用原 18 条和冻结留出验证真实 Agent 与隔离 ASGI 执行；不连接业务库。"""
import argparse
import asyncio
import inspect
import json
from pathlib import Path
import re
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from test_learning_goal_phase_a import ConfirmedGoalHttpTests
from app.core.config import settings
from app.models.learning_run import LearningAttempt, LearningResource
from app.models.user import Student
from app.services.planning_client import PlanningClient
from dotenv import dotenv_values


def cases():
    doc = ROOT.parent / "docs/verification/目标确认贯穿执行验收-2026-11-10.md"
    rows = re.findall(r"^\| ([CSA]\d) \| ([^|]+) \|", doc.read_text(encoding="utf-8"), re.M)
    codes = ["2.*", "8.*", "4.*", "5.2", "7.4", "3.2", "6.3", "6.5", "8.3",
             "5.*", "1.*", "3.*", "6.2", "2.6", "2.4", "4.1", "6.4", "8.2"]
    expected = ["verified"] * len(codes)
    methods = {3: "binary_number", 5: "bracket_match", 6: "bfs", 7: "floyd",
               8: "quick_partition", 14: "doubly_links", 16: "prim", 17: "shell_sort"}
    original = [dict(id=f"R{position + 1:02}-{key}", goal=goal.strip(), sections=[code], result=result,
                     method=methods.get(position))
                for position, ((key, goal), code, result) in enumerate(zip(rows, codes, expected, strict=True))]
    return original + json.loads((ROOT / "tools/fixtures/learning_goal_phase_a_holdout_20261110.json")
                                 .read_text(encoding="utf-8"))


def scope_codes(plan, index):
    scope = plan["scope"]
    excluded = {item["name"].split()[0] for item in plan["excluded"]}
    refs = [scope.get("section_name") or scope.get("chapter_name")]
    refs = [ref for ref in refs if ref] or [item["name"] for item in scope["options"]]
    result = []
    for name in refs:
        code = name.split()[0]
        chapter = re.fullmatch(r"第(\d+)章", code)
        if chapter:
            result.extend(name.split()[0] for name in index.sections if name.startswith(chapter[1] + ".")
                          and name.split()[0] not in excluded)
        elif code not in excluded:
            result.append(code)
    return result


def matches(expected, actual, index):
    if len(expected) == 1 and expected[0].endswith(".*"):
        return set(actual) == {name.split()[0] for name in index.sections if name.startswith(expected[0][:-1])}
    return set(actual) == set(expected)


async def run_case(test, index, case):
    report = dict(id=case["id"], goal=case["goal"], expected={k: v for k, v in case.items() if k != "goal"},
                  runs=[], starts_409=0)
    draft = await test.goal(case["goal"])
    report.update(status=draft["status"], plan=draft.get("plan"))
    plan = report["plan"]
    if not plan:
        report["outcome"] = "clarify" if draft["status"] == "clarify" else "unavailable"
        return report
    actual = scope_codes(plan, index)
    report["sections"] = actual
    if plan["scope"]["status"] != "resolved":
        report["outcome"] = "clarify" if plan["scope"]["status"] == "needs_clarification" else "unsupported"
        return report
    if not matches(case["sections"], actual, index):
        report["outcome"] = "wrong_scope"
        return report
    if plan["blockers"]:
        report["outcome"] = "gap"
        return report
    session = await test.confirm(draft)
    route = await test.route(session)
    report["initial_steps"] = route["steps"]
    if case.get("ordered") and [step["title"].split()[0] for step in route["steps"]] != case["sections"]:
        report["outcome"] = "wrong_order"
        return report
    while step := route["next_step"]:
        trace = {"section": step["title"], "questions": []}
        report["runs"].append(trace)
        response = await test.client.post("runs", json=test.create_body(session, step))
        if response.status_code != 200:
            trace.update(create_status=response.status_code, error=response.json().get("detail"))
            report["starts_409"] += response.status_code == 409
            report["outcome"] = "create_failed"
            return report
        run = await test.adopt(response.json())
        while run["current_activity_id"]:
            activity = next(item for item in run["activities"] if item["id"] == run["current_activity_id"])
            entered = await test.enter(run)
            run = entered["run"]
            if activity["mode"] == "learn":
                run = await test.ack(run)
                continue
            attempt = next(item["attempt"] for item in run["activities"] if item["id"] == activity["id"])
            saved = test.session.get(LearningAttempt, attempt["id"])
            content = test.session.get(LearningResource, saved.resource_id).content
            trace["questions"].append(dict(mode=activity["mode"], **content))
            run = await test.answer(run, method="")
        trace.update(phase=run["phase"], independent_passed=run["independent_passed"])
        route = await test.route(session)
    report["remaining_gaps"] = route["gaps"]
    executed = [row["section"].split()[0] for row in report["runs"]]
    report["outcome"] = "verified" if matches(case["sections"], executed, index) and not route["gaps"] and all(
        row["phase"] == "verified" and row["independent_passed"] == 2 for row in report["runs"]) else "gap"
    if report["outcome"] == "verified" and case.get("method") and any(
        question.get("source", {}).get("instance", {}).get("method") != case["method"]
        for row in report["runs"] for question in row["questions"]
    ):
        report["outcome"] = "wrong_evidence"
    return report


async def main(args):
    captured = {}
    previous = json.loads(args.replay.read_text(encoding="utf-8")) if args.replay else {}
    if not args.replay:
        token = dotenv_values(args.agent_env).get("PLANNING_SERVICE_TOKEN")
        if not token:
            raise SystemExit("未找到已运行 Agent 的委托令牌")
        settings.PLANNING_AGENT_URL = "http://127.0.0.1:8081"
        settings.AI_SERVICE_TOKEN = token
    selected = [case for case in cases() if not args.group or case["id"].startswith(args.group)]
    report = []
    with args.output.open("x", encoding="utf-8") as output:
        for position, case in enumerate(selected, 201):
            test = ConfirmedGoalHttpTests()
            await test.asyncSetUp()
            try:
                test.uid = position
                test.session.add(Student(stu_id=position, stu_name="隔离目标验收"))
                test.session.commit()
                index = test.load_textbook_snapshot()

                async def understand(client, payload):
                    if args.replay:
                        response = previous["responses"][case["id"]]
                    else:
                        response = await real_understand(client, payload)
                    captured[case["id"]] = response
                    return response

                with patch.object(PlanningClient, "understand_goal", new=understand):
                    record = await run_case(test, index, case)
                print(case["id"], record["outcome"], record.get("sections"), flush=True)
                report.append(record)
                output.seek(0)
                json.dump(dict(cases=report, responses=captured), output, ensure_ascii=False, indent=2)
                output.truncate()
                output.flush()
                if not args.replay and not captured:
                    raise SystemExit("真实 Agent 未返回结果，停止后续调用")
            finally:
                while test._cleanups:
                    cleanup, values, options = test._cleanups.pop()
                    result = cleanup(*values, **options)
                    if inspect.isawaitable(result):
                        await result


real_understand = PlanningClient.understand_goal
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--agent-env", type=Path, help="已运行本机 Agent 的环境文件，仅取委托令牌")
    mode.add_argument("--replay", type=Path, help="只回放已保存的 Agent 输出，零模型调用")
    parser.add_argument("--group", choices=["R", "H"])
    parser.add_argument("--output", type=Path, required=True)
    asyncio.run(main(parser.parse_args()))

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
