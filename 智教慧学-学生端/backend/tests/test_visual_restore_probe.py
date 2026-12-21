"""验收缺证时复用已复算的终态，不改写原用例。"""
from copy import deepcopy

from app.services.visual_pipeline import restoration_probe
from app.services.visual_oracle import freeze_cases

CASE = dict(name="压入", steps=[dict(action="click", selector="#push")], expected={"stack": [9]})
INITIAL = {"stack": []}
MISSING = [{"id": "persist", "reason": "缺少真实运行记录"}]
ACCEPTANCE = [{"id": "persist", "check": "刷新后恢复状态"}]


def test_restore_after_original_expectation_is_an_additional_action():
    cases = [deepcopy(CASE)]
    extra = restoration_probe(cases, INITIAL, MISSING, ACCEPTANCE)
    assert cases == [CASE]
    assert len(extra) == 1
    assert extra[0]["restoreAfter"] == 1
    assert extra[0]["steps"][0]["expected"] == CASE["expected"] == extra[0]["expected"]
    assert freeze_cases([], cases + extra).cases == cases + extra


def test_no_unrelated_or_vacuous_checkpoint():
    assert not restoration_probe([CASE], INITIAL, [], ACCEPTANCE)
    assert not restoration_probe([CASE], INITIAL, MISSING, [{"id": "persist", "check": "容量边界"}])
    assert not restoration_probe([CASE], CASE["expected"], MISSING, ACCEPTANCE)
    assert not restoration_probe([CASE], None, MISSING, ACCEPTANCE)
    assert not restoration_probe([dict(CASE, restoreAfter=1)], INITIAL, MISSING, ACCEPTANCE)
