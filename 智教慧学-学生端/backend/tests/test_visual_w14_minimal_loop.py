"""W14 最小闭环原型零付费测试：确定性用例、仲裁、失败映射与一次修复。"""
import asyncio
import copy
import json

from tools import visual_w14_minimal_loop as minimal


def _topic_and_contract(topic_id):
    fixture = minimal.topics._read_json(minimal.topics.FIXTURE_PATH)
    topic = next(item for item in fixture["topics"] if item["id"] == topic_id)
    manifest = json.loads(minimal.manifest_tool.DEFAULT_MANIFEST_PATH.read_text(encoding="utf-8"))
    task = next(
        item for item in manifest["tasks"]
        if item["route"] == "c" and item["topic_id"] == topic_id
    )
    return topic, task["request"]["context"]["experiment_contract"]


def _diagnostic(code):
    return {
        "schema": "visual_browser_diagnostic.v1",
        "code": code, "stage": "action", "step_index": 1,
        "control_index": 0, "action": "click",
        "first_divergence": True, "snapshot_consistent": None,
        "retryable": True,
    }


def _fixed_agent(topic, contract, html_first, html_repaired=None):
    phases = []

    async def fake_agent(path, payload):
        phase = path.rsplit("/", 1)[-1]
        phases.append(phase)
        return {
            "slot_id": "w14_slot",
            "title": topic["topic"],
            "plan_hash": payload.get("plan_hash", ""),
            "state_schema": "custom",
            "runtime_version": "2",
            "html": html_repaired if phase == "repair" and html_repaired else html_first,
            "snapshot_fields": copy.deepcopy(contract["snapshot_fields"]),
            "usage": {"prompt_tokens": 0, "completion_tokens": 0},
        }

    return fake_agent, phases


def _ok_rows(cases):
    return [
        {
            "name": case["name"], "width": width, "ok": True,
            "matched": True, "after": "b" * 64, "layout": {}, "mismatches": [],
        }
        for width in (960, 360, 390, 768)
        for case in cases
    ]


def test_minimal_loop_replay_replaces_legacy_model_test_chain():
    report = asyncio.run(minimal.replay_minimal_loop())
    assert report["all_ready"] is True
    assert report["task_count"] == 4 and report["ready"] == 4
    assert report["synthetic_model_calls"] == 8
    assert report["compose_calls"] == 4 and report["repair_calls"] == 4
    assert report["tokens"] == 0
    assert report["real_model_calls"] == 0
    assert report["network_calls"] == 0
    assert report["browser_containers"] == 0
    assert set(report["legacy_phases_removed"]) == {
        "plan", "plan_check", "tests", "review", "reference", "recount"
    }
    assert len(minimal.REPLAY_FAILURE_MODES) == 4
    for task in report["tasks"]:
        assert task["status"] == "ready"
        assert task["phases"] == ["compose", "repair"]
        assert task["arbitration"] == {"fault": "page_error", "action": "repair_page"}
        assert task["unknown_tokens"] == 0
    assert all(len(task["case_names"]) >= 2 for task in report["tasks"])


def test_compose_request_exposes_exact_controls_without_new_protocol_fields():
    fixture = minimal.topics._read_json(minimal.topics.FIXTURE_PATH)
    manifest = json.loads(minimal.manifest_tool.DEFAULT_MANIFEST_PATH.read_text(encoding="utf-8"))
    by_topic = {item["id"]: item for item in fixture["topics"]}
    for task in (item for item in manifest["tasks"] if item["route"] == "c"):
        topic = by_topic[task["topic_id"]]
        contract = task["request"]["context"]["experiment_contract"]
        request = minimal._compose_request(topic, contract, 9999)
        assert set(request["context"]) == {
            "original", "experiment_contract", "experiment_control_protocol",
        }
        assert request["context"]["experiment_control_protocol"] == "w14_controls_v1"
        required = "；".join(request["slot"]["required_actions"])
        convention = request["intent"]["convention"]
        for control_id in minimal.topics.control_protocol_ids(topic["spec"]):
            assert f"#{control_id}" in required
        for action in topic["spec"]["actions"]:
            assert action["name"] in convention
            for param in action["params"]:
                assert param["name"] in convention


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
        controls = set(minimal.topics.control_protocol_ids(topic["spec"]))
        for case in cases:
            assert 1 <= len(case["steps"]) <= 16
            assert all(step["selector"][1:] in controls for step in case["steps"])
            assert set(case["expected"]) <= set(contract["allowed_expected_fields"])


