"""教学视图覆盖台账：再生一致性与关键族可展示断言。"""
import json
from pathlib import Path

from tools.lesson_coverage import TARGET, build_ledger


def test_lesson_coverage_ledger_is_current_and_projects_w3_families():
    ledger = build_ledger()
    assert json.loads(TARGET.read_text(encoding="utf-8")) == ledger
    rows = {row["id"]: row for row in ledger["rows"]}
    for identifier in (
        "bubble_sort", "insertion_sort", "selection_sort", "shell_sort",
        "merge_sort_full", "radix_sort_full", "prim", "topological", "critical_path",
        "kmp_next", "hash_trace", "huffman", "union_find", "sequential_list",
        "complexity_growth",
    ):
        assert rows[identifier]["lesson_adapter"] == "steps", identifier
        assert rows[identifier]["status"]["可展示"] is True
    assert rows["quick_partition"]["lesson_adapter"] == "partition"
    assert rows["bfs"]["lesson_adapter"] == "traversal"
    assert rows["shortest_path"]["lesson_adapter"] == "path"
    assert rows["quick_sort"]["lesson_adapter"] == "quicksort"
    assert rows["sequential_list"]["interactive"] is True
    assert rows["traversal_space"]["lesson_adapter"] == "steps"
    for method in ("bplus_order", "btree_order", "hash_chain", "huffman_optimality",
                   "inorder_iterative", "preorder_iterative", "threaded_inorder"):
        assert rows[method]["lesson_adapter"] == "steps", method
    for method, algorithm, kind in (("dijkstra", "shortest_path", "path"),
                                    ("doubly_insert", "doubly_linked", "steps"),
                                    ("inorder", "tree_traversal", "steps")):
        assert rows[method]["mapped_algorithm"] == algorithm
        assert rows[method]["lesson_adapter"] == kind
    assert ledger["summary"]["gaps"] == []
    assert rows["binary_number"]["lesson_adapter"] == "steps"
    assert rows["binary_number"]["interaction"] == "method_playback"
    assert rows["quick_partition"]["interaction"] == "dedicated"
    assert rows["heap_sort"]["interaction"] == "dedicated"
    assert rows["binary_search"]["interaction"] == "dedicated"
    assert rows["bracket_match"]["interaction"] == "generic_edit"
    assert rows["dijkstra"]["interaction"] == "dedicated"
    assert rows["kruskal"]["lesson_adapter"] == "steps"
    assert rows["bst"]["lesson_adapter"] == "steps"
    assert rows["kruskal"]["browser_verified"] is True
    assert rows["bst"]["browser_verified"] is True
    assert ledger["summary"]["algorithms"] == 50
    assert ledger["summary"]["可展示"] == ledger["summary"]["total"]
    assert ledger["summary"]["可交互"] == ledger["summary"]["total"]
    assert Path(TARGET).exists()
