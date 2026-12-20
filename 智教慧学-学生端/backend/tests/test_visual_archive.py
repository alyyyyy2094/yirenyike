import copy
import json

import pytest

from app.services.visual_archive import (
    archive_from_detail,
    compare_archives,
    merge_requirements,
    plan_regression,
)

ORACLE = {
    "scope": "limited",
    "sha256": "sha256-fixture",
    "case_count": 3,
    "reference_count": 2,
    "basis": "independent_reference",
    "candidate_cases": [{"name": "不得复制"}],
}


def make_detail(
    *,
    version=1,
    goal="目标说明",
    required=None,
    excluded=None,
    convention="约定说明",
    required_actions=None,
    state_schema="schema.v1",
    oracle=None,
    intent_extra=None,
    slot_extra=None,
):
    intent = {
        "goal": goal,
        "required": [] if required is None else list(required),
        "excluded": [] if excluded is None else list(excluded),
        "convention": convention,
        "data_policy": "exact",
        "givens": ["input-a"],
        "assumptions": ["assume-a"],
        "supersedes": [],
        "original": "学生原话不应复制",
    }
    if intent_extra:
        intent.update(intent_extra)
    slot = {
        "id": "s1",
        "section_id": "main",
        "delivery": "canvas",
        "form": "交互实验",
        "required_actions": [] if required_actions is None else list(required_actions),
        "acceptance": [{"id": "c1", "check": "验收条件"}],
        "evidence_refs": ["ev1"],
        "state_schema": state_schema,
        "risk": "high",
    }
    if slot_extra:
        slot.update(slot_extra)
    verification = {
        "scope": "limited",
        "validator": "browser-v2",
        "digest": "digest-fixture",
        "checks": [{"id": "c1", "status": "pass", "reason": "通过"}],
        "screenshots": ["data:image/png;base64,secret"],
        "intent": intent,
        "slot": slot,
        "oracle": copy.deepcopy(ORACLE) if oracle is None else oracle,
    }
    return {
        "app_id": "app-secret-id",
        "version": version,
        "parent": 0,
        "head_version": version,
        "source": {"kind": "workspace", "excerpt": "来源原文秘密"},
        "title": "标题",
        "instruction": "学生原话秘密",
        "favorite": False,
        "verification": verification,
        "artifact": {"html": "<div>制品秘密</div>", "runtime_version": "2"},
        "state": {"schema": "schema.v1", "snapshot": {"n": 1}},
        "student_id": 123456,
        "created": 1.0,
    }


def make_archive(**kwargs):
    detail = make_detail(**kwargs)
    return archive_from_detail(detail)


def projection(archive):
    return {
        "required": list(archive["required"]),
        "excluded": list(archive["excluded"]),
        "convention": archive["convention"],
        "required_actions": list(archive["required_actions"]),
    }


def test_archive_from_detail_projects_whitelist_without_sensitive_data():
    detail = make_detail(
        required=["req-a", "req-b"],
        excluded=["excl-a"],
        required_actions=["action-a"],
        intent_extra={"private_note": "不复制"},
        slot_extra={"private_slot": "不复制"},
    )
    original = copy.deepcopy(detail)
    result = archive_from_detail(detail)

    assert result == {
        "version": 1,
        "goal": "目标说明",
        "required": ["req-a", "req-b"],
        "excluded": ["excl-a"],
        "convention": "约定说明",
        "required_actions": ["action-a"],
        "state_schema": "schema.v1",
        "oracle": {
            "scope": "limited",
            "sha256": "sha256-fixture",
            "case_count": 3,
            "reference_count": 2,
            "basis": "independent_reference",
        },
        "incomplete": False,
    }
    assert detail == original
    assert "html" not in result
    assert "state" not in result
    assert "source" not in result
    assert "instruction" not in result
    assert "student_id" not in result
    assert "candidate_cases" not in result["oracle"]
    assert "private_note" not in result
    assert "private_slot" not in result
    json.dumps(result, allow_nan=False)


