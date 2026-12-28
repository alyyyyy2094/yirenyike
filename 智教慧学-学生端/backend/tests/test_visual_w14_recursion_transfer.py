"""新递归教学需求，沿用事件表，并在恢复后单独核对三个返回时刻。"""
import asyncio
import json

from test_visual_w14_deque_teaching import evaluate_suite
from test_visual_w14_product_recovery import agent, request_for
import test_visual_w14_recursion_teaching as prior
from test_visual_w14_tree_loop import answer


SYSTEM = prior.SYSTEM + """
宿主保留 parent、location、opener、postMessage 等名称，局部变量、函数参数和属性也请避开。
父调用帧可以称为 callerFrame。运行时只在提交后调用 render，批量完成时逐步重放输入但中途不渲染。"""
TASK = """请做一张适合手机竖屏的递归求和实验卡，S(n)=n+S(n-1)，S(0)=0。
我想对照栈里的调用和正在传递的返回值。把当前栈顶、刚弹出的帧及它的结果分开显示。
基例说明为什么停止，弹栈时写清谁返回给谁，合并时用实际数字列出算式，并区别待返回与已返回。
""" + prior.TASK[prior.TASK.index("输入框 #cmd"):]


def messages():
    return [dict(role="system", content=SYSTEM), dict(role="user", content=TASK)]


def cases():
    suite = prior.cases()
    for end in (5, 6, 9):
        suite.append(dict(name=f"恢复后到达事件{end}", restoreAfter=end - 1,
                          steps=[prior.click(i) for i in range(1, end + 1)],
                          expected=prior.click(end)["expected"]))
    return suite


async def evaluate(agent, directory, completion):
    req = request_for(agent, {"title": "递归求和与返回值传递"})
    req.instruction = TASK
    req.slot.update(state_schema="lesson.recursion.v1", acceptance=[dict(id="a", check="弹栈与合并分步")])
    return await evaluate_suite(agent, directory, completion, req, cases())


def test_transfer(agent, tmp_path):
    assert all(c["name"] not in str(messages()) for c in cases())
    for faulty in (False, True):
        folder = tmp_path / str(faulty)
        folder.mkdir()
        rows = asyncio.run(evaluate(agent, folder, answer(prior.fixture(faulty))))
        report = json.loads((folder / "check.json").read_bytes())
        assert rows and report["total"] == 40
        assert report["passed"] == (32 if faulty else 40)
        if faulty:
            failures = [r for r in rows if not r["ok"]]
            assert {r["name"] for r in failures} == {cases()[0]["name"], cases()[-1]["name"]}
            assert all({d["key"] for d in r["mismatches"]} == {"last_return_from"} for r in failures)
