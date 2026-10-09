"""版本迁移配对回归（改善项 7）：exact/alias/vector 三级配对、unmatched 降级、章节不参与。"""
from unittest.mock import MagicMock, patch
import unittest

from app.kg_pipeline.migration import build_migration_plan, MIGRATION_VECTOR_THRESHOLD


def _snap(nodes: dict) -> dict:
    """{id: (name, type, description, aliases)} → snapshot 结构"""
    return {
        "node_info": {
            nid: {"name": name, "type": ntype, "description": desc, "uid": f"u-{nid}", "aliases": aliases}
            for nid, (name, ntype, desc, aliases) in nodes.items()
        },
        "edge_keys": set(),
    }


def _storage(name: str):
    s = MagicMock()
    s._graph_name = name
    return s


def _run(old_nodes: dict, new_nodes: dict, embeddings=None):
    snaps = {"kg_old": _snap(old_nodes), "kg_new": _snap(new_nodes)}

    def fake_snapshot(storage):
        return snaps[storage._graph_name]

    with patch("app.kg_pipeline.migration.snapshot_existing", side_effect=fake_snapshot), \
         patch("app.kg_pipeline.migration._embed_texts", return_value=embeddings):
        return build_migration_plan(_storage("kg_old"), _storage("kg_new"))


class MigrationPlanTests(unittest.TestCase):
    def test_exact_and_alias_without_vector_call(self):
        old = {
            "链表": ("链表", "DataStructure", "链式存储", []),
            "二叉排序树": ("二叉排序树", "DataStructure", "排序树", []),
        }
        new = {
            "链表": ("链表", "DataStructure", "链式存储线性表", []),
            "BST": ("BST", "DataStructure", "二叉搜索树", ["二叉排序树"]),
        }
        result = _run(old, new, embeddings=None)
        by_old = {m["old_name"]: m for m in result["mappings"]}
        self.assertEqual(by_old["链表"]["match_type"], "exact")
        self.assertEqual(by_old["链表"]["new_uid"], "u-链表")
        self.assertEqual(by_old["二叉排序树"]["match_type"], "alias")
        self.assertEqual(by_old["二叉排序树"]["new_name"], "BST")
        self.assertEqual(result["unmatched"], [])

    def test_vector_pairing_and_unmatched_fallback(self):
        old = {
            "哈希冲突": ("哈希冲突", "Concept", "冲突处理", []),
            "完全无关": ("完全无关", "Concept", "毫不相干", []),
        }
        new = {
            "冲突处理方法": ("冲突处理方法", "Concept", "开放定址等", []),
            "别的东西": ("别的东西", "Concept", "无关内容", []),
        }
        # 一维正交基构造：哈希冲突 ↔ 冲突处理方法 同向（1.0 > 阈值）；完全无关 ↔ 全部正交（0）
        embeddings = [[1.0], [0.5], [1.0], [0.0]]
        result = _run(old, new, embeddings=embeddings)
        by_old = {m["old_name"]: m for m in result["mappings"]}
        self.assertEqual(by_old["哈希冲突"]["match_type"], "vector")
        self.assertEqual(by_old["哈希冲突"]["new_name"], "冲突处理方法")
        self.assertEqual(len(result["unmatched"]), 1)
        self.assertEqual(result["unmatched"][0]["old_name"], "完全无关")
        # 0.5 恰在建议档（>=0.5 出建议、<0.70 不自动配对）
        self.assertEqual(result["unmatched"][0]["suggestion"], {"name": "冲突处理方法", "similarity": 0.5})

    def test_chapters_excluded_from_pairing(self):
        old = {"第2章 线性表": ("第2章 线性表", "Chapter", "章", [])}
        new = {"第2章 线性表": ("第2章 线性表", "Chapter", "章", [])}
        result = _run(old, new, embeddings=None)
        self.assertEqual(result["mappings"], [])
        self.assertEqual(result["unmatched"], [])


if __name__ == "__main__":
    unittest.main()