def test_archive_from_detail_legacy_missing_fields_are_incomplete():
    empty = archive_from_detail({"version": 1, "verification": {}})
    assert empty == {
        "version": 1,
        "goal": "",
        "required": [],
        "excluded": [],
        "convention": "",
        "required_actions": [],
        "state_schema": "",
        "oracle": {},
        "incomplete": True,
    }

    missing_verification = archive_from_detail({"version": 2})
    assert missing_verification["goal"] == ""
    assert missing_verification["required"] == []
    assert missing_verification["oracle"] == {}
    assert missing_verification["incomplete"] is True

    none_containers = archive_from_detail(
        {
            "version": 3,
            "verification": {"intent": None, "slot": None, "oracle": None},
        }
    )
    assert none_containers["required"] == []
    assert none_containers["required_actions"] == []
    assert none_containers["state_schema"] == ""
    assert none_containers["incomplete"] is True

    partial = archive_from_detail(
        {
            "version": 4,
            "verification": {
                "intent": {"goal": "部分目标"},
                "slot": {"state_schema": "partial.v1"},
                "oracle": {"scope": "limited"},
            },
        }
    )
    assert partial["goal"] == "部分目标"
    assert partial["required"] == []
    assert partial["excluded"] == []
    assert partial["convention"] == ""
    assert partial["state_schema"] == "partial.v1"
    assert partial["oracle"] == {"scope": "limited"}
    assert partial["incomplete"] is True

    missing_goal = make_archive(goal="")
    assert missing_goal["incomplete"] is True


@pytest.mark.parametrize(
    "detail",
    [
        None,
        [],
        {},
        {"version": 0, "verification": {}},
        {"version": -1, "verification": {}},
        {"version": True, "verification": {}},
        {"version": "1", "verification": {}},
        {"version": 1, "verification": []},
        {"version": 1, "verification": {"intent": []}},
        {"version": 1, "verification": {"intent": {"goal": 1}}},
        {"version": 1, "verification": {"intent": {"required": "x"}}},
        {"version": 1, "verification": {"intent": {"required": ["ok", 2]}}},
        {"version": 1, "verification": {"intent": {"excluded": [None]}}},
        {"version": 1, "verification": {"intent": {"convention": 1}}},
        {"version": 1, "verification": {"slot": []}},
        {"version": 1, "verification": {"slot": {"required_actions": "x"}}},
        {"version": 1, "verification": {"slot": {"required_actions": [1]}}},
        {"version": 1, "verification": {"slot": {"state_schema": 1}}},
        {"version": 1, "verification": {"oracle": []}},
        {"version": 1, "verification": {"oracle": {"scope": 1}}},
        {"version": 1, "verification": {"oracle": {"sha256": None}}},
        {"version": 1, "verification": {"oracle": {"case_count": -1}}},
        {"version": 1, "verification": {"oracle": {"reference_count": True}}},
        {"version": 1, "verification": {"oracle": {"case_count": 1.5}}},
    ],
)
def test_archive_from_detail_rejects_invalid_types(detail):
    with pytest.raises(ValueError):
        archive_from_detail(detail)


def test_archive_from_detail_error_does_not_include_student_content():
    secret = "私密要求内容"
    with pytest.raises(ValueError) as caught:
        archive_from_detail(
            {
                "version": 1,
                "verification": {
                    "intent": {"required": [secret, 7]},
                    "slot": {},
                    "oracle": {},
                },
            }
        )
    assert secret not in str(caught.value)


def test_archive_from_detail_does_not_share_nested_references():
    detail = make_detail(required=["req-a"], oracle=copy.deepcopy(ORACLE))
    detail["verification"]["intent"]["required"].append("req-b")
    first = archive_from_detail(detail)
    second = archive_from_detail(detail)
    assert first["required"] is not detail["verification"]["intent"]["required"]
    assert first["required"] is not second["required"]
    assert first["oracle"] is not detail["verification"]["oracle"]
    assert first["oracle"] is not second["oracle"]
    first["required"].append("changed")
    first["oracle"]["sha256"] = "changed"
    assert "changed" not in detail["verification"]["intent"]["required"]
    assert detail["verification"]["oracle"]["sha256"] == "sha256-fixture"
    assert second["required"] == ["req-a", "req-b"]
    assert second["oracle"]["sha256"] == "sha256-fixture"


