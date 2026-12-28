"""不重放付费返回。用冻结合成原件验证局部编辑、诊断、预算和独立浏览器判据。"""
import asyncio
import json
import os
from types import SimpleNamespace

import pytest

from app.services import visual_pipeline as pipeline
from tools import visual_w14_repair_lab as lab
from test_visual_w14_repair_probe import COMMENT, FAULT, digest, frozen, patch, request_for

REGION = (13, 15)
GUARD = "if(!s.size)return 'empty_removal_rejected'"
SENTINEL = "合成哨兵不可出现在报告中"


def independent_cases(frozen):
    # 增加未向模型提供的反例：从尾部删空后，拒绝不应把最近结果 B 改成 C。
    case = dict(name="从尾部删空后再次删除", steps=[
        dict(action="click", selector="#do_pop_rear", value="") for _ in range(3)],
        expected=dict(items=[], size=0, last_result="B", reason="empty_removal_rejected",
                      index=3, inputs=["pop_rear"] * 3))
    return frozen["cases"] + [case]


def exercise(frozen, path, answer, *, prior=0, prompt=1048):
    request = request_for(frozen)
    cases = independent_cases(frozen)
    original = digest(frozen)
    completion = SimpleNamespace(content=answer if isinstance(answer, str) else json.dumps(answer),
                                 prompt_tokens=prompt, completion_tokens=316)
    candidate = asyncio.run(lab.evaluate(request, completion, lines=REGION, cases=cases,
                                        report_path=path, prior_tokens=prior))
    assert digest(frozen) == original
    raw = path.read_text("utf8")
    assert SENTINEL not in raw and FAULT not in raw and "script>" not in raw
    report = json.loads(raw)
    assert report["source"] == pipeline.digest(request.artifact["html"])
    assert report["cases"] == pipeline.digest(cases)
    assert report["prompt"] == prompt and report["output"] == 316
    assert (candidate is not None) == (report["reason"] == "verified")
    return report


@pytest.mark.parametrize("answer,stage,reason", [
    (SENTINEL, "parse", "json_object"),
    (dict(html=SENTINEL), "patch", "patch_required"),
    (dict(changes=[dict(before=SENTINEL)]), "parse", "patch_schema"),
    (dict(changes=patch(COMMENT)["changes"] + patch(FAULT)["changes"]), "patch", "patch_count"),
    (patch(SENTINEL), "patch", "match_missing"),
    (patch("s.size"), "patch", "match_multiple"),
    (patch(FAULT, FAULT), "patch", "unchanged"),
    (patch("s.size===4", "s.size===8"), "scope", "outside_region"),
    (patch(FAULT, "</script><script>"), "scope", "script_boundary"),
    (patch(FAULT, "fetch('https://example.invalid')"), "static", "api"),
])
def test_rejection_before_browser(monkeypatch, frozen, tmp_path, answer, stage, reason):
    async def forbidden(*args):
        pytest.fail("被拒内容不能进入隔离执行器")
    monkeypatch.setattr(pipeline, "inspect_browser", forbidden)
    result = exercise(frozen, tmp_path / "result.json", answer)
    assert (result["stage"], result["reason"]) == (stage, reason)


def test_contract_and_usage(frozen, tmp_path):
    path = tmp_path / "usage.json"
    assert exercise(frozen, path, patch(FAULT), prompt=None)["reason"] == "unknown_usage"
    with pytest.raises(FileExistsError):
        exercise(frozen, path, patch(FAULT))
    assert exercise(frozen, tmp_path / "limit.json", patch(FAULT), prior=98636)["reason"] == "budget"
    task = json.loads(frozen["messages"][1]["content"])
    task["artifact"]["snapshot_fields"]["reason"]["text_data"] = True
    frozen["messages"][1]["content"] = json.dumps(task)
    report = exercise(frozen, tmp_path / "contract.json", patch(FAULT))
    assert (report["stage"], report["reason"]) == ("contract", "text_kind")


