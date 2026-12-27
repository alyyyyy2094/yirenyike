"""离线对照：拒绝后仅修正一个冗余标记，再走完整制品校验。禁止接入真实传输。"""
import asyncio
from copy import deepcopy
import json
from types import SimpleNamespace

import pytest
from pydantic import SecretStr

from app.services import visual_pipeline as pipeline
from test_visual_w14_action_buttons import DEQUE, TREE, click, fill, run, source_page
from test_visual_w14_entry_restore_isolation import intent, slot
from test_visual_w14_fixed_browser_e2e import FRONTEND


@pytest.fixture
def agent(monkeypatch):
    monkeypatch.syspath_prepend(str(FRONTEND.parent / "agents/learning_agent"))
    from learning_agent import visual_apps
    return visual_apps


def sample(tree=False, faulty=False):
    common = dict(reason=dict(kind="string", meaning="拒绝原因", text_data=True),
                  inputs=dict(kind="array", item_kind="string", meaning="操作记录"),
                  index=dict(kind="number", meaning="步号"))
    if tree:
        code = TREE
        buttons = dict(insert_child="插入子节点", delete_leaf="删除叶子")
        fields = dict(common, root=dict(kind="string", meaning="根"),
                      nodes=dict(kind="object", meaning="子节点"),
                      node_count=dict(kind="number", meaning="节点数"),
                      last_deleted=dict(kind="string", nullable=True, meaning="最近删除"))
        for key in ("preorder", "inorder", "postorder"):
            fields[key] = dict(kind="array", item_kind="string", meaning="遍历顺序")
        steps = [fill("D left E"), click("do_insert_child", preorder=list("ABDEC"), node_count=5),
                 fill("E"), click("do_delete_leaf", preorder=list("ABDC"), last_deleted="E")]
    else:
        code = DEQUE
        if faulty:
            code = code.replace("if(!s.size)return", "if(!s.size)s.last_result=null;if(!s.size)return")
        buttons = dict(pop_front="删首", pop_rear="删尾")
        fields = dict(common, items=dict(kind="array", item_kind="string", meaning="队列"),
                      size=dict(kind="number", meaning="长度"),
                      last_result=dict(kind="string", nullable=True, meaning="最近成功结果"))
        steps = [click("do_pop_front", items=["C"], last_result="B"),
                 click("do_pop_rear", items=[], last_result="C"),
                 click("do_pop_front", size=0, last_result="C", reason="empty_removal_rejected")]
    page = dict(title="可编辑二叉树" if tree else "双端队列", html=source_page(code, buttons), snapshot_fields=fields)
    cases = [dict(name=page["title"], steps=steps, expected=steps[-1].pop("expected"), restoreAfter=2)]
    return page, cases


def request_for(agent, page, retry=False):
    title = page["title"]
    return agent.Request(student_id="42", source=dict(kind="workspace"), mode="explicit",
                         instruction=title, intent=dict(intent(), goal=title, required=[title], convention=title),
                         slot=dict(slot("lesson.probe.v1"), form=title), context=dict(experiment_control_protocol="playTrace"),
                         issues=["制品与计划不一致，核对槽位、计划摘要、运行时版本和状态契约。"] if retry else None,
                         plan_hash="offline")


def compose(agent, page, retry=False, *, calls=None):
    request = request_for(agent, page, retry)

    async def complete(messages, **options):
        assert options["thinking"] and options["retries"] == 0
        completion = SimpleNamespace(content=json.dumps(page, ensure_ascii=False),
                                     prompt_tokens=10, completion_tokens=5)
        if calls is not None:
            calls.append(completion)
        return completion

    return asyncio.run(agent.run_app(agent.ModelSettings(api_key=SecretStr("offline")), "compose", request,
                                     transport=SimpleNamespace(complete=complete)))


def local_candidate(agent, page):
    # 仅在内存对合成原件操作。复用原解析器，未知字段、坏类型等不得通过删字段消失。
    calls = []
    try:
        compose(agent, page, calls=calls)
    except agent.InvalidVisualResponse as exc:
        return recheck_candidate(agent, request_for(agent, page), calls, exc)
    raise ValueError("无需修正")