def test_merge_requirements_ten_consecutive_edits_keep_history():
    initial = make_archive(
        excluded=["固定分区"],
        convention="从零开始",
        required_actions=["复位"],
    )
    previous = projection(initial)
    accumulated = []
    for index in range(10):
        label = f"req-{index}"
        accumulated.append(label)
        intent = {
            "goal": f"第{index}轮目标",
            "required": [label],
            "excluded": [],
            "convention": "从零开始",
            "supersedes": [],
            "other": {"round": index},
        }
        slot = {"id": f"s{index}", "required_actions": [], "state_schema": "schema.v1"}
        intent_before = copy.deepcopy(intent)
        slot_before = copy.deepcopy(slot)
        merged = merge_requirements(previous, intent, slot)
        assert intent == intent_before
        assert slot == slot_before
        assert merged["intent"]["required"] == accumulated
        assert merged["intent"]["excluded"] == ["固定分区"]
        assert merged["slot"]["required_actions"] == ["复位"]
        assert merged["intent"]["other"] == {"round": index}
        previous = {
            "required": list(merged["intent"]["required"]),
            "excluded": list(merged["intent"]["excluded"]),
            "convention": merged["intent"]["convention"],
            "required_actions": list(merged["slot"]["required_actions"]),
        }
    final_archive = archive_from_detail(
        make_detail(
            goal="最终目标",
            required=previous["required"],
            excluded=previous["excluded"],
            convention=previous["convention"],
            required_actions=previous["required_actions"],
        )
    )
    assert final_archive["required"] == accumulated
    assert final_archive["excluded"] == ["固定分区"]
    assert final_archive["required_actions"] == ["复位"]
    assert final_archive["incomplete"] is False


def test_merge_requirements_explicit_replacement_and_preserves_other_fields():
    previous = {
        "required": ["动画"],
        "excluded": ["声音"],
        "convention": "升序",
        "required_actions": ["暂停"],
    }
    intent = {
        "goal": "新目标",
        "convention": "降序",
        "supersedes": ["升序", "动画", "暂停"],
        "data_policy": "exact",
        "givens": ["g1"],
        "assumptions": [],
        "nested": {"items": [1, 2]},
    }
    slot = {
        "id": "s1",
        "delivery": "canvas",
        "required_actions": ["新操作"],
        "acceptance": [{"id": "c1", "check": "可测"}],
        "nested": {"items": [3]},
    }
    previous_before = copy.deepcopy(previous)
    intent_before = copy.deepcopy(intent)
    slot_before = copy.deepcopy(slot)
    merged = merge_requirements(previous, intent, slot)

    assert merged["intent"]["required"] == []
    assert merged["intent"]["excluded"] == ["声音"]
    assert merged["intent"]["convention"] == "降序"
    assert merged["slot"]["required_actions"] == ["新操作"]
    assert merged["intent"]["goal"] == "新目标"
    assert merged["intent"]["data_policy"] == "exact"
    assert merged["intent"]["givens"] == ["g1"]
    assert merged["intent"]["nested"] == {"items": [1, 2]}
    assert merged["slot"]["acceptance"] == [{"id": "c1", "check": "可测"}]
    assert merged["slot"]["nested"] == {"items": [3]}
    assert previous == previous_before
    assert intent == intent_before
    assert slot == slot_before

    merged["intent"]["nested"]["items"].append(9)
    merged["slot"]["acceptance"][0]["id"] = "changed"
    assert intent["nested"]["items"] == [1, 2]
    assert slot["acceptance"][0]["id"] == "c1"


def test_merge_requirements_keeps_old_items_without_keyword_guessing():
    previous = {
        "required": ["保留A", "旧能力"],
        "excluded": ["排除A"],
        "convention": "升序",
        "required_actions": ["复位", "暂停"],
    }
    intent = {
        "goal": "不要旧能力，取消排除A",
        "required": ["新能力", "保留A"],
        "excluded": ["新排除"],
        "convention": "升序",
    }
    slot = {"required_actions": ["复位", "步进"]}
    merged = merge_requirements(previous, intent, slot)
    assert merged["intent"]["required"] == ["保留A", "旧能力", "新能力"]
    assert merged["intent"]["excluded"] == ["排除A", "新排除"]
    assert merged["slot"]["required_actions"] == ["复位", "暂停", "步进"]


