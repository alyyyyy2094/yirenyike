import asyncio
import copy
import json

from app.services import visual_regression as regression
from app.services.visual_archive import archive_from_detail, compare_archives
from app.services.visual_oracle import freeze_cases, reference_cases, traversal_cases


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


def detail_with(
    *,
    required=None,
    required_actions=None,
    state_schema="shared.stack.v1",
    oracle_case_count=4,
    oracle_reference_count=3,
    oracle_basis="independent_reference",
):
    return {
        "app_id": "app-flow-secret",
        "version": 1,
        "parent": 0,
        "head_version": 1,
        "source": {"kind": "workspace", "excerpt": "来源秘密"},
        "title": "共享栈",
        "instruction": "学生原话秘密",
        "favorite": False,
        "verification": {
            "scope": "limited",
            "validator": "browser-v2",
            "digest": "digest-fixture",
            "checks": [{"id": "c1", "status": "pass", "reason": "通过"}],
            "screenshots": ["data:image/png;base64,secret"],
            "intent": {
                "goal": "演示共享栈",
                "required": ["共享空间", "双端入出栈"]
                if required is None
                else list(required),
                "excluded": ["固定分区"],
                "convention": "左端栈顶",
                "data_policy": "exact",
                "givens": ["容量5"],
                "assumptions": [],
                "supersedes": [],
                "original": "学生原话秘密",
            },
            "slot": {
                "id": "s1",
                "section_id": "main",
                "delivery": "canvas",
                "form": "共享栈交互",
                "required_actions": ["复位"]
                if required_actions is None
                else list(required_actions),
                "acceptance": [{"id": "c1", "check": "状态一致"}],
                "evidence_refs": ["ev1"],
                "state_schema": state_schema,
                "risk": "high",
            },
            "oracle": {
                "scope": "limited",
                "sha256": "a" * 64,
                "case_count": oracle_case_count,
                "reference_count": oracle_reference_count,
                "basis": oracle_basis,
            },
        },
        "artifact": {"html": "<script>const x=1</script>", "runtime_version": "2"},
        "state": {"schema": state_schema, "snapshot": {"revision": 1}},
        "student_id": 987654,
        "created": 1.0,
    }


def test_shared_stack_flow_from_freeze_to_reloaded_pack_and_runner_summary():
    references = reference_cases("共享栈", dict(shared_stack=SHARED_SPEC))
    dynamic = copy.deepcopy(references[0])
    dynamic["name"] = "终态复核"
    frozen = freeze_cases(references, [dynamic])
    assert frozen.evidence["reference_count"] == 3
    assert frozen.evidence["case_count"] == 4

    metadata = [
        {"id": "history-0", "features": ["共享栈", "双端"], "core": True},
        {"id": "history-1", "features": ["共享栈", "拒满"], "core": False},
        {"id": "history-2", "features": ["共享栈", "复位"], "core": True},
        {"id": "history-3", "features": ["共享栈", "交叉核对"], "core": False},
    ]
    pack = regression.build_pack(frozen, metadata)
    pack_snapshot = copy.deepcopy(pack)
    reloaded = json.loads(json.dumps(pack, ensure_ascii=False, allow_nan=False))
    assert reloaded == pack

    before_detail = detail_with()
    before_snapshot = copy.deepcopy(before_detail)
    before = archive_from_detail(before_detail)
    after = archive_from_detail(detail_with())
    comparison = compare_archives(before, after)
    assert comparison["incomplete"] is False
    assert not any(comparison[key] for key in ("goal_changed", "convention_changed", "schema_changed"))
    assert not any(comparison["added"][key] or comparison["removed"][key] for key in comparison["added"])

    targeted_received = []

    async def targeted_runner(cases):
        targeted_received.append(copy.deepcopy(cases))
        assert len(cases) == 2
        assert [case["name"] for case in cases] == [
            reloaded["cases"][0]["name"],
            reloaded["cases"][2]["name"],
        ]
        return [
            {"index": 0, "ok": True, "matched": True},
            {"index": 1, "ok": True, "matched": True},
        ]

    targeted_result = asyncio.run(
        regression.run_regression(before, after, reloaded, [], targeted_runner)
    )
    assert targeted_result == {
        "status": "passed",
        "mode": "targeted",
        "selected_count": 2,
        "failed_positions": [],
        "reasons": [],
    }
    assert len(targeted_received) == 1

    changed_detail = detail_with(
        required=["共享空间", "双端入出栈", "栈满判断"],
        oracle_case_count=4,
        oracle_reference_count=3,
    )
    changed_snapshot = copy.deepcopy(changed_detail)
    changed = archive_from_detail(changed_detail)
    comparison_changed = compare_archives(before, changed)
    assert comparison_changed["added"]["required"] == ["栈满判断"]
    full_received = []

    async def full_runner(cases):
        full_received.append(copy.deepcopy(cases))
        assert len(cases) == 4
        assert [case["name"] for case in cases] == [
            case["name"] for case in reloaded["cases"]
        ]
        return [
            {"index": 0, "ok": True, "matched": True},
            {"index": 1, "ok": True, "matched": True},
            {"index": 2, "ok": True, "matched": True},
            {"index": 3, "ok": False, "matched": False},
        ]

    full_result = asyncio.run(
        regression.run_regression(before, changed, reloaded, [], full_runner)
    )
    assert full_result == {
        "status": "failed",
        "mode": "full",
        "selected_count": 4,
        "failed_positions": [4],
        "reasons": ["regression_failed"],
    }
    assert len(full_received) == 1
    assert before_detail == before_snapshot
    assert changed_detail == changed_snapshot
    assert reloaded == pack_snapshot
    dumped = json.dumps(full_result, ensure_ascii=False)
    for forbidden in (
        "共享栈",
        "终态复核",
        "history-3",
        "<script>",
        "学生原话秘密",
        "987654",
    ):
        assert forbidden not in dumped


def test_graph_traversal_flow_full_without_core_cases():
    cases = traversal_cases(
        {
            "traversalKind": "graph-v1",
            "start": "A",
            "adjacency": {"A": ["B", "C"], "B": ["A", "D"], "C": ["D"], "D": []},
        },
        "traversal.graph.v1",
    )
    frozen = freeze_cases([], cases)
    metadata = [
        {"id": "graph-1", "features": ["图遍历", "广搜深搜"], "core": False},
        {"id": "graph-2", "features": ["图遍历", "复位"], "core": False},
    ]
    pack = regression.build_pack(frozen, metadata)
    reloaded = json.loads(json.dumps(pack, ensure_ascii=False, allow_nan=False))
    archive = archive_from_detail(
        detail_with(
            required=["图遍历"],
            required_actions=["逐步"],
            state_schema="traversal.graph.v1",
            oracle_case_count=2,
            oracle_reference_count=0,
            oracle_basis="observations_only",
        )
    )
    received = []

    async def runner(selected_cases):
        received.append(copy.deepcopy(selected_cases))
        return [
            {"index": index, "ok": True, "matched": True}
            for index in range(len(selected_cases))
        ]

    result = asyncio.run(
        regression.run_regression(archive, archive, reloaded, [], runner)
    )
    assert result == {
        "status": "passed",
        "mode": "full",
        "selected_count": 2,
        "failed_positions": [],
        "reasons": [],
    }
    assert len(received) == 1
    assert [case["name"] for case in received[0]] == [
        case["name"] for case in pack["cases"]
    ]
