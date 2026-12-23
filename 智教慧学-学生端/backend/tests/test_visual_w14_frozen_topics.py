"""W14 四题冻结夹具与独立验收测试；零模型、零网络、零数据库。"""
import copy

import pytest

from app.services import visual_teaching_spec
from app.services import visual_w14_contracts as contracts
from tools import visual_w14_topics as topics


def test_frozen_topics_cover_four_representative_themes_and_stay_immutable():
    report = topics.check_topics()
    assert report["all_ok"] is True
    assert report["topic_count"] == 4
    assert {item["id"] for item in report["topics"]} == {
        "deque_endpoints", "recursion_call_return", "editable_binary_tree", "tournament_tree",
    }
    assert report["semantic_case_count"] == 14
    assert report["metamorphic_case_count"] == 3
    for item in report["topics"]:
        assert item["ok"] is True
        assert item["manifest_ok"] is True
        assert item["preflight_ok"] is True
        assert item["preflight_property_count"] > 0
        assert len(item["spec_digest"]) == 64
        assert len(item["prompt_sha256"]) == 64
        assert all(case["passed"] is True for case in item["cases"])
        assert all(case["passed"] is True for case in item["metamorphic"])


def test_tournament_engine_independent_property_checks_catch_tampered_trace():
    fixture = topics._read_json(topics.FIXTURE_PATH)
    item = next(entry for entry in fixture["topics"] if entry["id"] == "tournament_tree")
    spec = item["spec"]
    case = item["semantic_cases"][1]
    trace = visual_teaching_spec.evaluate_teaching_spec(spec, copy.deepcopy(case["actions"]))
    checks = visual_teaching_spec.independent_property_checks(spec, trace)
    assert all(check["holds"] is True for check in checks)

    tampered = copy.deepcopy(trace)
    tampered["terminal_state"]["winner_index"] = 99
    broken = visual_teaching_spec.independent_property_checks(spec, tampered)
    failed = {check["code"] for check in broken if check["holds"] is not True}
    assert "tournament_state_matches_semantics" in failed
    assert "tournament_tie_leftmost" in failed


def test_tournament_engine_rejects_invalid_spec_and_actions_without_echo():
    fixture = topics._read_json(topics.FIXTURE_PATH)
    item = next(entry for entry in fixture["topics"] if entry["id"] == "tournament_tree")
    spec = item["spec"]
    bad = copy.deepcopy(spec)
    bad["semantics"]["tie"] = "rightmost"
    with pytest.raises(ValueError) as exc:
        visual_teaching_spec.evaluate_teaching_spec(bad, [])
    assert "锦标赛同值约定非法" in str(exc.value)
    with pytest.raises(ValueError):
        visual_teaching_spec.evaluate_teaching_spec(
            spec, [{"action": "update_leaf", "args": {"index": 0, "value": "哨兵"}}],
        )
