"""不计分误区检查题：来源白名单、固定模板、答案键与去重。"""
import unittest
from unittest.mock import AsyncMock, patch

from app.services.learning_misconception_probe import (
    candidates_from_pack,
    choose_candidate,
    feedback_text,
    grade_probe,
    select_probe,
)


def _pack(*, card_tier="full", link_status="ok", micro_topics=True):
    return {
        "schema_version": "knowledge-pack.v1",
        "status": "ok",
        "current": {
            "node_uid": "u-bfs",
            "node_name": "广度优先搜索",
            "section_uid": "u-sec63",
            "section_code": "6.3",
            "card": {
                "tier": card_tier,
                "summary": "用队列按层扩展",
                "common_errors": ["出队时才标记 visited，导致同一顶点多次入队"],
                "exam_tips": ["手算时写队列变化"],
            },
            "micro_topics": [{
                "id": "bfs.discovery",
                "label": "BFS 入队标记",
                "link_status": link_status,
                "misconceptions": [{
                    "id": "bfs.mark_on_dequeue",
                    "claim": "把“出队”当成标记时机，导致同一顶点重复入队",
                }],
            }] if micro_topics else [],
        },
        "prerequisites": [],
        "neighbors": [],
        "allowed_actions": ["practice"],
        "evidence_refs": [],
    }


class MisconceptionProbeTests(unittest.IsolatedAsyncioTestCase):
    def test_sources_are_whitelisted_by_card_tier_and_link_status(self):
        candidates = candidates_from_pack(_pack())
        self.assertEqual([item.source for item in candidates],
                         ["card_common_error", "micro_topic_misconception"])
        self.assertEqual(candidates[0].item_id, "card:u-bfs:0")
        self.assertEqual(candidates[1].item_id, "bfs.discovery:bfs.mark_on_dequeue")
        # 轻卡或 none 不参与“常见错误”结论；link_status 非 ok 不用误区。
        light = candidates_from_pack(_pack(card_tier="light"))
        self.assertEqual([item.source for item in light], ["micro_topic_misconception"])
        none_card = candidates_from_pack(_pack(card_tier="none", link_status="matched_by_name"))
        self.assertEqual(none_card, [])
        self.assertEqual(candidates_from_pack({"status": "graph_unavailable"}), [])

    def test_fixed_template_and_structured_answer_key(self):
        candidate = candidates_from_pack(_pack())[0]
        payload = candidate.payload()
        self.assertIn(candidate.claim, payload["prompt"])
        self.assertIn("A. 正确", payload["prompt"])
        self.assertIn("B. 错误", payload["prompt"])
        self.assertEqual(payload["key"], "A")
        self.assertFalse(payload["scored"])
        self.assertFalse(payload["recorded_grade"])
        self.assertEqual(grade_probe(payload, "A"), True)
        self.assertEqual(grade_probe(payload, "正确"), True)
        self.assertEqual(grade_probe(payload, "B"), False)
        self.assertEqual(grade_probe(payload, "错误"), False)
        self.assertIsNone(grade_probe(payload, "看不懂"))
        self.assertIsNone(grade_probe(payload, ""))
        self.assertIn("不计分", feedback_text(payload, True))
        self.assertIn("不计分", feedback_text(payload, False))

    def test_choose_candidate_respects_exposure_signatures(self):
        candidates = candidates_from_pack(_pack())
        seen = {candidates[0].signature}
        chosen = choose_candidate(candidates, seen)
        self.assertEqual(chosen, candidates[1])
        self.assertIsNone(choose_candidate(candidates, {item.signature for item in candidates}))

    async def test_select_probe_records_exposure_and_returns_payload(self):
        with patch("app.services.learning_misconception_probe.preview_variant_signatures",
                   new=AsyncMock(return_value=set())), \
             patch("app.services.learning_misconception_probe.record_preview_exposure",
                   new=AsyncMock(return_value=object())) as record:
            selected = await select_probe(None, 67, 1, _pack())
        self.assertIsNotNone(selected)
        candidate, payload = selected
        self.assertEqual(candidate.source, "card_common_error")
        self.assertEqual(payload["key"], "A")
        record.assert_awaited_once()
        self.assertEqual(record.await_args.kwargs["source_kind"], "runtime_preview")
        self.assertEqual(record.await_args.kwargs["variant_signature"], candidate.signature)

    async def test_select_probe_returns_none_when_exposure_unavailable(self):
        with patch("app.services.learning_misconception_probe.preview_variant_signatures",
                   new=AsyncMock(return_value=set())), \
             patch("app.services.learning_misconception_probe.record_preview_exposure",
                   new=AsyncMock(return_value=None)):
            selected = await select_probe(None, 67, 1, _pack())
        self.assertIsNone(selected)


if __name__ == "__main__":
    unittest.main()
