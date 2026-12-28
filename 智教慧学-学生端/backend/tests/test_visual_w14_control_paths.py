"""同题在两种 C 组入口的控件要求。只捕获请求，不发送到服务。"""
import asyncio
from copy import deepcopy

import pytest

from app.services import visual_pipeline as pipeline
from test_visual_w14_frozen_alignment import TASKS
from test_visual_w14_open_pair import ComposeCaptured, ROOT, capture


@pytest.mark.parametrize("key", TASKS)
def test_control_paths(key, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "agents" / "learning_agent"))
    req = deepcopy(TASKS[key]["request"])
    calls = []

    async def stop(self, path, payload, **kwargs):
        calls.append((path.rsplit("/", 1)[-1], payload))
        raise ComposeCaptured

    with monkeypatch.context() as patch:
        patch.setattr(pipeline.experiment_routes.settings, "VISUAL_EXPERIMENT_ROUTE", "c")
        patch.setattr(pipeline.PlanningClient, "_post", stop)
        with pytest.raises(ValueError) as stopped:
            asyncio.run(pipeline.generate(req, strict_experiment=True))
        assert isinstance(stopped.value.__cause__, ComposeCaptured)
    assert [phase for phase, _ in calls] == ["compose"]
    fixed = calls[0][1]
    assert fixed["context"]["experiment_control_protocol"] == "w14_controls_v1"
    actions = fixed["slot"]["required_actions"]
    for op in req["experiment_spec"]["actions"]:
        assert any("#w14_" + op["name"] in text for text in actions)

    # 开放入口使用固定规划替身，只证明给定交互槽时的协议选择。
    opened = asyncio.run(capture(monkeypatch, "c", req["instruction"]))
    system = opened[1][1][0]["content"]
    assert "@playTrace:read" in system and "@playTrace:batch" in system
    assert "#w14_" not in system
