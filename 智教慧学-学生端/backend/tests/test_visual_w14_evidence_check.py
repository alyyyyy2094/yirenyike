"""合成断点和隔离执行替身，不联网，不访问学生记录。"""

import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from tools import visual_w14_evidence_check as check

TARGET = {"stack": [3, 1], "min": 1}
CASES = {"弹出": (["P 3", "P 1", "P 1", "O"], TARGET)}


def rows():
    return [
        {
            "name": "弹出",
            "width": width,
            "ok": True,
            "matched": True,
            "mismatches": [],
            "layout": {
                "text": "弹出后最小值仍为 1",
                "clipped": [],
                "obscured": [],
                "overflow": False,
            },
        }
        for width in [960, 360, 390, 768]
    ]


def test_reference_requires_every_step(monkeypatch):
    run = AsyncMock(return_value=[[TARGET, TARGET]])
    monkeypatch.setattr(check.pipeline, "isolated_report", run)
    ops = [["P 1", "O"]]
    with pytest.raises(check.ReferenceRejected, match="第1组第2步"):
        asyncio.run(
            check.checked_reference("code", ops, [[TARGET, {"stack": [], "min": None}]])
        )
    run.assert_awaited_once_with({"program": "code", "inputs": ops}, reference=True)


@pytest.mark.parametrize(
    "invalid", [[], {}, [[None]], [[{"min": True}]], [[{"min": 1.0}]]]
)
def test_reference_failure_is_not_a_page_error(monkeypatch, invalid):
    monkeypatch.setattr(
        check.pipeline, "isolated_report", AsyncMock(return_value=invalid)
    )
    with pytest.raises(check.ReferenceRejected):
        asyncio.run(check.checked_reference("code", [["M"]], [[{"min": 1}]]))


def test_blind_input_excludes_expected_and_state():
    data = rows()
    data[0]["trace"] = [{"snapshot": "私有状态"}]
    blind = check.collect(data, CASES)[0].blind()
    assert blind == {"operations": CASES["弹出"][0], "text": "弹出后最小值仍为 1"}


@pytest.mark.parametrize(
    "change", ["missing", "duplicate", "clipped", "blank", "failed", "wrong_case"]
)
def test_invalid_evidence_stops(change):
    data = rows()
    if change == "missing":
        data.pop()
    elif change == "duplicate":
        data[-1] = data[0]
    elif change == "clipped":
        data[-1]["layout"]["clipped"] = ["按钮"]
    elif change == "blank":
        data[-1]["layout"]["text"] = " "
    elif change == "failed":
        data[-1]["matched"] = False
    else:
        data[-1]["name"] = "别页"
    with pytest.raises(check.pipeline.VerificationUnavailable):
        check.collect(data, CASES)


def test_verdict_is_bound_to_page():
    observation = check.collect(rows(), CASES)[0]
    reply = {"values": TARGET, "quote": "最小值仍为 1", "verdict": "一致"}
    assert check.assess(observation, reply) == "consistent"
    assert check.assess(observation, dict(reply, verdict="矛盾")) == "teaching_review"
    assert (
        check.assess(observation, dict(reply, quote="另一页", verdict="矛盾"))
        == "incomplete"
    )
    assert check.assess(observation, dict(reply, values={"min": 1})) == "incomplete"
    assert (
        check.assess(observation, dict(reply, values=dict(TARGET, min=True)))
        == "incomplete"
    )
    assert (
        check.assess(observation, dict(reply, values=dict(TARGET, min=3)))
        == "value_review"
    )


def test_duplicate_key():
    assert check.parse_reply(json.dumps(TARGET)) == TARGET
    with pytest.raises(ValueError):
        check.parse_reply('{"a":{"x":1,"x":2}}')


