"""W14-AU：只读开放工作台同题输入预检，无付费入口，不生成制品。"""
import asyncio
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import SecretStr

from app.services import visual_pipeline as pipeline
from test_visual_w14_entry_restore_isolation import intent, slot
from test_visual_w14_holdout_acceptance import build_model_input
from test_visual_w14_holdout_browser_e2e import KRUSKAL, QUESTION

ROOT = Path(__file__).resolve().parents[2]


class ComposeCaptured(Exception):
    """到达模型传输边界即停止，绝不获取生成响应。"""


async def capture(monkeypatch, route, prompt):
    from learning_agent.settings import ModelSettings
    from learning_agent.visual_apps import Request, run_app

    calls = []
    settings = ModelSettings(api_key=SecretStr("offline"))

    async def post(self, path, payload, **kwargs):
        phase = path.rsplit("/", 1)[-1]

        async def complete(messages, **options):
            calls.append((phase, messages, options))
            if phase == "compose":
                raise ComposeCaptured
            assert phase == "plan"
            # 两组完全相同的合成规划，只测开放交互槽的输入，不推断模型会选此槽。
            planned = dict(slot("lesson.probe.v1"), form="交互实验", required_actions=["下一步"],
                           acceptance=[dict(id="a", check=prompt)])
            result = dict(intent=dict(intent(), goal=prompt, required=[prompt], convention=prompt),
                          plan=dict(needed=True, dominance="ui", slots=[planned]))
            return SimpleNamespace(content=json.dumps(result), prompt_tokens=10, completion_tokens=5)

        return await run_app(settings, phase, Request.model_validate(payload),
                             transport=SimpleNamespace(complete=complete))

    with monkeypatch.context() as patch:
        patch.setattr(pipeline.experiment_routes.settings, "VISUAL_EXPERIMENT_ROUTE", route)
        patch.setattr(pipeline.PlanningClient, "_post", post)
        with pytest.raises(ValueError, match="无可安全发布的制品") as stopped:
            await pipeline.generate(dict(source=dict(kind="workspace", id="synthetic"),
                                         context={}, mode="explicit", stu_id=42, instruction=prompt))
        assert isinstance(stopped.value.__cause__, ComposeCaptured)
    assert [phase for phase, _, _ in calls] == ["plan", "compose"]
    return calls


@pytest.mark.parametrize("question,digest", [
    (QUESTION, "347e4530a95bb94109d10ce42e63ac638583a71aea8012116c76d94152c059a3"),
    (KRUSKAL, "c36d6d0339f6630c0aafa367bad6e1dd72e338939cf58977ff41e4f2dde625b4"),
])
def test_open_pair(monkeypatch, question, digest):
    monkeypatch.syspath_prepend(str(ROOT / "agents" / "learning_agent"))
    from learning_agent.visual_apps import _MANUAL_EVENTS, _TRACE_EVENTS

    prompt = build_model_input(question)["prompt"]
    assert hashlib.sha256(prompt.encode()).hexdigest() == digest
    baseline, treatment = [asyncio.run(capture(monkeypatch, route, prompt)) for route in ("a", "c")]
    assert baseline[0] == treatment[0]
    _, (a_system, a_user), a_options = baseline[1]
    _, (c_system, c_user), c_options = treatment[1]
    assert a_user == c_user and a_options == c_options
    for _, messages, _ in baseline:
        data = json.loads(messages[1]["content"])
        assert data["instruction"] == prompt
        assert data["source"] == {"kind": "workspace"}
        assert set(data["context"]) <= {"preferences", "evidence_index"}
        assert not any(data["context"].values())
        assert not {"student_id", "artifact", "observations", "issues"}.intersection(data)
    a, c = a_system["content"], c_system["content"]
    assert a.count(_MANUAL_EVENTS) == 1 and "playTrace(" not in a
    assert c.count("<script>playTrace(") == 1
    assert c == a.replace(_MANUAL_EVENTS, _TRACE_EVENTS)
    print(question, "题面摘要", digest,
          "生成系统消息字节 A/C", len(a.encode()), len(c.encode()))


@pytest.mark.parametrize("filename", ["paid_experiment_manifest.json", "minimal_loop_smoke_manifest.json"])
def test_existing_manifests_do_not_cover_open_c(filename):
    path = ROOT / "backend" / "tools" / "fixtures" / "w14" / filename
    manifest = json.loads(path.read_text(encoding="utf-8"))
    assert manifest["confirmation"]["execution_allowed"] is False
    tasks = [task for task in manifest["tasks"] if task["route"] == "c"]
    assert len(tasks) == 4
    for task in tasks:
        assert task["request"]["context"].get("experiment_contract")
