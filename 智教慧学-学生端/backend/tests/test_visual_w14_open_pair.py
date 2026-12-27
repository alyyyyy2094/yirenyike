"""开放工作台同题输入预检及提示片段的合成页面验证，无付费入口。"""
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


async def capture(monkeypatch, route, prompt, *, required_actions=None):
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
            planned = dict(slot("lesson.probe.v1"), form="交互实验", required_actions=required_actions or ["下一步"],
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
    assert c.count("@playTrace:fixedInputs") == 1
    assert 'LearningUI.on("restore"' in _TRACE_EVENTS
    assert "重放时运行时尚未注入" in c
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


@pytest.mark.parametrize("question,total", [(QUESTION, 4), (KRUSKAL, 5)])
def test_run_all_from_actual_prompt(monkeypatch, question, total):
    from test_visual_w14_holdout_browser_e2e import (
        fixed_page, graph_page, _install_real_browser_bridge,
    )

    monkeypatch.syspath_prepend(str(ROOT / "agents" / "learning_agent"))
    prompt = build_model_input(question)["prompt"]
    system = asyncio.run(capture(monkeypatch, "c", prompt))[1][1][0]["content"]
    marker, = [line for line in system.splitlines() if line == "@playTrace:batch"]
    assert "n.click()" not in system
    build = fixed_page if question == QUESTION else graph_page
    trace = """
initial.done = false
function read(s) { return String(s.events.length - 1) }
function applyInput(s, input) {
  const next = advance(s,input)
  return {...next, done:next.events.length === 终点}
}
""".replace("终点", str(total + 1))
    html = pipeline.bundle_trace(marker + '\n<button id="runAll">完成</button>' + build(prompt, trace, False))
    _install_real_browser_bridge(monkeypatch)

    def case(name, actions, end, restore=None):
        steps = [dict(action="click", selector="#" + action) for action in actions]
        if restore:
            steps[restore - 1]["expected"] = {"index": 1}
        return dict(name=name, steps=steps, restoreAfter=restore,
                    expected={"index": end, "inputs": list(map(str, range(end)))})

    cases = [case("逐步", ["next"] * total, total),
             case("重建后完成", ["next", "runAll"], total, 1),
             case("回退", ["runAll", "back"], total - 1),
             case("重做", ["runAll", "back", "runAll"], total),
             case("复位", ["runAll", "reset"], 0)]
    rows = asyncio.run(pipeline.inspect_browser(html, cases))
    assert len(rows) == 20
    for width in (360, 390, 768, 960):
        seen = {r["name"]: r["layout"]["text"] for r in rows if r["width"] == width and r["ok"] and r["matched"]}
        assert len(seen) == len(cases), rows
        assert seen["逐步"] == seen["重建后完成"] == seen["重做"]
        assert seen["回退"] != seen["逐步"]

@pytest.mark.parametrize("question,commands,faulty", [
    (QUESTION, ["add(1,3)", "add(4,5)", "add(2,2)", "sum(1,4)"], False),
    (QUESTION, ["add(1,3)", "add(4,5)", "add(2,2)", "sum(1,4)"], True),
    (KRUSKAL, ["边甲", "边乙", "边丙", "边丁", "边戊"], False),
])
def test_fixed_inputs_from_prompt(monkeypatch, question, commands, faulty):
    from test_visual_w14_holdout_browser_e2e import fixed_page, graph_page, _install_real_browser_bridge

    monkeypatch.syspath_prepend(str(ROOT / "agents" / "learning_agent"))
    prompt = build_model_input(question)["prompt"]
    system = asyncio.run(capture(monkeypatch, "c", prompt))[1][1][0]["content"]
    entry, = [line for line in system.splitlines() if line == "@playTrace:fixedInputs"]
    build = fixed_page if question == QUESTION else graph_page
    # 接入既有逐步算法，错误输入必须拒绝。页面本身不提供游标、done 或按钮事件。
    code = '''const fixedInputs = 序列
function applyInput(s, input) {
  const i = s.events.length - 1
  if (input === fixedInputs[i]) return advance(s, String(i))
}
'''.replace("序列", json.dumps(commands))
    fragment = entry + "\n" + '<button id="runAll">完成</button>' + build(prompt, code, faulty)
    page = pipeline.bundle_trace(fragment)
    assert page != fragment and pipeline.bundle_trace(page) == page
    _install_real_browser_bridge(monkeypatch)
    end = len(commands)

    def state(i):
        return dict(inputs=commands[:i], index=i, done=i == end)

    def case(name, actions, cut=None):
        steps = [dict(action="click", selector="#" + a, expected=state(i)) for a, i in actions]
        return dict(name=name, steps=steps, expected=steps[-1]["expected"], restoreAfter=cut)

    cases = [case("逐步", [("next", i) for i in range(1, end + 1)]),
             case("重载后完成", [("next", 1), ("runAll", end)], 1),
             case("终态重载再回退", [("runAll", end), ("back", end - 1), ("next", end)], 1),
             case("复位", [("runAll", end), ("reset", 0)])]
    rows = asyncio.run(pipeline.inspect_browser(page, cases))
    assert len(rows) == 16 and all(r["ok"] and r["matched"] for r in rows), rows
    if question == QUESTION:
        from test_visual_w14_holdout_acceptance import verify_trajectory

        for row in rows:
            if row["name"] == "逐步":
                events = json.loads(row["layout"]["text"].split("操作记录")[-1])
                violations = verify_trajectory(question, {"events": events})
                if faulty:
                    assert "fenwick_update_path_mismatch:step=1" in violations
                    assert "fenwick_range_sum_mismatch:step=4" not in violations
                else:
                    assert not violations
    for width in (360, 390, 768, 960):
        seen = {r["name"]: r["layout"]["text"] for r in rows if r["width"] == width}
        assert seen["逐步"] == seen["重载后完成"] == seen["终态重载再回退"]
        assert seen["复位"] != seen["逐步"]


def test_misplaced_call_is_not_manual_fallback(monkeypatch):
    from test_visual_w14_fixed_browser_e2e import _install_real_browser_bridge
    from visual_w14_open_result import record

    _install_real_browser_bridge(monkeypatch)
    html = '''<button id="next">前进</button><script>
const initial={result:0};playTrace({initial},render)
</script>'''
    assert pipeline.bundle_trace(html) == html
    cases = [dict(name="点击", steps=[dict(action="click", selector="#next")], expected={"result": 1})]
    rows = asyncio.run(pipeline.inspect_browser(html, cases))
    assert len(rows) == 4 and all(not r["stateChanged"] and not r["ok"] for r in rows)
    item = record("c", "<script>playTrace(", html, html, cases, rows, observed_digest=pipeline.digest(html))
    assert not item["entry"] and not item["bundled"] and not item["fallback"]
    assert item["status"] == "browser_failed"


def test_declared_missing_render_is_browser_failure(monkeypatch):
    from test_visual_w14_fixed_browser_e2e import _install_real_browser_bridge
    from visual_w14_open_result import record

    log = _install_real_browser_bridge(monkeypatch)
    marker = "@playTrace:fixedInputs"
    fragment = marker + """
<button id="next">前进</button><button id="back">回退</button><button id="reset">复位</button>
<button id="runAll">完成</button>
<script>const initial={result:0}, fixedInputs=['加一'], applyInput=()=>({result:1})</script>"""
    html = pipeline.bundle_trace(fragment)
    cases = [dict(name="点击", steps=[dict(action="click", selector="#next")], expected={"result": 1})]
    rows = asyncio.run(pipeline.inspect_browser(html, cases))
    item = record("c", marker, fragment, html, cases, rows, observed_digest=log["calls"][-1]["artifact_digest"])
    assert item["entry"] and item["bundled"] and not item["fallback"]
    assert len(rows) == 4 and all(not r["stateChanged"] for r in rows)
    assert item["status"] == "browser_failed"


def test_batch_long_input(monkeypatch):
    from test_visual_w14_fixed_browser_e2e import _install_real_browser_bridge
    _install_real_browser_bridge(monkeypatch)
    check_batch_long_input()


def check_batch_long_input(*, overflow=False):
    html = pipeline.bundle_trace("""@playTrace:batch
<input id="limit" value="3"><button id="next">前进</button><button id="back">回退</button>
<button id="reset">复位</button><button id="runAll">完成</button><output id="value"></output>
<script>
const initial={result:0,done:false}
function read(s){return document.querySelector('#limit').value}
function applyInput(s,input){return {result:s.result+1,done:s.result+1===Number(input)}}
function render(s){
  document.querySelector('#limit').value=s.inputs.at(-1)??'3'
  document.querySelector('#value').textContent=String(s.result)
}
</script>""")
    if overflow:
        html = html.replace("return document.querySelector('#limit').value",
                            "return document.querySelector('#limit').value.padStart(64,'中')").replace(
                                "Number(input)", "Number(input.slice(-3))")
    pipeline.check_html(html)
    if overflow:
        steps = [dict(action="fill", selector="#limit", value="130"),
                 dict(action="click", selector="#next"), dict(action="click", selector="#runAll")]
        cases = [dict(name="超限保留", steps=steps,
                      expected=dict(index=1, result=1, done=False, inputs=["中"*61+"130"])),
                 dict(name="缩短后续做", steps=steps + [dict(action="fill", selector="#limit", value="003"),
                      dict(action="click", selector="#runAll", expected=dict(index=3))],
                      restoreAfter=5, expected=dict(index=3, result=3, done=True,
                          inputs=["中"*61+"130"] + ["中"*61+"003"]*2))]
        rows = asyncio.run(pipeline.inspect_browser(html, cases))
        assert len(rows) == 8
        for row in rows:
            assert row["ok"] and row["matched"], row
            assert ("16 KiB" in row["layout"]["text"]) == (row["name"] == "超限保留")
        return

    def step(button, n):
        return dict(action="click", selector="#" + button,
                    expected=dict(result=n, index=n, inputs=["130"]*n, done=n == 130))
    steps = [dict(action="fill", selector="#limit", value="130"), step("next", 1),
             step("runAll", 130), step("back", 129), step("next", 130)]
    case = dict(name="长序列重建", steps=steps, restoreAfter=3, expected=steps[-1]["expected"])
    rows = asyncio.run(pipeline.inspect_browser(html, [case]))
    assert len(rows) == 4 and all(r["ok"] and r["matched"] for r in rows), rows


def test_batch_overflow(monkeypatch):
    from test_visual_w14_fixed_browser_e2e import _install_real_browser_bridge
    _install_real_browser_bridge(monkeypatch)
    check_batch_long_input(overflow=True)