def recheck_candidate(agent, request, calls, rejection):
    if (request.previous is not None or not isinstance(rejection.__cause__, agent._ProductViolation)
            or rejection.__cause__.rule != "text_kind"):
        raise rejection
    original, = calls
    candidate = agent.parse_json_object(original.content)
    targets = [field for field in candidate["snapshot_fields"].values()
               if field["kind"] == "string" and field.get("text_data") is True and not field.get("labels")]
    if len(targets) != 1:
        raise ValueError("没有唯一可修正字段")
    del targets[0]["text_data"]
    # 再校验只使用内存中的候选，不触发第二次模型调用。
    completion = SimpleNamespace(content=json.dumps(candidate, ensure_ascii=False),
                                 prompt_tokens=original.prompt_tokens, completion_tokens=original.completion_tokens)
    result = agent._parse_completion("compose", request, agent.Slot.model_validate(request.slot), completion)
    pipeline.check_html(pipeline.bundle_trace(result["html"]))
    return result


@pytest.mark.parametrize("tree,faulty", [(False, False), (True, False), (False, True)])
def test_local_vs_full_replacement(agent, monkeypatch, tree, faulty):
    page, cases = sample(tree, faulty)
    before = deepcopy(page)
    local = local_candidate(agent, page)
    assert page == before and local["html"] == page["html"]
    full = deepcopy(page)
    del full["snapshot_fields"]["reason"]["text_data"]
    regenerated = compose(agent, full, retry=True)
    assert local == regenerated and local["snapshot_fields"] == full["snapshot_fields"]
    # 两条路径得到完全相同的内容，浏览器只运行一次。错误算法不得借字段修正过关。
    rows = run(monkeypatch, pipeline.bundle_trace(local["html"]), cases)
    assert sorted(r["width"] for r in rows) == [360, 390, 768, 960]
    for row in rows:
        if faulty:
            assert not row["ok"] and [(m["index"], m["key"]) for m in row["mismatches"]] == [(3, "last_result")]
        else:
            assert row["ok"] and row["matched"], row["mismatches"]


def test_recheck_rejects_edit_and_preserves_unknown_usage(agent):
    page, _ = sample()
    calls = []
    with pytest.raises(agent.InvalidVisualResponse) as failure:
        compose(agent, page, calls=calls)
    request = request_for(agent, page)
    edit = request.model_copy(update={"previous": {"artifact": page}})
    with pytest.raises(agent.InvalidVisualResponse) as refused:
        recheck_candidate(agent, edit, calls, failure.value)
    assert refused.value is failure.value
    calls[0].completion_tokens = None
    result = recheck_candidate(agent, request, calls, failure.value)
    assert result["usage"] == dict(prompt_tokens=10, completion_tokens=None)


def test_reject_ambiguous_or_unsafe(agent):
    page, _ = sample()
    for extra in (dict(labels={"ok": "成功"}), dict(kind="number"), dict(kind="mixed", labels={"ok": "成功"}),
                  dict(cumulative=True), dict(unknown=True)):
        bad = deepcopy(page)
        bad["snapshot_fields"]["reason"].update(extra)
        with pytest.raises(ValueError):
            local_candidate(agent, bad)
    duplicate = deepcopy(page)
    duplicate["snapshot_fields"]["last_result"]["text_data"] = True
    with pytest.raises(ValueError, match="唯一"):
        local_candidate(agent, duplicate)
    with pytest.raises(pipeline.FragmentRejected):
        local_candidate(agent, dict(page, html=page["html"] + '<script src="https://invalid.invalid/x"></script>'))
    with pytest.raises(agent._ProductViolation) as rejected:
        local_candidate(agent, dict(page, html="文" * 22000))
    assert rejected.value.rule == "html_bytes"


def test_full_replacement_can_change_algorithm(agent, monkeypatch):
    # 故意让整页替身修对字段却破坏算法。此反例只检查验收能力，不估计真实回归概率。
    replacement, _ = sample(faulty=True)
    original, cases = sample()
    del replacement["snapshot_fields"]["reason"]["text_data"]
    result = compose(agent, replacement, retry=True)
    assert result["html"] != original["html"]
    rows = run(monkeypatch, pipeline.bundle_trace(result["html"]), cases)
    assert all(not row["ok"] and {m["key"] for m in row["mismatches"]} == {"last_result"} for row in rows)
