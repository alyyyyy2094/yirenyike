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
        {"id": "dfs", "name": "深度优先搜索", "type": "Algorithm",
         "uid": "10a8e675-73c6-427a-bce5-82afbfd49a0c", "primary_section_uid": "6.3 图的遍历"},
        {"id": "dijkstra", "name": "Dijkstra 算法", "type": "Algorithm",
         "uid": "bf01eef5-b38a-4e8f-9824-05923c585a8c", "primary_section_uid": "6.5 最短路径"},
        {"id": "floyd", "name": "Floyd算法", "type": "Algorithm",
         "uid": "14714968-5984-421e-ae2e-a6c5a7657585", "primary_section_uid": "6.5 最短路径"},
        {"id": "inorder", "name": "中序遍历", "type": "Algorithm",
         "uid": "19301622-2158-41d1-b760-396a8a8a5447", "primary_section_uid": "5.3 二叉树的遍历"},
        {"id": "prim", "name": "Prim算法", "type": "Algorithm",
         "uid": "71aa76ff-06ed-404a-8c9b-f94c250b9e11", "primary_section_uid": "6.4 最小生成树"},
        {"id": "critical", "name": "关键路径", "type": "Concept",
         "uid": "09efccdc-f30f-46ef-ac1c-53b038769bb4", "primary_section_uid": "6.6 拓扑排序与关键路径"},
        {"id": "huffman", "name": "哈夫曼编码", "type": "Algorithm",
         "uid": "6256ae22-e9cd-426c-a836-086817a58d84", "primary_section_uid": "5.6 哈夫曼树与哈夫曼编码"},
        {"id": "heap", "name": "堆排序", "type": "Algorithm",
         "uid": "ba27b97a-7ebf-4f84-94c3-25034521d62d", "primary_section_uid": "8.4 选择排序"},
        {"id": "merge", "name": "归并排序", "type": "Algorithm",
         "uid": "f7826309-06f1-495c-becf-6a44c4f3ce92", "primary_section_uid": "8.5 归并排序"},
        {"id": "radix", "name": "基数排序", "type": "Algorithm",
         "uid": "c64798cd-d4c1-4211-a852-72350ec2c439", "primary_section_uid": "8.6 基数排序"},
        {"id": "chain", "name": "链地址法", "type": "Algorithm",
         "uid": "0eec289a-f8a0-4358-81ff-7babd4de14ac", "primary_section_uid": "7.4 哈希表"},
        {"id": "open", "name": "开放定址法", "type": "Algorithm",
         "uid": "cc917c0b-c718-42c4-bc0f-93d24de5a768", "primary_section_uid": "7.4 哈希表"},
        {"id": "rehash", "name": "再哈希法", "type": "Algorithm",
         "uid": "91a195c7-835d-4383-9a76-9f09d4df8428", "primary_section_uid": "7.4 哈希表"},
        {"id": "balanced", "name": "平衡二叉树", "type": "DataStructure",
         "uid": "76fad29e-d4af-4f46-819b-dcbd39472211", "primary_section_uid": "7.3 树形结构的查找"},
        {"id": "dinsert", "name": "双链表插入", "type": "Algorithm",
         "uid": "0e61025e-4b56-4ce0-b0e4-f4b86198d6a5", "primary_section_uid": "2.4 双链表"},
        {"id": "ddelete", "name": "双链表删除", "type": "Algorithm",
         "uid": "1d6a6b2e-c6b4-42f6-82b1-606262a6e1f0", "primary_section_uid": "2.4 双链表"},
        {"id": "dlist", "name": "双链表", "type": "DataStructure",
         "uid": "ef73eafb-7bf0-40ae-9cc2-aa61269efa9f", "primary_section_uid": "2.4 双链表"},
        {"id": "shell", "name": "希尔排序", "type": "Algorithm",
         "uid": "b904ace8-b061-445f-ad3a-d68b12d0fa6a", "primary_section_uid": "8.2 插入排序"},
        {"id": "binsert", "name": "折半插入排序", "type": "Algorithm",
         "uid": "78553c9f-9d52-40cb-9ff6-9ee85e57899a", "primary_section_uid": "8.2 插入排序"},
        {"id": "btree", "name": "B树", "type": "DataStructure",
         "uid": "06e5792a-6ab6-4f9b-84c6-fb00e9691183", "primary_section_uid": "7.3 树形结构的查找"},
        {"id": "bplus", "name": "B+树", "type": "DataStructure",
         "uid": "b3d63a36-1e2b-41a0-81da-db21ddca7503", "primary_section_uid": "7.3 树形结构的查找"},
        {"id": "preorder", "name": "先序遍历", "type": "Algorithm",
         "uid": "1c6acc0a-f922-4cd8-92c3-5895037d86df", "primary_section_uid": "5.3 二叉树的遍历"},
        {"id": "postorder", "name": "后序遍历", "type": "Algorithm",
         "uid": "db80a1dd-caab-4920-ba4a-71e021803c07", "primary_section_uid": "5.3 二叉树的遍历"},
        {"id": "levelorder", "name": "层次遍历", "type": "Algorithm",
         "uid": "280fab0b-79c9-4ff1-9379-94ffe3a425c4", "primary_section_uid": "5.3 二叉树的遍历"},
        {"id": "threaded", "name": "中序线索二叉树", "type": "DataStructure",
         "uid": "57704c36-1d38-44ce-b965-034a7ef4fadb", "primary_section_uid": "5.4 线索二叉树"},
        {"id": "bracket", "name": "括号匹配", "type": "Algorithm",
         "uid": "4812e4e4-1172-4c37-8668-1fc994b9ec1b", "primary_section_uid": "3.2 栈的应用"},
        {"id": "expression", "name": "表达式求值", "type": "Algorithm",
         "uid": "66e211ba-64d4-4bcb-a91b-5e907137d4cf", "primary_section_uid": "3.2 栈的应用"},
        {"id": "baseconv", "name": "数制转换", "type": "Algorithm",
         "uid": "29320c7c-e160-4ec4-9582-09f617adb873", "primary_section_uid": "3.2 栈的应用"},
        {"id": "sparse", "name": "稀疏矩阵", "type": "Concept",
         "uid": "ef33d9d7-8498-4328-bd2e-f807049cde54", "primary_section_uid": "4.2 数组与特殊矩阵的压缩存储"},
        {"id": "multiway", "name": "多路归并", "type": "Algorithm",
         "uid": "807716b0-4556-49eb-b81e-9b4622595fc5", "primary_section_uid": "8.5 归并排序"},
        {"id": "replacement", "name": "置换—选择排序", "type": "Algorithm",
         "uid": "c7ca4b57-a4a0-4e7f-a156-398e85ba53c4", "primary_section_uid": "8.7 外部排序"},
        {"id": "loser", "name": "败者树", "type": "DataStructure",
         "uid": "b0901d5d-27a9-45ba-b9d7-c57c6b66c1ea", "primary_section_uid": "8.5 归并排序"},
        {"id": "generaltree", "name": "一般树", "type": "DataStructure",
         "uid": "655d7e14-a2ea-436c-9ab1-f3a1a9e7c472", "primary_section_uid": "5.5 树、森林与二叉树的转换"},
        {"id": "bfs65", "name": "BFS", "type": "Algorithm",
         "uid": "41ee010b-f2d2-497e-ab58-130a85b6d1ef", "primary_section_uid": "6.5 最短路径"},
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