def test_batch_binds_input_and_checks_ids():
    one = check.collect(rows(), CASES)[0]
    two = check.Observation("另一页", 360, "最小值已改变", TARGET, ("M",))
    observations = {"a": one, "b": two}
    sent = {key: item.blind() for key, item in observations.items()}
    row = {"values": TARGET, "quote": "仍为 1", "verdict": "一致"}
    raw = json.dumps({"b": row, "a": row})
    assert check.assess_batch(observations, sent, raw) == {
        "a": "consistent",
        "b": "incomplete",
    }
    with pytest.raises(ValueError):
        check.assess_batch(observations, sent, json.dumps({"a": row}))
    with pytest.raises(ValueError):
        check.assess_batch(observations, {"a": two.blind(), "b": one.blind()}, raw)
    sent["a"]["operations"].append("不在原记录中的操作")
    with pytest.raises(ValueError):
        check.assess_batch(observations, sent, raw)


@pytest.mark.parametrize(
    "contract,source",
    [
        (False, "<div>普通页面</div>"),
        (True, "<script>LearningUI.on('restore', render)</script>"),
        (True, "@playTrace:read\n<div>已有声明</div>"),
    ],
)
def test_no_inferred_or_duplicate_entry(monkeypatch, contract, source):
    inspect = AsyncMock(return_value={"controls": [{"id": "next"}], "initial": None})
    monkeypatch.setattr(check.pipeline, "inspect_browser", inspect)
    with pytest.raises(check.pipeline.VerificationUnavailable):
        asyncio.run(check._prepare_interactive(source, read_contract=contract))
    assert inspect.await_count == 1


def test_host_entry_requires_new_browser_evidence(monkeypatch):
    absent = {"controls": [{"id": "next"}], "initial": None}
    present = dict(absent, initial={"index": 0})
    inspect = AsyncMock(side_effect=[absent, present, present, absent, absent])
    monkeypatch.setattr(check.pipeline, "inspect_browser", inspect)
    source = "<div>交互片段</div>"
    candidate, changed = asyncio.run(
        check._prepare_interactive(source, read_contract=True)
    )
    assert changed and candidate == check.pipeline.bundle_trace(
        "@playTrace:read\n" + source
    )
    assert asyncio.run(check._prepare_interactive(source, read_contract=True)) == (
        source,
        False,
    )
    with pytest.raises(check.pipeline.VerificationUnavailable):
        asyncio.run(check._prepare_interactive(source, read_contract=True))
    assert inspect.await_count == 5


@pytest.mark.parametrize(
    "report",
    [{}, {"controls": [{}]}, {"controls": [{}], "initial": None, "error": True}],
)
def test_collection_failure_does_not_trigger_reassembly(monkeypatch, report):
    inspect = AsyncMock(return_value=report)
    monkeypatch.setattr(check.pipeline, "inspect_browser", inspect)
    with pytest.raises(check.pipeline.VerificationUnavailable):
        asyncio.run(check._prepare_interactive("<div>页面</div>", read_contract=True))
    assert inspect.await_count == 1


@pytest.mark.parametrize(
    "raw",
    [
        '{"html":"x","read_contract":true}',
        '{"html":"x","html":"y"}',
        '{"html":"@playTrace:batch\\n<div>页面</div>"}',
        '{"html":null}',
        "{}",
    ],
)
def test_reply_cannot_change_host_mode(monkeypatch, raw):
    inspect = AsyncMock()
    monkeypatch.setattr(check.pipeline, "inspect_browser", inspect)
    with pytest.raises(ValueError):
        asyncio.run(check.compose_read("实验", AsyncMock(return_value=raw)))
    inspect.assert_not_awaited()


def test_compose_read_binds_message_before_missing_header_retry(monkeypatch):
    absent = {"controls": [{"id": "next"}], "initial": None}
    inspect = AsyncMock(side_effect=[absent, dict(absent, initial={"index": 0})])
    monkeypatch.setattr(check.pipeline, "inspect_browser", inspect)
    complete = AsyncMock(return_value=json.dumps({"html": "<div>片段</div>"}))
    _, changed = asyncio.run(check.compose_read("演示入栈", complete))
    assert changed and complete.await_count == 1 and inspect.await_count == 2
    (message,) = complete.await_args.args[0]
    assert message["content"].startswith("演示入栈 ")
    assert "首行独占 @playTrace:read" in message["content"]


