"""中间操作的断言覆盖与来源隔离。"""
import pytest

from app.services.visual_pipeline import freeze_cases, workspace_restore_cases
from tools.audits.visual_intermediate_coverage import audit_intermediate
from tools.visual_w14_minimal_loop import build_browser_cases
from test_visual_w14_fixed_browser_e2e import _raw_contract
from test_visual_w14_open_representatives import TOPICS
from test_visual_w14_process_score import with_intermediate_checks

FIELDS = {"value": {}, "index": {}, "done": {}, "inputs": {}}


def case(value, count, *, expected=None, restore=None):
    steps = [dict(action="fill", selector="#input", value=value)]
    steps.extend(dict(action="click", selector="#next") for _ in range(count))
    if expected is not None:
        steps[1]["expected"] = expected
    result = dict(name="合成", steps=steps, expected={"value": count})
    if restore:
        result["restoreAfter"] = restore
    return result


def test_overlap_and_distinct_inputs():
    frozen = freeze_cases([case("甲", 1)], [
        case("甲", 2, expected={"value": 1}), case("乙", 2, expected={"index": 1, "extra": 0}),
        case("丙", 2, expected={"value": 1}), case("甲", 2)])
    result = audit_intermediate(frozen, FIELDS, ["reference", "model_tests", "model_tests",
                                                  "supplement", "unknown"])
    assert result == dict(prefixes=3, asserted=2, missing=[(3, 2)], progress_only=1,
                          sources=dict(reference=1, model_tests=1, supplement=1, unknown=0))
    assert "甲" not in str(result)
    with pytest.raises(ValueError):
        audit_intermediate(frozen, FIELDS, ["reference"] * 5)


def test_restored_path_cannot_borrow_later_reference():
    frozen = freeze_cases([case("甲", 2)], [case("甲", 3, expected={"value": 1}, restore=2)])
    result = audit_intermediate(frozen, FIELDS)
    assert result["prefixes"] == 2 and result["missing"] == [(2, 3)]
    assert result["sources"]["reference"] == 0
    assert result["sources"]["unknown"] == 1


def test_resume_is_not_a_business_assertion():
    cases = [case("甲", 2)]
    probes = workspace_restore_cases(cases, {"value": 0})
    assert probes[-1]["resumeOnly"]
    result = audit_intermediate(freeze_cases([], cases + probes), FIELDS)
    assert result["prefixes"] == 1 and result["asserted"] == 0
    assert result["progress_only"] == 0
    assert audit_intermediate(freeze_cases([], [case("甲", 1)]), FIELDS)["prefixes"] == 0


@pytest.mark.parametrize("topic", TOPICS, ids=lambda t: t["id"])
def test_frozen_topics(topic):
    contract = _raw_contract(topic)
    cases = build_browser_cases(topic, contract)
    fields = contract["snapshot_fields"]
    baseline = audit_intermediate(freeze_cases([], cases), fields)
    enriched = audit_intermediate(freeze_cases([], with_intermediate_checks(topic, cases)), fields)
    counts = {"deque_endpoints": (6, 0), "recursion_call_return": (7, 0),
              "editable_binary_tree": (3, 0), "tournament_tree": (2, 1)}
    assert (baseline["prefixes"], baseline["asserted"]) == counts[topic["id"]]
    assert baseline["asserted"] <= enriched["asserted"] == baseline["prefixes"]
    assert enriched["sources"]["reference"] == 0


def test_reference_count_does_not_certify_model_order():
    reference = case("甲", 1)
    reference["expected"] = {"size": 1}
    frozen = freeze_cases([reference], [case("甲", 2, expected={"items": ["甲"]}),
                                       case("甲", 2, expected={"index": 1})])
    fields = {**FIELDS, "size": {}, "items": {}}
    origins = ["reference", "model_tests", "supplement"]
    report = audit_intermediate(frozen, fields, origins, field="items")
    assert report["sources"] == dict(reference=0, model_tests=1, supplement=0, unknown=0)
    missing = audit_intermediate(frozen, fields, origins, field="value")
    assert missing["missing"] == [(2, 2)] and missing["progress_only"] == 0
    for invalid in ("index", "inputs", "done", "undeclared"):
        with pytest.raises(ValueError):
            audit_intermediate(frozen, fields, origins, field=invalid)
