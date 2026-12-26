"""W14-BO：操作次数相同且输入历史正确，不代表实际用了指令参数。"""
import asyncio
import json

import pytest

from app.services import visual_pipeline as pipeline
from test_visual_w14_fixed_browser_e2e import _install_real_browser_bridge
from test_visual_w14_holdout_browser_e2e import fixed_page

BASE = ((1, 3), (4, 5), (1, 4))
CHANGED = ((1, 3), (3, 6), (2, 3))
SAME_TOTAL = ((1, 3), (3, 5), (1, 4))


def reference(sequence):
    # 用普通数组求和重建每个节点的覆盖区间，不复用页面的向上更新或前缀查询。
    values = [0] * 4
    trees = [values.copy()]
    for index, delta in sequence[:-1]:
        values[index - 1] += delta
        trees.append([sum(values[k - (k & -k):k]) for k in range(1, 5)])
    left, right = sequence[-1]
    return trees + [trees[-1]], sum(values[left - 1:right])


@pytest.mark.parametrize("sequence", [BASE, CHANGED, SAME_TOTAL], ids=["原序列", "换参数", "同和异树"])
@pytest.mark.parametrize("stale", [False, True], ids=["读指令", "套用旧步号"])
def test_trace_input(monkeypatch, sequence, stale):
    commands = [f"add({i},{d})" for i, d in sequence[:-1]]
    left, right = sequence[-1]
    prompt = f"容量 4，{'、'.join(commands)}，查询区间 [{left},{right}]"
    commands.append(f"range_sum({left},{right})")
    # 两个版本都保留旧题的内部操作表。只有反例忽略传入字符串，按步号读旧表。
    original = "容量 4，add(1,3)、add(4,5)，查询区间 [1,4]"
    logic = r"""
function applyInput({events}, input) {
  const [,op,a,b] = /^(add|range_sum)\((\d+),(\d+)\)$/.exec(input)
  const next = calculate(events.at(-1).state, events.length - 1, [op, Number(a), Number(b)])
  return {events:[...events,next]}
}
"""
    if stale:
        logic = "function applyInput(s) { return advance(s, String(s.events.length - 1)) }"
    body = fixed_page(original, "const fixedInputs = " + json.dumps(commands) + "\n" + logic, False)
    assert body.count(original) == 1
    html = pipeline.bundle_trace("@playTrace:fixedInputs\n" + body.replace(original, prompt))
    pipeline.check_html(html)
    _install_real_browser_bridge(monkeypatch)

    steps = [dict(action="click", selector="#next",
                  expected=dict(index=i, inputs=commands[:i], done=i == len(commands)))
             for i in range(1, len(commands) + 1)]
    case = dict(name="第二次更新后重载再查询", steps=steps, restoreAfter=2, expected=steps[-1]["expected"])
    rows = asyncio.run(pipeline.isolated_report(dict(html=html, cases=[case])))
    assert sorted(row["width"] for row in rows) == [360, 390, 768, 960]
    trees, result = reference(sequence)
    for row in rows:
        assert row["ok"] and row["matched"] and row["stateChanged"] and row["domChanged"], row
        events = json.loads(row["layout"]["text"].split("操作记录")[-1])
        assert len(events) == len(trees)
        observed = [event["state"]["tree"] for event in events]
        answer = events[-1]["state"]["range_sum"]
        if stale and sequence != BASE:
            assert (observed, answer) == reference(BASE)
            assert observed[:2] == trees[:2] and observed[2] != trees[2]
            # 区间和碰巧一致时，只有中间节点能暴露沿用旧操作。
            assert (answer == result) == (sequence == SAME_TOTAL)
        else:
            assert (observed, answer) == (trees, result)
        # 浏览器仅在 960 宽度保留逐步快照，逐项对照最终可见记录。
        if row["width"] == 960:
            snapshots = [json.loads(item["snapshot"]) for item in row["trace"]]
            assert len(snapshots) == len(events)
            for i, snap in enumerate(snapshots):
                assert snap["events"] == events[:i + 1] and snap["inputs"] == commands[:i]
