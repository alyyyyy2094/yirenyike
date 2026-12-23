"""生成前只由已校验的规格提供初态，预检与最小闭环共用同一投影。"""
from copy import deepcopy

import pytest

from app.services import visual_experiment_routes as routes
from tools import visual_w14_extension as extension
from tools import visual_w14_minimal_loop as minimal


def _topics():
    frozen, extra, _ = extension._load_topics()
    return {**frozen, **extra}


@pytest.mark.parametrize("topic_id", sorted(_topics()))
def test_generation_snapshot_matches_fixture_and_is_isolated(topic_id):
    topic = _topics()[topic_id]
    original = deepcopy(topic)
    spec = topic["spec"]
    contract = extension._contract_for(topic)
    expected = {k: v for k, v in spec["initial_state"].items() if k in contract["snapshot_fields"]}
    assert contract["initial_snapshot"] == expected
    contract["initial_snapshot"] = {}
    summary, bound = routes.prepare_c(spec, topic["preflight_actions"], contract)
    assert summary["all_hold"] and "initial_state" not in summary
    request = minimal._compose_request(topic, contract, 950000)
    assert request["context"]["experiment_contract"] == bound
    assert bound["initial_snapshot"] == expected
    assert "restored_value" not in bound["initial_snapshot"]
    for value in bound["initial_snapshot"].values():
        if isinstance(value, (list, dict)):
            value.clear()
    assert topic == original
    assert contract["initial_snapshot"] == {}


@pytest.mark.parametrize("topic_id", [
    "circular_queue", "shared_stack", "two_stack_queue", "sorting_stability",
    "hash_table_tombstone", "graph_bfs", "graph_dfs",
])
def test_required_initial_fields_suffice_for_generation(topic_id):
    topic = _topics()[topic_id]
    spec = topic["spec"]
    full = deepcopy(spec["initial_state"])
    spec["initial_state"] = {k: v for k, v in full.items() if spec["observables"][k]["timing"] == "initial"}
    contract = extension._contract_for(topic)
    assert len(spec["initial_state"]) < len(full)
    expected = {k: v for k, v in full.items() if k in contract["snapshot_fields"]}
    assert contract["initial_snapshot"] == expected
    contract["initial_snapshot"] = {}
    _, bound = routes.prepare_c(spec, topic["preflight_actions"], contract)
    assert bound["initial_snapshot"] == expected


def test_inconsistent_spec_cannot_override_replayed_initial_state():
    topic = _topics()["circular_queue"]
    spec = topic["spec"]
    spec["initial_state"]["count"] = 0
    with pytest.raises(ValueError, match="初态输入"):
        extension._contract_for(topic)
