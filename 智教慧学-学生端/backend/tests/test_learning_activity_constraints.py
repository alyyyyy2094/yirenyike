# -*- coding: utf-8 -*-
"""A504：活动组成、已开始前缀与冻结完成策略的统一约束。"""
from __future__ import annotations

import unittest
from types import SimpleNamespace

from fastapi import HTTPException

from app.services.learning_activity_constraints import (
    expected_modes,
    expected_modes_for_run,
    frozen_completion_policy,
    policy_source,
    started_prefix,
    validate_activity_sequence,
    validate_new_plan,
)


class LearningActivityConstraintTests(unittest.TestCase):
    def test_expected_modes_uses_frozen_prefix_and_check_count(self):
        self.assertEqual(expected_modes({"prefix_modes": ["learn", "practice"]}, 2),
                         ["learn", "practice", "independent_check", "independent_check"])
        self.assertEqual(expected_modes({}, 0), ["learn", "practice"])
        self.assertEqual(expected_modes({}, 1, default_prefix=("learn",)), ["learn", "independent_check"])

    def test_expected_modes_for_run_prefers_frozen_policy(self):
        policy = {"prefix_modes": ["learn"], "required_distinct_new_variants": 1}
        run = SimpleNamespace(scope="node:6.3",
                              planning_input={"context": {"completion_policy": policy}})
        self.assertEqual(expected_modes_for_run(run), ["learn", "independent_check"])

    def test_sequence_must_match_order_mode_and_count(self):
        validate_activity_sequence(
            [{"mode": "learn"}, {"mode": "practice"}, {"mode": "independent_check"}],
            ["learn", "practice", "independent_check"], message="活动组成错误",
        )
        for steps in (
            [{"mode": "practice"}, {"mode": "learn"}, {"mode": "independent_check"}],
            [{"mode": "learn"}, {"mode": "practice"}],
            [{"mode": "learn"}, {"mode": "practice"}, {"mode": "independent_check"},
             {"mode": "independent_check"}],
        ):
            with self.assertRaises(HTTPException) as raised:
                validate_activity_sequence(steps, ["learn", "practice", "independent_check"],
                                           message="活动组成错误")
            self.assertEqual(raised.exception.status_code, 409)
            self.assertEqual(raised.exception.detail, "活动组成错误")

    def test_validate_new_plan_uses_run_policy(self):
        run = SimpleNamespace(scope="binary_tree.inorder", planning_input=None)
        self.assertEqual(
            validate_new_plan(run, [{"mode": "learn"}, {"mode": "practice"},
                                    {"mode": "independent_check"}, {"mode": "independent_check"}],
                              message="活动组成错误"),
            ["learn", "practice", "independent_check", "independent_check"],
        )
        with self.assertRaises(HTTPException):
            validate_new_plan(run, [{"mode": "learn"}, {"mode": "practice"}], message="活动组成错误")

    def test_started_prefix_stops_at_first_pending(self):
        activities = [
            SimpleNamespace(position=0, mode="learn", status="completed"),
            SimpleNamespace(position=1, mode="practice", status="in_progress"),
            SimpleNamespace(position=2, mode="independent_check", status="pending"),
            SimpleNamespace(position=3, mode="independent_check", status="pending"),
        ]
        self.assertEqual(started_prefix(activities), ["learn", "practice"])
        self.assertEqual(started_prefix([]), [])
        activities[1].status = "replaced"
        self.assertEqual(started_prefix(activities), ["learn", "practice"])

    def test_frozen_policy_and_source(self):
        policy = {"prefix_modes": ["learn"], "required_distinct_new_variants": 2}
        frozen = SimpleNamespace(scope="node:6.3",
                                 planning_input={"context": {"completion_policy": policy}})
        self.assertEqual(frozen_completion_policy(frozen), policy)
        self.assertEqual(policy_source(frozen), "frozen")

        legacy = SimpleNamespace(
            scope="binary_tree.inorder",
            planning_input={"model_input": {"schema_version": "learning-planning-model.v0.1"}},
        )
        self.assertIsNone(frozen_completion_policy(legacy))
        self.assertEqual(policy_source(legacy), "legacy")

        catalog = SimpleNamespace(scope="binary_tree.inorder", planning_input=None)
        self.assertIsNone(frozen_completion_policy(catalog))
        self.assertEqual(policy_source(catalog), "catalog")


if __name__ == "__main__":
    unittest.main()
