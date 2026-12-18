"""M4 覆盖：44 个 trace_ready 方法的先修路径与探针、232 知识点探针映射。"""
import json
import unittest
from pathlib import Path

from app.services.learning_method_coverage import build_method_coverage
from app.services.prerequisite_probe import (
    PROBE_TOPICS,
    descriptor_for,
    descriptors,
    select_probe,
)

_SERVICE_DIR = Path(__file__).resolve().parents[1] / "app" / "services"
_COVERAGE = json.loads((_SERVICE_DIR / "learning_prerequisite_coverage.json").read_text(encoding="utf-8"))
_PROBE_TOPICS = json.loads((_SERVICE_DIR / "learning_prerequisite_probe_topics.json").read_text(encoding="utf-8"))


class PrerequisiteM4CoverageTests(unittest.TestCase):
    def test_probe_topics_cover_all_302_knowledge_nodes_and_generate_questions(self):
        topics = _PROBE_TOPICS["topics"]
        self.assertEqual(len(topics), 302)
        self.assertGreaterEqual(len(PROBE_TOPICS), 17)
        merged = descriptors()
        for name, spec in topics.items():
            with self.subTest(node=name):
                self.assertIn(name, merged)
                descriptor = descriptor_for(name)
                self.assertIsNotNone(descriptor)
                question = select_probe(name, seen=set())
                self.assertIsNotNone(question, name)
                self.assertTrue(question.key, name)
        # 显式映射仍优先覆盖生成映射。
        self.assertEqual(descriptor_for("图的遍历")["topic_key"], "section:6.3")
        self.assertEqual(descriptor_for("先进先出")["kind"], "queue_fifo")

    def test_all_44_trace_ready_methods_have_path_and_probe(self):
        traceable = {
            row["method"] for row in build_method_coverage()["methods"]
            if row["status"] == "trace_ready"
        }
        self.assertEqual(len(traceable), 44)
        methods = _COVERAGE["methods"]
        self.assertEqual(set(methods), traceable)
        self.assertEqual(_COVERAGE["summary"]["methods"], 44)
        self.assertEqual(_COVERAGE["summary"]["missing_path"], [])
        self.assertEqual(_COVERAGE["summary"]["missing_probe"], [])
        for method, info in methods.items():
            with self.subTest(method=method):
                self.assertTrue(info["node_name"])
                self.assertTrue(info["node_uid"])
                self.assertTrue(info["path"], method)
                self.assertTrue(all(item.get("node_name") for item in info["path"]), method)
                probe_node = info["probe_node"]
                self.assertIsNotNone(descriptor_for(probe_node), method)
                self.assertEqual(descriptor_for(probe_node)["topic_key"], info["probe_topic_key"])
                question = select_probe(probe_node, seen=set())
                self.assertIsNotNone(question, method)

    def test_every_closure_node_in_manifest_is_probe_mapped(self):
        topics = _PROBE_TOPICS["topics"]
        for method, info in _COVERAGE["methods"].items():
            for step in info["path"]:
                with self.subTest(method=method, node=step["node_name"]):
                    self.assertIn(step["node_name"], topics)


if __name__ == "__main__":
    unittest.main()
