"""分开核验输入草稿与运行态复位。原 DP 用例保持冻结。"""
import asyncio

from app.services import visual_pipeline as pipeline
from test_visual_w14_recursion_teaching import click, fixture


def reset_cases():
    def fill(n):
        return dict(action="fill", selector="#cmd", value=str(n))

    def step(n, stack, phase, *, result=None, origin=None, pending=None):
        return dict(action="click", selector="#next", expected=dict(
            index=n, input_value=2, call_stack=stack, current=stack[-1] if stack else None,
            phase=phase, last_return=result, last_return_from=origin, pending=pending,
            done=not stack, finished=not stack, reason=""))

    reset = click(0, "#reset")
    reset["expected"]["inputs"] = []
    restart = [reset, click(1)]
    # 独立手列输入 2 的轨迹。三个调用、一次基例、两次合并、三次弹栈。
    trace = [fill(2), step(1, [2], "call"), step(2, [2, 1], "call"),
             step(3, [2, 1, 0], "call"), step(4, [2, 1, 0], "base", pending=0),
             step(5, [2, 1], "pop", result=0, origin=0),
             step(6, [2, 1], "consume", result=0, origin=0, pending=1),
             step(7, [2], "pop", result=1, origin=1),
             step(8, [2], "consume", result=1, origin=1, pending=3),
             step(9, [], "done", result=3, origin=2)]
    return [
        dict(name="未提交草稿复位再推进", steps=[fill(6)] + restart, expected=click(1)["expected"]),
        dict(name="基例直接复位再推进", steps=[click(i) for i in range(1, 6)] + restart,
             expected=click(1)["expected"]),
        dict(name="非默认合并恢复后复位", steps=trace[:7] + restart, restoreAfter=7,
             expected=click(1)["expected"]),
        dict(name="非默认终态复位再推进", steps=trace + restart, restoreAfter=6,
             expected=click(1)["expected"]),
    ]


async def inspect(source):
    html = pipeline.bundle_trace(source)
    pipeline.check_html(html)
    return await pipeline.inspect_browser(html, reset_cases())


def test_reset_variants():
    source = fixture(False)["html"]
    for lock in (False, True):
        code = source.replace("function render(s){", "function render(s){\n"
                              "document.querySelector('#cmd').disabled=s.phase!=='idle'") if lock else source
        rows = asyncio.run(inspect(code))
        assert len(rows) == 16 and all(row["ok"] and row["matched"] for row in rows)
    # 错误版本：算法复位但输入框残留旧值，再次推进应揭示不一致。
    bad = source.replace("document.querySelector('#cmd').value=String(s.input_value)",
                         "if(s.index)document.querySelector('#cmd').value=String(s.input_value)")
    assert bad != source
    rows = asyncio.run(inspect(bad))
    failed = [r for r in rows if not r["matched"]]
    assert len(failed) == 12
    assert all(any(d.get("key") == "input_value" for d in r["mismatches"]) for r in failed)
