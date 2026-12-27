"""固定规格评分对照。保持冻结终态与页面不变，仅增加已有字段的中间断言。"""
import asyncio
from copy import deepcopy

import pytest

from app.services import visual_pipeline as pipeline
from app.services.visual_teaching_spec import evaluate_teaching_spec
from tools.audits.visual_intermediate_coverage import audit_intermediate
from tools.visual_w14_minimal_loop import _rows_pass, build_browser_cases
from test_visual_w14_fixed_browser_e2e import (
    _deque_html, _install_real_browser_bridge, _raw_contract, _tree_html,
)
from test_visual_w14_open_representatives import TOPICS


def with_intermediate_checks(topic, cases):
    spec = topic["spec"]
    actions = {c["name"]: c["actions"] for c in topic["semantic_cases"]}
    enriched = deepcopy(cases)
    for case in enriched:
        sequence = actions[case["name"]]
        trace = evaluate_teaching_spec(spec, sequence)
        clicks = [step for step in case["steps"] if step["action"] == "click"]
        fields = [key for key in case["expected"] if spec["observables"][key]["timing"] == "after_action"]
        for index, (step, action, event) in enumerate(zip(clicks, sequence, trace["steps"], strict=True)):
            if step["selector"] != "#w14_" + action["action"]:
                raise ValueError("动作绑定不一致")
            if index < len(sequence) - 1 and fields:
                step["expected"] = {key: event["state"][key] for key in fields}
    return enriched


@pytest.mark.parametrize("topic_id,page,old,new,key,index", [
    ("deque_endpoints", _deque_html, "size: items.length,",
     "size: items[0]==='A' && items.length===3 ? 2 : items.length,", "size", 2),
    ("editable_binary_tree", _tree_html, "const order = traversals()",
     "const order = traversals(); if(nodes.E) order.pre.reverse()", "preorder", 4),
])
def test_terminal_score_misses_transient_fault(monkeypatch, topic_id, page, old, new, key, index):
    topic = next(t for t in TOPICS if t["id"] == topic_id)
    terminal = build_browser_cases(topic, _raw_contract(topic))[:1]
    enriched = with_intermediate_checks(topic, terminal)
    assert enriched[0]["expected"] == terminal[0]["expected"]
    enriched[0]["name"] += "_过程"
    fields = _raw_contract(topic)["snapshot_fields"]
    before = audit_intermediate(pipeline.freeze_cases([], terminal), fields)
    after = audit_intermediate(pipeline.freeze_cases([], enriched), fields)
    assert (1, index) in before["missing"] and not after["missing"]
    cases = terminal + enriched
    _install_real_browser_bridge(monkeypatch)
    source = page()
    assert source.count(old) == 1
    for html, faulty in [(source, False), (source.replace(old, new), True)]:
        pipeline.check_html(html)
        rows = asyncio.run(pipeline.inspect_browser(html, cases))
        baseline = [r for r in rows if r["name"] == terminal[0]["name"]]
        checked = [r for r in rows if r["name"] == enriched[0]["name"]]
        assert _rows_pass(baseline, terminal), baseline[0].get("mismatches")
        assert _rows_pass(checked, enriched) == (not faulty), checked[0].get("mismatches")
        if faulty:
            assert len(checked) == 4
            for row in checked:
                assert [(m["index"], m["key"]) for m in row["mismatches"]] == [(index, key)]


@pytest.mark.parametrize("topic", TOPICS, ids=lambda topic: topic["id"])
def test_process_assertions_survive_freezing(topic):
    cases = build_browser_cases(topic, _raw_contract(topic))
    enriched = with_intermediate_checks(topic, cases)
    assert pipeline.freeze_cases([], enriched).cases == enriched
    for original, checked in zip(cases, enriched, strict=True):
        assert checked["expected"] == original["expected"]
        clicks = [s for s in checked["steps"] if s["action"] == "click"]
        assert all(s.get("expected") for s in clicks[:-1])
        assert all("expected" not in s for s in original["steps"])


def test_open_terminal_assertion_does_not_supply_intermediate_evidence():
    product = {"snapshot_fields": {"value": {}}}
    cases = [dict(name="两步", steps=[dict(action="click", selector="#next") for _ in range(2)],
                  expected={"value": 2})]
    pipeline._require_trace_assertion(product, cases)
    frozen = pipeline.freeze_cases([], cases)
    probes = pipeline.workspace_restore_cases(frozen.cases, {"value": 0})
    assert [probe["restoreAfter"] for probe in probes] == [2, 1]
    assert probes[1]["resumeOnly"] and probes[1]["steps"][0]["expected"] == {}
    assert all(not c["steps"][0].get("expected") for c in frozen.cases + probes)


@pytest.mark.parametrize("topic_id,page,count,content,index,old,new", [
    ("deque_endpoints", _deque_html, "size", "items", 2,
     "function render(){", """function shownItems(){
       return feedback==="ok:push_front" ? items.slice().reverse() : items
     }
     function render(){
       const items = shownItems()"""),
    ("editable_binary_tree", _tree_html, "node_count", "preorder", 4,
     "const order = traversals()", "const order = traversals(); if(nodes.E) order.pre.reverse()"),
])
def test_count_cannot_prove_order(monkeypatch, topic_id, page, count, content, index, old, new):
    topic = next(t for t in TOPICS if t["id"] == topic_id)
    contract = _raw_contract(topic)
    fields = contract["snapshot_fields"]
    full = with_intermediate_checks(topic, build_browser_cases(topic, contract)[:1])
    # 两组只差一个内容字段，终态、操作与数量断言完全相同。
    for step in full[0]["steps"]:
        if "expected" in step:
            step["expected"] = {k: step["expected"][k] for k in (count, content)}
    weak = deepcopy(full)
    weak[0]["name"] += "_仅数量"
    for step in weak[0]["steps"]:
        if "expected" in step:
            step["expected"] = {count: step["expected"][count]}
    for suite, complete in [(weak, False), (full, True)]:
        frozen = pipeline.freeze_cases([], suite)
        assert not audit_intermediate(frozen, fields)["missing"]
        assert not audit_intermediate(frozen, fields, field=count)["missing"]
        report = audit_intermediate(frozen, fields, field=content)
        assert ((1, index) not in report["missing"]) == complete
        assert report["asserted"] == (report["prefixes"] if complete else 0)

    _install_real_browser_bridge(monkeypatch)
    source = page()
    assert source.count(old) == 1
    for html, faulty in [(source, False), (source.replace(old, new), True)]:
        pipeline.check_html(html)
        rows = asyncio.run(pipeline.inspect_browser(html, weak + full))
        for suite in (weak, full):
            group = [r for r in rows if r["name"] == suite[0]["name"]]
            assert len(group) == 4
            if faulty and suite is full:
                assert not _rows_pass(group, suite)
                for row in group:
                    assert [(m["index"], m["key"]) for m in row["mismatches"]] == [(index, content)]
            else:
                assert _rows_pass(group, suite)
