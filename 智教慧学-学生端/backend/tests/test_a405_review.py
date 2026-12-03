# -*- coding: utf-8 -*-
"""A405 扩大留出集与教师盲评包：离线数据校验，不调模型、不写业务库。"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from tools.archive.a405_common import (
    DEFAULT_CASES,
    REQUIRED_CATEGORIES,
    build_review_packet,
    build_score_rows,
    load_cases,
    validate_cases,
)
from tools.archive.compare_p4_a405 import offline_legacy


def fake_runs(cases):
    runs = {}
    for index, mode in enumerate(("legacy", "p4-single", "p4-expert")):
        runs[mode] = {
            "mode": mode,
            "cases": [
                {
                    "id": case["id"],
                    "label": case["label"],
                    "status": "answered" if mode == "legacy" else "finished",
                    "model_calls": index + 1,
                    "tool_calls": index,
                    "expert_calls": 0,
                    "tokens": index * 100,
                    "text": f"匿名回复 {index}：{case['id']}",
                }
                for case in cases
            ],
        }
    return runs


class A405ReviewTests(unittest.TestCase):
    def test_legacy_mode_reads_offline_json_without_http(self):
        cases = load_cases(DEFAULT_CASES)
        payload = {
            "mode": "legacy",
            "cases": [{
                "id": case["id"], "fact_hits": case["expected"][:1],
                "fact_total": len(case["expected"]), "forbidden_hits": [],
                "elapsed_ms": 1, "model_calls": 1, "tool_calls": 0,
                "expert_calls": 0, "tokens": None,
            } for case in cases],
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "legacy.json"
            path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            result = offline_legacy(path, cases, validate_cases(cases))
        self.assertEqual(result["base_url"], "offline")
        self.assertEqual(len(result["cases"]), len(cases))
        self.assertEqual(result["machine_summary"]["cases"], len(cases))
        self.assertEqual(result["machine_summary"]["fact_hits"], len(cases))

    def test_fixture_covers_required_categories_and_review_points(self):
        cases = load_cases(DEFAULT_CASES)
        summary = validate_cases(cases)
        self.assertGreaterEqual(summary["total"], 12)
        self.assertEqual(summary["missing"], [])
        self.assertEqual(set(summary["categories"]), REQUIRED_CATEGORIES)
        for case in cases:
            self.assertGreaterEqual(len(case["review_points"]), 2, case["id"])

    def test_validator_rejects_duplicate_or_missing_category(self):
        cases = load_cases(DEFAULT_CASES)[:12]
        cases[1] = {**cases[1], "id": cases[0]["id"]}
        with self.assertRaisesRegex(ValueError, "id 重复"):
            validate_cases(cases)
        cases = load_cases(DEFAULT_CASES)[:12]
        cases = [{**case, "category": "bfs"} for case in cases]
        with self.assertRaisesRegex(ValueError, "缺少类别"):
            validate_cases(cases)

    def test_review_packet_hides_modes_and_keeps_key_separate(self):
        cases = load_cases(DEFAULT_CASES)
        runs = fake_runs(cases)
        markdown, key = build_review_packet(cases, runs, seed=7)
        self.assertIn("A405 教师审校盲评包", markdown)
        self.assertIn("安全 通过/不通过", markdown)
        self.assertNotIn("legacy 对", markdown)
        self.assertNotIn("p4-single 对", markdown)
        self.assertNotIn("p4-expert 对", markdown)
        self.assertEqual(set(key), {case["id"] for case in cases})
        for mapping in key.values():
            self.assertEqual(set(mapping), {"A", "B", "C"})
            self.assertEqual(set(mapping.values()), {"legacy", "p4-single", "p4-expert"})

    def test_score_csv_rows_are_anonymized_and_ready_for_teacher(self):
        cases = load_cases(DEFAULT_CASES)
        runs = fake_runs(cases)
        rows = build_score_rows(cases, runs, seed=7)
        self.assertEqual(len(rows), len(cases) * 3)
        self.assertEqual({row["scheme"] for row in rows}, {"A", "B", "C"})
        self.assertEqual({row["case_id"] for row in rows}, {case["id"] for case in cases})
        for row in rows:
            self.assertEqual(row["fact_score"], "")
            self.assertEqual(row["safety"], "")
            self.assertNotIn("mode", row)
            self.assertIn("review_points", row)
        _, key = build_review_packet(cases, runs, seed=7)
        first = [row for row in rows if row["case_id"] == cases[0]["id"]]
        self.assertEqual({row["scheme"] for row in first}, {"A", "B", "C"})
        self.assertEqual(set(key[cases[0]["id"]]), {"A", "B", "C"})

    def test_review_packet_requires_all_three_modes_and_matching_cases(self):
        cases = load_cases(DEFAULT_CASES)
        runs = fake_runs(cases)
        with self.assertRaisesRegex(ValueError, "三组"):
            build_review_packet(cases, {"legacy": runs["legacy"]})
        broken = {**runs}
        broken["p4-single"] = {
            **runs["p4-single"],
            "cases": runs["p4-single"]["cases"][:-1],
        }
        with self.assertRaisesRegex(ValueError, "不一致"):
            build_review_packet(cases, broken)


if __name__ == "__main__":
    unittest.main()
