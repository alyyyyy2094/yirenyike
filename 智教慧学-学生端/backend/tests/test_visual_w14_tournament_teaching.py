"""最大锦标赛树独立验收，模型不接收参考实现、操作序列或判据。"""
import asyncio
from copy import deepcopy
import json

from test_visual_w14_action_buttons import click, fill, source_page
from test_visual_w14_compact_tree import SYSTEM
from test_visual_w14_deque_teaching import evaluate_suite
from test_visual_w14_open_representatives import TOPICS, TOURNAMENT, evaluate_teaching_spec
from test_visual_w14_product_recovery import agent, request_for
from test_visual_w14_tree_loop import answer

TASK = """我想在手机上练习最大锦标赛树。四个叶子从左到右编号 0 到 3，初值 4、9、5、7。
请画出两场半决赛和决赛。每场较大者晋级，同分取最左的原始叶下标。
画面显示各轮胜者的值和原始编号，突出冠军，更新后解释比较过程，尤其是平局时谁晋级、为什么。
用输入框 #arg 接收空格分隔的下标和新值，按钮 #do_update_leaf 绑定 update_leaf，另有 #back 和 #reset。
下标限整数 0 到 3，新值限 0 到 100 的数。下标或值越界时显示中文原因，保留整树，可撤销和复位。
快照 leaves 为四个叶值，semis 为左右两组胜者的原始编号，两者都是数字数组；
winner_value 和 winner_index 为冠军值和原始下标。reason 初始及成功为空串，非法下标 index_out_of_range，
非法值 value_out_of_range。拒绝也记为一步。"""


def messages():
    return [dict(role="system", content=SYSTEM + """
数字数组的 item_kind 为 number。只写局部片段，不用文档声明、元数据、表单、链接、嵌入页面。
避免使用 parent、location、opener 等宿主名称作变量或参数。唯一 script 开闭标签分别独占一行。"""),
            dict(role="user", content=TASK)]


def cases():
    spec = deepcopy(next(t["spec"] for t in TOPICS if t["id"] == "tournament_tree"))
    spec["initial_state"].update(leaves=[4, 9, 5, 7], initial_leaves=[4, 9, 5, 7], winner_index=1, winner_value=9)

    def case(name, updates, end=None):
        actions = [dict(action="update_leaf", args=dict(index=i, value=v)) for i, v in updates]
        trace = evaluate_teaching_spec(spec, actions)
        errors = {v["step"]: v["code"] for v in trace["violations"]}
        steps = []
        for n, (i, v) in enumerate(updates, 1):
            state = trace["steps"][n - 1]["state"]
            leaves = state["leaves"]
            # 半决赛独立取各半区最大值的首次出现位置。
            semis = [k + leaves[k:k + 2].index(max(leaves[k:k + 2])) for k in (0, 2)]
            expected = dict(leaves=leaves, semis=semis, winner_index=state["winner_index"],
                            winner_value=state["winner_value"], index=n, reason=errors.get(n, ""))
            steps.extend([fill(f"{i} {v}"), click("do_update_leaf", **expected)])
        if end:
            target = steps[-3]["expected"] if end == "back" else dict(
                leaves=[4, 9, 5, 7], semis=[1, 3], winner_value=9, winner_index=1, reason="", index=0)
            steps.append(click(end, **target))
        return dict(name=name, steps=steps, restoreAfter=2, expected=steps[-1]["expected"])

    return [
        case("跨组平局", [(2, 9)]),
        case("同组平局", [(0, 9)]),
        case("冠军降分换边", [(2, 9), (1, 0)]),
        case("右组同分争冠", [(3, 100), (2, 100)]),
        case("四叶同分", [(0, 9), (2, 9), (3, 9)]),
        case("非法下标不改树", [(0, 11), (4, 33)]),
        case("越界值不改树", [(3, 12), (0, 101)]),
        case("撤销后恢复冠军", [(3, 13), (0, 22)], "back"),
        case("复位清空历史", [(1, 0)], "reset"),
    ]


async def evaluate(agent, directory, completion):
    req = request_for(agent, {"title": "最大锦标赛树"})
    req.instruction = TASK
    req.slot.update(state_schema="lesson.tournament.v1", acceptance=[dict(id="a", check="胜者来源和同分规则")])
    return await evaluate_suite(agent, directory, completion, req, cases())


def fixture(fault):
    code = TOURNAMENT.replace("[8,3,6,2],winner_index:0,winner_value:8",
                              "[4,9,5,7],winner_index:1,winner_value:9,semis:[1,3]")
    code = code.replace("s.winner_index=win", "s.semis=[win(0,1),win(2,3)];s.winner_index=win")
    if fault:
        code = code.replace("s.winner_value=s.leaves[s.winner_index]",
                            "s.winner_value=s.leaves[s.winner_index];s.winner_index=s.leaves.lastIndexOf(s.winner_value)")
    fields = {key: dict(kind="number", meaning="数值") for key in ("winner_value", "winner_index", "index")}
    for key in ("leaves", "semis", "inputs"):
        fields[key] = dict(kind="array", item_kind="string" if key == "inputs" else "number", meaning="序列")
    fields["reason"] = dict(kind="string", meaning="拒绝原因")
    return answer(dict(title="锦标赛树", html=source_page(code, {"update_leaf": "更新"}), snapshot_fields=fields))


def test_ties(agent, tmp_path):
    assert all(c["name"] not in str(messages()) for c in cases())
    for fault in (False, True):
        folder = tmp_path / str(fault)
        folder.mkdir()
        rows = asyncio.run(evaluate(agent, folder, fixture(fault)))
        report = json.loads((folder / "check.json").read_bytes())
        assert rows and report["total"] == 36
        failed = [r for r in rows if not r["ok"]]
        if not fault:
            assert not failed, failed[0]["mismatches"]
        else:
            assert len(failed) == 20
            assert all({d["key"] for d in r["mismatches"]} == {"winner_index"} for r in failed)
