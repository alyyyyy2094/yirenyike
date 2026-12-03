# -*- coding: utf-8 -*-
"""发布前工程自检：矩阵/外部来源/四类夹具合成闸门。"""
from __future__ import annotations

from tools.runbook.audit_workbench_release import build_release_report, to_markdown


def test_release_gate_passes_engineering_checks():
    report = build_release_report()
    engineering = report["engineering"]
    assert engineering["passed"], engineering["errors"]
    assert engineering["release_ready"] is False
    assert engineering["matrix"]["missing_cells"] == 0
    assert engineering["external"]["missing"] == 0
    assert set(engineering["subjects"]) == {
        "mathematics", "natural_science", "humanities", "language",
    }
    assert report["external_boundaries"]


def test_release_markdown_separates_engineering_and_external_boundaries():
    text = to_markdown(build_release_report())
    assert "工程闸门" in text
    assert "外部边界（不计入工程 PASS）" in text
    assert "独立教师" in text
    assert "真人试学" in text
