"""W14-AT：独立操作只检验声明与行为是否相容，不用验收答案选择字段。"""
import asyncio
from copy import deepcopy

import pytest

from app.services import visual_pipeline as pipeline
from test_visual_w14_fixed_browser_e2e import _install_real_browser_bridge
from test_visual_w14_holdout_acceptance import build_model_input, verify_trajectory
from test_visual_w14_holdout_browser_e2e import QUESTION, scenario
from test_visual_w14_host_observation import FENWICK_FIELDS, read_frames
from test_visual_w14_snapshot_mapping import OPAQUE, PACK, ROLES, artifact, bind, observe

# 空输入沿用原题，非空输入由浏览器填入，运行时重放时不读取当前控件。
INTERACTIVE = PACK + """
let cursor = 0
</script>
<label>输入更新或查询（如 add 2 1、sum 1 2）
<input id="command" maxlength="64"></label>
<script>playTrace({
  initial: pack(initial.events[0]),
  read: () => document.querySelector('#command').value.trim() || String(cursor),
  applyInput(frame, input) {
    const [op, x, y, extra] = input.split(' ')
    let command
    if (x !== undefined) {
      const a = Number(x), b = Number(y)
      if (extra !== undefined || !Number.isSafeInteger(a) || !Number.isSafeInteger(b)
          || a < 1 || a > size) return
      if (op === 'add') command = [op, a, b]
      else if (op === 'sum' && a <= b && b <= size) command = ['range_sum', a, b]
      else return
    }
    const event = calculate({tree:frame.NODES}, Number(input), command)
    if (event) return pack(event)
  }
}, frame => {
  cursor = frame.index
  display({state:{tree:frame.NODES, affected:frame.PATH, range_sum:frame.SUM ?? undefined}})
})
"""


def probe_case():
    steps, inputs = [], []

    def history():
        return dict(index=len(inputs), inputs=inputs.copy())

    def act(text):
        steps.append(dict(action="fill", selector="#command", value=text, expected=history()))
        inputs.append(text)
        steps.append(dict(action="click", selector="#next", expected=history()))

    act("add 3 7")
    act("sum 2 6")
    for _ in range(2):
        inputs.pop()
        steps.append(dict(action="click", selector="#back", expected=history()))
    act("add 3 -2")
    return dict(name="异量更新与只读查询", steps=steps, expected=history(), restoreAfter=4)


def check_binding(frames, fields, declared):
    """只看类型和变化关系。不给出替代字段，也不接触留出题轨迹。"""
    responsive = []
    for name, spec in fields.items():
        if (spec["kind"], spec.get("item_kind"), spec.get("result_scope")) != (
                "array", "number", "state"):
            continue
        values = [frame.get(name) for frame in frames]
        if any(not isinstance(v, list) or not v or any(type(n) not in (int, float) for n in v)
               for v in values):
            raise pipeline.EvidenceIncomplete("候选字段缺失或类型异常")
        start, filled, updated, pending, queried, undone, reset, ready, branch = values
        if (start == filled == reset == ready and updated == pending == queried == undone
                and start != updated and branch != start and branch != updated):
            responsive.append(name)
    if len(responsive) != 1:
        raise pipeline.EvidenceIncomplete(f"行为候选数 {len(responsive)}")
    if responsive[0] != declared:
        raise pipeline.ReferenceConflict("声明与更新行为冲突")


@pytest.mark.parametrize("variant", ["正常", "漏更新", "同步副本"])
def test_behavior_before_oracle(monkeypatch, variant):
    script = INTERACTIVE
    if variant == "同步副本":
        # 第二个同型字段与节点数组同步变化，但不等于节点数组。
        script = script.replace("(_,i) => i+1", "n => n * 2")
    product = artifact(**build_model_input(QUESTION), keys=OPAQUE, faulty=variant == "漏更新", script=script)
    fields = product["snapshot_fields"]
    if variant == "同步副本":
        fields["offsets"]["meaning"] = "缩放后的绘图数据"
    mapping = bind(fields, ROLES)
    html = pipeline.bundle_trace(product["html"])
    _install_real_browser_bridge(monkeypatch)
    case = probe_case()
    rows = asyncio.run(pipeline.inspect_browser(html, [case]))
    assert all(row["ok"] and row["domChanged"] for row in rows)
    positions = [0] + [step["expected"]["index"] for step in case["steps"]]
    frames = read_frames(rows, len(case["steps"]), positions=positions)
    if variant == "同步副本":
        with pytest.raises(pipeline.EvidenceIncomplete, match="行为候选数 2"):
            check_binding(frames, fields, mapping["tree"])
        return
    check_binding(frames, fields, mapping["tree"])
    if variant == "正常":
        swapped = deepcopy(fields)
        tree = mapping["tree"]
        swapped[tree]["meaning"], swapped["offsets"]["meaning"] = (
            swapped["offsets"]["meaning"], swapped[tree]["meaning"])
        with pytest.raises(pipeline.ReferenceConflict, match="声明与更新行为冲突"):
            check_binding(frames, swapped, bind(swapped, ROLES)["tree"])
        # 模拟采集器冻结更新字段，不能将没有可观测变化直接认作声明错误。
        stale = [dict(frame, **{tree: frames[0][tree]}) for frame in frames]
        with pytest.raises(pipeline.EvidenceIncomplete, match="行为候选数 0"):
            check_binding(stale, fields, tree)
        incomplete = deepcopy(frames)
        incomplete[4].pop(tree)
        with pytest.raises(pipeline.EvidenceIncomplete, match="候选字段缺失"):
            check_binding(incomplete, fields, tree)

    # 在独立的全新页面执行原题，使用探针之前冻结的映射。
    rows = asyncio.run(pipeline.inspect_browser(html, [scenario("原题", [1, 2, 3, 4])]))
    assert all(row["ok"] for row in rows)
    trajectory = observe(read_frames(rows, 4), fields, mapping, FENWICK_FIELDS)
    violations = verify_trajectory(QUESTION, trajectory)
    if variant == "漏更新":
        assert "fenwick_update_path_mismatch:step=1" in violations
        assert "fenwick_tree_invariant_violated:step=1" in violations
    else:
        assert not violations, violations
