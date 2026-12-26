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


def test_workspace_probe_reuses_independent_prefix_without_mutation():
    from app.services.visual_pipeline import workspace_restore_cases

    click = dict(action="click", selector="#next")
    cases = [dict(name="执行到底", steps=[click] * 4, expected={"index": 4}),
             dict(name="前两步", steps=[click] * 2, expected={"index": 2})]
    before = deepcopy(cases)
    prefix, resume = workspace_restore_cases(cases, {"index": 0})
    assert prefix["expected"] == resume["steps"][1]["expected"] == {"index": 2}
    assert resume["expected"] == {"index": 4}
    assert prefix["restoreAfter"] == resume["restoreAfter"] == 2
    assert freeze_cases([], cases + [prefix, resume]).cases[:2] == before
    assert not workspace_restore_cases([resume], {"index": 0})
    assert not workspace_restore_cases(cases, {})
    assert not workspace_restore_cases([dict(cases[0], expected={"index": 0})], {"index": 0})
    assert not workspace_restore_cases([dict(cases[0], steps=[dict(click, action="fill")])], {"index": 0})
    terminal, = workspace_restore_cases(cases[:1], {"index": 0})
    assert terminal["restoreAfter"] == 4
    assert terminal["steps"][-1]["expected"] == terminal["expected"] == {"index": 4}
    resume["steps"][1]["expected"]["index"] = 99
    assert cases == before and prefix["expected"] == {"index": 2}
