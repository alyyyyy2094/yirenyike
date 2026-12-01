import unittest
from unittest.mock import AsyncMock, patch

from app.services.learning_micro_topic_graph_links import (
    public_graph_links,
    resolve_links,
)


def fake_graph():
    return {"nodes": [
        {"id": "bfs", "name": "广度优先搜索", "type": "Algorithm",
         "uid": "c8ad4be9-3181-4c16-9e80-6c07459b97f5", "primary_section_uid": "6.3 图的遍历"},
        {"id": "queue", "name": "循环队列", "type": "DataStructure",
         "uid": "e8fd1a96-4ff6-43d2-b4bc-10582069b791", "primary_section_uid": "3.3 队列的定义与实现"},
        {"id": "quick", "name": "快速排序", "type": "Algorithm",
         "uid": "7b1a6921-03e6-49c4-880d-96236aa80ec4", "primary_section_uid": "8.3 交换排序"},
        {"id": "pivot", "name": "枢轴", "type": "Concept",
         "uid": "028c7fbe-d2b4-439f-9f80-60a84fe0ce16", "primary_section_uid": "8.3 交换排序"},
        {"id": "kmp", "name": "KMP算法", "type": "Algorithm",
         "uid": "095413bd-65fd-4255-9968-18b6a312fd99", "primary_section_uid": "4.1 串"},
    ], "edges": []}


class MicroTopicGraphLinkTests(unittest.IsolatedAsyncioTestCase):
    def test_registry_keeps_many_to_one_and_one_to_many_links(self):
        links = resolve_links(fake_graph())
        self.assertEqual(len(links["queue.circular_wrap"]), 1)
        self.assertEqual(len(links["queue.full"]), 1)
        self.assertEqual(len(links["queue.empty"]), 1)
        self.assertEqual({item["node_uid"] for item in links["queue.full"]},
                         {"e8fd1a96-4ff6-43d2-b4bc-10582069b791"})
        self.assertEqual([item["role"] for item in links["quick_partition.equal"]],
                         ["primary", "supporting"])
        self.assertEqual({item["status"] for items in links.values() for item in items}, {"ok"})

    def test_uid_missing_falls_back_to_unique_name_and_changed_name_is_stale(self):
        graph = fake_graph()
        graph["nodes"][0]["uid"] = ""
        links = resolve_links(graph)
        self.assertEqual(links["bfs.discovery"][0]["status"], "matched_by_name")

        renamed = fake_graph()
        renamed["nodes"][0]["name"] = "BFS"
        links = resolve_links(renamed)
        self.assertEqual(links["bfs.discovery"][0]["status"], "stale")

    async def test_section_mismatch_is_stale_and_missing_graph_is_unavailable(self):
        graph = fake_graph()
        graph["nodes"][1]["primary_section_uid"] = "8.3 交换排序"
        links = resolve_links(graph)
        self.assertEqual(links["queue.full"][0]["status"], "stale")

        with patch("app.services.learning_micro_topic_graph_links.load_scope",
                   AsyncMock(side_effect=RuntimeError("graph_unavailable"))):
            links, status = await await_public_graph_links()
        self.assertEqual(links, {})
        self.assertEqual(status, "unavailable")


async def await_public_graph_links():
    return await public_graph_links(None, 10)
