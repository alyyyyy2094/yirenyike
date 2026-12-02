# -*- coding: utf-8 -*-
"""47 小节 × 10 维工作台能力矩阵与可视化输入口径。"""
from __future__ import annotations

from app.services.learning_checkpoint_coaching import checkpoint_rule_ids
from app.services.learning_visual_inputs import (
    SECTION_INPUT_KINDS,
    section_input_kind,
    section_is_read_only,
)
from app.services.workbench_capability_matrix import DIMENSIONS, build_matrix, to_markdown


def test_visual_input_mapping_covers_47_sections():
    assert len(SECTION_INPUT_KINDS) == 42
    assert sum(1 for code in SECTION_INPUT_KINDS if section_is_read_only(code)) == 0
    # 5 个只读小节来自覆盖清单：1.1/1.2/1.3/1.4/8.8 等概念章节。
    assert section_input_kind("6.3") == "graph_canvas"
    assert section_input_kind("8.3") == "array_editor"
    assert section_input_kind("4.1") == "string_editor"
    assert section_input_kind("1.1") == ""


def test_checkpoint_rule_ids_include_known_rules():
    rules = checkpoint_rule_ids()
    assert "queue.circular_counter.v1" in rules
    assert "section.5.3.inorder.v1" in rules
    assert "section.8.3.v1" in rules
    assert "section.6.5.floyd.v1" in rules


def test_workbench_matrix_has_47_sections_and_ten_dimensions():
    report = build_matrix()
    assert report["summary"]["sections"] == 47
    assert report["summary"]["dimensions"] == 10
    assert [item["id"] for item in report["dimensions"]] == list(DIMENSIONS)
    assert report["summary"]["missing_cells"] == 0
    assert len(report["sections"]) == 47
    for section in report["sections"]:
        assert set(section["dimensions"]) == set(DIMENSIONS)
        for value in section["dimensions"].values():
            assert value["status"] in {"ready", "partial", "missing", "review", "n/a"}
            assert value["reason"]
    markdown = to_markdown(report)
    assert "47 小节 × 10 项能力矩阵" in markdown
    assert "| 1.1 数据结构的基本概念 |" in markdown
    assert "## 逐节矩阵" in markdown


def test_workbench_matrix_keeps_review_queue_separate_from_missing():
    report = build_matrix()
    assert report["summary"]["review_cells"] > 0
    assert all(item["status"] == "review" for item in report["review_queue"])
    assert all(item["status"] in {"missing", "partial"} for item in report["gaps"])


def test_workbench_matrix_consumes_graph_prerequisite_snapshot():
    report = build_matrix()
    assert report["graph_prerequisites"]["mapped_edges"] > 0
    rows = {item["section_code"]: item for item in report["sections"]}
    assert rows["5.2"]["dimensions"]["prerequisite"]["status"] == "review"
    assert rows["5.2"]["graph_prerequisites"]["incoming"] > 0
    # 没有图谱边的概念/比较节仍保留静态先修 partial，不伪造边。
    assert rows["1.2"]["dimensions"]["prerequisite"]["status"] == "partial"


def test_workbench_matrix_consumes_method_level_practice_forms():
    report = build_matrix()
    assert report["method_coverage"]["summary"]["trace_ready"] == 44
    rows = {item["section_code"]: item for item in report["sections"]}
    for code in ("4.1", "4.2", "4.3"):
        section = rows[code]
        assert section["dimensions"]["practice"]["status"] == "ready", code
        assert section["interactive"]["practice_forms"], code
        assert section["interactive"]["example_ids"], code
    # 4.1/4.3 的小节级示例把题型从单一单选扩到步骤/填空。
    assert rows["4.1"]["dimensions"]["question_types"]["status"] == "ready"
    assert rows["4.3"]["dimensions"]["question_types"]["status"] == "ready"
