"""验证语义族声明对完整回放生效，不修改共享夹具。"""
import pytest

from app.services import visual_teaching_spec as teaching
from tools.visual_w14_extension import _load_topics


def _topics():
    frozen, extra, _ = _load_topics()
    return {**frozen, **extra}


@pytest.mark.parametrize("topic_id", sorted(_topics()))
def test_one_binding_controls_every_phase(monkeypatch, topic_id):
    topic = _topics()[topic_id]
    spec = topic["spec"]
    family = spec["semantics"]["family"]
    original = teaching._FAMILIES[family]
    instances = []
    calls = []

    class RecordingEngine(original.engine):
        def __init__(self, spec):
            super().__init__(spec)
            instances.append(self)

    def record(state, step, engine):
        calls.append((state, step, engine))
        return original.checks(state, step, engine)

    binding = original._replace(
        engine=RecordingEngine, checks=record, reset_code="test_reset",
        replay=teaching._ReplayRule("test_projection", tuple(spec["initial_state"])),
    )
    monkeypatch.setitem(teaching._FAMILIES, family, binding)
    actions = topic["preflight_actions"] + [{"action": "reset", "args": {}}]
    trace = teaching.evaluate_teaching_spec(spec, actions)
    checks = teaching.independent_property_checks(spec, trace)
    assert len(instances) == 2 and instances[0] is not instances[1]
    states = [trace["initial_state"], *(s["state"] for s in trace["steps"]), trace["terminal_state"]]
    assert len(calls) == len(states)
    assert all(state is expected and engine is instances[1]
               for (state, _, engine), expected in zip(calls, states))
    assert sum(c["code"] == "test_projection" for c in checks) == len(actions) + 1
    assert any(c["code"] == "test_reset" and c["holds"] for c in checks)


@pytest.mark.parametrize("family", ["unknown", "", [], {}])
def test_explicit_invalid_family_cannot_fall_back_to_action_names(family):
    spec = _topics()["stack_lifo"]["spec"]
    spec["semantics"]["family"] = family
    with pytest.raises(ValueError, match="语义族非法"):
        teaching._family_of(spec)