def test_merge_requirements_ordered_dedupe_and_explicit_supersede():
    previous = {
        "required": ["a", "b", "c"],
        "excluded": ["x", "y"],
        "convention": "约定",
        "required_actions": ["p", "q"],
    }
    intent = {
        "required": ["d", "a", "c", "d"],
        "excluded": [],
        "convention": "约定",
        "supersedes": ["b"],
    }
    slot = {"required_actions": ["q", "r", "q"]}
    merged = merge_requirements(previous, intent, slot)
    assert merged["intent"]["required"] == ["a", "c", "d"]
    assert merged["intent"]["excluded"] == ["x", "y"]
    assert merged["slot"]["required_actions"] == ["p", "q", "r"]


def test_merge_requirements_rejects_unknown_supersede_conflict_and_convention():
    previous = {
        "required": ["动画"],
        "excluded": ["声音"],
        "convention": "升序",
        "required_actions": ["暂停"],
    }
    with pytest.raises(ValueError, match="替代") as unknown:
        merge_requirements(
            previous,
            {"convention": "升序", "supersedes": ["秘密未知条目"]},
            {},
        )
    assert "秘密未知条目" not in str(unknown.value)

    with pytest.raises(ValueError, match="冲突"):
        merge_requirements(
            previous,
            {"required": ["声音"], "convention": "升序"},
            {},
        )
    with pytest.raises(ValueError, match="冲突"):
        merge_requirements(
            previous,
            {"required": ["新要求"], "excluded": ["动画"], "convention": "升序"},
            {},
        )
    with pytest.raises(ValueError, match="冲突"):
        merge_requirements(
            previous,
            {"convention": "升序"},
            {"required_actions": ["声音"]},
        )

    with pytest.raises(ValueError, match="约定"):
        merge_requirements(previous, {"convention": "降序"}, {})
    with pytest.raises(ValueError, match="约定"):
        merge_requirements(previous, {}, {})
    replaced = merge_requirements(
        previous,
        {"convention": "降序", "supersedes": ["升序"]},
        {},
    )
    assert replaced["intent"]["convention"] == "降序"
    assert replaced["intent"]["required"] == ["动画"]


def test_merge_requirements_capacity_boundaries():
    previous_23 = {
        "required": [f"r{i}" for i in range(23)],
        "excluded": [],
        "convention": "c",
        "required_actions": [],
    }
    merged = merge_requirements(
        previous_23,
        {"required": ["r23"], "convention": "c"},
        {},
    )
    assert len(merged["intent"]["required"]) == 24

    with pytest.raises(ValueError, match="容量"):
        merge_requirements(
            previous_23,
            {"required": ["r23", "r24"], "convention": "c"},
            {},
        )

    previous_24 = {
        "required": [f"r{i}" for i in range(24)],
        "excluded": [],
        "convention": "c",
        "required_actions": [],
    }
    deduped = merge_requirements(
        previous_24,
        {"required": ["r0"], "convention": "c"},
        {},
    )
    assert len(deduped["intent"]["required"]) == 24

    with pytest.raises(ValueError, match="容量"):
        merge_requirements(
            previous_24,
            {"required": [f"x{i}" for i in range(25)], "convention": "c"},
            {},
        )
    with pytest.raises(ValueError, match="容量"):
        merge_requirements(
            {"required": [f"r{i}" for i in range(25)], "excluded": [], "convention": "c", "required_actions": []},
            {"convention": "c"},
            {},
        )
    with pytest.raises(ValueError, match="容量"):
        merge_requirements(
            previous_24,
            {"convention": "c", "supersedes": [f"r{i}" for i in range(24)] + ["c"]},
            {},
        )
    with pytest.raises(ValueError, match="容量"):
        merge_requirements(
            {"required": [], "excluded": [], "convention": "c", "required_actions": []},
            {"convention": "c"},
            {"required_actions": [f"a{i}" for i in range(25)]},
        )


