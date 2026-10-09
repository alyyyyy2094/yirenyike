"""学习规划结构化计划项（方向五核销）——服务端校验归一化回归"""
from app.agent.learning_plan_agent import LearningPlanAgent


def test_normalize_keeps_only_known_nodes():
    kg = {"链表": 1.0, "栈": 0.5}
    items = LearningPlanAgent._normalize_plan_items([
        {"node": "链表", "target_mastery": 0.75, "actions": [{"type": "practice", "note": "做 5 道链表题"}]},
        {"node": "臆造的知识点", "target_mastery": 0.7},  # 不在掌握度数据中 → 剔除
        {"node": "栈"},  # 缺 target → 默认 0.7；缺 actions → 空列表
        "不是字典",
    ], kg)
    assert [i["node"] for i in items] == ["链表", "栈"]
    assert items[0]["current_mastery"] == 0.2  # 1.0/5，账本实际值覆盖 LLM 输出
    assert items[0]["target_mastery"] == 0.75
    assert items[0]["actions"][0]["note"] == "做 5 道链表题"
    assert items[1]["target_mastery"] == 0.7
    assert items[1]["actions"] == []


def test_normalize_clamps_and_caps():
    kg = {f"节点{i}": 0.0 for i in range(8)}
    raw = [
        {"node": "节点1", "target_mastery": 0.3, "actions": [{"note": "a" * 100}]},  # target 下截、note 截断
        {"node": "节点2", "target_mastery": 2.0},  # target 上截
        *[{"node": f"节点{i}"} for i in range(3, 8)],  # 总数超 5 → 截断
    ]
    items = LearningPlanAgent._normalize_plan_items(raw, kg)
    assert len(items) == 5
    assert items[0]["target_mastery"] == 0.5
    assert items[1]["target_mastery"] == 0.9
    assert len(items[0]["actions"]) == 1
    assert len(items[0]["actions"][0]["note"]) == 60


def test_normalize_invalid_inputs():
    assert LearningPlanAgent._normalize_plan_items(None, {"链表": 1.0}) == []
    assert LearningPlanAgent._normalize_plan_items("abc", {"链表": 1.0}) == []
    # target 非法值 → 默认 0.7
    items = LearningPlanAgent._normalize_plan_items(
        [{"node": "链表", "target_mastery": "高"}], {"链表": 1.0},
    )
    assert items[0]["target_mastery"] == 0.7


def test_candidates_text_sorted_by_mastery():
    text = LearningPlanAgent._plan_candidates_text({"B树": 2.0, "链表": 0.5})
    assert "链表" in text and "B树" in text
    assert text.index("链表") < text.index("B树")  # 掌握度升序，最薄弱在前
    assert "只能从下列名字中选取" in text
    assert LearningPlanAgent._plan_candidates_text(None) == ""
    assert LearningPlanAgent._plan_candidates_text({}) == ""


def test_pending_text():
    pend = LearningPlanAgent._pending_text(["栈", "队列"])
    assert "上期计划未完成" in pend and "栈" in pend and "队列" in pend
    assert LearningPlanAgent._pending_text(None) == ""
    assert LearningPlanAgent._pending_text([]) == ""
