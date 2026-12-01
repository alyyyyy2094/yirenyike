"""路由短 TTL 缓存：键、过期和容量边界。"""
import unittest

from learning_agent.capability_router import RouteCapabilityInput
from learning_agent.route_cache import RouteCache


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class RouteCacheTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.cache = RouteCache(ttl_seconds=10, max_entries=2, clock=self.clock)

    def inputs(self, **overrides):
        return RouteCapabilityInput(**{
            "student_id": "101", "course_id": 10, "message": "带我做一道 BFS 题",
            **overrides,
        })

    def test_key_excludes_student_id_but_keeps_route_context(self):
        first = self.cache.key(self.inputs(student_id="101"))
        second = self.cache.key(self.inputs(student_id="202"))
        changed = self.cache.key(self.inputs(message="换一道"))
        self.assertEqual(first, second)
        self.assertNotEqual(first, changed)

    def test_ttl_expiry_and_value_copy(self):
        value = {"capability": "practice", "matched_rules": ["practice_guided_request"]}
        self.cache.put(self.inputs(), value)
        value["capability"] = "tutor"
        hit = self.cache.get(self.inputs())
        self.assertEqual(hit["capability"], "practice")
        hit["capability"] = "demo"
        self.assertEqual(self.cache.get(self.inputs())["capability"], "practice")
        self.clock.now = 10.0
        self.assertIsNone(self.cache.get(self.inputs()))

    def test_lru_evicts_oldest_and_ttl_zero_is_disabled(self):
        self.cache.put(self.inputs(message="a"), {"capability": "tutor"})
        self.cache.put(self.inputs(message="b"), {"capability": "practice"})
        self.cache.put(self.inputs(message="c"), {"capability": "demo"})
        self.assertIsNone(self.cache.get(self.inputs(message="a")))
        self.assertIsNotNone(self.cache.get(self.inputs(message="b")))
        disabled = RouteCache(ttl_seconds=0, clock=self.clock)
        disabled.put(self.inputs(), {"capability": "tutor"})
        self.assertIsNone(disabled.get(self.inputs()))


if __name__ == "__main__":
    unittest.main()
