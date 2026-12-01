"""学生卡纯投影：节点、弱点、卡点、复习与提示依赖。"""
import unittest
from datetime import datetime
from types import SimpleNamespace

from app.schemas.learning_weakness import WeaknessItem, WeaknessProfile, WeaknessSummary
from app.services.learning_learner_state import (
    compact_learner_state,
    course_node_names,
    hint_dependence,
    mastery_items,
    review_items,
    stuck_items,
    weakness_items,
)


def _node(name: str, degree: float, *, band: str = "weak", answered: int = 2) -> SimpleNamespace:
    return SimpleNamespace(
        node_name=name, mastery_degree=degree, mastery_band=band,
        mastery_label={"weak": "薄弱", "solid": "基本掌握"}.get(band, band),
        answered=answered, correct=max(0, answered - 1),
        accuracy=(answered - 1) / answered if answered else None,
        last_answered_at=None,
    )


def _section(uid: str, name: str, *, weak=(), strong=(), nodes=(), stuck=()) -> SimpleNamespace:
    return SimpleNamespace(
        section_uid=uid, section_name=name,
        evidence=SimpleNamespace(
            weak_nodes=list(weak), strong_nodes=list(strong), nodes=list(nodes),
            refs=[f"section:{uid}"], evidence_strength="medium",
            stuck_items=list(stuck),
        ),
    )


def _status(*sections) -> SimpleNamespace:
    return SimpleNamespace(chapters=[SimpleNamespace(sections=list(sections))])


class LearnerStateProjectionTests(unittest.TestCase):
    def test_mastery_items_dedupe_and_sort(self):
        status = _status(
            _section("s1", "6.3 图的遍历", weak=[_node("BFS", 1.0), _node("DFS", 2.0)]),
            _section("s2", "3.3 循环队列", weak=[_node("BFS", 0.5)], strong=[_node("队列", 4.5, band="solid")]),
        )
        weak, strong = mastery_items(status)
        self.assertEqual(weak[0].node_name, "BFS")
        self.assertEqual(weak[0].mastery_degree, 0.5)
        self.assertEqual(weak[0].belief, 0.1)
        self.assertEqual(strong[0].node_name, "队列")
        self.assertEqual(strong[0].mastery_band, "solid")

    def test_weakness_items_keep_active_and_pending_only(self):
        profile = WeaknessProfile(
            course_id=1, captured_at=datetime(2026, 11, 26, 12, 0), evidence_version="ev",
            summary=WeaknessSummary(active=1, pending=1, resolved=1),
            weaknesses=[
                WeaknessItem(weakness_id="w1", status="active", claim="BFS 入队标记",
                             section_uid="s1", section_name="6.3 图的遍历",
                             first_seen=datetime(2026, 11, 20, 9, 0),
                             last_seen=datetime(2026, 11, 25, 10, 0)),
                WeaknessItem(weakness_id="w2", status="pending", claim="DFS 访问顺序",
                             section_uid="s1", section_name="6.3 图的遍历"),
                WeaknessItem(weakness_id="w3", status="resolved", claim="已解决",
                             section_uid="s2", section_name="3.3 循环队列"),
            ],
        )
        items = weakness_items(profile)
        self.assertEqual([item.weakness_id for item in items], ["w1", "w2"])
        self.assertEqual(items[0].first_seen, datetime(2026, 11, 20, 9, 0))
        self.assertEqual(items[0].last_seen, datetime(2026, 11, 25, 10, 0))

    def test_stuck_items_and_course_nodes(self):
        stuck = SimpleNamespace(id="stuck:1", title="入队后忘了标记", detail="开放卡点")
        status = _status(_section("s1", "6.3 图的遍历", nodes=[_node("BFS", 1.0)], stuck=[stuck]))
        self.assertEqual(stuck_items(status)[0].description, "入队后忘了标记")
        self.assertIn("BFS", course_node_names(status))

    def test_review_items_are_filtered_to_course_nodes(self):
        now = datetime(2026, 11, 26, 12, 0)
        payload = {"items": [
            {"id": 1, "target_type": "node", "kg_node_name": "BFS", "due_date": now,
             "overdue_days": 2, "reps": 2, "interval_days": 6, "ease_factor": 2.5},
            {"id": 2, "target_type": "node", "kg_node_name": "别的课程", "due_date": now,
             "overdue_days": 1, "reps": 1, "interval_days": 1, "ease_factor": 2.5},
        ]}
        items = review_items(payload, {"BFS"})
        self.assertEqual([item.id for item in items], [1])
        self.assertEqual(items[0].overdue_days, 2)

    def test_hint_dependence_rate(self):
        item = hint_dependence(10, 3, 30)
        self.assertEqual(item.total_attempts, 10)
        self.assertEqual(item.assisted_attempts, 3)
        self.assertEqual(item.assisted_rate, 0.3)
        self.assertIsNone(hint_dependence(0, 0, 30).assisted_rate)

    def test_compact_card_keeps_only_decision_fields(self):
        from app.schemas.learning_personalization import LearnerStateSnapshot
        snapshot = LearnerStateSnapshot(
            course_id=1, course_name="数据结构", captured_at=datetime(2026, 11, 26, 12, 0),
            evidence_version="ev", review_due_total=2,
            weak_nodes=[{
                "node_name": "BFS", "section_uid": "s1", "section_name": "6.3 图的遍历",
                "belief": 0.2, "uncertainty": 0.2, "mastery_degree": 1.0,
                "mastery_band": "weak", "mastery_label": "薄弱", "answered": 2, "correct": 0,
            }],
            weaknesses=[{
                "weakness_id": "w1", "status": "active", "claim": "BFS 入队标记",
                "section_uid": "s1", "section_name": "6.3 图的遍历", "next_probe": "先练一次",
            }],
        )
        card = compact_learner_state(snapshot)
        self.assertEqual(card["weak_nodes"][0]["node_name"], "BFS")
        self.assertEqual(card["weaknesses"][0]["claim"], "BFS 入队标记")
        self.assertEqual(card["review_due_total"], 2)
        self.assertNotIn("evidence_refs", card["weak_nodes"][0])


if __name__ == "__main__":
    unittest.main()