@pytest.mark.parametrize(
    "previous,intent,slot",
    [
        (None, {}, {}),
        ([], {}, {}),
        ({}, {}, {}),
        ({"required": [], "excluded": [], "convention": "c"}, {}, {}),
        ({"required": "x", "excluded": [], "convention": "c", "required_actions": []}, {}, {}),
        ({"required": [], "excluded": [1], "convention": "c", "required_actions": []}, {}, {}),
        ({"required": [], "excluded": [], "convention": 1, "required_actions": []}, {}, {}),
        ({"required": [], "excluded": [], "convention": "c", "required_actions": "x"}, {}, {}),
        ({"required": [], "excluded": [], "convention": "c", "required_actions": []}, None, {}),
        ({"required": [], "excluded": [], "convention": "c", "required_actions": []}, [], {}),
        ({"required": [], "excluded": [], "convention": "c", "required_actions": []}, {"supersedes": "x"}, {}),
        ({"required": [], "excluded": [], "convention": "c", "required_actions": []}, {"supersedes": [1]}, {}),
        ({"required": [], "excluded": [], "convention": "c", "required_actions": []}, {"required": "x"}, {}),
        ({"required": [], "excluded": [], "convention": "c", "required_actions": []}, {"excluded": [1]}, {}),
        ({"required": [], "excluded": [], "convention": "c", "required_actions": []}, {"convention": 1}, {}),
        ({"required": [], "excluded": [], "convention": "c", "required_actions": []}, {}, []),
        ({"required": [], "excluded": [], "convention": "c", "required_actions": []}, {}, {"required_actions": "x"}),
        ({"required": [], "excluded": [], "convention": "c", "required_actions": []}, {}, {"required_actions": [1]}),
        ({"required": [], "excluded": [], "convention": "c", "required_actions": []}, {"other": ("tuple",)}, {}),
    ],
)
def test_merge_requirements_rejects_invalid_types(previous, intent, slot):
    with pytest.raises(ValueError):
        merge_requirements(previous, intent, slot)


def test_merge_requirements_errors_do_not_leak_content():
    secret = "学生私密内容"
    with pytest.raises(ValueError) as caught:
        merge_requirements(
            {
                "required": [],
                "excluded": [secret],
                "convention": "c",
                "required_actions": [],
            },
            {"required": [secret], "convention": "c"},
            {},
        )
    assert secret not in str(caught.value)


def test_compare_archives_added_removed_order_and_flags():
    before = make_archive(
        goal="目标一",
        required=["a", "b", "c"],
        excluded=["x"],
        convention="升序",
        required_actions=["act1", "act2"],
        state_schema="schema.a",
    )
    after = make_archive(
        goal="目标二",
        required=["c", "d", "a", "d"],
        excluded=["y", "x", "z"],
        convention="降序",
        required_actions=["act2", "act3"],
        state_schema="schema.b",
    )
    before_before = copy.deepcopy(before)
    after_before = copy.deepcopy(after)
    result = compare_archives(before, after)

    assert result == {
        "added": {
            "required": ["d"],
            "excluded": ["y", "z"],
            "required_actions": ["act3"],
        },
        "removed": {
            "required": ["b"],
            "excluded": [],
            "required_actions": ["act1"],
        },
        "goal_changed": True,
        "convention_changed": True,
        "schema_changed": True,
        "incomplete": False,
    }
    assert before == before_before
    assert after == after_before
    result["added"]["required"].append("changed")
    result["removed"]["required"].append("changed")
    assert before["required"] == ["a", "b", "c"]
    assert after["required"] == ["c", "d", "a", "d"]
    json.dumps(result, allow_nan=False)


def test_compare_archives_marks_missing_evidence_incomplete():
    complete = make_archive(required=["a"])
    old = archive_from_detail({"version": 1, "verification": {}})
    assert old["incomplete"] is True
    result = compare_archives(old, complete)
    assert result["incomplete"] is True
    assert result["goal_changed"] is True
    assert result["convention_changed"] is True
    assert result["schema_changed"] is True
    assert result["added"]["required"] == ["a"]

    partial_oracle = make_archive(required=["a"])
    partial_oracle["oracle"] = {"scope": "limited"}
    partial_oracle["incomplete"] = False
    assert compare_archives(partial_oracle, complete)["incomplete"] is True


