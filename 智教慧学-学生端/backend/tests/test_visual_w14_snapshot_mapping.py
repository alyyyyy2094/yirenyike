"""W14-AS：独立指定观测角色，只用声明绑定，禁止按名字或答案试配。"""
import asyncio
from copy import deepcopy
from pathlib import Path

import pytest

from app.services import visual_pipeline as pipeline
from test_visual_w14_fixed_browser_e2e import _install_real_browser_bridge
from test_visual_w14_holdout_acceptance import build_model_input, verify_trajectory
from test_visual_w14_holdout_browser_e2e import QUESTION, fixed_page, scenario
from test_visual_w14_host_observation import FENWICK_FIELDS, project, read_frames

# 观测要求由验收侧给出。不同数组可能同型同作用范围，不能据此猜测用途。
ROLES = {
    "action": ("当前操作", "string", None, None),
    "params": ("操作参数", "object", None, None),
    "outcome": ("操作状态", "string", None, None),
    "tree": ("树节点值", "array", "number", "state"),
    "affected": ("更新影响的节点", "array", "number", "last_operation"),
    "range_sum": ("区间和", "number", None, "last_operation"),
}


def bind(fields, roles):
    """类型兼容且含义唯一时才绑定。此处没有页面代码、观测值或预期值。"""
    result = {}
    for role, signature in roles.items():
        candidates = [
            key for key, spec in fields.items()
            if (spec["meaning"].strip(), spec["kind"], spec.get("item_kind"),
                spec.get("result_scope")) == signature
        ]
        if len(candidates) != 1 or candidates[0] in result.values():
            raise pipeline.EvidenceIncomplete(f"{role} 无唯一映射，候选数 {len(candidates)}")
        result[role] = candidates[0]
    return result


def observe(frames, fields, mapping, required):
    try:
        pipeline.check_representation(frames, pipeline.reference_fields({"snapshot_fields": fields}), "snapshot")
    except pipeline.ReferenceConflict as exc:
        raise pipeline.EvidenceIncomplete("快照与声明类型冲突") from exc
    normalized = []
    for i, frame in enumerate(frames):
        values = {role: frame[key] for role, key in mapping.items() if key in frame}
        action = values.get("action")
        if action not in required:
            raise pipeline.EvidenceIncomplete(f"第 {i} 步操作未知")
        data = {name: values.get(name) for name in required[action]}
        if any(value is None for value in data.values()) or (
                i and (values.get("params") is None or values.get("outcome") is None)):
            raise pipeline.EvidenceIncomplete(f"第 {i} 步缺少实测值")
        normalized.append(dict(action=action, data=data, params=values.get("params"),
                               outcome=values.get("outcome")))
    return project(normalized, required)


# 固定页面只上报当前值，字段名与声明由页面提供。保留同类型的无关数组。
PACK = """
function pack(event) {
  return {
    ACTION: event.op, PARAMS: event.args ?? null, STATUS: event.result ?? null,
    NODES: event.state.tree, PATH: event.state.affected ?? null,
    SUM: event.state.range_sum ?? null, offsets: event.state.tree.map((_,i) => i+1)
  }
}
"""
SCRIPT = PACK + """let cursor = 0
</script><script>
playTrace({
  initial: pack(initial.events[0]),
  read: () => String(cursor),
  applyInput(frame, input) {
    const event = calculate({tree:frame.NODES}, Number(input))
    if (event) return pack(event)
  }
}, frame => {
  cursor = frame.index
  display({state:{tree:frame.NODES, affected:frame.PATH, range_sum:frame.SUM ?? undefined}})
})
"""