def test_first_pass_ready_does_not_trigger_repair():
    topic, contract = _topic_and_contract("deque_endpoints")
    agent, phases = _fixed_agent(topic, contract, "<div data-fixed='1'></div>")
    calls = []

    async def fake_browser(html, cases):
        calls.append(html)
        return _ok_rows(cases)

    result = asyncio.run(minimal.run_c_task(
        topic, contract, student_id=9960, agent_post=agent, browser=fake_browser,
    ))
    assert result["status"] == "ready"
    assert result["failure_code"] is None
    assert result["phases"] == ["compose"] and phases == ["compose"]
    assert result["calls"] == 1 and result["repairs"] == 0
    assert result["arbitration"] is None and result["tokens"] == 0
    assert len(calls) == 1


def test_protocol_failure_mapping_covers_control_and_layout_diagnostics():
    for code in (
        "control_missing", "control_disabled", "control_obscured", "fill_failed",
        "state_missing", "layout_overflow", "no_visible_change",
    ):
        rows = [{
            "name": "c1", "width": 960, "ok": False, "matched": False,
            "layout": {}, "mismatches": [{"index": 1, "error": "控件不可用"}],
            "diagnostic": _diagnostic(code),
        }]
        assert minimal._protocol_failure_code(rows) == code
    unknown = [{
        "name": "c1", "width": 960, "ok": False, "matched": False,
        "layout": {}, "mismatches": [],
        "diagnostic": _diagnostic("unknown_error"),
    }]
    assert minimal._protocol_failure_code(unknown) is None
    mixed = [{
        "name": "c1", "width": 960, "ok": False, "matched": False,
        "layout": {}, "mismatches": [{"index": 1, "key": "items", "actual": "bad"}],
    }]
    assert minimal._protocol_failure_code(mixed) is None


def test_deterministic_mismatch_over_four_fields_triggers_single_repair():
    topic, contract = _topic_and_contract("recursion_call_return")
    agent, phases = _fixed_agent(topic, contract, "<div data-first='1'></div>",
                                 "<div data-fixed='1'></div>")
    call_count = 0

    async def fake_browser(html, cases):
        nonlocal call_count
        call_count += 1
        if "data-fixed" in html:
            return _ok_rows(cases)
        rows = []
        for width in (960, 360, 390, 768):
            for case in cases:
                keys = list(case["expected"])[:4]
                rows.append({
                    "name": case["name"], "width": width, "ok": False, "matched": False,
                    "layout": {}, "mismatches": [
                        {
                            "index": 1, "key": key,
                            "expected": json.dumps(case["expected"][key], ensure_ascii=False),
                            "actual": json.dumps("__truncated__"),
                        } for key in keys
                    ],
                })
        return rows

    result = asyncio.run(minimal.run_c_task(
        topic, contract, student_id=9964, agent_post=agent, browser=fake_browser,
    ))
    assert result["status"] == "ready"
    assert result["phases"] == ["compose", "repair"] and phases == ["compose", "repair"]
    assert result["calls"] == 2 and result["repairs"] == 1
    assert result["arbitration"] == {"fault": "page_error", "action": "repair_page"}
    assert result["unknown_tokens"] == 0 and call_count == 2