@pytest.mark.parametrize(
    "before,after",
    [
        (None, {}),
        ([], {}),
        ({}, []),
        ({}, {}),
        (
            {**make_archive(), "goal": 1},
            make_archive(),
        ),
        (
            {**make_archive(), "required": "x"},
            make_archive(),
        ),
        (
            {**make_archive(), "excluded": [1]},
            make_archive(),
        ),
        (
            {**make_archive(), "required_actions": [None]},
            make_archive(),
        ),
        (
            {**make_archive(), "convention": 1},
            make_archive(),
        ),
        (
            {**make_archive(), "state_schema": 1},
            make_archive(),
        ),
        (
            {**make_archive(), "oracle": []},
            make_archive(),
        ),
        (
            {**make_archive(), "incomplete": 1},
            make_archive(),
        ),
        (
            {**make_archive(), "version": True},
            make_archive(),
        ),
        (
            {key: value for key, value in make_archive().items() if key != "required"},
            make_archive(),
        ),
    ],
)
def test_compare_archives_rejects_invalid_input(before, after):
    with pytest.raises(ValueError):
        compare_archives(before, after)


def test_compare_archives_error_does_not_leak_content():
    before = make_archive(required=["私密旧要求"])
    before["required"].append(123)
    with pytest.raises(ValueError) as caught:
        compare_archives(before, make_archive())
    assert "私密旧要求" not in str(caught.value)


def test_plan_regression_targeted_keeps_core_cases_in_order():
    before = make_archive(required=["a"], required_actions=["op"])
    after = copy.deepcopy(before)
    history = [
        {"id": "case-1", "features": ["a"], "core": True},
        {"id": "case-2", "features": ["op"], "core": False},
        {"id": "case-3", "features": ["b"], "core": True},
    ]
    result = plan_regression(before, after, history, [])
    assert result == {
        "mode": "targeted",
        "case_ids": ["case-1", "case-3"],
        "unapproved": [],
        "review_ids": [],
        "reasons": ["core_cases_only"],
    }
    assert set(result) == {"mode", "case_ids", "unapproved", "review_ids", "reasons"}
    assert "passed" not in result and "executed" not in result
    json.dumps(result, allow_nan=False)


def test_plan_regression_full_when_no_core_cases():
    archive = make_archive(required=["a"])
    history = [
        {"id": "case-1", "features": ["a"], "core": False},
        {"id": "case-2", "features": ["b"], "core": False},
    ]
    result = plan_regression(archive, archive, history, [])
    assert result["mode"] == "full"
    assert result["case_ids"] == ["case-1", "case-2"]
    assert result["reasons"] == ["no_core_cases"]
    assert result["review_ids"] == []
    assert result["unapproved"] == []


@pytest.mark.parametrize(
    "after_kwargs,expected_reason",
    [
        ({"goal": "目标变化"}, "goal_changed"),
        ({"convention": "约定变化"}, "convention_changed"),
        ({"state_schema": "schema.v2"}, "schema_changed"),
        ({"required": ["a", "新增要求"]}, "functional_change"),
        ({"required": []}, "functional_change"),
        ({"excluded": ["新增排除"]}, "functional_change"),
        ({"required_actions": ["op", "新增操作"]}, "functional_change"),
    ],
)
def test_plan_regression_full_on_material_changes(after_kwargs, expected_reason):
    before = make_archive(
        required=["a"],
        excluded=[],
        convention="约定",
        required_actions=["op"],
        state_schema="schema.v1",
    )
    after_kwargs_full = {
        "goal": before["goal"],
        "required": list(before["required"]),
        "excluded": list(before["excluded"]),
        "convention": before["convention"],
        "required_actions": list(before["required_actions"]),
        "state_schema": before["state_schema"],
    }
    after_kwargs_full.update(after_kwargs)
    after = make_archive(**after_kwargs_full)
    history = [
        {"id": "case-2", "features": ["a"], "core": True},
        {"id": "case-1", "features": ["op"], "core": False},
    ]
    approved = []
    if after_kwargs == {"required": []}:
        approved = ["a"]
    result = plan_regression(before, after, history, approved)
    assert result["mode"] == "full"
    assert result["case_ids"] == ["case-2", "case-1"]
    assert expected_reason in result["reasons"]
    assert result["unapproved"] == []


