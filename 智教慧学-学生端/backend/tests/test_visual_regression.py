import asyncio
import copy
import hashlib
import json

import pytest

from app.services import visual_regression as regression
from app.services.visual_archive import archive_from_detail, plan_regression
from app.services.visual_oracle import FrozenCases, freeze_cases, reference_cases


SHARED_SPEC = dict(
    capacity=5,
    input="#v",
    push_left="#pl",
    push_right="#pr",
    pop_left="#ol",
    pop_right="#orr",
    reset="#reset",
    cells="a",
    left="l",
    right="r",
    accepted="ok",
    removed="out",
)


def compute_digest(pack):
    body = {key: pack[key] for key in regression.DIGEST_FIELDS}
    raw = json.dumps(
        body,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def make_case(index, expected=None, name=None):
    return {
        "name": name or f"用例-{index}",
        "steps": [{"action": "click", "selector": f"#c{index}"}],
        "expected": {"value": index} if expected is None else expected,
    }


def make_frozen(count=1):
    cases = [make_case(index) for index in range(count)]
    return freeze_cases([], cases)


def make_metadata(count=1, *, core_indices=(), features=None):
    return [
        {
            "id": f"case-{index}",
            "features": ["基础"] if features is None else list(features),
            "core": index in core_indices,
        }
        for index in range(count)
    ]


def test_resume_only_requires_original_and_preserves_checkpoint():
    from app.services.visual_pipeline import workspace_restore_cases

    base = make_case(2)
    base["steps"] *= 2
    frozen = freeze_cases([], [base] + workspace_restore_cases([base], {"value": 0}))
    pack = regression.build_pack(frozen, make_metadata(3))
    assert pack["cases"] == frozen.cases
    assert pack["cases"][2]["resumeOnly"] and pack["cases"][2]["restoreAfter"] == 1
    assert pack["digest"] == compute_digest(pack)
    del pack["cases"][2]["resumeOnly"]
    with pytest.raises(ValueError):
        regression.build_pack(freeze_cases([], pack["cases"]), make_metadata(3))


def test_build_pack_real_shared_stack_cases_roundtrip():
    references = reference_cases("共享栈", dict(shared_stack=SHARED_SPEC))
    frozen = freeze_cases(references, [])
    metadata = [
        {
            "id": f"history-{index}",
            "features": ["共享栈", "栈操作"],
            "core": index == 0,
        }
        for index in range(len(references))
    ]
    original_metadata = copy.deepcopy(metadata)

    pack = regression.build_pack(frozen, metadata)

    assert set(pack) == {"schema", "cases", "history", "reference_count", "digest"}
    assert pack["schema"] == "visual.regression.v1"
    assert pack["cases"] == frozen.cases
    assert pack["history"] == original_metadata
    assert pack["reference_count"] == frozen.evidence["reference_count"] == 3
    assert len(pack["cases"]) == len(metadata) == 3
    assert pack["digest"] == compute_digest(pack)
    assert regression.DIGEST_PATTERN.fullmatch(pack["digest"])
    assert json.loads(json.dumps(pack, allow_nan=False, ensure_ascii=False)) == pack

    assert pack["history"] is not metadata
    assert pack["history"][0] is not metadata[0]
    assert pack["history"][0]["features"] is not metadata[0]["features"]
    assert pack["cases"] is not frozen.cases


def test_build_pack_observations_only_and_unicode_canonical_digest():
    frozen = freeze_cases(
        [],
        [make_case(1, {"中文键": 1.5}, name="中文用例")],
    )
    metadata = [
        {"id": "编号-甲", "features": ["中文特征", "浮点"], "core": True},
    ]

    pack = regression.build_pack(frozen, metadata)

    assert pack["reference_count"] == frozen.evidence["reference_count"] == 0
    assert frozen.evidence["basis"] == "observations_only"
    assert pack["digest"] == compute_digest(pack)
    canonical = json.dumps(
        {
            "schema": pack["schema"],
            "cases": pack["cases"],
            "history": pack["history"],
            "reference_count": pack["reference_count"],
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    assert hashlib.sha256(canonical).hexdigest() == pack["digest"]


def test_build_pack_reference_count_matches_evidence_and_basis():
    reference = [make_case(1, {"value": 1}, name="参考用例")]
    dynamic = [make_case(2, {"value": 2}, name="动态用例")]
    frozen = freeze_cases(reference, dynamic)
    metadata = make_metadata(2)

    pack = regression.build_pack(frozen, metadata)

    assert pack["reference_count"] == frozen.evidence["reference_count"] == 1
    assert pack["reference_count"] == 1
    assert frozen.evidence["basis"] == "independent_reference"
    assert len(pack["cases"]) == 2

    single_reference = FrozenCases(json.dumps([make_case(3)]), 1)
    assert regression.build_pack(single_reference, make_metadata(1))["reference_count"] == 1

    too_many_references = FrozenCases(json.dumps([make_case(3)]), 2)
    with pytest.raises(ValueError):
        regression.build_pack(too_many_references, make_metadata(1))

    negative_references = FrozenCases(json.dumps([make_case(3)]), -1)
    with pytest.raises(ValueError):
        regression.build_pack(negative_references, make_metadata(1))


def test_build_pack_keeps_inputs_and_outputs_independent_and_deterministic():
    frozen = make_frozen(2)
    metadata = make_metadata(2, core_indices=(1,))
    metadata_snapshot = copy.deepcopy(metadata)
    frozen_cases_snapshot = copy.deepcopy(frozen.cases)

    first = regression.build_pack(frozen, metadata)
    second = regression.build_pack(frozen, metadata)

    assert first == second
    assert first is not second
    assert metadata == metadata_snapshot
    assert frozen.cases == frozen_cases_snapshot

    first["history"][0]["features"].append("被改写")
    first["history"][0]["core"] = True
    first["cases"][0]["expected"]["value"] = 999
    assert metadata == metadata_snapshot
    assert frozen.cases == frozen_cases_snapshot
    assert second["history"][0]["features"] == ["基础"]
    assert second["history"][0]["core"] is False
    assert second["cases"][0]["expected"] == {"value": 0}


@pytest.mark.parametrize(
    "frozen,metadata",
    [
        (None, make_metadata(1)),
        (object(), make_metadata(1)),
        (FrozenCases("[]", 0), make_metadata(1)),
        (FrozenCases("{}", 0), make_metadata(1)),
        (FrozenCases("{", 0), make_metadata(1)),
        (
            FrozenCases(
                json.dumps(
                    [{"name": "静态", "steps": [], "expected": {}}],
                    ensure_ascii=False,
                ),
                0,
            ),
            make_metadata(1),
        ),
        (
            FrozenCases(
                json.dumps(
                    [
                        {
                            "name": "坏动作",
                            "steps": [{"action": "eval", "selector": "#a"}],
                            "expected": {"v": 1},
                        }
                    ]
                ),
                0,
            ),
            make_metadata(1),
        ),
        (
            FrozenCases(
                json.dumps(
                    [
                        {
                            "name": "坏预期",
                            "steps": [{"action": "click", "selector": "#a"}],
                            "expected": [],
                        }
                    ]
                ),
                0,
            ),
            make_metadata(1),
        ),
        (
            FrozenCases(
                json.dumps(
                    [
                        {
                            "name": "缺失预期",
                            "steps": [{"action": "click", "selector": "#a"}],
                        }
                    ]
                ),
                0,
            ),
            make_metadata(1),
        ),
        (
            FrozenCases(
                json.dumps(
                    [
                        {
                            "name": "非有限",
                            "steps": [{"action": "click", "selector": "#a"}],
                            "expected": {"v": float("nan")},
                        }
                    ]
                ),
                0,
            ),
            make_metadata(1),
        ),
        (
            FrozenCases(
                json.dumps(
                    [
                        {
                            "name": "非有限",
                            "steps": [{"action": "click", "selector": "#a"}],
                            "expected": {"v": float("inf")},
                        }
                    ]
                ),
                0,
            ),
            make_metadata(1),
        ),
        (make_frozen(2), make_metadata(1)),
        (make_frozen(1), make_metadata(2)),
    ],
)
def test_build_pack_rejects_invalid_frozen_or_count(frozen, metadata):
    if type(frozen) is type(None) or type(frozen) is not FrozenCases:
        with pytest.raises(ValueError):
            regression.build_pack(frozen, metadata)
        return
    with pytest.raises(ValueError):
        regression.build_pack(frozen, metadata)


def test_build_pack_rejects_invalid_metadata_shapes_and_types():
    frozen = make_frozen(2)
    base = make_metadata(2)
    secret = "私密历史标识"

    cases = [
        None,
        "not-list",
        {},
        [None],
        [{"id": "a", "features": []}],
        [{"id": "a", "core": True}],
        [{"id": "a", "features": []}, {"id": "b", "features": [], "core": True}],
        [dict(base[0], extra=1), base[1]],
        [dict(base[0], id=1), base[1]],
        [dict(base[0], id=" "), base[1]],
        [dict(base[0], id=""), base[1]],
        [dict(base[0], id=secret), dict(base[1], id=secret)],
        [dict(base[0], features="基础"), base[1]],
        [dict(base[0], features=("基础",)), base[1]],
        [dict(base[0], features=["基础", 1]), base[1]],
        [dict(base[0], core=1), base[1]],
        [dict(base[0], core="true"), base[1]],
        [dict(base[0], core=None), base[1]],
        [dict(base[0], features=["f"] * (regression.MAX_FEATURES + 1)), base[1]],
    ]
    for metadata in cases:
        with pytest.raises(ValueError) as caught:
            regression.build_pack(frozen, metadata)
        assert secret not in str(caught.value)


def test_build_pack_limits_are_explicit_and_reject_without_truncation():
    max_features = ["f"] * regression.MAX_FEATURES
    ok_pack = regression.build_pack(
        make_frozen(1),
        [{"id": "a", "features": max_features, "core": True}],
    )
    assert len(ok_pack["history"][0]["features"]) == regression.MAX_FEATURES

    with pytest.raises(ValueError):
        regression.build_pack(
            make_frozen(1),
            [{"id": "a", "features": max_features + ["f"], "core": True}],
        )

    max_cases_frozen = make_frozen(regression.MAX_CASES)
    max_metadata = make_metadata(regression.MAX_CASES)
    max_pack = regression.build_pack(max_cases_frozen, max_metadata)
    assert len(max_pack["cases"]) == regression.MAX_CASES
    assert len(max_pack["history"]) == regression.MAX_CASES

    too_many_frozen = make_frozen(regression.MAX_CASES + 1)
    with pytest.raises(ValueError):
        regression.build_pack(too_many_frozen, make_metadata(regression.MAX_CASES + 1))

    with pytest.raises(ValueError):
        regression.build_pack(make_frozen(1), make_metadata(regression.MAX_CASES + 1))

    def nested(level):
        value = {"leaf": 1}
        for _ in range(level):
            value = {"next": value}
        return value

    regression.build_pack(
        freeze_cases([], [make_case(1, {"value": nested(4)})]),
        make_metadata(1),
    )
    with pytest.raises(ValueError):
        regression.build_pack(
            freeze_cases([], [make_case(1, {"value": nested(regression.MAX_DEPTH)})]),
            make_metadata(1),
        )

    huge = "x" * regression.MAX_BYTES
    with pytest.raises(ValueError) as caught:
        regression.build_pack(
            make_frozen(1),
            [{"id": "a", "features": [huge], "core": True}],
        )
    assert huge[:64] not in str(caught.value)


def test_build_pack_rejects_duplicate_and_unsafe_serialization_values():
    frozen = make_frozen(2)
    duplicate = [
        {"id": "dup", "features": ["基础"], "core": True},
        {"id": "dup", "features": ["基础"], "core": False},
    ]
    with pytest.raises(ValueError) as caught:
        regression.build_pack(frozen, duplicate)
    assert "dup" not in str(caught.value)

    surrogate = FrozenCases(
        json.dumps([make_case(1, {"value": "\ud800"})]),
        0,
    )
    with pytest.raises(ValueError):
        regression.build_pack(surrogate, make_metadata(1))


def test_build_pack_digest_binds_each_field_excluding_digest():
    frozen = make_frozen(2)
    metadata = make_metadata(2, core_indices=(0,))
    pack = regression.build_pack(frozen, metadata)
    original_digest = pack["digest"]

    changed = copy.deepcopy(pack)
    changed["history"][0]["core"] = False
    assert compute_digest(changed) != original_digest

    changed = copy.deepcopy(pack)
    changed["cases"][0]["expected"]["value"] = 42
    assert compute_digest(changed) != original_digest

    changed = copy.deepcopy(pack)
    changed["reference_count"] = 1
    assert compute_digest(changed) != original_digest

    changed = copy.deepcopy(pack)
    changed["schema"] = "visual.regression.v0"
    assert compute_digest(changed) != original_digest

    same_digest = regression.build_pack(
        frozen,
        [{"id": item["id"], "features": item["features"], "core": item["core"]} for item in metadata],
    )
    assert same_digest["digest"] == original_digest


def test_build_pack_error_messages_do_not_include_case_content():
    secret = "私密动作预期内容"
    frozen = FrozenCases(
        json.dumps(
            [
                {
                    "name": "坏例",
                    "steps": [{"action": "click", "selector": secret}],
                    "expected": {"secret": secret},
                }
            ],
            ensure_ascii=False,
        ),
        0,
    )
    with pytest.raises(ValueError) as caught:
        regression.build_pack(frozen, make_metadata(1))
    assert secret not in str(caught.value)


def make_detail(
    *,
    version=1,
    goal="目标说明",
    required=None,
    excluded=None,
    convention="约定说明",
    required_actions=None,
    state_schema="schema.v1",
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
        "original": "学生原话秘密",
    }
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
    verification = {
        "scope": "limited",
        "validator": "browser-v2",
        "digest": "digest-fixture",
        "checks": [{"id": "c1", "status": "pass", "reason": "通过"}],
        "screenshots": ["data:image/png;base64,secret"],
        "intent": intent,
        "slot": slot,
        "oracle": {
            "scope": "limited",
            "sha256": "f" * 64,
            "case_count": 3,
            "reference_count": 3,
            "basis": "independent_reference",
        },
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
    return archive_from_detail(make_detail(**kwargs))


def redigest(pack):
    result = copy.deepcopy(pack)
    result["digest"] = compute_digest(result)
    return result


def assert_fixed_result(
    result,
    *,
    status=None,
    mode=None,
    selected_count=None,
    failed_positions=None,
    reasons=None,
):
    assert type(result) is dict
    assert set(result) == {
        "status",
        "mode",
        "selected_count",
        "failed_positions",
        "reasons",
    }
    assert result["status"] in ("passed", "failed", "blocked")
    assert result["mode"] in ("full", "targeted", "blocked")
    assert type(result["selected_count"]) is int and result["selected_count"] >= 0
    positions = result["failed_positions"]
    assert type(positions) is list
    assert all(type(position) is int and position >= 1 for position in positions)
    assert positions == sorted(positions)
    assert len(set(positions)) == len(positions)
    assert type(result["reasons"]) is list
    assert all(
        type(reason) is str and reason in regression.FIXED_REASONS
        for reason in result["reasons"]
    )
    if status is not None:
        assert result["status"] == status
    if mode is not None:
        assert result["mode"] == mode
    if selected_count is not None:
        assert result["selected_count"] == selected_count
    if failed_positions is not None:
        assert result["failed_positions"] == failed_positions
    if reasons is not None:
        assert result["reasons"] == reasons
    json.dumps(result, allow_nan=False, ensure_ascii=False)


def run_regression(before, after, pack, approved, runner):
    return asyncio.run(
        regression.run_regression(before, after, pack, approved, runner)
    )


def test_run_regression_full_mode_passes_in_order_and_runner_gets_deep_copy():
    pack = regression.build_pack(make_frozen(2), make_metadata(2, core_indices=(0,)))
    pack_snapshot = copy.deepcopy(pack)
    before = make_archive(required=["a"], convention="约定")
    after = make_archive(required=["a", "b"], convention="约定")
    received = []
    calls = []

    async def runner(*args, **kwargs):
        calls.append((args, kwargs))
        assert len(args) == 1
        assert kwargs == {}
        cases = args[0]
        assert type(cases) is list
        assert cases is not pack["cases"]
        assert [case["name"] for case in cases] == ["用例-0", "用例-1"]
        assert all(
            set(case) <= {"name", "steps", "expected", "restoreAfter"}
            and "id" not in case
            and "features" not in case
            and "core" not in case
            for case in cases
        )
        received.append(copy.deepcopy(cases))
        cases[0]["expected"]["value"] = 999
        cases[0]["steps"][0]["selector"] = "#changed"
        cases.pop()
        return [
            {"index": 0, "ok": True, "matched": True},
            {"index": 1, "ok": True, "matched": True},
        ]

    result = run_regression(before, after, pack, [], runner)

    assert_fixed_result(
        result,
        status="passed",
        mode="full",
        selected_count=2,
        failed_positions=[],
        reasons=[],
    )
    assert len(calls) == 1
    assert pack == pack_snapshot
    assert received[0][0]["expected"] == {"value": 0}
    assert received[0][0]["steps"][0]["selector"] == "#c0"


def test_run_regression_targeted_uses_core_cases_in_original_order_without_names():
    frozen = freeze_cases(
        [],
        [
            make_case(0, {"value": 0}, name="同名"),
            make_case(1, {"value": 1}, name="同名"),
            make_case(2, {"value": 2}, name="同名"),
        ],
    )
    metadata = [
        {"id": "m0", "features": ["a"], "core": True},
        {"id": "m1", "features": ["a"], "core": False},
        {"id": "m2", "features": ["a"], "core": True},
    ]
    pack = regression.build_pack(frozen, metadata)
    archive = make_archive(required=["a"])
    seen = []

    async def runner(cases):
        seen.append(cases)
        assert len(cases) == 2
        assert [case["steps"][0]["selector"] for case in cases] == ["#c0", "#c2"]
        return [
            {"index": 1, "ok": True, "matched": True},
            {"index": 0, "ok": True, "matched": True},
        ]

    result = run_regression(archive, archive, pack, [], runner)

    assert_fixed_result(
        result,
        status="passed",
        mode="targeted",
        selected_count=2,
        failed_positions=[],
        reasons=[],
    )
    assert len(seen) == 1


def test_selected_scope_differs_from_full_scope():
    pack = regression.build_pack(
        make_frozen(2),
        [
            {"id": "m0", "features": ["a"], "core": True},
            {"id": "m1", "features": ["a"], "core": False},
        ],
    )
    before = make_archive(required=["a"])
    after_changed = make_archive(required=["a"], goal="新目标")

    async def passing(cases):
        return [
            {"index": index, "ok": True, "matched": True}
            for index in range(len(cases))
        ]

    targeted = run_regression(before, before, pack, [], passing)
    assert_fixed_result(
        targeted,
        status="passed",
        mode="targeted",
        selected_count=1,
        failed_positions=[],
        reasons=[],
    )

    async def non_core_fails(cases):
        return [
            {"index": 0, "ok": True, "matched": True},
            {"index": 1, "ok": True, "matched": False},
        ]

    full = run_regression(before, after_changed, pack, [], non_core_fails)
    assert_fixed_result(
        full,
        status="failed",
        mode="full",
        selected_count=2,
        failed_positions=[2],
        reasons=["regression_failed"],
    )


def test_run_regression_failed_rows_report_sorted_one_based_positions():
    pack = regression.build_pack(
        make_frozen(3), make_metadata(3, core_indices=(0, 1, 2))
    )
    before = make_archive(required=["a"])
    after = make_archive(required=["a"], state_schema="schema.v2")

    async def runner(cases):
        assert len(cases) == 3
        return [
            {"index": 2, "ok": False, "matched": True},
            {"index": 0, "ok": True, "matched": False},
            {"index": 1, "ok": True, "matched": True},
        ]

    result = run_regression(before, after, pack, [], runner)

    assert_fixed_result(
        result,
        status="failed",
        mode="full",
        selected_count=3,
        failed_positions=[1, 3],
        reasons=["regression_failed"],
    )


@pytest.mark.parametrize(
    "raw",
    [
        None,
        {},
        "ok",
        (),
        [None],
        [{"index": 0, "ok": True}],
        [{"index": 0, "ok": True, "matched": True, "extra": 1}],
        [{"index": False, "ok": True, "matched": True}],
        [{"index": "0", "ok": True, "matched": True}],
        [{"index": 0.0, "ok": True, "matched": True}],
        [{"index": 0, "ok": 1, "matched": True}],
        [{"index": 0, "ok": True, "matched": 1}],
        [{"index": 0, "ok": "true", "matched": True}],
        [{"index": 0, "ok": True, "matched": None}],
    ],
)
def test_runner_malformed_results_fail_and_are_called_once(raw):
    pack = regression.build_pack(
        make_frozen(1), make_metadata(1, core_indices=(0,))
    )
    archive = make_archive(required=["a"])
    calls = []

    async def runner(cases):
        calls.append(cases)
        return raw

    result = run_regression(archive, archive, pack, [], runner)

    assert_fixed_result(
        result,
        status="failed",
        mode="targeted",
        selected_count=1,
        failed_positions=[],
        reasons=["runner_malformed"],
    )
    assert len(calls) == 1


def test_runner_missing_duplicate_and_out_of_range_are_rejected():
    single_pack = regression.build_pack(
        make_frozen(1), make_metadata(1, core_indices=(0,))
    )
    double_pack = regression.build_pack(
        make_frozen(2), make_metadata(2, core_indices=(0, 1))
    )
    archive = make_archive(required=["a"])
    calls = []

    async def missing(cases):
        calls.append("missing")
        return [{"index": 0, "ok": True, "matched": True}]

    async def duplicate(cases):
        calls.append("duplicate")
        return [
            {"index": 0, "ok": True, "matched": True},
            {"index": 0, "ok": False, "matched": False},
        ]

    async def duplicate_and_missing(cases):
        calls.append("both")
        return [
            {"index": 0, "ok": True, "matched": True},
            {"index": 0, "ok": True, "matched": True},
        ]

    async def out_of_range(cases):
        calls.append("range")
        return [
            {"index": 0, "ok": True, "matched": True},
            {"index": 2, "ok": True, "matched": True},
        ]

    result = run_regression(archive, archive, double_pack, [], missing)
    assert_fixed_result(
        result,
        status="failed",
        mode="targeted",
        selected_count=2,
        failed_positions=[],
        reasons=["runner_missing_rows"],
    )

    result = run_regression(archive, archive, single_pack, [], duplicate)
    assert_fixed_result(
        result,
        status="failed",
        mode="targeted",
        selected_count=1,
        failed_positions=[],
        reasons=["runner_duplicate_rows"],
    )

    result = run_regression(archive, archive, double_pack, [], duplicate_and_missing)
    assert_fixed_result(
        result,
        status="failed",
        mode="targeted",
        selected_count=2,
        failed_positions=[],
        reasons=["runner_duplicate_rows", "runner_missing_rows"],
    )

    result = run_regression(archive, archive, double_pack, [], out_of_range)
    assert_fixed_result(
        result,
        status="failed",
        mode="targeted",
        selected_count=2,
        failed_positions=[],
        reasons=["runner_index_out_of_range"],
    )
    assert calls == ["missing", "duplicate", "both", "range"]


def test_runner_timeout_and_raised_timeout_fail(monkeypatch):
    pack = regression.build_pack(
        make_frozen(1), make_metadata(1, core_indices=(0,))
    )
    archive = make_archive(required=["a"])
    monkeypatch.setattr(regression, "RUNNER_TIMEOUT_SECONDS", 0.02)
    calls = []

    async def slow(cases):
        calls.append("slow")
        await asyncio.sleep(10)

    result = run_regression(archive, archive, pack, [], slow)
    assert_fixed_result(
        result,
        status="failed",
        mode="targeted",
        selected_count=1,
        failed_positions=[],
        reasons=["runner_timeout"],
    )
    assert calls == ["slow"]

    async def raises_timeout(cases):
        calls.append("raises")
        raise TimeoutError("秘密超时文本")

    result = run_regression(archive, archive, pack, [], raises_timeout)
    assert_fixed_result(
        result,
        status="failed",
        mode="targeted",
        selected_count=1,
        failed_positions=[],
        reasons=["runner_timeout"],
    )
    assert "秘密超时文本" not in json.dumps(result, ensure_ascii=False)
    assert calls == ["slow", "raises"]


def test_runner_exception_sentinel_does_not_pass_or_leak():
    pack = regression.build_pack(
        make_frozen(1), make_metadata(1, core_indices=(0,))
    )
    archive = make_archive(required=["a"])
    sentinel = "SENTINEL-动作-预期-账号-异常文本-123456"

    async def runner(cases):
        raise RuntimeError(sentinel)

    result = run_regression(archive, archive, pack, [], runner)

    assert_fixed_result(
        result,
        status="failed",
        mode="targeted",
        selected_count=1,
        failed_positions=[],
        reasons=["runner_error"],
    )
    assert sentinel not in json.dumps(result, ensure_ascii=False)


def test_runner_cancelled_error_propagates():
    pack = regression.build_pack(
        make_frozen(1), make_metadata(1, core_indices=(0,))
    )
    archive = make_archive(required=["a"])

    async def runner(cases):
        raise asyncio.CancelledError("取消哨兵")

    async def scenario():
        with pytest.raises(asyncio.CancelledError):
            await regression.run_regression(
                archive, archive, pack, [], runner
            )

    asyncio.run(scenario())


def test_outer_cancellation_propagates():
    pack = regression.build_pack(
        make_frozen(1), make_metadata(1, core_indices=(0,))
    )
    archive = make_archive(required=["a"])

    async def scenario():
        started = asyncio.Event()

        async def runner(cases):
            started.set()
            await asyncio.sleep(10)

        task = asyncio.create_task(
            regression.run_regression(archive, archive, pack, [], runner)
        )
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())


def test_non_callable_runner_fails_without_exception():
    pack = regression.build_pack(
        make_frozen(1), make_metadata(1, core_indices=(0,))
    )
    archive = make_archive(required=["a"])
    result = run_regression(archive, archive, pack, [], None)
    assert_fixed_result(
        result,
        status="failed",
        mode="targeted",
        selected_count=1,
        failed_positions=[],
        reasons=["runner_error"],
    )


@pytest.mark.parametrize(
    "mutate",
    [
        lambda pack: None,
        lambda pack: {},
        lambda pack: "not-dict",
        lambda pack: [],
        lambda pack: {key: value for key, value in pack.items() if key != "digest"},
        lambda pack: {**pack, "extra": 1},
        lambda pack: {**pack, "schema": "visual.regression.v2"},
        lambda pack: {**pack, "digest": "0" * 63},
        lambda pack: {**pack, "digest": "g" * 64},
        lambda pack: {**pack, "reference_count": -1},
        lambda pack: {**pack, "reference_count": True},
    ],
)
def test_run_regression_blocks_invalid_pack_without_runner(mutate):
    base_pack = regression.build_pack(
        make_frozen(1), make_metadata(1, core_indices=(0,))
    )
    pack = mutate(base_pack)
    archive = make_archive(required=["a"])
    calls = []

    async def runner(cases):
        calls.append(cases)
        return []

    result = run_regression(archive, archive, pack, [], runner)

    assert_fixed_result(
        result,
        status="blocked",
        mode="blocked",
        selected_count=0,
        failed_positions=[],
        reasons=["invalid_pack"],
    )
    assert calls == []


def test_run_regression_blocks_empty_history_pack():
    empty = {
        "schema": regression.SCHEMA,
        "cases": [],
        "history": [],
        "reference_count": 0,
    }
    empty["digest"] = compute_digest(empty)
    archive = make_archive(required=["a"])
    calls = []

    async def runner(cases):
        calls.append(cases)
        return []

    result = run_regression(archive, archive, empty, [], runner)
    assert_fixed_result(
        result,
        status="blocked",
        mode="blocked",
        selected_count=0,
        failed_positions=[],
        reasons=["invalid_pack"],
    )
    assert calls == []


@pytest.mark.parametrize(
    "tamper",
    [
        lambda pack: pack["history"][0].update({"core": False}),
        lambda pack: pack["cases"][0]["expected"].update({"value": 42}),
        lambda pack: pack["cases"][0]["steps"][0].update({"selector": "#other"}),
        lambda pack: pack.update({"reference_count": 1}),
    ],
)
def test_run_regression_detects_tampered_pack_before_runner(tamper):
    pack = copy.deepcopy(
        regression.build_pack(make_frozen(1), make_metadata(1, core_indices=(0,)))
    )
    tamper(pack)
    archive = make_archive(required=["a"])
    calls = []

    async def runner(cases):
        calls.append(cases)
        return []

    result = run_regression(archive, archive, pack, [], runner)

    assert_fixed_result(
        result,
        status="blocked",
        mode="blocked",
        selected_count=0,
        failed_positions=[],
        reasons=["pack_digest_mismatch"],
    )
    assert calls == []


def test_run_regression_rejects_recomputed_digest_with_invalid_structure():
    base_pack = regression.build_pack(
        make_frozen(2), make_metadata(2, core_indices=(0,))
    )
    archive = make_archive(required=["a"])
    calls = []

    async def runner(cases):
        calls.append(cases)
        return []

    def mutation_duplicate_ids(pack):
        pack["history"][1]["id"] = pack["history"][0]["id"]

    def mutation_extra_history_key(pack):
        pack["history"][0]["extra"] = "x"

    def mutation_missing_history_key(pack):
        del pack["history"][0]["core"]

    def mutation_bad_core(pack):
        pack["history"][0]["core"] = 1

    def mutation_bad_features(pack):
        pack["history"][0]["features"] = "a"

    def mutation_bad_selector(pack):
        pack["cases"][0]["steps"][0]["selector"] = "bad selector"

    def mutation_static_case(pack):
        pack["cases"][0]["steps"] = []
        pack["cases"][0]["expected"] = {}

    def mutation_case_type(pack):
        pack["cases"][0]["expected"] = []

    def mutation_count_mismatch(pack):
        pack["history"].pop()

    def mutation_reference_count(pack):
        pack["reference_count"] = 3

    def mutation_extra_top_level(pack):
        pack["extra"] = 1

    def mutation_unsupported_schema(pack):
        pack["schema"] = "visual.regression.v2"

    mutations = [
        mutation_duplicate_ids,
        mutation_extra_history_key,
        mutation_missing_history_key,
        mutation_bad_core,
        mutation_bad_features,
        mutation_bad_selector,
        mutation_static_case,
        mutation_case_type,
        mutation_count_mismatch,
        mutation_reference_count,
        mutation_extra_top_level,
        mutation_unsupported_schema,
    ]
    for mutation in mutations:
        pack = copy.deepcopy(base_pack)
        mutation(pack)
        pack = redigest(pack)
        result = run_regression(archive, archive, pack, [], runner)
        assert_fixed_result(
            result,
            status="blocked",
            mode="blocked",
            selected_count=0,
            failed_positions=[],
            reasons=["invalid_pack"],
        )
    assert calls == []


def test_run_regression_rejects_unsafe_pack_values_even_with_digest():
    pack = copy.deepcopy(
        regression.build_pack(make_frozen(1), make_metadata(1, core_indices=(0,)))
    )
    archive = make_archive(required=["a"])
    calls = []

    async def runner(cases):
        calls.append(cases)
        return []

    for unsafe in (
        lambda item: item["expected"].update({"value": float("nan")}),
        lambda item: item["expected"].update({"value": float("inf")}),
        lambda item: item["expected"].update({"value": ("tuple",)}),
        lambda item: item["expected"].update({"value": {"nested": {1: "bad"}}}),
    ):
        corrupted = copy.deepcopy(pack)
        unsafe(corrupted["cases"][0])
        result = run_regression(archive, archive, corrupted, [], runner)
        assert_fixed_result(
            result,
            status="blocked",
            mode="blocked",
            selected_count=0,
            failed_positions=[],
            reasons=["invalid_pack"],
        )
    assert calls == []


@pytest.mark.parametrize(
    "before,after,expected_reason",
    [
        (None, make_archive(required=["a"]), "missing_archive"),
        (make_archive(required=["a"]), None, "missing_archive"),
        ({}, make_archive(required=["a"]), "missing_archive"),
        (make_archive(required=["a"]), {}, "missing_archive"),
        (
            archive_from_detail({"version": 1, "verification": {}}),
            make_archive(required=["a"]),
            "incomplete_archive",
        ),
        (
            make_archive(required=["a"]),
            {**make_archive(required=["a"]), "incomplete": True},
            "incomplete_archive",
        ),
    ],
)
def test_run_regression_blocks_missing_or_incomplete_archive(before, after, expected_reason):
    pack = regression.build_pack(
        make_frozen(1), make_metadata(1, core_indices=(0,))
    )
    calls = []

    async def runner(cases):
        calls.append(cases)
        return []

    result = run_regression(before, after, pack, [], runner)
    assert_fixed_result(
        result,
        status="blocked",
        mode="blocked",
        selected_count=0,
        failed_positions=[],
    )
    assert result["reasons"] == [expected_reason]
    assert calls == []


@pytest.mark.parametrize(
    "before,after,approved",
    [
        ("not-dict", make_archive(), []),
        (make_archive(), [], []),
        (make_archive(), make_archive(), "not-list"),
        (make_archive(), make_archive(), [1]),
        (make_archive(), make_archive(), ["未知授权项"]),
    ],
)
def test_run_regression_blocks_invalid_plan_inputs(before, after, approved):
    pack = regression.build_pack(
        make_frozen(1), make_metadata(1, core_indices=(0,))
    )
    calls = []

    async def runner(cases):
        calls.append(cases)
        return []

    result = run_regression(before, after, pack, approved, runner)
    assert_fixed_result(
        result,
        status="blocked",
        mode="blocked",
        selected_count=0,
        failed_positions=[],
        reasons=["invalid_plan_input"],
    )
    assert calls == []


def test_run_regression_blocks_unapproved_removals_without_runner():
    pack = regression.build_pack(
        make_frozen(2),
        [
            {"id": "m0", "features": ["a"], "core": True},
            {"id": "m1", "features": ["b"], "core": False},
        ],
    )
    before = make_archive(required=["a", "b"])
    after = make_archive(required=["a"])
    calls = []

    async def runner(cases):
        calls.append(cases)
        return []

    result = run_regression(before, after, pack, [], runner)
    assert_fixed_result(
        result,
        status="blocked",
        mode="blocked",
        selected_count=0,
        failed_positions=[],
        reasons=["unapproved_removals"],
    )
    assert calls == []


def test_run_regression_blocks_review_ids_even_when_removal_approved():
    pack = regression.build_pack(
        make_frozen(2),
        [
            {"id": "m0", "features": ["b"], "core": True},
            {"id": "m1", "features": ["a"], "core": False},
        ],
    )
    before = make_archive(required=["a", "b"])
    after = make_archive(required=["a"])
    calls = []

    async def runner(cases):
        calls.append(cases)
        return [{"index": 0, "ok": True, "matched": True}]

    result = run_regression(before, after, pack, ["b"], runner)
    assert_fixed_result(
        result,
        status="blocked",
        mode="blocked",
        selected_count=0,
        failed_positions=[],
        reasons=["review_required"],
    )
    assert calls == []


def test_run_regression_runs_full_when_approved_removals_need_no_review():
    pack = regression.build_pack(
        make_frozen(1), make_metadata(1, core_indices=(0,))
    )
    before = make_archive(required=["a", "b"])
    after = make_archive(required=["a"])
    calls = []

    async def runner(cases):
        calls.append(cases)
        return [{"index": 0, "ok": True, "matched": True}]

    result = run_regression(before, after, pack, ["b"], runner)
    assert_fixed_result(
        result,
        status="passed",
        mode="full",
        selected_count=1,
        failed_positions=[],
        reasons=[],
    )
    assert len(calls) == 1


def test_run_regression_does_not_assume_removal_approval():
    pack = regression.build_pack(
        make_frozen(1), make_metadata(1, core_indices=(0,))
    )
    before = make_archive(required=["a", "b"])
    after = make_archive(required=["a"])
    calls = []

    async def runner(cases):
        calls.append(cases)
        return [{"index": 0, "ok": True, "matched": True}]

    result = run_regression(before, after, pack, [], runner)
    assert result["status"] == "blocked"
    assert "unapproved_removals" in result["reasons"]
    assert calls == []


def test_run_regression_repeated_execution_has_no_shared_state_and_inputs_unchanged():
    pack = regression.build_pack(
        make_frozen(2), make_metadata(2, core_indices=(0, 1))
    )
    before = make_archive(required=["a"])
    after = make_archive(required=["a", "b"], required_actions=["复位"])
    approved = []
    snapshots = (
        copy.deepcopy(pack),
        copy.deepcopy(before),
        copy.deepcopy(after),
        copy.deepcopy(approved),
    )
    received = []

    async def runner(cases):
        received.append(copy.deepcopy(cases))
        cases[0]["expected"]["value"] = "tampered"
        cases[0]["steps"].clear()
        return [
            {"index": index, "ok": True, "matched": True}
            for index in range(len(cases))
        ]

    first = run_regression(before, after, pack, approved, runner)
    second = run_regression(before, after, pack, approved, runner)

    assert_fixed_result(first, status="passed", mode="full", selected_count=2)
    assert_fixed_result(second, status="passed", mode="full", selected_count=2)
    assert (pack, before, after, approved) == snapshots
    assert len(received) == 2
    assert received[0] == received[1]
    assert received[0][0]["expected"] == {"value": 0}
    first["failed_positions"].append(9)
    first["reasons"].append("changed")
    assert second["failed_positions"] == []
    assert second["reasons"] == []


def test_run_regression_legacy_detail_input_is_unchanged_and_blocks():
    pack = regression.build_pack(
        make_frozen(1), make_metadata(1, core_indices=(0,))
    )
    detail = {"version": 1, "verification": {}}
    detail_snapshot = copy.deepcopy(detail)
    legacy_archive = archive_from_detail(detail)
    assert legacy_archive["incomplete"] is True
    assert detail == detail_snapshot
    calls = []

    async def runner(cases):
        calls.append(cases)
        return []

    result = run_regression(
        legacy_archive, make_archive(required=["a"]), pack, [], runner
    )
    assert_fixed_result(
        result,
        status="blocked",
        mode="blocked",
        selected_count=0,
        failed_positions=[],
        reasons=["incomplete_archive"],
    )
    assert detail == detail_snapshot
    assert calls == []


def test_run_regression_result_does_not_include_artifacts_or_identity():
    detail = make_detail(required=["a"])
    archive = archive_from_detail(detail)
    pack = regression.build_pack(
        make_frozen(1), make_metadata(1, core_indices=(0,))
    )
    secret_expected = "预期答案秘密值"
    pack["cases"][0]["expected"] = {"value": secret_expected}
    pack = redigest(pack)
    calls = []

    async def runner(cases):
        calls.append(copy.deepcopy(cases))
        assert secret_expected in json.dumps(cases, ensure_ascii=False)
        return [{"index": 0, "ok": False, "matched": False}]

    result = run_regression(archive, archive, pack, [], runner)
    dump = json.dumps(result, ensure_ascii=False)
    assert_fixed_result(
        result,
        status="failed",
        mode="targeted",
        selected_count=1,
        failed_positions=[1],
        reasons=["regression_failed"],
    )
    for forbidden in (
        secret_expected,
        "<div>制品秘密</div>",
        "学生原话秘密",
        "来源原文秘密",
        "app-secret-id",
        "123456",
        "case-0",
    ):
        assert forbidden not in dump
    assert len(calls) == 1


def test_run_regression_selection_still_uses_plan_regression_contract():
    pack = regression.build_pack(
        make_frozen(2),
        [
            {"id": "m0", "features": ["a"], "core": True},
            {"id": "m1", "features": ["b"], "core": False},
        ],
    )
    before = make_archive(required=["a", "b"])
    after = make_archive(required=["a"])
    expected_plan = plan_regression(
        before, after, pack["history"], ["b"]
    )
    assert expected_plan["mode"] == "full"
    assert expected_plan["review_ids"] == ["m1"]

    calls = []

    async def runner(cases):
        calls.append(cases)
        return [{"index": 0, "ok": True, "matched": True}]

    result = run_regression(before, after, pack, ["b"], runner)
    assert result["status"] == "blocked"
    assert result["reasons"] == ["review_required"]
    assert calls == []


@pytest.mark.parametrize("bad", ["program", "html", "position", "unchecked", "boolean"])
def test_reject_extra_case_payload_even_with_recomputed_digest(bad):
    pack = regression.build_pack(make_frozen(), make_metadata())
    case = pack["cases"][0]
    if bad == "program":
        case["program"] = "不应入包"
    elif bad == "html":
        case["steps"][0]["html"] = "不应入包"
    else:
        case["restoreAfter"] = {"position": 2, "unchecked": 1, "boolean": True}[bad]
    with pytest.raises(ValueError):
        regression.build_pack(freeze_cases([], [case]), make_metadata())
    pack["digest"] = compute_digest(pack)
    result = asyncio.run(regression.run_regression(None, None, pack, [], None))
    assert result["status"] == "blocked"
    assert result["reasons"] == ["invalid_pack"]
