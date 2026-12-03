"""方法注册表一致性：名称/capability/规则/锚点不再各写一份方法 ID。"""
from __future__ import annotations

import unittest

from app.services.learning_goal_focus import METHOD_NAMES as FOCUS_NAMES
from app.services.learning_memory_anchors import METHOD_LABELS
from app.services.learning_method_coverage import METHOD_NAMES as COVERAGE_NAMES
from app.services.learning_method_visuals import METHOD_NAMES as VISUAL_NAMES
from app.services.learning_methods.registry import (
    METHOD_BY_ID,
    METHOD_CAPABILITIES,
    METHOD_NAMES,
    METHODS,
    READING_ONLY_METHODS,
)
from app.services.learning_section_rules import METHOD_RULES


class MethodRegistryConsistencyTests(unittest.TestCase):
    def test_public_imports_derive_from_registry(self):
        self.assertIs(FOCUS_NAMES, METHOD_NAMES)
        self.assertIs(COVERAGE_NAMES, METHOD_NAMES)
        self.assertIs(VISUAL_NAMES, METHOD_NAMES)

    def test_specs_and_method_map_match(self):
        self.assertEqual(len(METHODS), len(METHOD_NAMES))
        self.assertEqual(set(METHOD_BY_ID), set(METHOD_NAMES))
        for spec in METHODS:
            self.assertEqual(spec.label, METHOD_NAMES[spec.method_id])
            self.assertEqual(spec.reading_only, spec.method_id in READING_ONLY_METHODS)
            self.assertEqual(spec.capability_id, METHOD_CAPABILITIES.get(spec.method_id))

    def test_rule_and_anchor_ids_are_known_methods(self):
        self.assertTrue(set(METHOD_RULES).issubset(METHOD_NAMES))
        self.assertFalse(
            set(METHOD_LABELS) - set(METHOD_NAMES)
            - {"forest_traversal", "bfs_shortest_path", "circular_queue", "hash_probe", "kmp_next"}
        )

    def test_only_documented_methods_lack_section_capability(self):
        missing = {method for method in METHOD_NAMES if method not in METHOD_CAPABILITIES}
        self.assertEqual(missing, {"dfs", "dijkstra"})
