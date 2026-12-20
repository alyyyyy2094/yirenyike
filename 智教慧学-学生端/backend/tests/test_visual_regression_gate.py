"""私有历史包建包、去重合并与四宽归并的纯函数回归。

不连接数据库、不启动浏览器、不调用模型；真实隔离浏览器由主控复验。
"""
import asyncio
import copy

import pytest

from app.services import visual_regression as regression
from app.services import visual_regression_gate as gate
from app.services.visual_oracle import freeze_cases


def make_case(index, name=None):
    return {
        "name": name or f"例{index}",
        "steps": [{"action": "click", "selector": f"#c{index}"}],
        "expected": {"value": index},
    }


def make_frozen(cases):
    return freeze_cases([], copy.deepcopy(cases))


def make_pack(cases):
    return gate.build_slot_pack(make_frozen(cases))


def test_build_slot_pack_is_stable_numbered_and_all_core():
    cases = [make_case(0, "同名"), make_case(1, "同名"), make_case(2, "同名")]
    fz = make_frozen(cases)
    pack = gate.build_slot_pack(fz)

    assert pack["schema"] == regression.SCHEMA
    assert pack["cases"] == fz.cases
    assert pack["reference_count"] == 0
    assert [entry["id"] for entry in pack["history"]] == ["case-0000", "case-0001", "case-0002"]
    assert all(entry["core"] is True and entry["features"] == [] for entry in pack["history"])
    assert pack["digest"] == regression.build_pack(fz, pack["history"])["digest"]
    assert gate.build_slot_pack(fz) == pack
    assert pack is not fz.cases


def test_build_slot_pack_includes_supplement_cases():
    base = [make_case(0), make_case(1)]
    supplemented = base + [make_case(2, "补测例")]
    pack = make_pack(supplemented)
    assert [case["name"] for case in pack["cases"]] == ["例0", "例1", "补测例"]
    assert len(pack["history"]) == 3


def test_build_slot_pack_rejects_static_case_without_faking_history():
    static = freeze_cases(
        [], [{"name": "静态呈现", "steps": [], "expected": {}}], static=True
    )
    with pytest.raises(gate.RegressionBlocked) as caught:
        gate.build_slot_pack(static)
    assert caught.value.code == "regression_invalid"


def test_public_verification_strips_private_key_without_mutation():
    verification = {"intent": {"goal": "目标"}, gate.PRIVATE_KEY: {"schema": "x"}}
    public = gate.public_verification(verification)
    assert public == {"intent": {"goal": "目标"}}
    assert gate.PRIVATE_KEY in verification


def test_read_private_pack_absent_valid_and_corrupt():
    assert gate.read_private_pack({}) is None
    assert gate.read_private_pack(None) is None
    assert gate.read_private_pack({"intent": {}}) is None

    pack = make_pack([make_case(0)])
    assert gate.read_private_pack({gate.PRIVATE_KEY: pack}) == pack

    corrupt = copy.deepcopy(pack)
    corrupt["cases"][0]["expected"]["value"] = 99
    with pytest.raises(gate.RegressionBlocked) as caught:
        gate.read_private_pack({gate.PRIVATE_KEY: corrupt})
    assert caught.value.code == "regression_invalid"
    assert caught.value.reasons == ["pack_digest_mismatch"]

    with pytest.raises(gate.RegressionBlocked) as caught:
        gate.read_private_pack({gate.PRIVATE_KEY: {"schema": "bad"}})
    assert caught.value.code == "regression_invalid"


def test_merge_preserves_old_core_cases_first_and_dedups_by_content():
    first, second, third = make_case(0), make_case(1), make_case(2)
    base = make_pack([first, second])
    new = make_pack([copy.deepcopy(second), third])

    merged = gate.merge_packs(base, new)

    assert [case["name"] for case in merged["cases"]] == ["例0", "例1", "例2"]
    assert [entry["id"] for entry in merged["history"]] == ["case-0000", "case-0001", "case-0002"]
    assert all(entry["core"] for entry in merged["history"])
    assert gate.read_private_pack({gate.PRIVATE_KEY: merged}) == merged


