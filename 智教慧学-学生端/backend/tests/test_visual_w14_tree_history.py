"""对冻结六例以外的历史操作追加复验。页面只进入无网浏览器。"""
import asyncio

from app.services import visual_pipeline as pipeline
from test_visual_w14_product_recovery import sample
from test_visual_w14_tree_loop import click, fill


def state(pre, ino, post, index, last=None, reason=""):
    return dict(preorder=list(pre), inorder=list(ino), postorder=list(post),
                node_count=len(pre), index=index, last_deleted=last, reason=reason)


def cases():
    initial = state("ABDC", "DBAC", "DBCA", 0)
    removed = state("ABC", "BAC", "BCA", 1, "D")
    delete = [fill("D"), click("do_delete_leaf", **removed)]
    undo = delete + [click("back", **initial)]
    return [
        dict(name="恢复后撤销删除", steps=undo, restoreAfter=2, expected=initial),
        dict(name="撤销后分支", steps=undo + [fill("B right X"), click("do_insert_child")],
             restoreAfter=3, expected=state("ABDXC", "DBXAC", "DXBCA", 1)),
        dict(name="连续删除后复位", steps=delete + [fill("B"), click("do_delete_leaf",
             **state("AC", "AC", "CA", 2, "B")), click("reset")], restoreAfter=4, expected=initial),
        dict(name="同名重新插入", steps=delete + [fill("C right D"), click("do_insert_child")],
             restoreAfter=2, expected=state("ABCD", "BACD", "BDCA", 2, "D")),
        dict(name="删除后拒绝再撤销", steps=delete + [fill("A"), click("do_delete_leaf",
             **state("ABC", "BAC", "BCA", 2, "D", "delete_root_rejected")), click("back")],
             restoreAfter=4, expected=removed),
    ]


async def inspect(html):
    bundled = pipeline.bundle_trace(html)
    pipeline.check_html(bundled)
    return await pipeline.inspect_browser(bundled, cases())


def test_history():
    page, _ = sample(tree=True)
    rows = asyncio.run(inspect(page["html"]))
    assert len(rows) == 20
    assert all(row["matched"] and not row["mismatches"] for row in rows)



def teaching_cases():
    # 一例公开，另两例检查换字母和拒绝操作，避免只针对公开样本。
    return [cases()[3],
            dict(name="换字母重新插入", steps=[fill("C"), click("do_delete_leaf"),
                 fill("B right C"), click("do_insert_child")], restoreAfter=2,
                 expected=state("ABDC", "DBCA", "DCBA", 2, "C")),
            dict(name="最近一次操作被拒绝", steps=[fill("D"), click("do_delete_leaf"),
                 fill("A"), click("do_delete_leaf")], restoreAfter=2,
                 expected=state("ABC", "BAC", "BCA", 2, "D", "delete_root_rejected"))]


def teaching_flags(row):
    # 只检测已观察到的提示矛盾。其他措辞仍须复核，不能由关键词缺失宣告成功。
    text = row["layout"]["text"]
    name = row["name"]
    case = next(c for c in teaching_cases() if c["name"] == name)
    label = case["expected"]["last_deleted"]
    present = label in case["expected"]["preorder"]
    return dict(name=name, width=row["width"], passed=row["ok"] and row["matched"],
                stale=present and ("已移出三序" in text or "已不在当前三序中" in text),
                misleading_back="点“回退”可查看删除前的结果" in text)


def repair_messages(html, task):
    import json
    from test_visual_w14_tree_loop import repair

    steps = teaching_cases()[0]["steps"]
    feedback = dict(steps=steps, restoreAfter=2,
                    observed="当前三序均含 D，界面却称最近删除的 D 已移出三序，且回退一步就能查看删除前结果。",
                    expected="说明最近删除与当前状态的区别。若字母回到树中应明确说明。回退仅撤销一步，提示须准确。")
    items = repair(html, feedback)
    items[0]["content"] += "仅修改 render 内教学提示，保留算法、状态、操作和三序展示。"
    items[1]["content"] = json.dumps(dict(task=task, html=html, feedback=feedback), ensure_ascii=False)
    return items


def test_teaching():
    examples = teaching_cases()
    before = dict(name=examples[0]["name"], width=360, ok=True, matched=True,
                  layout=dict(text="最近删除 D（已移出三序）点“回退”可查看删除前的结果。"))
    assert teaching_flags(before)["stale"] and teaching_flags(before)["misleading_back"]
    assert not teaching_flags(dict(before, name=examples[-1]["name"]))["stale"]
    assert not teaching_flags(dict(before, layout=dict(text="最近删除 D，当前树中已有 D")))["stale"]
    output = str(repair_messages("原件", "合成题"))
    assert "C right D" in output and "B right C" not in output
