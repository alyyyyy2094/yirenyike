"""后端可信边唯一口径：新图、旧图兜底、证据与复核门禁。"""
import unittest

from app.services.kg_relations import (
    BACKBONE_LAYER,
    FACT_LAYER,
    PEDAGOGY_LAYER,
    UNKNOWN_LAYER,
    edge_layer_of,
    evidence_of,
    is_soft_prerequisite_edge,
    is_trusted_prerequisite_edge,
    prerequisite_endpoints,
)


def _edge(**overrides):
    base = {
        "source": "a",
        "target": "b",
        "relationship_name": "依赖",
        "layer": "fact",
        "review_status": "reviewed",
        "evidence_text": "教材原文证据",
        "confidence": "high",
    }
    base.update(overrides)
    return base


class KgRelationsTests(unittest.TestCase):
    def test_full_new_edge_is_trusted(self):
        self.assertTrue(is_trusted_prerequisite_edge(_edge()))

    def test_legacy_edge_without_layer_is_trusted_by_evidence_and_review(self):
        edge = _edge()
        edge.pop("layer")
        self.assertEqual(edge_layer_of(edge), FACT_LAYER)
        self.assertTrue(is_trusted_prerequisite_edge(edge))

    def test_legacy_edge_without_evidence_stays_pedagogy(self):
        edge = _edge(evidence_text="")
        edge.pop("layer")
        self.assertEqual(edge_layer_of(edge), PEDAGOGY_LAYER)
        self.assertFalse(is_trusted_prerequisite_edge(edge))

    def test_explicit_pedagogy_is_not_trusted(self):
        edge = _edge(layer="pedagogy")
        self.assertEqual(edge_layer_of(edge), PEDAGOGY_LAYER)
        self.assertFalse(is_trusted_prerequisite_edge(edge))

    def test_unreviewed_edge_is_not_trusted(self):
        self.assertFalse(is_trusted_prerequisite_edge(_edge(review_status="draft")))

    def test_low_confidence_is_not_trusted(self):
        self.assertFalse(is_trusted_prerequisite_edge(_edge(confidence="low")))

    def test_missing_confidence_is_allowed(self):
        edge = _edge()
        edge.pop("confidence")
        self.assertTrue(is_trusted_prerequisite_edge(edge))

    def test_self_loop_is_not_trusted(self):
        self.assertFalse(is_trusted_prerequisite_edge(_edge(source="a", target="a")))

    def test_premise_relation_is_accepted(self):
        self.assertTrue(is_trusted_prerequisite_edge(_edge(relationship_name="前提")))

    def test_non_prerequisite_relation_is_rejected(self):
        self.assertFalse(is_trusted_prerequisite_edge(_edge(relationship_name="使用")))

    def test_evidence_variants(self):
        self.assertEqual(evidence_of({"source_chunk_id": "chunk-1"}), "chunk-1")
        self.assertEqual(evidence_of({"evidence": ["第一段", "第二段"]}), "第一段 第二段")
        self.assertEqual(evidence_of({"evidence": {"quote": "原文"}}), "原文")
        self.assertEqual(evidence_of({}), "")

    def test_layer_of_backbone_and_unknown(self):
        self.assertEqual(edge_layer_of({"relationship_name": "包含"}), BACKBONE_LAYER)
        self.assertEqual(edge_layer_of({"relationship_name": "未知关系"}), UNKNOWN_LAYER)

    def test_hard_edge_endpoints_keep_direction(self):
        self.assertEqual(prerequisite_endpoints(_edge(relationship_name="依赖")), ("b", "a", "hard"))
        self.assertEqual(prerequisite_endpoints(_edge(relationship_name="前提")), ("b", "a", "hard"))

    def test_soft_usage_edge_is_soft_prerequisite_with_reversed_direction(self):
        edge = _edge(relationship_name="使用")
        self.assertFalse(is_trusted_prerequisite_edge(edge))
        self.assertTrue(is_soft_prerequisite_edge(edge))
        self.assertEqual(prerequisite_endpoints(edge), ("a", "b", "soft"))

    def test_soft_base_edge_is_soft_prerequisite_with_reversed_direction(self):
        edge = _edge(relationship_name="基于")
        self.assertTrue(is_soft_prerequisite_edge(edge))
        self.assertEqual(prerequisite_endpoints(edge), ("a", "b", "soft"))

    def test_soft_edge_requires_fact_review_evidence_and_confidence(self):
        self.assertFalse(is_soft_prerequisite_edge(_edge(relationship_name="使用", layer="pedagogy")))
        self.assertFalse(is_soft_prerequisite_edge(_edge(relationship_name="使用", review_status="draft")))
        self.assertFalse(is_soft_prerequisite_edge(_edge(relationship_name="使用", evidence_text="")))
        self.assertFalse(is_soft_prerequisite_edge(_edge(relationship_name="使用", confidence="low")))
        self.assertFalse(is_soft_prerequisite_edge(_edge(relationship_name="使用", source="a", target="a")))


if __name__ == "__main__":
    unittest.main()
