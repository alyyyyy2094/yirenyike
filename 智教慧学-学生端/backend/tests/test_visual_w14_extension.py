"""W14 零付费扩展验证测试：14 主题协议暴露、失败矩阵与零成本边界。"""
import json

from tools import visual_w14_extension as extension
from tools import visual_w14_minimal_loop as minimal
from tools import visual_w14_topics as topics


def test_extension_validation_covers_fourteen_topics_and_seven_zero_paid_scenarios():
    report = extension.run_extension_validation()
    summary = report["summary"]
    assert summary["all_ok"] is True
    assert summary["topic_count"] == 14
    assert summary["frozen_topic_count"] == 4
    assert summary["extension_topic_count"] == 10
    assert summary["scenario_count"] == 14 * 7
    assert summary["scenarios_passed"] == summary["scenario_count"]
    assert summary["real_model_calls"] == 0
    assert summary["network_calls"] == 0
    assert summary["browser_containers"] == 0
    assert summary["tokens"] == 0
    assert summary["unknown_tokens"] == 0
    assert report["paid_models_called"] is False
    assert {item["source"] for item in report["topics"]} == {"frozen", "extension"}
    assert len([item for item in report["topics"] if item["source"] == "extension"]) == 10
    for item in report["topics"]:
        assert item["ok"] is True
        assert item["semantic_ok"] is True
        assert item["controls_ok"] is True
        assert item["compose_protocol_ok"] is True
        assert item["passed"] == item["total"] == 7


def test_extension_fixture_stays_data_driven_without_protocol_growth():
    frozen_by_id, extension_by_id, _ = extension._load_topics()
    assert set(extension_by_id) == extension.EXPECTED_EXTENSION_IDS
    for topic in [*frozen_by_id.values(), *extension_by_id.values()]:
        contract = extension._contract_for(topic)
        request = minimal._compose_request(topic, contract, 9999)
        assert set(request["context"]) == {
            "original", "experiment_contract", "experiment_control_protocol",
        }
        assert request["context"]["experiment_control_protocol"] == minimal.CONTROL_PROTOCOL
        required = "；".join(request["slot"]["required_actions"])
        convention = request["intent"]["convention"]
        for control_id in topics.control_protocol_ids(topic["spec"]):
            assert f"#{control_id}" in required
        for action in topic["spec"]["actions"]:
            assert action["name"] in convention
            for param in action["params"]:
                assert param["name"] in convention
    fixture = json.loads(extension.EXTENSION_FIXTURE_PATH.read_text(encoding="utf-8"))
    assert fixture["schema"] == "visual_w14_extension_topics.v1"
    assert len(fixture["topics"]) == 10

def test_extension_fixture_rejects_duplicate_or_unknown_family_without_echo():
    import copy

    from app.services import visual_teaching_spec
    import pytest

    _, extension_by_id, _ = extension._load_topics()
    spec = copy.deepcopy(extension_by_id["stack_lifo"]["spec"])
    spec["semantics"]["family"] = "graph_traversal"
    with pytest.raises(ValueError, match="语义族非法"):
        visual_teaching_spec.evaluate_teaching_spec(spec, [])
    with pytest.raises(ValueError, match="语义族无法确定"):
        visual_teaching_spec._engine_for(extension_by_id["stack_lifo"]["spec"], "unknown_family")
