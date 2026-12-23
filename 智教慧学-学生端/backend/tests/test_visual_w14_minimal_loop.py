"""W14 最小闭环原型零付费测试：确定性用例、仲裁与一次修复。"""
import asyncio
import json

from tools import visual_w14_minimal_loop as minimal


def test_minimal_loop_replay_replaces_legacy_model_test_chain():
    report = asyncio.run(minimal.replay_minimal_loop())
    assert report["all_ready"] is True
    assert report["task_count"] == 4 and report["ready"] == 4
    assert report["synthetic_model_calls"] == 6
    assert report["compose_calls"] == 4 and report["repair_calls"] == 2
    assert report["tokens"] == 0
    assert report["real_model_calls"] == 0
    assert report["network_calls"] == 0
    assert report["browser_containers"] == 0
    assert set(report["legacy_phases_removed"]) == {
        "plan", "plan_check", "tests", "review", "reference", "recount"
    }
    for task in report["tasks"]:
        assert task["status"] == "ready"
        if task["phases"] == ["compose", "repair"]:
            assert task["arbitration"] == {"fault": "page_error", "action": "repair_page"}
        else:
            assert task["phases"] == ["compose"]
    assert all(len(task["case_names"]) >= 2 for task in report["tasks"])


def test_minimal_cases_use_control_ids_and_independent_spec_expectations():
    fixture = minimal.topics._read_json(minimal.topics.FIXTURE_PATH)
    manifest = json.loads(minimal.manifest_tool.DEFAULT_MANIFEST_PATH.read_text(encoding="utf-8"))
    by_topic = {item["id"]: item for item in fixture["topics"]}
    for task in (item for item in manifest["tasks"] if item["route"] == "c"):
        topic = by_topic[task["topic_id"]]
        contract = task["request"]["context"]["experiment_contract"]
        cases = minimal.build_browser_cases(topic, contract)
        assert [case["name"] for case in cases] == [
            item["name"] for item in contract["semantic_cases"]
        ]
        for case in cases:
            assert 1 <= len(case["steps"]) <= 16
            assert all(step["selector"].startswith("#w14_") for step in case["steps"])
            assert set(case["expected"]) <= set(contract["allowed_expected_fields"])


def test_smoke_manifest_is_frozen_four_c_tasks_with_explicit_gates():
    report = minimal.check_smoke_manifest()
    assert report["manifest_valid"] is True
    assert report["execution_allowed"] is False
    assert report["task_count"] == 4
    assert report["errors"] == []
    manifest = json.loads(minimal.SMOKE_PATH.read_text(encoding="utf-8"))
    assert manifest["status"] == "awaiting_user_confirmation"
    assert manifest["budget"]["per_task"] == {"calls": 2, "tokens": 60000, "repairs": 1}
    assert manifest["budget"]["whole_batch"] == {"tasks": 4, "calls": 8, "tokens": 240000}
    assert manifest["pricing"]["status"] == "awaiting_user_confirmation"
    assert manifest["confirmation"]["execution_allowed"] is False
    assert [task["route"] for task in manifest["tasks"]] == ["c", "c", "c", "c"]
    assert len({task["request"]["stu_id"] for task in manifest["tasks"]}) == 4
    replay = asyncio.run(minimal.replay_minimal_loop(minimal.SMOKE_PATH))
    assert replay["all_ready"] is True and replay["ready"] == 4
    assert replay["synthetic_model_calls"] == 6
    assert replay["real_model_calls"] == 0 and replay["tokens"] == 0


def test_smoke_run_refuses_without_confirmation_and_pricing_basis():
    import pytest

    async def attempt(**overrides):
        kwargs = {
            "env_file": minimal.SMOKE_PATH.with_name("not-used.env"),
            "agent_port": 18081,
            "output_dir": minimal.SMOKE_PATH.with_name("unused-output"),
            "pricing_note": "", "execute": False, "confirm_paid_smoke": False,
            "accept_unknown_rmb_cost": False,
        }
        kwargs.update(overrides)
        await minimal.run_smoke(minimal.SMOKE_PATH, **kwargs)

    with pytest.raises(ValueError, match="未提供 --execute"):
        asyncio.run(attempt())
    with pytest.raises(ValueError, match="未确认 C-only 最小闭环"):
        asyncio.run(attempt(execute=True))
    with pytest.raises(ValueError, match="缺少计价口径"):
        asyncio.run(attempt(execute=True, confirm_paid_smoke=True))
    with pytest.raises(ValueError, match="人民币费用未知"):
        asyncio.run(attempt(execute=True, confirm_paid_smoke=True, pricing_note="按公式"))