def test_plan_regression_approved_removals_keep_all_tests_and_review_ids():
    before = make_archive(
        required=["a", "b", "c"],
        excluded=["x"],
        required_actions=["op1", "op2"],
    )
    after = make_archive(
        required=["a", "c"],
        excluded=[],
        required_actions=["op1"],
    )
    history = [
        {"id": "case-1", "features": ["a"], "core": True},
        {"id": "case-b", "features": ["b", "other"], "core": False},
        {"id": "case-x", "features": ["x"], "core": True},
        {"id": "case-op", "features": ["op2"], "core": False},
    ]
    result = plan_regression(before, after, history, ["op2", "x", "b"])
    assert result["mode"] == "full"
    assert result["case_ids"] == ["case-1", "case-b", "case-x", "case-op"]
    assert result["unapproved"] == []
    assert result["review_ids"] == ["case-b", "case-x", "case-op"]
    assert "functional_change" in result["reasons"]


def test_plan_regression_unapproved_removals_block_and_preserve_order():
    before = make_archive(
        required=["r1", "r2"],
        excluded=["e1", "e2"],
        required_actions=["a1", "a2"],
    )
    after = make_archive(required=[], excluded=[], required_actions=[])
    history = [{"id": "case-1", "features": ["r1"], "core": True}]
    result = plan_regression(before, after, history, [])
    assert result["mode"] == "blocked"
    assert result["case_ids"] == []
    assert result["review_ids"] == []
    assert result["unapproved"] == ["r1", "r2", "e1", "e2", "a1", "a2"]
    assert result["reasons"] == ["unapproved_removals"]

    partial = plan_regression(before, after, history, ["r1", "e2", "a1"])
    assert partial["mode"] == "blocked"
    assert partial["unapproved"] == ["r2", "e1", "a2"]
    assert partial["reasons"] == ["unapproved_removals"]


def test_plan_regression_missing_or_incomplete_archive_blocks():
    archive = make_archive(required=["a"])
    history = [{"id": "case-1", "features": ["a"], "core": True}]

    for before, after, expected_reason in [
        (None, archive, "missing_archive"),
        (archive, None, "missing_archive"),
        ({}, archive, "missing_archive"),
        (archive, {}, "missing_archive"),
        (
            archive_from_detail({"version": 1, "verification": {}}),
            archive,
            "incomplete_archive",
        ),
        (
            {**archive, "incomplete": True},
            archive,
            "incomplete_archive",
        ),
    ]:
        result = plan_regression(before, after, history, [])
        assert result["mode"] == "blocked"
        assert expected_reason in result["reasons"]
        assert result["case_ids"] == []
        assert result["review_ids"] == []

    partial_oracle = copy.deepcopy(archive)
    partial_oracle["oracle"] = {"scope": "limited"}
    result = plan_regression(partial_oracle, archive, history, [])
    assert result["mode"] == "blocked"
    assert "incomplete_archive" in result["reasons"]


def test_plan_regression_missing_history_evidence_blocks():
    archive = make_archive(required=["a"])
    result = plan_regression(archive, archive, [], [])
    assert result == {
        "mode": "blocked",
        "case_ids": [],
        "unapproved": [],
        "review_ids": [],
        "reasons": ["missing_test_evidence"],
    }

    removed = make_archive(required=[])
    result = plan_regression(archive, removed, [], [])
    assert result["mode"] == "blocked"
    assert result["unapproved"] == ["a"]
    assert "missing_test_evidence" in result["reasons"]
    assert "unapproved_removals" in result["reasons"]