@pytest.mark.parametrize(
    "fragment",
    [
        "<div id='view'></div><script>render()</script>",
        "@playTrace:fixedInputs\n<div id='view'></div><script>render()</script>",
        "@playTrace:read\n<button id='next'></button><div id='view'></div><script></script>",
        "@playTrace:read\n<div id='view'>文本</div><script></script>",
        "@playTrace:read\n<div id='view'></div><script>LearningUI.stateChanged({})</script>",
        "@playTrace:read\n<div id='view'></div><script></script><script></script>",
    ],
)
def test_read_shell_rejects_ambiguous_fragment(fragment):
    with pytest.raises(ValueError):
        asyncio.run(check.mount_read_shell(fragment))


def test_read_shell_preserves_script_and_rechecks_initial(monkeypatch):
    source = "@playTrace:read\n<style></style><div id='view'></div><script>const initial={}</script>"
    inspect = AsyncMock(return_value={"controls": [{"id": "next"}], "initial": None})
    monkeypatch.setattr(check.pipeline, "inspect_browser", inspect)
    with pytest.raises(check.pipeline.VerificationUnavailable):
        asyncio.run(check.mount_read_shell(source))
    inspect.return_value = {"controls": [{"id": "next"}], "initial": {"index": 0}}
    html = asyncio.run(check.mount_read_shell(source))
    assert inspect.await_count == 2
    assert "const initial={}" in html
    for name in ("arg", "next", "back", "reset"):
        assert html.count(f'id="{name}"') == 1


@pytest.mark.parametrize(
    "mode,buttons",
    [
        ("deque", ["left", "right"]),
        ("pair", ["pos", "val", "next"]),
        ("diamond", ["A", "B", "C", "D"]),
    ],
)
def test_hosted_controls_are_bound_before_generation(monkeypatch, mode, buttons):
    script = "const initial={};function applyInput(s,x){return s}function render(){}"
    complete = AsyncMock(return_value=json.dumps({"script": script}))
    controls = [
        {"id": key, "tag": "INPUT" if key in {"pos", "val"} else "BUTTON", "disabled": False}
        for key in [*buttons, "back", "reset"]
    ]
    inspect = AsyncMock(return_value={"controls": controls, "initial": {"index": 0}})
    monkeypatch.setattr(check.pipeline, "inspect_browser", inspect)
    html = asyncio.run(check.compose_hosted("演示", mode, complete))
    assert html == inspect.await_args.args[0]
    assert script in html
    assert complete.await_count == inspect.await_count == 1
    for key in [*buttons, "back", "reset"]:
        assert html.count(f'id="{key}"') == 1
    assert ('id="next"' in html) == (mode == "pair")


@pytest.mark.parametrize(
    "reply",
    [
        '{"script":"x","mode":"pair"}',
        '{"script":"x","script":"y"}',
        '{"script":"</ScRiPt><input>"}',
        '{"script":null}',
    ],
)
def test_hosted_rejects_control_override(monkeypatch, reply):
    inspect = AsyncMock()
    monkeypatch.setattr(check.pipeline, "inspect_browser", inspect)
    with pytest.raises(ValueError):
        asyncio.run(check.compose_hosted("演示", "diamond", AsyncMock(return_value=reply)))
    inspect.assert_not_awaited()


def test_hosted_unknown_mode_never_calls_model():
    complete = AsyncMock()
    with pytest.raises(ValueError):
        asyncio.run(check.compose_hosted("演示", "unknown", complete))
    complete.assert_not_awaited()


@pytest.mark.parametrize("change", [{"id": "other"}, {"disabled": True}, {"tag": "INPUT"}])
def test_hosted_requires_live_controls(monkeypatch, change):
    controls = [{"tag": "BUTTON", "id": key, "disabled": False} for key in ("left", "right", "back", "reset")]
    controls[0].update(change)
    inspect = AsyncMock(return_value={"controls": controls, "initial": {"index": 0}})
    monkeypatch.setattr(check.pipeline, "inspect_browser", inspect)
    with pytest.raises(check.pipeline.VerificationUnavailable):
        asyncio.run(check.compose_hosted("演示", "deque", AsyncMock(return_value='{"script":"const initial={}"}')))