def test_merge_rejects_overflowing_capacity_instead_of_dropping_history():
    base_cases = [make_case(index) for index in range(regression.MAX_CASES)]
    base = make_pack(base_cases)
    extra = {"name": "新增", "steps": [{"action": "click", "selector": "#extra"}],
             "expected": {"value": 999}}
    new = make_pack([extra])

    with pytest.raises(gate.RegressionBlocked) as caught:
        gate.merge_packs(base, new)
    assert caught.value.code == "regression_capacity"


def test_store_pack_keeps_old_coverage_when_candidate_has_no_pack():
    base = make_pack([make_case(0)])
    assert gate.store_pack(None, None) is None
    assert gate.store_pack(None, base) == base
    assert gate.store_pack(base, None) == base
    merged = gate.store_pack(base, make_pack([make_case(1)]))
    assert [case["name"] for case in merged["cases"]] == ["例0", "例1"]


def test_four_width_runner_aggregates_by_position_for_duplicate_names():
    cases = [make_case(0, "同名"), make_case(1, "同名")]

    async def passing(html, selected):
        return [dict(name=case["name"], width=width, ok=True, matched=True)
                for width in gate.WIDTHS for case in selected]

    rows = asyncio.run(gate.four_width_runner("<div></div>", passing)(cases))
    assert rows == [dict(index=0, ok=True, matched=True), dict(index=1, ok=True, matched=True)]

    async def one_width_failed(html, selected):
        rows = [dict(width=width, ok=True, matched=True)
                for width in gate.WIDTHS for _ in selected]
        rows[1 * len(selected) + 1]["matched"] = False
        return rows

    result = asyncio.run(gate.four_width_runner("<div></div>", one_width_failed)(cases))
    assert result == [dict(index=0, ok=True, matched=True), dict(index=1, ok=True, matched=False)]


def test_four_width_runner_requires_every_width_and_correct_positions():
    cases = [make_case(0)]

    async def missing(html, selected):
        return [dict(width=width, ok=True, matched=True) for width in gate.WIDTHS][:-1]

    with pytest.raises(ValueError):
        asyncio.run(gate.four_width_runner("<div></div>", missing)(cases))

    async def shifted(html, selected):
        return [dict(width=width, ok=True, matched=True) for width in gate.WIDTHS][::-1]

    with pytest.raises(ValueError):
        asyncio.run(gate.four_width_runner("<div></div>", shifted)(cases))

    async def missing_matched(html, selected):
        return [dict(width=width, ok=True) for width in gate.WIDTHS]

    result = asyncio.run(gate.four_width_runner("<div></div>", missing_matched)(cases))
    assert result == [dict(index=0, ok=True, matched=False)]


@pytest.mark.parametrize(
    "old_stack,new_stack,schema_before,schema_after,expected",
    [
        ({"capacity": 3}, {"capacity": 5}, "shared.stack.v1", "shared.stack.v1",
         "control_protocol_changed"),
        (None, None, "traversal.graph.v1", "traversal.tree.v1", "state_schema_changed"),
        ({"capacity": 3}, None, "shared.stack.v1", "shared.stack.v1",
         "control_protocol_changed"),
        ({"capacity": 3}, {"capacity": 3}, "shared.stack.v1", "shared.stack.v1", None),
        (None, None, "custom", "custom", None),
    ],
)
def test_control_change_flags_capacity_and_protocol(old_stack, new_stack,
                                                    schema_before, schema_after, expected):
    previous = {"artifact": {"shared_stack": old_stack} if old_stack else {}}
    artifact = {"shared_stack": new_stack} if new_stack else {}
    before = {"state_schema": schema_before}
    after = {"state_schema": schema_after}
    assert gate.control_change(previous, artifact, before, after) == expected
