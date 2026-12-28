"""对同一浏览器制品交叉使用冻结终态、独立事件和公开字段判据。"""
import pytest

from app.services import visual_pipeline as pipeline
from test_visual_w14_frozen_alignment import TOPICS, frozen, run
from test_visual_w14_recursion_events import EVENTS, RECURSION, SPLIT
from test_visual_w14_recursion_teaching import fixture

TOPIC = next(t for t in TOPICS if t["id"] == "recursion_call_return")


def event_case(labels=None, *, stages=True):
    # 只读原题公开量。阶段映射由测试预先给定，不从实际输出猜测。
    steps = []
    for stack, phase, value, origin, _ in EVENTS:
        expected = dict(input_value=3, call_stack=stack, current=stack[-1] if stack else None,
                        last_return=value, last_return_from=origin, finished=not stack)
        if stages:
            expected["phase"] = labels[phase] if labels else phase
        steps.append(dict(action="click", selector="#next", expected=expected))
    return dict(name="事件" if stages else "数值", steps=steps, restoreAfter=6,
                expected=steps[-1]["expected"])


def terminal_case():
    _, suite = frozen(TOPIC)
    full = next(c for c in suite if c["name"] == "recursion_full")
    # 仅保留正式 spec_cases 的终态断言，移除 DT 追加的中间断言与恢复。
    steps = [dict(action=s["action"], selector=s["selector"]) for s in full["steps"]]
    assert len(steps) == 8
    return dict(name="冻结终态", steps=steps, expected=full["expected"])


def source(kind):
    html = fixture(kind == "来源错误")["html"]
    if kind == "合并八步":
        html = html.replace(SPLIT, RECURSION)
        assert RECURSION in html
    if kind in ("空等", "虚报合并"):
        # 合并推迟到弹栈，单独的合并步骤改为空等，数值及最终答案保持正确。
        html = html.replace("s.pending=s.current+s.last_return", "s.pending=null").replace(
            "s.phase='consume'", "s.phase='wait'" if kind == "空等" else "s.phase='consume'").replace(
            "s.last_return=s.pending", "s.last_return=s.pending??(s.last_return_from+s.last_return)")
    if kind == "中文":
        for key, value in LABELS.items():
            html = html.replace("'" + key + "'", "'" + value + "'")
    if kind == "放行越界":
        html = html.replace("n>6", "n>7")
    html = html.replace("function render(s){", """function render(s){
  document.querySelector('#cmd').disabled=s.phase!=='idle'""").replace(
        "JSON.stringify(s)", "'步骤 '+s.index+' 栈 '+JSON.stringify(s.call_stack)+' 阶段 '+s.phase"
        "+' 返回 '+s.last_return+' 来源 '+s.last_return_from")
    return pipeline.bundle_trace(html)


LABELS = dict(call="调用", base="基例", pop="弹栈", consume="合并", done="完成")


@pytest.mark.parametrize("kind", ["合并八步", "拆分十二步", "来源错误", "空等", "中文"])
def test_cross(kind):
    suite = [terminal_case(), event_case(LABELS if kind == "中文" else None)]
    if kind in ("空等", "合并八步"):
        suite.append(event_case(stages=False))
    for row in run(source(kind), suite):
        name = row["name"]
        diff = [(m["index"], m.get("key")) for m in row["mismatches"]]
        if name == "冻结终态" and kind != "合并八步":
            assert not row["matched"] and (8, "call_stack") in diff, diff
        elif name == "数值" and kind == "合并八步":
            assert not row["matched"] and (5, "call_stack") in diff, diff
        elif name == "事件" and kind in ("合并八步", "来源错误", "空等"):
            assert not row["matched"]
            if kind == "来源错误":
                assert diff == [(8, "last_return_from"), (9, "last_return_from")]
            elif kind == "空等":
                assert diff == [(i, "phase") for i in (7, 9, 11)]
            else:
                assert (1, "phase") in diff
        else:
            assert row["ok"] and row["matched"] and not diff, (name, row["width"], diff)


@pytest.mark.parametrize("bad", [False, True])
def test_range(bad):
    step = dict(action="click", selector="#next")
    expected = dict(input_value=3, call_stack=[], current=None, last_return=None,
                    last_return_from=None, finished=False, reason="parameter_out_of_range")
    suite = [dict(name=str(n), steps=[dict(action="fill", selector="#cmd", value=str(n)), step],
                  expected=expected) for n in (-1, 7)]
    for row in run(source("放行越界" if bad else "拆分十二步"), suite):
        if bad and row["name"] == "7":
            assert {"input_value", "call_stack", "reason"} <= {m.get("key") for m in row["mismatches"]}
        else:
            assert row["ok"] and row["matched"], (row["name"], row["mismatches"])


def test_unobservable_merge():
    # 两版只在待返回值上有差异。额外字段仅用于证明盲区，不作为开放制品必填项。
    public = event_case()
    extra = event_case()
    extra["name"] = "待返回值"
    for step, event in zip(extra["steps"], EVENTS, strict=True):
        step["expected"]["pending"] = event[-1]
    for kind in ("虚报合并", "拆分十二步"):
        for row in run(source(kind), [public, extra]):
            if kind == "虚报合并" and row["name"] == extra["name"]:
                assert [(m["index"], m["key"]) for m in row["mismatches"]] == [
                    (i, "pending") for i in (7, 9, 11)]
            else:
                assert row["ok"] and row["matched"], (kind, row["name"], row["mismatches"])
