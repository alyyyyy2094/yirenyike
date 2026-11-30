"""上下文预算：超限时先删可选画像，保留模型可行动的工具名。"""
from app.services.teaching_runtime.context_budget import fit_payload


def test_actions_survive_trimming():
    payload = {
        "message": "请演示 BFS",
        "personalization_context": {"weakness": "x" * 5000},
        "available_actions": [
            {"name": "simulate_example", "description": "d" * 500, "arguments": "a" * 500},
            {"name": "read_visible_source", "description": "d" * 500, "arguments": "a" * 500},
        ],
        "available_experts": [{"role": "tutoring", "description": "d" * 500}],
        "teaching_state": {"task": {}, "history": ["h" * 500] * 20},
    }
    fitted = fit_payload(payload, max_tokens=2000)
    assert "personalization_context" not in fitted
    assert [item["name"] for item in fitted["available_actions"]] == [
        "simulate_example", "read_visible_source"]
    assert fitted["_context_budget"]["dropped_fields"]


def test_small_payload_is_not_trimmed():
    payload = {"message": "hi", "available_actions": [{"name": "read_visible_source"}]}
    fitted = fit_payload(payload, max_tokens=2000)
    assert fitted["_context_budget"]["trimmed"] is False
    assert fitted["available_actions"] == [{"name": "read_visible_source"}]