def test_repair_invalid_output_accounts_usage_and_preserves_arbitration():
    from app.services.planning_client import InvalidVisualOutput

    topic, contract = _topic_and_contract("editable_binary_tree")
    calls = {"compose": 0, "repair": 0}

    async def fake_agent(path, payload):
        phase = path.rsplit("/", 1)[-1]
        calls[phase] += 1
        if phase == "compose":
            return {
                "slot_id": "w14_slot", "title": topic["topic"],
                "plan_hash": payload.get("plan_hash", ""),
                "state_schema": "custom", "runtime_version": "2",
                "html": "<div data-first='1'></div>",
                "snapshot_fields": copy.deepcopy(contract["snapshot_fields"]),
                "usage": {"prompt_tokens": 10, "completion_tokens": 5},
            }
        raise InvalidVisualOutput(
            usage={"prompt_tokens": 7, "completion_tokens": 3},
            reason="contract",
        )

    async def fake_browser(html, cases):
        return [
            {
                "name": case["name"], "width": width, "ok": False, "matched": False,
                "layout": {}, "mismatches": [{"index": 1, "error": "控件不可用"}],
                "diagnostic": _diagnostic("control_missing"),
            }
            for width in (960, 360, 390, 768) for case in cases
        ]

    result = asyncio.run(minimal.run_c_task(
        topic, contract, student_id=9965, agent_post=fake_agent, browser=fake_browser,
    ))
    assert result["status"] == "failed"
    assert result["failure_code"] == "invalidvisualoutput:contract"
    assert result["calls"] == 2 and result["repairs"] == 1
    assert result["tokens"] == 25 and result["unknown_tokens"] == 0
    assert result["phases"] == ["compose", "repair"]
    assert result["arbitration"] == {"fault": "page_error", "action": "repair_page"}
    assert calls == {"compose": 1, "repair": 1}


def test_repair_failed_call_without_usage_keeps_unknown_tokens():
    topic, contract = _topic_and_contract("tournament_tree")

    async def fake_agent(path, payload):
        if path.endswith("/compose"):
            return {
                "slot_id": "w14_slot", "title": topic["topic"],
                "plan_hash": payload.get("plan_hash", ""),
                "state_schema": "custom", "runtime_version": "2",
                "html": "<div data-first='1'></div>",
                "snapshot_fields": copy.deepcopy(contract["snapshot_fields"]),
                "usage": {"prompt_tokens": 4, "completion_tokens": 2},
            }
        raise ValueError("upstream unavailable")

    async def fake_browser(html, cases):
        return [
            {
                "name": case["name"], "width": width, "ok": False, "matched": False,
                "layout": {}, "mismatches": [{"index": 1, "error": "控件不可用"}],
                "diagnostic": _diagnostic("control_missing"),
            }
            for width in (960, 360, 390, 768) for case in cases
        ]

    result = asyncio.run(minimal.run_c_task(
        topic, contract, student_id=9966, agent_post=fake_agent, browser=fake_browser,
    ))
    assert result["status"] == "failed"
    assert result["calls"] == 2 and result["repairs"] == 1
    assert result["tokens"] == 6 and result["unknown_tokens"] is None
    assert result["phases"] == ["compose", "repair"]


def test_unknown_diagnostic_stays_evidence_incomplete_without_repair():
    topic, contract = _topic_and_contract("recursion_call_return")
    agent, phases = _fixed_agent(topic, contract, "<div data-first='1'></div>")

    async def fake_browser(html, cases):
        return [
            {
                "name": case["name"], "width": width, "ok": False, "matched": False,
                "layout": {}, "mismatches": [{"index": 1, "error": "未知控件错误"}],
                "diagnostic": _diagnostic("unknown_error"),
            }
            for width in (960, 360, 390, 768) for case in cases
        ]

    result = asyncio.run(minimal.run_c_task(
        topic, contract, student_id=9961, agent_post=agent, browser=fake_browser,
    ))
    assert result["status"] == "failed"
    assert result["failure_code"] == "evidence_incomplete"
    assert result["phases"] == ["compose"] and phases == ["compose"]
    assert result["calls"] == 1 and result["repairs"] == 0


def test_fragment_rejection_repairs_once_and_never_leaks_raw_html():
    topic, contract = _topic_and_contract("editable_binary_tree")
    secret = "SENTINEL_RAW_FRAGMENT"
    first_html = f"<div data-first='1'><a href='{secret}'>{secret}</a></div>"
    agent, phases = _fixed_agent(topic, contract, first_html, first_html)
    seen_issues = []

    async def fake_browser(html, cases):
        from app.services.visual_pipeline import check_html

        check_html(html)
        return _ok_rows(cases)

    async def capture_agent(path, payload):
        if path.endswith("/repair"):
            seen_issues.append(copy.deepcopy(payload["issues"]))
        return await agent(path, payload)

    result = asyncio.run(minimal.run_c_task(
        topic, contract, student_id=9962, agent_post=capture_agent, browser=fake_browser,
    ))
    assert result["status"] == "failed"
    assert result["failure_code"] == "repair_insufficient:fragmentrejected:tag"
    assert result["phases"] == ["compose", "repair"] and phases == ["compose", "repair"]
    assert result["calls"] == 2 and result["repairs"] == 1
    assert seen_issues and seen_issues[0]["error"] == "fragment_invalid:tag"
    assert secret not in json.dumps(result, ensure_ascii=False)
    assert secret not in json.dumps(seen_issues, ensure_ascii=False)


