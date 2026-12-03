import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "archive"))

from check_learning_goal_spans import (
    annotate_expected, build_inputs, build_passages, by_id, fill, load_sections, parse_labels,
    read_json, resolve, span_packet, split_goal,
)


class GoalSpanToolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        catalog = read_json("learning_goal_fact_catalog.json")
        cls.vocab = {k: catalog[k] for k in ("methods", "dimensions")}
        cls.facts = by_id(catalog["facts"])
        cls.passages = build_passages(load_sections())
        goals = read_json("learning_goal_span_cases.json")["goals"]
        cls.inputs = build_inputs(goals, catalog, cls.facts, cls.passages)
        cls.pieces = {key: split_goal(item) for key, item in cls.inputs.items()}
        cls.roles = annotate_expected(goals, cls.pieces)

    def ref(self, key, phrase):
        refs = [r for r, p in self.pieces[key].items() if phrase in p["text"]]
        self.assertEqual(len(refs), 1)
        return refs[0]

    def check(self, key, method, action, goal, *conditions):
        goal_ref = self.ref(key, goal)
        labels = self.roles[key] | {goal_ref: "goal"}
        decision = {"status": "intent", "method": method, "action": action,
                    "goal_ref": goal_ref, "conditions": list(conditions)}
        filled, error = fill(decision, self.pieces[key], labels)
        if error:
            return None, error
        return resolve(filled, self.inputs[key], self.vocab, self.facts, self.passages), None

    def test_clause_offsets_recover_original_without_generated_punctuation(self):
        item = {"id": "test", "text": "　条件从零开始，  求出地址。\n说明原因。"}
        pieces = list(split_goal(item).values())
        self.assertEqual([p["text"] for p in pieces], ["条件从零开始", "求出地址", "说明原因"])
        for p in pieces:
            self.assertEqual(item["text"][p["start"]:p["end"]], p["text"])
        packet = span_packet(["S01"], self.pieces)
        self.assertEqual(set(packet), {"goals"})
        self.assertTrue(all(set(p) == {"ref", "text"} for p in packet["goals"][0]["spans"]))

    def test_confirmed_condition_binds_while_rejected_option_cannot_be_reused(self):
        key = "S01"
        condition = {"dimension": "queue_rule", "state": "set",
                     "links": [{"ref": self.ref(key, "保留一个空槽"), "value": "reserved"}]}
        final, error = self.check(key, "queue_full", "trace", "想手推", condition)
        self.assertIsNone(error)
        self.assertEqual((final["status"], final["fact"]), ("ready_for_intent_review", "F03"))
        self.assertFalse(final["can_start"] or final["can_practice"] or final["can_verify"])
        condition["links"] = [{"ref": self.ref(key, "版本不采用"), "value": "counted"}]
        self.assertEqual(self.check(key, "queue_full", "trace", "想手推", condition), (None, "role"))

    def test_cross_case_reference_is_rejected_in_both_steps(self):
        foreign = self.ref("S01", "保留一个空槽")
        self.assertIsNone(parse_labels({"id": "S02", "labels": [{"ref": foreign, "role": "set"}]}, self.pieces["S02"]))
        condition = {"dimension": "queue_rule", "state": "set", "links": [{"ref": foreign, "value": "reserved"}]}
        self.assertEqual(self.check("S02", "queue_full", "trace", "我要手推", condition), (None, "foreign_ref"))

    def test_unselected_options_cannot_be_filled_in_as_a_choice_by_the_system(self):
        key = "S02"
        options = [{"ref": self.ref(key, "一个保留空槽"), "value": "reserved"},
                   {"ref": self.ref(key, "独立的计数变量"), "value": "counted"}]
        condition = {"dimension": "queue_rule", "state": "choice", "links": options}
        final, error = self.check(key, "queue_full", "trace", "我要手推", condition)
        self.assertIsNone(error)
        self.assertEqual((final["status"], final["dimension"]), ("clarify", "queue_rule"))
        self.assertEqual({o["value"] for o in final["options"]}, {"reserved", "counted"})
        self.assertNotIn("fact", final)
        condition.update(state="set", links=options[:1])
        self.assertEqual(self.check(key, "queue_full", "trace", "我要手推", condition), (None, "role"))

    def test_missing_condition_and_unlisted_goal_remain_distinct(self):
        key = "S08"
        condition = {"dimension": "tree_order", "state": "missing",
                     "links": [{"ref": self.ref(key, "没抄下来"), "value": "unspecified"}]}
        final, error = self.check(key, "thread_successor", "trace", "我要手推", condition)
        self.assertIsNone(error)
        self.assertEqual((final["status"], final["dimension"], final["options"]), ("clarify", "tree_order", []))
        final, error = self.check("S11", "unlisted", "trace", "手推把末尾元素")
        self.assertIsNone(error)
        self.assertEqual((final["status"], final["reason"]), ("needs_evidence", "unlisted"))
        self.assertEqual(final["goal"], self.inputs["S11"]["text"])


if __name__ == "__main__":
    unittest.main()