def test_selector_binds_choices_by_id_without_reordering():
    complete = AsyncMock(return_value='{"2":"custom","1":"text","0":"pair"}')
    questions = ["按位置插入", "只讲解", "自定义绘图"]
    assert asyncio.run(check.select_interactions(questions, complete)) == ["pair", "text", "custom"]
    system, data = complete.await_args.args[0]
    assert system["role"] == "system" and data["role"] == "user"
    assert json.loads(data["content"]) == {str(i): q for i, q in enumerate(questions)}


@pytest.mark.parametrize("raw", [
    '{"0":"deque","0":"pair"}',
    '{"0":"deque","1":"text"}',
    '{"1":"pair"}',
    '{"0":"not-supported"}',
    '{"0":[]}',
    '["pair"]',
])
def test_selector_rejects_unbound_responses(raw):
    with pytest.raises(ValueError):
        asyncio.run(check.select_interactions(["问题"], AsyncMock(return_value=raw)))


@pytest.mark.parametrize("items", [[], [" "], ["x"] * 17, ["x" * 1201], [None]])
def test_selector_invalid_input_has_no_charge(items):
    complete = AsyncMock()
    with pytest.raises(ValueError):
        asyncio.run(check.select_interactions(items, complete))
    complete.assert_not_awaited()


@pytest.mark.parametrize("choice", ["clarify", "text", "custom"])
def test_non_hosted_choice_does_not_generate(choice):
    generate = AsyncMock()
    assert asyncio.run(check.compose_selected(
        "学习需求", AsyncMock(return_value=json.dumps({"0": choice})), generate
    )) == (choice, None)
    generate.assert_not_awaited()


def test_selected_mode_binds_original_need_once(monkeypatch):
    hosted = AsyncMock(return_value="装配结果")
    monkeypatch.setattr(check, "compose_hosted", hosted)
    generate = AsyncMock()
    result = asyncio.run(check.compose_selected(
        "点击图节点", AsyncMock(return_value='{"0":"diamond"}'), generate
    ))
    assert result == ("diamond", "装配结果")
    hosted.assert_awaited_once_with("点击图节点", "diamond", generate)


def planning_reply():
    return {
        "intent": {"goal": "取货"},
        "plan": {"needed": True, "slots": [{"id": "s1", "delivery": "component"}]},
        "interaction": {"mode": "deque", "slot_id": "s1", "history": "each_submit"},
    }


@pytest.mark.parametrize("field,value", [
    ("slot_id", "s2"), ("mode", "unknown"), ("history", "success_only"), ("extra", True),
])
def test_interaction_binding_rejects_mismatch(field, value):
    data = planning_reply()
    data["interaction"][field] = value
    with pytest.raises(ValueError):
        check.separate_interaction(json.dumps(data))


@pytest.mark.parametrize("change", [
    {"needed": False}, {"clarification": "请确认"}, {"slots": []},
    {"slots": [{"id": "s1", "delivery": "static"}]},
    {"slots": [{"id": "s1", "delivery": "canvas"}, {"id": "s2", "delivery": "component"}]},
])
def test_interaction_binding_rejects_incompatible_plan(change):
    data = planning_reply()
    data["plan"].update(change)
    with pytest.raises(ValueError):
        check.separate_interaction(json.dumps(data))