def test_protocol_failure_repairs_once_and_reports_safe_detail_when_still_failing():
    topic, contract = _topic_and_contract("tournament_tree")
    agent, phases = _fixed_agent(topic, contract, "<div data-first='1'></div>")
    seen_issues = []

    async def capture_agent(path, payload):
        if path.endswith("/repair"):
            seen_issues.append(copy.deepcopy(payload["issues"]))
        return await agent(path, payload)

    async def fake_browser(html, cases):
        return [
            {
                "name": case["name"], "width": width, "ok": False, "matched": False,
                "layout": {}, "mismatches": [{"index": 1, "error": "控件不可用"}],
                "diagnostic": _diagnostic("control_missing"),
                "diagnostics": [_diagnostic("control_missing")],
            }
            for width in (960, 360, 390, 768) for case in cases
        ]

    result = asyncio.run(minimal.run_c_task(
        topic, contract, student_id=9963, agent_post=capture_agent, browser=fake_browser,
    ))
    assert result["status"] == "failed"
    assert result["failure_code"] == "repair_insufficient:control_missing"
    assert result["phases"] == ["compose", "repair"] and phases == ["compose", "repair"]
    assert result["calls"] == 2 and result["repairs"] == 1
    assert result["arbitration"] == {"fault": "page_error", "action": "repair_page"}
    first = seen_issues[0]["first_failure"]
    assert first["error"] == "control_missing"
    assert "w14_" in first["instruction"]


def test_smoke_manifest_is_frozen_four_c_tasks_with_explicit_gates():
    report = minimal.check_smoke_manifest()
    assert report["manifest_valid"] is True
    assert report["execution_allowed"] is False
    assert report["task_count"] == 4
    assert report["errors"] == []
    manifest = json.loads(minimal.SMOKE_PATH.read_text(encoding="utf-8"))
    assert manifest["status"] == "awaiting_user_confirmation"
    altered = copy.deepcopy(manifest)
    altered["model"]["thinking"]["type"] = "disabled"
    assert "smoke 模型参数不一致" in minimal.validate_smoke_manifest(altered)
    assert manifest["budget"]["per_task"] == {"calls": 2, "tokens": 60000, "repairs": 1}
    assert manifest["budget"]["whole_batch"] == {"tasks": 4, "calls": 8, "tokens": 240000}
    assert manifest["pricing"]["status"] == "awaiting_user_confirmation"
    assert manifest["confirmation"]["execution_allowed"] is False
    assert [task["route"] for task in manifest["tasks"]] == ["c", "c", "c", "c"]
    assert len({task["request"]["stu_id"] for task in manifest["tasks"]}) == 4
    replay = asyncio.run(minimal.replay_minimal_loop(minimal.SMOKE_PATH))
    assert replay["all_ready"] is True and replay["ready"] == 4
    assert replay["synthetic_model_calls"] == 8 and replay["repair_calls"] == 4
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


def test_strict_smoke_stops_before_repair():
    from app.services.visual_pipeline import check_html

    topic, contract = _topic_and_contract("editable_binary_tree")

    async def browser(html, cases):
        check_html(html)
        raise AssertionError("反例应被拒绝")

    for usage, tokens, reason in [
        ({}, 0, "unknown_usage"),
        (dict(prompt_tokens=8), 8, "unknown_usage"),
        (dict(prompt_tokens=0, completion_tokens=0), 0, "unknown_usage"),
        (dict(prompt_tokens=59998, completion_tokens=1), 59999, "per_task_budget"),
        (dict(prompt_tokens=59999, completion_tokens=1), 60000, "per_task_budget"),
    ]:
        async def agent(path, payload):
            return dict(html="<a href='x'>示例</a>", usage=usage)

        result = asyncio.run(minimal.run_c_task(
            topic, contract, student_id=42, agent_post=agent, browser=browser, strict_experiment=True))
        assert result["failure_code"] == reason
        assert result["tokens"] == tokens and result["calls"] == 1
        assert (result["unknown_tokens"] is None) == (reason == "unknown_usage")