def test_browser_evidence_is_not_forwarded(monkeypatch, frozen, tmp_path):
    async def inspect(html, cases):
        return [dict(name=case["name"], width=width, ok=False, matched=False,
                     mismatches=[dict(key=SENTINEL, actual=SENTINEL), dict(key="size", actual=SENTINEL)])
                for width in (390, 960, 360, 768) for case in cases]
    monkeypatch.setattr(pipeline, "inspect_browser", inspect)
    result = exercise(frozen, tmp_path / "result.json", patch(FAULT))
    assert result["feedback"] == dict(width=390, field="size")
    assert result["reason"] == "behavior_mismatch"


@pytest.mark.skipif(os.getenv("W14_CY_DOCKER") != "1", reason="仅显式运行本地无网 Docker")
@pytest.mark.parametrize("name,answer,passed", [
    ("statement", patch(FAULT), 20),
    ("line", patch("    " + FAULT + "\n"), 20),
    ("space", patch(FAULT, " "), 20),
    ("joint", patch("    // " + COMMENT + "\n    " + FAULT + "\n"), 20),
    ("block", patch(FAULT + "\n    " + GUARD, "if(s.size===0){return 'empty_removal_rejected'}"), 20),
    ("comment", patch(COMMENT), 4),
    ("wrong", patch(FAULT, "if(!s.size)s.last_result='B';"), 8),
    ("overfit", patch(FAULT, "if(!s.size)s.last_result='C';"), 16),
])
def test_isolated_verification(frozen, tmp_path, name, answer, passed):
    report = exercise(frozen, tmp_path / (name + ".json"), answer)
    print(name, report["reason"], report["passed"], report["total"], flush=True)
    assert report["total"] == 20 and report["passed"] == passed
    if passed < 20:
        assert report["reason"] == "behavior_mismatch"
        assert report["feedback"]["field"] == "last_result"
    else:
        assert report["reason"] == "verified"


async def diagnostic_pair(frozen):
    """截获标准消息，两组统一限制一次局部补丁。函数没有联网入口。"""
    from learning_agent import visual_apps as agent

    request = request_for(frozen)
    request.context["experiment_control_protocol"] = "playTrace"
    captured = []

    async def capture(messages, **options):
        assert options == dict(thinking=True, max_tokens=24576, retries=0, timeout_seconds=120)
        captured.append(messages)
        return SimpleNamespace(content=json.dumps(patch(FAULT)), prompt_tokens=10, completion_tokens=5)

    await agent.run_app(agent.ModelSettings(), "repair", request, transport=SimpleNamespace(complete=capture))
    standard, = captured
    compact = json.loads(json.dumps(frozen["messages"]))
    for messages in (compact, standard):
        messages[0]["content"] += (
            "本次诊断只接受一个 JSON 对象，唯一格式为"
            '{"changes":[{"before":"唯一的原始连续片段","after":"替换文本"}]}。'
            "只修改发生错误的分支。不要重写整页、改变其他行为或针对样例返回固定结果。")
    return compact, standard


def test_pair_keeps_source_and_hides_extra_case(frozen):
    compact, standard = asyncio.run(diagnostic_pair(frozen))
    tasks = [json.loads(messages[1]["content"]) for messages in (compact, standard)]
    assert tasks[0]["instruction"] == tasks[1]["instruction"]
    assert tasks[0]["artifact"]["html"] == tasks[1]["artifact"]["html"]
    for data in tasks:
        assert data["issues"]["cases"] == [frozen["cases"][1]]
        assert "student_id" not in data and "从尾部删空后再次删除" not in str(data)
    assert digest(compact) != digest(standard)
    assert digest(compact) != digest(frozen["messages"])


def test_overlap_and_incomplete_evidence(frozen, tmp_path, monkeypatch):
    task = json.loads(frozen["messages"][1]["content"])
    task["artifact"]["html"] += "xxx"
    frozen["messages"][1]["content"] = json.dumps(task)
    report = exercise(frozen, tmp_path / "overlap.json", patch("xx"))
    assert report["reason"] == "match_multiple"

    async def incomplete(html, cases):
        return [dict(name=cases[0]["name"], width=960, ok=True)]

    monkeypatch.setattr(pipeline, "inspect_browser", incomplete)
    assert exercise(frozen, tmp_path / "incomplete.json", patch(FAULT))["reason"] == "incomplete"