def test_fused_planner_keeps_original_validation_and_usage():
    from dataclasses import dataclass
    from types import SimpleNamespace

    @dataclass(frozen=True)
    class Reply:
        content: str
        prompt_tokens: int

    data = planning_reply()
    transport = SimpleNamespace(complete=AsyncMock(return_value=Reply(json.dumps(data), 17)))
    messages = [{"role": "system", "content": "规划"}, {"role": "user", "content": "取货"}]

    async def run(client):
        reply = await client.complete(messages, thinking=True, retries=0)
        assert reply.prompt_tokens == 17
        assert json.loads(reply.content) == {"intent": data["intent"], "plan": data["plan"]}
        return json.loads(reply.content)

    validated, mode = asyncio.run(check.plan_and_select(run, transport))
    assert mode == "deque" and validated["plan"] == data["plan"]
    assert messages[0]["content"] == "规划"
    assert transport.complete.await_count == 1

    async def reject(client):
        await run(client)
        raise ValueError("原规划未通过")

    with pytest.raises(ValueError, match="原规划未通过"):
        asyncio.run(check.plan_and_select(reject, transport))


def test_null_interaction_uses_no_preset():
    data = planning_reply()
    data["interaction"] = None
    assert check.separate_interaction(json.dumps(data))[1] == "custom"


@pytest.mark.parametrize("thinking,retries", [(False, 0), (True, 1)])
def test_planning_experiment_rejects_downgrade_or_retry(thinking, retries):
    from types import SimpleNamespace

    transport = SimpleNamespace(complete=AsyncMock())

    async def run(client):
        await client.complete([], thinking=thinking, retries=retries)

    with pytest.raises(ValueError, match="高强度"):
        asyncio.run(check.plan_and_select(run, transport))
    transport.complete.assert_not_awaited()


def test_contradictory_clarification_is_never_silently_removed():
    data = planning_reply()
    data["plan"]["clarification"] = "无需澄清"
    with pytest.raises(ValueError, match="不匹配"):
        check.separate_interaction(json.dumps(data))
    data["interaction"] = None
    raw, _ = check.separate_interaction(json.dumps(data))
    assert json.loads(raw)["plan"]["clarification"] == "无需澄清"


def custom_plan():
    return {
        "intent": {"original": "操作", "convention": "只撤销成功操作", "excluded": []},
        "plan": {
            "needed": True, "clarification": "",
            "slots": [{
                "delivery": "canvas", "required_actions": ["取货"],
                "acceptance": [{"check": "隐藏的独立预期"}],
            }],
        },
    }


def test_custom_branch_keeps_checks_out_of_prompt():
    complete = AsyncMock(return_value='{"html":"<button>取货</button>"}')
    html = asyncio.run(check.compose_success_history("操作", custom_plan(), "custom", complete))
    assert html == "<button>取货</button>"
    messages = complete.await_args.args[0]
    assert "隐藏的独立预期" not in str(messages)
    assert json.loads(messages[1]["content"])["约定"] == "只撤销成功操作"
    assert complete.await_count == 1


@pytest.mark.parametrize("mode,question", [
    ("custom", "另一需求"), ("clarify", "操作"), ("text", "操作"), ("deque", "操作"),
])
def test_custom_branch_rejects_wrong_source_or_mode(mode, question):
    complete = AsyncMock()
    with pytest.raises(ValueError):
        asyncio.run(check.compose_success_history(question, custom_plan(), mode, complete))
    complete.assert_not_awaited()


@pytest.mark.parametrize("change", [
    {"needed": False}, {"clarification": "确认"}, {"slots": []},
    {"slots": [{"delivery": "static"}]}, {"slots": [{}, {}]},
])
def test_custom_branch_rejects_ineligible_plan(change):
    plan = custom_plan()
    plan["plan"].update(change)
    complete = AsyncMock()
    with pytest.raises(ValueError):
        asyncio.run(check.compose_success_history("操作", plan, "custom", complete))
    complete.assert_not_awaited()


@pytest.mark.parametrize("answer", [
    '{"html":"<meta>"}', '{"html":"@playTrace:read"}', '{"html":"<iframe></iframe>"}',
    '{"html":"a","html":"b"}', '{"html":"a","mode":"custom"}', '{"html":null}',
])
def test_custom_branch_rejects_unsafe_or_ambiguous_fragment(answer):
    with pytest.raises((ValueError, check.pipeline.FragmentRejected)):
        asyncio.run(check.compose_success_history("操作", custom_plan(), "custom", AsyncMock(return_value=answer)))
