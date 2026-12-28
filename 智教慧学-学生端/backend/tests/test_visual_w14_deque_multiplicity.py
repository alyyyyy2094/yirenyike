"""追加独立反例，区分同值剩余份数与简单的存在性判断。"""
import asyncio

from app.services import visual_pipeline as pipeline
from test_visual_w14_action_buttons import DEQUE, click, fill, page


def cases():
    def state(items, index, reason=""):
        return dict(items=list(items), size=len(items), last_result="B", index=index, reason=reason)

    two = [fill("B"), click("do_push_front"), fill("B"), click("do_push_rear"),
           click("do_pop_front", **state("BCB", 3))]
    three = two + [fill("B"), click("do_push_front", **state("BBCB", 4))]
    refused = three + [fill("Z"), click("do_push_rear", **state("BBCB", 5, "capacity_full"))]
    return [
        dict(name="仍有两份", steps=two, expected=state("BCB", 3), restoreAfter=5),
        dict(name="放回增至三份", steps=three, expected=state("BBCB", 4), restoreAfter=5),
        dict(name="满拒仍有三份", steps=refused, expected=state("BBCB", 5, "capacity_full"), restoreAfter=7),
        dict(name="仅撤销满拒", steps=refused + [click("back")], expected=state("BBCB", 4), restoreAfter=9),
        dict(name="再撤销放回", steps=refused + [click("back"), click("back")],
             expected=state("BCB", 3), restoreAfter=9),
    ]


def test_counts_and_undo():
    html = page(DEQUE, dict(push_front="首插", push_rear="尾插", pop_front="首删"))
    suite = cases()
    assert [c["expected"]["items"].count(c["expected"]["last_result"]) for c in suite] == [2, 3, 3, 3, 2]
    rows = asyncio.run(pipeline.inspect_browser(html, suite))
    assert len(rows) == 20 and all(row["matched"] and row["ok"] for row in rows)