def artifact(prompt, keys, faulty=False, *, script=SCRIPT):
    action, params, status, nodes, path, total = keys
    fields = {
        action: dict(kind="string", meaning="当前操作"),
        params: dict(kind="object", meaning="操作参数", nullable=True),
        status: dict(kind="string", meaning="操作状态", nullable=True),
        path: dict(kind="array", item_kind="number", meaning="更新影响的节点",
                   result_scope="last_operation", nullable=True),
        total: dict(kind="number", meaning="区间和", result_scope="last_operation", nullable=True),
        "offsets": dict(kind="array", item_kind="number", meaning="节点编号", result_scope="state"),
        nodes: dict(kind="array", item_kind="number", meaning="树节点值", result_scope="state"),
        "inputs": dict(kind="array", item_kind="string", meaning="历史输入"),
        "index": dict(kind="number", meaning="当前步号"),
    }
    for placeholder, key in zip(("ACTION", "PARAMS", "STATUS", "NODES", "PATH", "SUM"), keys, strict=True):
        script = script.replace(placeholder, key)
    html = fixed_page(prompt, script, faulty, history=False)
    return dict(title="树状数组", html=html, snapshot_fields=fields)


PLAIN = ("action", "params", "outcome", "tree", "affected", "range_sum")
RENAMED = ("cmd", "argumentsUsed", "flag", "bit", "tree", "answer")
OPAQUE = ("z1", "m8", "x3", "v7", "r4", "q9")


@pytest.mark.parametrize("keys,faulty", [(PLAIN, False), (RENAMED, False), (OPAQUE, False), (OPAQUE, True)])
def test_browser_mapping(monkeypatch, keys, faulty):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "agents" / "learning_agent"))
    from learning_agent.visual_apps import Product

    product = Product.model_validate(artifact(**build_model_input(QUESTION), keys=keys, faulty=faulty))
    fields = product.model_dump(exclude_defaults=True)["snapshot_fields"]
    mapping = bind(fields, ROLES)
    assert mapping == bind(dict(reversed(fields.items())), ROLES)
    assert mapping["tree"] == keys[3] and mapping["affected"] == keys[4]
    _install_real_browser_bridge(monkeypatch)
    rows = asyncio.run(pipeline.inspect_browser(pipeline.bundle_trace(product.html),
                                               [scenario("按序操作", [1, 2, 3, 4])]))
    assert all(row["ok"] and row["domChanged"] for row in rows)
    frames = read_frames(rows, 4)
    trajectory = observe(frames, fields, mapping, FENWICK_FIELDS)
    findings = verify_trajectory(QUESTION, trajectory)
    if faulty:
        assert "fenwick_update_path_mismatch:step=1" in findings
        assert "fenwick_tree_invariant_violated:step=1" in findings
    else:
        assert not findings, findings
    if keys == OPAQUE and not faulty:
        # 同一批实测快照，只调换同型字段说明。声明能定位值，不能证明它可信。
        misleading = deepcopy(fields)
        misleading["offsets"]["meaning"], misleading["v7"]["meaning"] = (
            misleading["v7"]["meaning"], misleading["offsets"]["meaning"])
        wrong = bind(misleading, ROLES)
        assert wrong["tree"] == "offsets"
        rejected = observe(frames, misleading, wrong, FENWICK_FIELDS)
        assert "fenwick_tree_invariant_violated:step=0" in verify_trajectory(QUESTION, rejected)
        # 下列两项模拟采集损坏，不计入浏览器实测行数。
        damaged = deepcopy(frames)
        damaged[2].pop(mapping["tree"])
        with pytest.raises(pipeline.EvidenceIncomplete, match="第 2 步缺少实测值"):
            observe(damaged, fields, mapping, FENWICK_FIELDS)
        damaged[2][mapping["tree"]] = [True]
        with pytest.raises(pipeline.EvidenceIncomplete, match="快照与声明类型冲突"):
            observe(damaged, fields, mapping, FENWICK_FIELDS)


@pytest.mark.parametrize("change", ["缺失", "歧义", "元素类型", "作用范围", "近义", "否定"])
def test_refuse_uncertain_mapping(change):
    fields = artifact(**build_model_input(QUESTION), keys=PLAIN)["snapshot_fields"]
    if change == "缺失":
        fields.pop("tree")
    elif change == "歧义":
        fields["other"] = dict(fields["tree"])
    else:
        fields["tree"].update({
            "元素类型": dict(item_kind="string"), "作用范围": dict(result_scope="history"),
            "近义": dict(meaning="树状数组中各节点的值"), "否定": dict(meaning="不是树节点值"),
        }[change])
    with pytest.raises(pipeline.EvidenceIncomplete, match="tree 无唯一映射"):
        bind(fields, ROLES)
