"""W14 付费筛选运行清单冻结测试；零模型、零网络。"""
import copy
import hashlib
import json

from app.services import visual_w14_contracts as contracts
from tools import visual_w14_paid_manifest as manifest_tool
from tools import visual_w14_topics as topics


def _manifest():
    return json.loads(manifest_tool.DEFAULT_MANIFEST_PATH.read_text(encoding="utf-8"))


def test_paid_manifest_contains_four_topics_three_routes_and_frozen_requests():
    report = manifest_tool.check_manifest()
    assert report["manifest_valid"] is True
    assert report["execution_allowed"] is False
    assert report["task_count"] == 12
    assert report["route_counts"] == {"a": 4, "b": 4, "c": 4}
    assert report["pricing_status"] == "awaiting_user_confirmation"
    assert report["errors"] == []
    assert "等待用户确认计价口径、单价与费用上限" in report["blocking_reasons"]
    manifest = _manifest()
    fixture = topics._read_json(manifest_tool.FIXTURE_PATH)
    topics_by_id = {item["id"]: item for item in fixture["topics"]}
    assert manifest["status"] == "awaiting_user_confirmation"
    assert manifest["fixture"]["sha256"] == hashlib.sha256(
        manifest_tool.FIXTURE_PATH.read_bytes()).hexdigest()
    assert manifest["candidate"]["code_digest"] == manifest_tool.runtime_code_digest()
    assert manifest["model"]["model"] == "deepseek-flash"
    assert manifest["model"]["visual_model_retries"] == 0
    assert manifest["model"]["reasoning_effort"] == "high"
    assert manifest["model"]["thinking"] == {"type": "enabled"}
    assert "temperature" not in manifest["model"]
    altered = copy.deepcopy(manifest)
    altered["model"]["reasoning_effort"] = "low"
    assert manifest_tool.validate_manifest(altered)
    assert manifest["environment"]["browser"]["image"] == "gui-visual-check:v3"
    assert manifest["environment"]["browser"]["image_id"].startswith("sha256:")
    assert manifest["environment"]["browser"]["network"] == "none"
    assert manifest["environment"]["browser"]["read_only"] is True
    assert manifest["pricing"]["unit_prices"] == {
        "input_per_million_tokens": None,
        "output_per_million_tokens": None,
        "cache_hit_input_per_million_tokens": None,
        "per_call": None,
    }
    assert [item["id"] for item in manifest["stop_conditions"]] == list(manifest_tool.STOP_IDS)
    assert manifest["confirmation"]["execution_allowed"] is False
    assert manifest["execution_order"] == [task["task_id"] for task in manifest["tasks"]]
    assert all(task["evidence"]["log_schema"] == "visual_w14_experiment_task.v1"
               for task in manifest["tasks"])
    assert all(task["evidence"]["log_fields"] == manifest_tool.TASK_LOG_FIELDS
               for task in manifest["tasks"])
    assert all(task["evidence"]["result_fields"] == manifest_tool.TASK_RESULT_FIELDS
               for task in manifest["tasks"])
    grouped = {}
    for task in manifest["tasks"]:
        grouped.setdefault((task["topic_id"], task["route"]), []).append(task)
        topic = topics_by_id[task["topic_id"]]
        payload = task["request"]
        assert payload["instruction"] == topic["prompt"]
        assert payload["context"]["original"] == topic["prompt"]
        assert task["prompt_sha256"] == hashlib.sha256(
            topic["prompt"].encode("utf-8")).hexdigest()
        assert task["spec_digest"] == contracts.teaching_spec_digest(topic["spec"])
        assert task["env"]["VISUAL_EXPERIMENT_ROUTE"] == task["route"]
        assert task["env"]["PLANNING_VISUAL_LOOP_EXPERIMENT"] == (
            "false" if task["route"] == "a" else "true")
        assert task["budget"] == {"calls": 16, "tokens": 100000, "repairs": 1}
        if task["route"] in {"a", "b"}:
            assert "experiment_spec" not in payload
            assert "experiment_actions" not in payload
            assert "experiment_semantic_cases" not in payload
            assert "experiment_contract" not in payload["context"]
            assert task["c_binding"] is None
        else:
            assert payload["experiment_spec"] == topic["spec"]
            assert payload["experiment_actions"] == topic["preflight_actions"]
            contract = payload["context"]["experiment_contract"]
            names = [item["name"] for item in contract["semantic_cases"]]
            assert list(payload["experiment_semantic_cases"]) == names
            assert contract["spec_digest"] == task["spec_digest"]
            assert contract["initial_snapshot"] == {
                k: v for k, v in topic["spec"]["initial_state"].items()
                if k in contract["snapshot_fields"]
            }
            for name in names:
                frozen_actions = next(
                    case["actions"] for case in topic["semantic_cases"] if case["name"] == name
                )
                assert payload["experiment_semantic_cases"][name] == {"actions": frozen_actions}
            assert task["c_binding"] == {
                "semantic_case_names": names,
                "allowed_expected_fields": list(contract["allowed_expected_fields"]),
                "contract_schema": "visual_w14_c_model_contract.v1",
            }
    assert set(grouped) == {
        (topic_id, route) for topic_id in topics_by_id for route in ("a", "b", "c")
    }
    assert all(len(items) == 1 for items in grouped.values())
    assert len({task["request"]["stu_id"] for task in manifest["tasks"]}) == 12
    assert manifest["budget"]["whole_batch"] == {"tasks": 12, "calls": 192, "tokens": 1200000}


def test_tampered_paid_manifest_fails_closed():
    manifest = _manifest()
    broken = copy.deepcopy(manifest)
    broken["tasks"][2]["request"]["experiment_semantic_cases"].pop(
        next(iter(broken["tasks"][2]["request"]["experiment_semantic_cases"])))
    errors = manifest_tool.validate_manifest(broken)
    assert any("语义用例" in error for error in errors)

    broken = copy.deepcopy(manifest)
    broken["tasks"][0]["request"]["experiment_spec"] = copy.deepcopy(
        manifest["tasks"][2]["request"]["experiment_spec"])
    errors = manifest_tool.validate_manifest(broken)
    assert any("A/B 请求含实验字段" in error for error in errors)

    broken = copy.deepcopy(manifest)
    broken["tasks"][1]["env"]["VISUAL_EXPERIMENT_ROUTE"] = "c"
    errors = manifest_tool.validate_manifest(broken)
    assert any("环境变量非法" in error for error in errors)

    broken = copy.deepcopy(manifest)
    broken["pricing"]["unit_prices"]["input_per_million_tokens"] = 0
    errors = manifest_tool.validate_manifest(broken)
    assert any("计价口径" in error for error in errors)

    broken = copy.deepcopy(manifest)
    broken["stop_conditions"] = broken["stop_conditions"][:-1]
    errors = manifest_tool.validate_manifest(broken)
    assert any("停止条件" in error for error in errors)

    broken = copy.deepcopy(manifest)
    broken["confirmation"]["execution_allowed"] = True
    errors = manifest_tool.validate_manifest(broken)
    assert any("确认门" in error for error in errors)

    broken = copy.deepcopy(manifest)
    broken["candidate"]["code_digest"] = "0" * 64
    errors = manifest_tool.validate_manifest(broken)
    assert any("运行时摘要" in error for error in errors)
