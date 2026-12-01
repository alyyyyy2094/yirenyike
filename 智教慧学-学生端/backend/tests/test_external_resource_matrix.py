# -*- coding: utf-8 -*-
"""外部阅读/练习来源逐节覆盖与许可矩阵。"""
from __future__ import annotations

from app.services.external_resource_matrix import build_report, to_markdown


def test_external_resource_matrix_covers_47_sections():
    report = build_report()
    summary = report["summary"]
    assert summary["sections"] == 47
    assert summary["ready"] + summary["partial"] + summary["missing"] == 47
    assert summary["missing"] == 0
    assert summary["sources"] > 20
    for section in report["sections"]:
        assert section["section_code"]
        assert section["status"] in {"ready", "partial", "missing"}
        assert isinstance(section["publishers"], list)
        assert isinstance(section["languages"], list)
        assert isinstance(section["gaps"], list)
        assert isinstance(section["license_gaps"], list)


def test_external_resource_matrix_marks_chapter4_exercise_gaps():
    report = build_report()
    rows = {row["section_code"]: row for row in report["sections"]}
    for code in ("4.1", "4.2", "4.3"):
        assert rows[code]["status"] == "partial"
        assert "没有已登记的练习入口" in rows[code]["gaps"]
    assert rows["4.1"]["section_specific_readings"] >= 2
    assert rows["4.2"]["section_specific_readings"] == 0
    assert rows["4.3"]["publisher_count"] == 1


def test_external_matrix_separates_link_coverage_from_teaching_readiness():
    report = build_report()
    summary = report["summary"]
    assert summary["teaching_ready"] == 2
    assert summary["zero_approved_sections"] == 45
    assert summary["projected_sources"] == 59
    assert summary["unprojected_sources"] == []
    rows = {row["section_code"]: row for row in report["sections"]}
    assert rows["3.3"]["teaching_ready"] is True
    assert rows["6.3"]["teaching_ready"] is True
    assert rows["5.3"]["teaching_ready"] is False


def test_external_resource_markdown_has_license_matrix():
    report = build_report()
    text = to_markdown(report)
    assert "外部阅读与练习来源逐节许可矩阵" in text
    assert "## 逐节覆盖" in text
    assert "## 来源许可" in text
    assert "link_only" in text
    assert "| 4.1 串 |" in text