def test_plan_regression_rejects_duplicate_ids_invalid_types_and_unknown_approval():
    archive = make_archive(required=["a"])
    history = [{"id": "case-1", "features": ["a"], "core": True}]
    secret_id = "私密用例编号"
    with pytest.raises(ValueError) as duplicate:
        plan_regression(
            archive,
            archive,
            [
                {"id": secret_id, "features": ["a"], "core": True},
                {"id": secret_id, "features": ["a"], "core": False},
            ],
            [],
        )
    assert secret_id not in str(duplicate.value)

    secret_approval = "私密未知授权"
    with pytest.raises(ValueError) as unknown:
        plan_regression(archive, archive, history, [secret_approval])
    assert secret_approval not in str(unknown.value)

    invalid_cases = [
        (archive, archive, "not-list", []),
        (archive, archive, [None], []),
        (archive, archive, [{"id": "c1", "features": ["a"]}], []),
        (archive, archive, [{"id": 1, "features": ["a"], "core": True}], []),
        (archive, archive, [{"id": " ", "features": ["a"], "core": True}], []),
        (archive, archive, [{"id": "c1", "features": "a", "core": True}], []),
        (archive, archive, [{"id": "c1", "features": [1], "core": True}], []),
        (archive, archive, [{"id": "c1", "features": ["a"], "core": 1}], []),
        (archive, archive, [{"id": "c1", "features": ["a"], "core": "true"}], []),
        (archive, archive, history, "not-list"),
        (archive, archive, history, [1]),
        (archive, archive, history, [None]),
        ("not-dict", archive, history, []),
        (archive, [], history, []),
        ({**archive, "incomplete": "yes"}, archive, history, []),
    ]
    for before, after, cases, approved in invalid_cases:
        with pytest.raises(ValueError):
            plan_regression(before, after, cases, approved)


def test_plan_regression_does_not_mutate_inputs_or_share_nested_lists():
    before = make_archive(required=["a", "b"])
    after = make_archive(required=["a"])
    history = [
        {"id": "case-1", "features": ["a"], "core": True},
        {"id": "case-2", "features": ["b"], "core": False},
    ]
    approved = ["b"]
    snapshots = (copy.deepcopy(before), copy.deepcopy(after), copy.deepcopy(history), copy.deepcopy(approved))
    first = plan_regression(before, after, history, approved)
    second = plan_regression(before, after, history, approved)
    assert (before, after, history, approved) == snapshots
    assert first["case_ids"] is not second["case_ids"]
    assert first["review_ids"] is not second["review_ids"]
    assert first["unapproved"] is not second["unapproved"]
    assert first["reasons"] is not second["reasons"]
    first["case_ids"].append("changed")
    first["review_ids"].append("changed")
    assert history[0]["id"] == "case-1"
    assert second["case_ids"] == ["case-1", "case-2"]
    assert second["review_ids"] == ["case-2"]


def test_ten_rounds_of_archive_evolution_keep_all_features_and_tests():
    initial = make_archive(
        goal="初始目标",
        required=["base"],
        excluded=["excluded-keep"],
        convention="约定",
        required_actions=["reset"],
        state_schema="schema.v1",
    )
    history = [
        {"id": "core-case", "features": ["base"], "core": True},
        {"id": "action-case", "features": ["reset"], "core": False},
    ]
    previous = initial
    for index in range(10):
        new_label = f"feature-{index}"
        merged = merge_requirements(
            projection(previous),
            {
                "goal": "初始目标",
                "required": [new_label],
                "excluded": [],
                "convention": "约定",
                "supersedes": [],
            },
            {"required_actions": []},
        )
        current = make_archive(
            goal=merged["intent"]["goal"],
            required=merged["intent"]["required"],
            excluded=merged["intent"]["excluded"],
            convention=merged["intent"]["convention"],
            required_actions=merged["slot"]["required_actions"],
            state_schema="schema.v1",
        )
        selection = plan_regression(previous, current, history, [])
        assert selection["mode"] == "full"
        assert selection["case_ids"] == ["core-case", "action-case"]
        assert selection["review_ids"] == []
        assert "functional_change" in selection["reasons"]
        assert new_label in current["required"]
        assert current["excluded"] == ["excluded-keep"]
        assert current["required_actions"] == ["reset"]
        previous = current
    assert previous["required"] == ["base"] + [f"feature-{index}" for index in range(10)]
    assert len(previous["required"]) == 11
    assert previous["incomplete"] is False


def test_protocol_change_forces_full_regression_and_keeps_all_history():
    before = make_archive(state_schema="schema.v1", required=["a"])
    after = make_archive(state_schema="schema.v2", required=["a"])
    history = [
        {"id": "case-1", "features": ["a"], "core": True},
        {"id": "case-2", "features": ["other"], "core": False},
    ]
    result = plan_regression(before, after, history, [])
    assert result["mode"] == "full"
    assert result["case_ids"] == ["case-1", "case-2"]
    assert result["reasons"] == ["schema_changed"]
    assert result["unapproved"] == []
    assert result["review_ids"] == []
