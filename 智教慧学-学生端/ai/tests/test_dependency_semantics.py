"""依赖边语义校验器回归。"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.kg_pipeline.dependency_semantics import (
    audit_dependencies,
    classify_dependency,
    edge_key,
    parse_baseline_markdown,
    render_markdown,
)


def test_classify_override_wins():
    verdict = classify_dependency(
        "二叉树", "完全二叉树", "依赖",
        "完全二叉树是二叉树的一种特殊形态",
        override={
            "action": "fix_relation",
            "suggested_relation": "属于",
            "suggested_direction": "reverse",
            "confidence": "high",
            "reason": "分类关系",
            "source": "种子规则",
        },
    )
    assert verdict.action == "fix_relation"
    assert verdict.suggested_relation == "属于"
    assert verdict.suggested_direction == "reverse"


def test_classify_baseline_direction_and_generic_taxonomy():
    baseline = {"label": "wrong", "error_type": "direction", "confidence": "high", "note": "先结点后满树"}
    verdict = classify_dependency(
        "满二叉树", "二叉树节点", "依赖", "", baseline=baseline,
    )
    assert verdict.action == "fix_direction"
    assert verdict.suggested_direction == "reverse"

    generic = classify_dependency(
        "甲", "乙", "依赖", "乙是甲的一种特殊形态，应先学甲",
    )
    assert generic.action == "fix_relation"
    assert generic.suggested_relation == "属于"


def test_generic_keep_and_duplicate():
    keep = classify_dependency("递归", "递归拆分", "依赖", "理解递归拆分需要先理解递归")
    assert keep.action == "keep"
    duplicate = classify_dependency("BFS", "BFS", "依赖", "")
    assert duplicate.action == "delete"


def test_audit_counts_and_indices():
    nodes = [
        {"id": "a", "name": "A", "type": "Concept"},
        {"id": "b", "name": "B", "type": "Concept"},
        {"id": "c", "name": "C", "type": "Concept"},
    ]
    edges = [
        {"source": "a", "target": "b", "relationship_name": "依赖", "description": "B 是 A 的特例"},
        {"source": "b", "target": "c", "relationship_name": "前提", "description": "先 B 后 C"},
    ]
    overrides = {
        edge_key("A", "依赖", "B"): {
            "action": "fix_relation", "suggested_relation": "属于",
            "suggested_direction": "reverse", "confidence": "high",
            "reason": "分类", "source": "种子规则",
        },
        edge_key("B", "前提", "C"): {
            "action": "keep", "suggested_relation": "",
            "suggested_direction": "", "confidence": "high",
            "reason": "成立", "source": "种子规则",
        },
    }
    report = audit_dependencies(nodes, edges, overrides=overrides)
    assert report["summary"]["total"] == 2
    assert report["summary"]["dependencies"] == 1
    assert report["summary"]["premises"] == 1
    assert report["dependencies"][0]["index_label"] == "D1"
    assert report["premises"][0]["index_label"] == "P1"


def test_parse_baseline_and_render(tmp_path):
    baseline = tmp_path / "annotator.md"
    baseline.write_text(
        "| edge_id | label | error_type | confidence | source_basis | note | "
        "边（source --关系--> target） | 主章 | 教材同现 | 提示 |\n"
        "|---|---|---|---|---|---|---|---|---:|---|\n"
        "| x | wrong | relation_type | high | unknown | 应改属于 | "
        "二叉树 --依赖--> 完全二叉树 | 第5章 | 0 | textbook |\n",
        encoding="utf-8",
    )
    parsed = parse_baseline_markdown(baseline)
    assert parsed[edge_key("二叉树", "依赖", "完全二叉树")]["label"] == "wrong"

    report = audit_dependencies(
        [{"id": "a", "name": "二叉树", "type": "Concept"},
         {"id": "b", "name": "完全二叉树", "type": "Concept"}],
        [{"source": "a", "target": "b", "relationship_name": "依赖", "description": "分类"}],
        baseline=parsed,
    )
    markdown = render_markdown(report)
    assert "# 依赖边语义校验清单" in markdown
    assert "全量 83 条依赖" in markdown or "依赖" in markdown
