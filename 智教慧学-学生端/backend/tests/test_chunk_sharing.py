"""3.1 未锚定片段共享决策：清单、内容哈希与拒绝条件。"""
import unittest
from types import SimpleNamespace

from app.services.chunk_sharing import (
    REVIEWED_SHARED_CHUNK_IDS,
    chunk_content_hash,
    chunk_share_decision,
)

TEXT = "栈的三种常见实现：顺序栈、共享栈、链栈。"
ROW = dict(
    id=63,
    owner_id=None,
    is_public=False,
    chunk_text=TEXT,
    chunk_metadata={"chapter_path": "数据结构 > 第3章 栈和队列 > 3.1 栈的定义与实现"},
)


def _row(**changes):
    values = dict(ROW)
    values.update(changes)
    return SimpleNamespace(**values)


class ChunkSharingTests(unittest.TestCase):
    def test_allowlist_has_two_chunks(self):
        self.assertEqual(len(REVIEWED_SHARED_CHUNK_IDS), 2)

    def test_eligible_with_matching_hash(self):
        registry = {63: chunk_content_hash(TEXT)}
        self.assertEqual(chunk_share_decision(_row(), registry), (True, "eligible"))

    def test_already_public_is_idempotent(self):
        registry = {63: chunk_content_hash(TEXT)}
        self.assertEqual(chunk_share_decision(_row(is_public=True), registry), (True, "already_public"))

    def test_content_change_is_rejected(self):
        registry = {63: chunk_content_hash(TEXT)}
        self.assertEqual(chunk_share_decision(_row(chunk_text=TEXT + "改"), registry)[1], "content_changed")

    def test_outside_3_1_is_rejected(self):
        registry = {63: chunk_content_hash(TEXT)}
        self.assertEqual(chunk_share_decision(_row(chunk_metadata={"chapter_path": "5.1 树"}), registry)[1], "outside_3_1")

    def test_not_in_allowlist(self):
        self.assertEqual(chunk_share_decision(_row(id=65), {63: chunk_content_hash(TEXT)})[1], "not_in_allowlist")

    def test_private_owner_is_rejected(self):
        registry = {63: chunk_content_hash(TEXT)}
        self.assertEqual(chunk_share_decision(_row(owner_id=1), registry)[1], "not_shared_owner")


if __name__ == "__main__":
    unittest.main()
