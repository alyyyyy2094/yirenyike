"""跨主题回放回归，验证同一规则覆盖动作、复位和终态。"""
from copy import deepcopy

import pytest

from app.services import visual_teaching_spec as teaching
from tools.visual_w14_extension import _load_topics


@pytest.mark.parametrize("topic_id,field,code", [
    ("circular_queue", "items", "linear_items_match_semantics"),
    ("shared_stack", "size_a", "multi_stack_state_matches_semantics"),
    ("two_stack_queue", "transfer_count", "queue_adapter_state_matches_semantics"),
    ("sorting_stability", "labels", "sorting_state_matches_semantics"),
    ("hash_table_tombstone", "states", "hash_state_matches_semantics"),
    ("graph_bfs", "frontier", "graph_state_matches_semantics"),
    ("graph_dfs", "visited", "graph_state_matches_semantics"),
])
def test_replay_projection(topic_id, field, code):
    topic = _load_topics()[1][topic_id]
    spec = topic["spec"]
    actions = topic["preflight_actions"] + [{"action": "reset", "args": {}}]
    trace = teaching.evaluate_teaching_spec(spec, actions)
    assert all(row["holds"] for row in teaching.independent_property_checks(spec, trace))
    for terminal in (False, True):
        broken = deepcopy(trace)
        state = broken["terminal_state"] if terminal else broken["steps"][0]["state"]
        del state[field]
        assert any(row["code"] == code and not row["holds"]
                   and (row["step"] is None) == terminal
                   for row in teaching.independent_property_checks(spec, broken))


@pytest.mark.parametrize("topic_id,field,code", [
    ("circular_queue", "wrap_count", "ring_wrap_count_monotonic"),
    ("two_stack_queue", "transfer_count", "queue_adapter_transfer_count_monotonic"),
    ("sorting_stability", "compare_count", "sorting_counts_monotonic"),
    ("sorting_stability", "swap_count", "sorting_counts_monotonic"),
    ("hash_table_tombstone", "probe_count", "hash_probe_count_monotonic"),
    ("graph_bfs", "step_count", "graph_step_count_monotonic"),
])
def test_counter_requires_integer_and_skips_reset(topic_id, field, code):
    topic = _load_topics()[1][topic_id]
    spec = topic["spec"]
    actions = topic["preflight_actions"][:1] + [{"action": "reset", "args": {}}]
    trace = teaching.evaluate_teaching_spec(spec, actions)
    for value, expected in ((trace["steps"][0]["state"][field], True), (True, False), (-1, False)):
        trace["steps"][0]["state"][field] = value
        checks = teaching.independent_property_checks(spec, trace)
        assert [row["holds"] for row in checks if row["code"] == code] == [expected]
