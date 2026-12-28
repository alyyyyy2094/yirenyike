"""用已有事件表核对递归过程，不向生成端提供用例、轨迹或正确代码。"""
import asyncio
import json

from test_visual_w14_deque_teaching import evaluate_suite
from test_visual_w14_product_recovery import agent, request_for
from test_visual_w14_recursion_events import PANEL, SPLIT, click
from test_visual_w14_tree_loop import answer

SYSTEM = """为数据结构学生制作紧凑的交互教学应用，仅输出 JSON 对象，键为 title、snapshot_fields、html。
snapshot_fields 将快照字段名映射到描述对象，含中文 meaning 和 kind（number、boolean、string、array），
数组另加 item_kind 为 number 或 string，可空另加 nullable 为 true。声明所有状态和运行时追加的 inputs 字符串数组及 index 数字。
html 是宿主内的局部片段，第一行只有 @playTrace:batch，随后写样式、控件和一个普通 script，开闭标签各自独占一行。
脚本顶层定义 const initial 初态对象、function read(s) 读取控件返回不超过64字符的操作字符串、
function applyInput(s,input) 纯计算返回下一状态、function render(s) 用安全 DOM 和 textContent 展示。
宿主自动启动，绑定 #next 单步、#runAll 重复到 done、#back 回退和 #reset 复位，并重放 inputs 恢复。
每次 applyInput 只推进一个事件。不自写事件、历史、inputs 或 index。不要文档外壳、元数据、链接、表单、外部资源、
网络、存储、宿主通信、动态执行或 innerHTML。避免宿主全局名。适配360像素。"""

TASK = """我总弄不清子函数已经返回和父函数已经算完的区别。做一个手机上能逐步操作的递归求和实验，
S(n)=n+S(n-1)，S(0)=0。把栈顶标出来，用短句解释每一步，父帧接收子结果时展示加法。
输入框 #cmd 默认 3，首次推进选定整数 0 到 6，之后直到复位不改。初始 input_value 为 3。
越界单步拒绝，reason 为 parameter_out_of_range，保留空栈和初值，其余情况 reason 为空串。
提供单步、完成、回退和复位四按钮。复位恢复输入框和初态。
状态约定：call_stack 为栈底到栈顶的数字数组，current 是当前栈顶或 null。phase 初始 idle，
每次压入一帧为 call（含 0），下一步单独确认基例为 base，弹出一帧为 pop，父帧另一步合并为 consume，
最外帧弹出为 done。last_return、last_return_from 分别是最近一次已弹出的结果和来源帧参数，未弹出前为 null。
pending 是当前帧待返回值，仅 base 和 consume 时非空。finished 和 done 两个布尔字段只在终态为 true。"""


def messages():
    return [dict(role="system", content=SYSTEM), dict(role="user", content=TASK)]


def cases():
    steps = [click(i) for i in range(1, 13)]
    reset = click(0, "#reset")
    reset["expected"]["inputs"] = []
    suite = [
        dict(name="逐步核对返回传播", steps=steps, restoreAfter=6, expected=steps[-1]["expected"]),
        dict(name="合并后回退再合并", steps=steps[:7] + [click(6, "#back"), click(7)],
             restoreAfter=7, expected=click(7)["expected"]),
        dict(name="终态回退到外层待返回", steps=[click(12, "#runAll"), click(11, "#back")],
             restoreAfter=1, expected=click(11)["expected"]),
        dict(name="带草稿复位", steps=steps[:5] + [dict(action="fill", selector="#cmd", value="6"),
             reset, click(1)], expected=click(1)["expected"]),
    ]
    for n, count, value in [(0, 3, 0), (6, 21, 21), (7, 1, None)]:
        valid = value is not None
        expected = dict(index=count, input_value=n if valid else 3, call_stack=[], current=None,
                        phase="done" if valid else "idle", done=valid, finished=valid, pending=None,
                        last_return=value, last_return_from=n if valid else None,
                        reason="" if valid else "parameter_out_of_range")
        suite.append(dict(name=f"输入边界{n}", steps=[dict(action="fill", selector="#cmd", value=str(n)),
                     dict(action="click", selector="#runAll" if valid else "#next", expected=expected)],
                     expected=expected))
    return suite


async def evaluate(agent, directory, completion):
    req = request_for(agent, {"title": "递归调用与返回"})
    req.instruction = TASK
    req.slot.update(state_schema="lesson.recursion.v1", acceptance=[dict(id="a", check="逐步区分弹栈与消费")])
    return await evaluate_suite(agent, directory, completion, req, cases())


def fixture(fault):
    code = SPLIT
    if fault:
        code = code.replace("s.last_return_from=stack.pop()", "s.last_return_from=stack.pop();if(s.last_return_from===1)s.last_return_from=0")
    html = "@playTrace:batch\n" + PANEL.replace("算法", code).replace(
        "额外按钮", '<button id="runAll">完成</button>').replace("advance 3", "3").replace(
        "return document.querySelector", "return 'advance '+document.querySelector").replace(
        "s.inputs.at(-1)??'3'", "String(s.input_value)")
    fields = {key: dict(kind="number", nullable=True, meaning="递归数值")
              for key in ("current", "pending", "last_return", "last_return_from")}
    for key, kind in (("input_value", "number"), ("phase", "string"), ("reason", "string"),
                      ("index", "number"), ("finished", "boolean"), ("done", "boolean")):
        fields[key] = dict(kind=kind, meaning="当前状态")
    fields.update(inputs=dict(kind="array", item_kind="string", meaning="历史"),
                  call_stack=dict(kind="array", item_kind="number", meaning="调用栈"))
    return dict(title="求和", html=html, snapshot_fields=fields)


def test_process(agent, tmp_path):
    for fault in (False, True):
        folder = tmp_path / str(fault)
        folder.mkdir()
        rows = asyncio.run(evaluate(agent, folder, answer(fixture(fault))))
        report = json.loads((folder / "check.json").read_bytes())
        assert rows, report
        if fault:
            main = [r for r in rows if r["name"] == cases()[0]["name"]]
            assert len(main) == 4
            for row in main:
                assert [(m["index"], m["key"]) for m in row["mismatches"]] == [
                    (8, "last_return_from"), (9, "last_return_from")]
            assert report["passed"] == 24
        else:
            assert report["passed"] == 28, [(r["name"], r["mismatches"]) for r in rows if not r["ok"]][:3]
