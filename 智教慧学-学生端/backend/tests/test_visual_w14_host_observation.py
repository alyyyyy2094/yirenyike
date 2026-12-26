"""W14-AR：从宿主逐帧取证，页面不输出可供裁判解析的文本日志。"""
import asyncio
import json

import pytest

from app.services import visual_pipeline as pipeline
from test_visual_w14_fixed_browser_e2e import _install_real_browser_bridge
from test_visual_w14_holdout_acceptance import build_model_input, verify_trajectory
from test_visual_w14_holdout_browser_e2e import KRUSKAL, QUESTION, fixed_page, graph_page, scenario

# 只保留当前数据、当前操作与返回值。历史输入由统一运行时管理。
CURRENT = """
let cursor = 0
</script><script>
playTrace({
  initial: {action:initial.events[0].op, data:initial.events[0].state},
  read: () => String(cursor),
  applyInput(frame, input) {
    const event = calculate(frame.data, Number(input))
    if (!event) return
    return {action:event.op, params:event.args, data:event.state, outcome:event.result}
  }
}, frame => {
  cursor = frame.index
  display({state:frame.data, args:frame.params, result:frame.outcome})
})
"""


def read_frames(rows, count, *, positions=None):
    """核对采样顺序与每次操作后的运行时游标。缺帧和截断不得进入算法判定。"""
    desktop, = [row for row in rows if row["width"] == 960]
    trace = desktop.get("trace") or []
    if len(trace) != count + 1:
        raise pipeline.EvidenceIncomplete("缺少逐步快照")
    positions = range(count + 1) if positions is None else positions
    frames = []
    for index, sample in enumerate(trace):
        try:
            frame = json.loads(sample["snapshot"])
        except (KeyError, TypeError, json.JSONDecodeError) as exc:
            raise pipeline.EvidenceIncomplete(f"第 {index} 步快照缺失或截断") from exc
        if (not isinstance(frame, dict) or sample.get("index") != index
                or frame.get("index") != positions[index]):
            raise pipeline.EvidenceIncomplete(f"第 {index} 步快照错位")
        frames.append(frame)
    return frames


# 留出题的字段清单只说明要观测什么，不含状态值或算法计算。
TREE = {"tree": "tree"}
FOREST = {"links": "parent", "selected": "selected", "total": "total"}
FENWICK_FIELDS = {"init": TREE, "add": dict(TREE, affected="affected"),
                  "range_sum": dict(TREE, range_sum="range_sum")}
GRAPH_FIELDS = {"init": FOREST, "consider": FOREST}


def project(frames, fields):
    """只映射实测字段；不认识的动作不猜测其语义。"""
    events = []
    for i, frame in enumerate(frames):
        data = frame.get("data")
        action = frame.get("action")
        if not isinstance(data, dict) or not isinstance(action, str) or action not in fields:
            raise pipeline.EvidenceIncomplete(f"第 {i} 步缺操作映射或数据")
        names = fields[action]
        try:
            state = {target: data[source] for source, target in names.items()}
            event = dict(op=frame["action"], state=state)
            if i:
                event.update(args=frame["params"], result=frame["outcome"])
        except KeyError as exc:
            raise pipeline.EvidenceIncomplete(f"第 {i} 步缺字段 {exc.args[0]}") from exc
        events.append(event)
    return {"events": events}


@pytest.mark.parametrize("question,build,fields,count,error", [
    (QUESTION, fixed_page, FENWICK_FIELDS, 4, "fenwick_update_path_mismatch:step=1"),
    (KRUSKAL, graph_page, GRAPH_FIELDS, 5, "kruskal_cycle_selected:step=4"),
])
@pytest.mark.parametrize("faulty", [False, True])
def test_host_semantics(monkeypatch, question, build, fields, count, error, faulty):
    _install_real_browser_bridge(monkeypatch)
    fragment = build(**build_model_input(question), interaction=CURRENT, faulty=faulty, history=False)
    assert not any(label in fragment for label in ("操作记录", "当前操作", "JSON.stringify"))
    html = pipeline.bundle_trace(fragment)
    path = list(range(1, count + 1))
    rows = asyncio.run(pipeline.inspect_browser(html, [scenario("采样", path)]))
    assert all(row["ok"] and row["domChanged"] for row in rows)
    frames = read_frames(rows, count)
    findings = verify_trajectory(question, project(frames, fields))
    if faulty:
        assert error in findings
        return
    assert not findings, findings
    # 独立核验通过后再跨屏复跑；不将桌面轨迹冒充移动端的原始观测。
    checked = compare_widths(html, frames)
    assert all(row["ok"] and row["matched"] for row in checked), checked


@pytest.mark.parametrize("change,reason", [
    ("if (input === '1') delete event.state.affected", "第 2 步缺字段 affected"),
    ("if (input === '1') event.state.note = '长'.repeat(650)", "第 2 步快照缺失或截断"),
])
def test_partial_capture(monkeypatch, change, reason):
    _install_real_browser_bridge(monkeypatch)
    script = CURRENT.replace("if (!event) return", "if (!event) return\n    " + change)
    page = fixed_page(**build_model_input(QUESTION), interaction=script, faulty=False, history=False)
    rows = asyncio.run(pipeline.inspect_browser(pipeline.bundle_trace(page), [scenario("缺证据", [1, 2, 3, 4])]))
    assert all(row["ok"] for row in rows)
    with pytest.raises(pipeline.EvidenceIncomplete, match=reason):
        project(read_frames(rows, 4), FENWICK_FIELDS)

def compare_widths(html, frames):
    count = len(frames) - 1
    path = list(range(1, count + 1))
    replay = scenario("逐步比对", path + [count - 1, count], restore=count)
    for step, index in zip(replay["steps"], path + [count - 1, count], strict=True):
        step["expected"] = frames[index]
    replay["expected"] = frames[-1]
    return asyncio.run(pipeline.inspect_browser(html, [replay]))


def test_narrow_intermediate_difference(monkeypatch):
    _install_real_browser_bridge(monkeypatch)
    # 仅窄屏首步漏展示最后一个受影响节点，后续树值和查询均正确。
    script = CURRENT.replace("if (!event) return", """if (!event) return
    if (innerWidth < 380 && input === '0') event.state.affected.pop()""")
    page = fixed_page(**build_model_input(QUESTION), interaction=script, faulty=False, history=False)
    html = pipeline.bundle_trace(page)
    rows = asyncio.run(pipeline.inspect_browser(html, [scenario("采样", [1, 2, 3, 4])]))
    assert all(row["ok"] for row in rows)
    frames = read_frames(rows, 4)
    assert not verify_trajectory(QUESTION, project(frames, FENWICK_FIELDS))
    checked = compare_widths(html, frames)
    assert [row["width"] for row in checked if not row["ok"]] == [360]
    narrow, = [row for row in checked if not row["matched"]]
    assert [(m["index"], m["key"]) for m in narrow["mismatches"]] == [(1, "data")]
