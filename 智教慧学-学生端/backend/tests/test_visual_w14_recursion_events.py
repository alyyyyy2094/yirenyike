"""递归原题的独立事件判据，保留冻结八步实现作对照。"""
import asyncio

from app.services import visual_pipeline as pipeline
from test_visual_w14_open_representatives import PANEL, RECURSION, _install_real_browser_bridge


SPLIT = """
const initial={input_value:3,call_stack:[],current:null,phase:'idle',last_return:null,
  last_return_from:null,finished:false,done:false,pending:null}
function change(s,op,x){
  const stack=s.call_stack
  if(s.phase==='idle'||(s.phase==='call'&&s.current>0)){
    const n=stack.length?s.current-1:Number(x)
    if(!Number.isInteger(n)||n<0||n>6)return 'parameter_out_of_range'
    if(!stack.length)s.input_value=n
    stack.push(n)
    s.phase='call'
  }else if(s.phase==='call'){
    s.pending=0
    s.phase='base'
  }else if(s.phase==='pop'){
    s.pending=s.current+s.last_return
    s.phase='consume'
  }else{
    s.last_return_from=stack.pop()
    s.last_return=s.pending
    s.pending=null
    s.finished=s.done=!stack.length
    s.phase=s.done?'done':'pop'
  }
  s.current=stack.at(-1)??null
}
"""

# 栈、事件、最近已弹出的结果及来源、当前帧待返回值。手列，避免复用被测状态机。
EVENTS = [
    ([3], "call", None, None, None),
    ([3, 2], "call", None, None, None),
    ([3, 2, 1], "call", None, None, None),
    ([3, 2, 1, 0], "call", None, None, None),
    ([3, 2, 1, 0], "base", None, None, 0),
    ([3, 2, 1], "pop", 0, 0, None),
    ([3, 2, 1], "consume", 0, 0, 1),
    ([3, 2], "pop", 1, 1, None),
    ([3, 2], "consume", 1, 1, 3),
    ([3], "pop", 3, 2, None),
    ([3], "consume", 3, 2, 6),
    ([], "done", 6, 3, None),
]


def click(index, selector="#next"):
    stack, phase, result, origin, pending = EVENTS[index - 1] if index else ([], "idle", None, None, None)
    return dict(action="click", selector=selector, expected=dict(
        index=index, input_value=3, call_stack=stack, current=stack[-1] if stack else None,
        phase=phase, last_return=result, last_return_from=origin, pending=pending,
        finished=index == 12, done=index == 12, reason=""))


def inspect(monkeypatch, code, cases):
    source = "@playTrace:batch\n" + PANEL.replace("算法", code).replace(
        "额外按钮", '<button id="runAll">完成</button>')
    html = pipeline.bundle_trace(source)
    pipeline.check_html(html)
    _install_real_browser_bridge(monkeypatch)
    rows = asyncio.run(pipeline.inspect_browser(html, cases))
    assert len(rows) == 4 * len(cases)
    return rows


def test_distinct_events(monkeypatch):
    steps = [click(i) for i in range(1, 13)]
    reset = click(0, "#reset")
    reset["expected"]["inputs"] = []
    cases = [
        dict(name="父帧消费后恢复并回退", restoreAfter=7,
             steps=steps[:7] + [click(6, "#back")] + steps[6:], expected=steps[-1]["expected"]),
        dict(name="带有越界草稿时无参复位", restoreAfter=5,
             steps=steps[:5] + [dict(action="fill", selector="#cmd", value="advance 7"), reset, click(1)],
             expected=click(1)["expected"]),
        dict(name="批量完成后回退", restoreAfter=1, steps=[click(12, "#runAll"), click(11, "#back")],
             expected=click(11)["expected"]),
    ]
    for value, count, result in [(0, 3, 0), (6, 21, 21), (7, 1, None)]:
        valid = result is not None
        expected = dict(index=count, input_value=value if valid else 3, call_stack=[],
                        finished=valid, done=valid, last_return=result,
                        last_return_from=value if valid else None,
                        reason="" if valid else "parameter_out_of_range")
        cases.append(dict(name=f"边界输入{value}", restoreAfter=2, steps=[
            dict(action="fill", selector="#cmd", value=f"advance {value}"),
            dict(action="click", selector="#runAll" if valid else "#next", expected=expected),
            reset], expected=reset["expected"]))
    for row in inspect(monkeypatch, SPLIT, cases):
        assert row["ok"] and row["matched"], (row["name"], row["mismatches"], row.get("diagnostic"))


def test_merged_return_is_too_early(monkeypatch):
    # 只比对公共栈字段，排除阶段命名、扩展字段造成的假阳性。
    steps = [dict(action="click", selector="#next", expected={"call_stack": e[0]}) for e in EVENTS[:8]]
    case = dict(name="合并版提前完成", steps=steps, restoreAfter=4,
                expected=dict(last_return=6, finished=True))
    for row in inspect(monkeypatch, RECURSION, [case]):
        assert not row["ok"]
        assert [(m["index"], m["key"]) for m in row["mismatches"]] == [
            (i, "call_stack") for i in range(5, 9)]
