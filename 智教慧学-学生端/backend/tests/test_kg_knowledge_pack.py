"""knowledge-pack.v1 纯函数与服务：裁剪、证据状态、掌握度与降级。"""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.services.course_scope import ScopeNodes
from app.services.kg_identity import GraphIdentityIndex
from app.services.kg_knowledge_pack import KnowledgePackService
from app.services.kg_knowledge_pack_pure import (
    MAX_JSON_BYTES,
    build_knowledge_pack,
    pack_bytes,
)


def _cards(name="广度优先搜索", *, tier="full", common_errors=None, exam_tips=None, quote="实现依赖队列"):
    return json.dumps([{
        "card_tier": tier,
        "node": name,
        "summary": f"{name}的一句话结论",
        "common_errors": common_errors if common_errors is not None else ["出队时才标记 visited"],
        "exam_tips": exam_tips if exam_tips is not None else ["手写队列变化"],
        "evidence": [{"chunk_id": 151, "quote": quote, "span": [0, len(quote)]}],
    }], ensure_ascii=False)


def _closure_item(
    node_id, uid, name, *, depth=1, relation="依赖", relation_kind="hard",
    path_soft=False, evidence_text="", chunk_id="", layer="fact",
):
    return {
        "node_id": node_id, "node_uid": uid, "node_name": name, "depth": depth,
        "relation": relation, "layer": layer, "review_status": "reviewed",
        "description": "", "evidence_text": evidence_text, "evidence_chunk_id": chunk_id,
        "relation_kind": relation_kind, "path_soft": path_soft,
    }


def _closure_result(items=None):
    return {
        "schema_version": "prerequisite-closure.v1",
        "status": "ok",
        "message": "",
        "current": {"node_id": "bfs", "node_uid": "u-bfs", "node_name": "广度优先搜索"},
        "closure": list(items or [
            _closure_item("traversal", "u-traversal", "图的遍历",
                          evidence_text="先理解图的遍历与访问标记", chunk_id="149"),
            _closure_item("queue", "u-queue", "队列",
                          evidence_text="实现依赖队列", chunk_id="151"),
            _closure_item("adj", "u-adj", "邻接表",
                          evidence_text="广度优先搜索按邻接表访问邻点", chunk_id="150"),
        ]),
    }


def _fixture():
    nodes = [
        {"id": "bfs", "uid": "u-bfs", "name": "广度优先搜索", "type": "Algorithm",
         "primary_section_uid": "6.3 图的遍历", "description": "按层扩展的图遍历",
         "fact_cards": _cards()},
        {"id": "traversal", "uid": "u-traversal", "name": "图的遍历", "type": "Concept",
         "primary_section_uid": "6.3 图的遍历"},
        {"id": "queue", "uid": "u-queue", "name": "队列", "type": "DataStructure",
         "primary_section_uid": "3.3 队列的定义与实现",
         "fact_cards": _cards("队列", common_errors=["队满仍入队"], exam_tips=["先判空判满"],
                              quote="队列遵循先进先出")},
        {"id": "fifo", "uid": "u-fifo", "name": "先进先出", "type": "Principle",
         "primary_section_uid": "3.4 栈与队列的比较"},
        {"id": "linear", "uid": "u-linear", "name": "线性表", "type": "DataStructure",
         "primary_section_uid": "2.1 线性表的定义与基本运算"},
        {"id": "adj", "uid": "u-adj", "name": "邻接表", "type": "DataStructure",
         "primary_section_uid": "6.2 图的存储结构"},
        {"id": "graph", "uid": "u-graph", "name": "图", "type": "Concept",
         "primary_section_uid": "6.1 图的定义与基本术语"},
        {"id": "dfs", "uid": "u-dfs", "name": "深度优先搜索", "type": "Algorithm",
         "primary_section_uid": "6.3 图的遍历"},
        {"id": "sec63", "uid": "u-sec63", "name": "6.3 图的遍历", "type": "Chapter",
         "primary_section_uid": "6.3 图的遍历"},
        {"id": "sec33", "uid": "u-sec33", "name": "3.3 队列的定义与实现", "type": "Chapter",
         "primary_section_uid": "3.3 队列的定义与实现"},
    ]
    edges = [
        {"source": "sec63", "target": "bfs", "relationship_name": "包含",
         "layer": "backbone", "review_status": "derived", "confidence": "high"},
        {"source": "traversal", "target": "bfs", "relationship_name": "依赖",
         "layer": "fact", "review_status": "reviewed", "confidence": "high",
         "evidence_text": "先理解图的遍历与访问标记", "source_chunk_id": "149"},
        {"source": "queue", "target": "bfs", "relationship_name": "依赖",
         "layer": "fact", "review_status": "reviewed", "confidence": "high",
         "evidence_text": "实现依赖队列", "source_chunk_id": "151"},
        {"source": "bfs", "target": "queue", "relationship_name": "使用",
         "layer": "fact", "review_status": "reviewed", "confidence": "medium",
         "evidence_text": "按层推进时依赖队列保存待访问元素", "source_chunk_id": "151"},
        {"source": "adj", "target": "bfs", "relationship_name": "依赖",
         "review_status": "reviewed", "confidence": "high",
         "evidence_text": "广度优先搜索按邻接表访问邻点", "source_chunk_id": "150"},
        {"source": "bfs", "target": "graph", "relationship_name": "应用",
         "layer": "fact", "review_status": "reviewed", "confidence": "medium",
         "evidence_text": "用于图的遍历", "source_chunk_id": "82"},
        {"source": "dfs", "target": "bfs", "relationship_name": "使用",
         "layer": "fact", "review_status": "reviewed", "confidence": "medium",
         "evidence_text": "图遍历的两种方法", "source_chunk_id": "150"},
        {"source": "sec33", "target": "queue", "relationship_name": "包含",
         "layer": "backbone", "review_status": "derived", "confidence": "high"},
        {"source": "sec33", "target": "fifo", "relationship_name": "包含",
         "layer": "backbone", "review_status": "derived", "confidence": "high"},
    ]
    chunk_texts = {
        "151": "广度优先搜索按层扩展，实现依赖队列，按层推进时依赖队列保存待访问元素。",
        "149": "先理解图的遍历与访问标记，再学按层入队的广度优先搜索。",
        "79": "队列遵循先进先出原则。",
        "150": "广度优先搜索按邻接表访问邻点；图遍历的两种方法。",
        "58": "线性表是数据结构基础。",
        "82": "广度优先搜索用于图的遍历。",
    }
    mastery_rows = [
        {"node_uid": "u-bfs", "node_name": "广度优先搜索", "degree": 2.1, "answered": 3},
        {"node_uid": "u-traversal", "node_name": "图的遍历", "degree": 2.2, "answered": 4},
        {"node_uid": "u-queue", "node_name": "队列", "degree": 0.0, "answered": 0},
        {"node_uid": "u-adj", "node_name": "邻接表", "degree": 3.8, "answered": 5},
        {"node_uid": "u-fifo", "node_name": "先进先出", "degree": 0.0, "answered": 0},
        {"node_uid": "u-linear", "node_name": "线性表", "degree": 1.0, "answered": 1},
    ]
    micro_topics = [
        {"id": "bfs.discovery", "label": "BFS 入队标记",
         "misconceptions": [{"id": "bfs.mark_on_dequeue", "claim": "出队时才标记"}]},
        {"id": "bfs.front", "label": "BFS 下一次出队",
         "misconceptions": [{"id": "bfs.front_confusion", "claim": "把队尾当队首"}]},
        {"id": "bfs.order", "label": "BFS 邻接顺序",
         "misconceptions": [{"id": "bfs.ignores_neighbor_order", "claim": "忽略邻接顺序"}]},
        {"id": "bfs.extra", "label": "BFS 额外",
         "misconceptions": [{"id": "bfs.extra.bad", "claim": "不应进入前三"}]},
        {"id": "dfs.discovery", "label": "DFS 发现",
         "misconceptions": [{"id": "dfs.visit_on_pop", "claim": "出栈才访问"}]},
    ]
    resolved_links = {
        "bfs.discovery": [{"node_uid": "u-bfs", "node_name": "广度优先搜索", "status": "ok",
                           "role": "primary", "section_code": "6.3"}],
        "bfs.front": [{"node_uid": "u-bfs", "node_name": "广度优先搜索", "status": "ok",
                       "role": "supporting", "section_code": "6.3"}],
        "bfs.order": [{"node_uid": "u-bfs", "node_name": "广度优先搜索", "status": "ok",
                       "role": "supporting", "section_code": "6.3"}],
        "bfs.extra": [{"node_uid": "u-bfs", "node_name": "广度优先搜索", "status": "ok",
                       "role": "supporting", "section_code": "6.3"}],
        "dfs.discovery": [{"node_uid": "u-dfs", "node_name": "深度优先搜索", "status": "stale",
                           "role": "primary", "section_code": "6.3"}],
    }
    probes = {
        "图的遍历": {"topic_key": "section:6.3", "section_code": "6.3",
                     "kind": "graph_traversal", "method": "", "question_hint": "判断遍历序列"},
    }
    graph = {"name": "data_structures", "snapshot_version": "sha256:abc", "stale": None}
    return dict(
        course_id=1, graph=graph, nodes=nodes, edges=edges,
        current_uid="u-bfs", focus="discovery", step=3, field="next_vertex",
        chosen="D", expected="C", mastery_rows=mastery_rows, probes=probes,
        prerequisite_closure=_closure_result(),
        resolved_links=resolved_links, micro_topics=micro_topics, chunk_texts=chunk_texts,
        capability="tutor",
    )


class KnowledgePackPureTests(unittest.TestCase):
    def test_builds_contract_with_limits_and_status(self):
        pack = build_knowledge_pack(**_fixture())
        self.assertEqual(pack["schema_version"], "knowledge-pack.v1")
        self.assertEqual(pack["status"], "ok")
        self.assertEqual(pack["course_id"], 1)
        self.assertEqual(pack["graph"]["snapshot_version"], "sha256:abc")
        self.assertIsNone(pack["personal"])
        self.assertEqual(pack["limits"]["max_depth"], 2)
        self.assertEqual(pack["limits"]["max_json_bytes"], 6144)
        current = pack["current"]
        self.assertEqual(current["node_uid"], "u-bfs")
        self.assertEqual(current["node_name"], "广度优先搜索")
        self.assertEqual(current["node_type"], "Algorithm")
        self.assertEqual(current["section_code"], "6.3")
        self.assertEqual(current["section_uid"], "u-sec63")
        self.assertEqual(current["card"]["tier"], "full")
        self.assertIn("出队时才标记 visited", current["card"]["common_errors"])
        self.assertEqual(len(current["micro_topics"]), 3)
        self.assertEqual({item["id"] for item in current["micro_topics"]},
                         {"bfs.discovery", "bfs.front", "bfs.order"})
        self.assertTrue(all(item["link_status"] == "ok" for item in current["micro_topics"]))
        self.assertEqual(len(pack["allowed_actions"]), 6)
        self.assertLessEqual(pack_bytes(pack), MAX_JSON_BYTES)
        self.assertLess(pack_bytes(pack), MAX_JSON_BYTES)

    def test_soft_depth_two_and_upstream_cap_five(self):
        data = _fixture()
        data["edges"].extend([
            {"source": "queue", "target": "fifo", "relationship_name": "基于",
             "layer": "fact", "review_status": "reviewed", "confidence": "medium",
             "evidence_text": "队列遵循先进先出", "source_chunk_id": "79"},
            {"source": "linear", "target": "queue", "relationship_name": "依赖",
             "layer": "fact", "review_status": "reviewed", "confidence": "high",
             "evidence_text": "这句不在切片里", "source_chunk_id": "58"},
            {"source": "extra", "target": "bfs", "relationship_name": "依赖",
             "layer": "fact", "review_status": "reviewed", "confidence": "high",
             "evidence_text": "额外先修", "source_chunk_id": "58"},
        ])
        data["nodes"].append({
            "id": "extra", "uid": "u-extra", "name": "额外先修", "type": "Concept",
            "primary_section_uid": "6.3 图的遍历",
        })
        data["prerequisite_closure"] = _closure_result([
            _closure_item("traversal", "u-traversal", "图的遍历",
                          evidence_text="先理解图的遍历与访问标记", chunk_id="149"),
            _closure_item("queue", "u-queue", "队列",
                          evidence_text="实现依赖队列", chunk_id="151"),
            _closure_item("adj", "u-adj", "邻接表",
                          evidence_text="广度优先搜索按邻接表访问邻点", chunk_id="150"),
            _closure_item("extra", "u-extra", "额外先修",
                          evidence_text="额外先修", chunk_id="58"),
            _closure_item("linear", "u-linear", "线性表", depth=2,
                          evidence_text="这句不在切片里", chunk_id="58"),
            _closure_item("fifo", "u-fifo", "先进先出", depth=2, relation="基于",
                          relation_kind="soft", path_soft=True,
                          evidence_text="队列遵循先进先出", chunk_id="79"),
        ])
        data["resolved_links"] = {}
        # 清掉卡片引文与邻居，让重点落在先修闭包与数量上限。
        data["micro_topics"] = []
        data["nodes"][0]["fact_cards"] = _cards(tier="full", common_errors=[], exam_tips=[],
                                                quote="实现依赖队列")
        pack = build_knowledge_pack(**data)
        prerequisites = pack["prerequisites"]
        self.assertLessEqual(len(prerequisites), 5)
        by_name = {item["node_name"]: item for item in prerequisites}
        self.assertEqual(by_name["先进先出"]["depth"], 2)
        self.assertEqual(by_name["先进先出"]["strength"], "soft")
        self.assertEqual(by_name["先进先出"]["relation_kind"], "soft")
        self.assertEqual(by_name["先进先出"]["mastery"]["status"], "unseen")
        self.assertEqual(by_name["先进先出"]["mastery"]["confidence"], "none")
        self.assertEqual(by_name["线性表"]["evidence"]["status"], "relation_only")
        self.assertNotIn("quote", by_name["线性表"]["evidence"])
        self.assertEqual(by_name["线性表"]["layer"], "fact")

    def test_prerequisites_two_layers_max_five_and_evidence_states(self):
        data = _fixture()
        data["edges"].extend([
            {"source": "queue", "target": "fifo", "relationship_name": "基于",
             "layer": "fact", "review_status": "reviewed", "confidence": "medium",
             "evidence_text": "队列遵循先进先出", "source_chunk_id": "79"},
            {"source": "linear", "target": "queue", "relationship_name": "依赖",
             "layer": "fact", "review_status": "reviewed", "confidence": "high",
             "evidence_text": "这句不在切片里", "source_chunk_id": "58"},
        ])
        data["prerequisite_closure"] = _closure_result([
            _closure_item("traversal", "u-traversal", "图的遍历",
                          evidence_text="先理解图的遍历与访问标记", chunk_id="149"),
            _closure_item("queue", "u-queue", "队列",
                          evidence_text="实现依赖队列", chunk_id="151"),
            _closure_item("adj", "u-adj", "邻接表",
                          evidence_text="广度优先搜索按邻接表访问邻点", chunk_id="150"),
            _closure_item("linear", "u-linear", "线性表", depth=2,
                          evidence_text="这句不在切片里", chunk_id="58"),
            _closure_item("fifo", "u-fifo", "先进先出", depth=2, relation="基于",
                          relation_kind="soft", path_soft=True,
                          evidence_text="队列遵循先进先出", chunk_id="79"),
        ])
        data["resolved_links"] = {}
        data["micro_topics"] = []
        pack = build_knowledge_pack(**data)
        prerequisites = pack["prerequisites"]
        self.assertLessEqual(len(prerequisites), 5)
        self.assertTrue(prerequisites)
        self.assertTrue(all(item["depth"] <= 2 for item in prerequisites))
        names = {item["node_name"] for item in prerequisites}
        self.assertIn("图的遍历", names)
        self.assertIn("队列", names)
        self.assertIn("邻接表", names)
        by_name = {item["node_name"]: item for item in prerequisites}
        self.assertEqual(by_name["队列"]["strength"], "hard")
        self.assertEqual(by_name["队列"]["evidence"]["status"], "quoted")
        self.assertIn("实现依赖队列", by_name["队列"]["evidence"]["quote"])
        self.assertEqual(by_name["队列"]["evidence"]["chunk_id"], "151")
        # 缺 layer 的旧图边按 kg_relations 规则视为 fact，仍进入可信先修。
        self.assertEqual(by_name["邻接表"]["layer"], "fact")
        # 原文不在切片里时不能冒充分句证据。
        linear = by_name.get("线性表")
        if linear is not None:
            self.assertEqual(linear["evidence"]["status"], "relation_only")
            self.assertNotIn("quote", linear["evidence"])
        traversal = by_name["图的遍历"]
        self.assertEqual(traversal["mastery"]["status"], "weak")
        self.assertEqual(traversal["probe"]["status"], "available")
        self.assertEqual(traversal["probe"]["topic_key"], "section:6.3")
        self.assertTrue(traversal["where"]["available"])
        self.assertIn("第 3 步", traversal["where"]["text"])
        self.assertTrue(traversal["what_if_missing"]["available"])
        queue = by_name["队列"]
        self.assertEqual(queue["mastery"]["status"], "unseen")
        self.assertIsNone(queue["mastery"]["degree"])
        self.assertEqual(queue["mastery"]["confidence"], "none")
        self.assertEqual(queue["probe"]["status"], "unavailable")
        fifo = by_name.get("先进先出")
        if fifo is not None:
            self.assertEqual(fifo["strength"], "soft")
            self.assertEqual(fifo["card"]["tier"], "none")
            self.assertEqual(fifo["card"]["common_errors"], [])
            self.assertEqual(fifo["why"]["available"], True)
            self.assertEqual(fifo["why"]["text"], "队列遵循先进先出")

    def test_neighbors_direction_layer_and_cap(self):
        pack = build_knowledge_pack(**_fixture())
        neighbors = pack["neighbors"]
        self.assertLessEqual(len(neighbors), 5)
        by_name = {item["node_name"]: item for item in neighbors}
        self.assertIn("图", by_name)
        self.assertEqual(by_name["图"]["direction"], "out")
        self.assertEqual(by_name["图"]["evidence_status"], "quoted")
        self.assertEqual(by_name["图"]["layer"], "fact")
        self.assertEqual(by_name["图"]["card_tier"], "none")
        if "深度优先搜索" in by_name:
            self.assertEqual(by_name["深度优先搜索"]["direction"], "in")
        self.assertNotIn("6.3 图的遍历", by_name)

    def test_light_and_none_card_fields(self):
        data = _fixture()
        for node in data["nodes"]:
            if node["id"] == "queue":
                node["fact_cards"] = _cards(
                    "队列", tier="light", common_errors=["不应展示"], exam_tips=["不应展示"],
                    quote="队列遵循先进先出",
                )
        pack = build_knowledge_pack(**data)
        queue_node = next(node for node in data["nodes"] if node["id"] == "queue")
        self.assertEqual(queue_node["fact_cards"] and "light", "light")
        queue = next(item for item in pack["prerequisites"] if item["node_name"] == "队列")
        self.assertEqual(queue["card"]["tier"], "light")
        self.assertEqual(queue["card"]["common_errors"], [])
        self.assertEqual(queue["card"]["exam_tips"], [])
        self.assertTrue(queue["card"]["summary"])
        fifo = next((item for item in pack["prerequisites"] if item["node_name"] == "先进先出"), None)
        if fifo is not None:
            self.assertEqual(fifo["card"], {
                "tier": "none", "summary": "", "common_errors": [], "exam_tips": [],
            })

    def test_ambiguous_mastery_is_not_guessed(self):
        data = _fixture()
        data["current_uid"] = None
        data["current_name"] = "广度优先搜索"
        data["mastery_rows"] = [
            {"node_uid": "other-a", "node_name": "广度优先搜索", "degree": 1.0, "answered": 2},
            {"node_uid": "other-b", "node_name": "广度优先搜索", "degree": 4.0, "answered": 5},
        ]
        pack = build_knowledge_pack(**data)
        self.assertEqual(pack["status"], "ok")
        self.assertEqual(pack["current"]["mastery"]["status"], "ambiguous")
        self.assertIsNone(pack["current"]["mastery"]["degree"])
        self.assertIsNone(pack["current"]["mastery"]["answered"])
        self.assertEqual(pack["current"]["mastery"]["confidence"], "none")

    def test_identity_unresolved_and_ambiguous_current(self):
        data = _fixture()
        data["current_uid"] = "uid-missing"
        pack = build_knowledge_pack(**data)
        self.assertEqual(pack["status"], "identity_unresolved")
        self.assertIsNone(pack["current"])
        # Current UID 冲突（同名多节点）时返回 ambiguous，不猜。
        data = _fixture()
        data["nodes"].append({
            "id": "bfs-2", "uid": "u-bfs", "name": "广度优先搜索", "type": "Algorithm",
        })
        pack = build_knowledge_pack(**data)
        self.assertEqual(pack["status"], "ambiguous")

    def test_micro_topics_matched_by_name_and_stale_excluded(self):
        data = _fixture()
        data["resolved_links"] = {
            "bfs.discovery": [{"node_uid": "u-bfs", "node_name": "广度优先搜索",
                               "status": "matched_by_name", "role": "primary", "section_code": "6.3"}],
            "dfs.discovery": [{"node_uid": "u-dfs", "node_name": "深度优先搜索",
                               "status": "stale", "role": "primary", "section_code": "6.3"}],
            "bfs.order": [{"node_uid": "u-bfs", "node_name": "广度优先搜索",
                           "status": "missing", "role": "supporting", "section_code": "6.3"}],
        }
        pack = build_knowledge_pack(**data)
        topics = pack["current"]["micro_topics"]
        self.assertEqual(len(topics), 1)
        self.assertEqual(topics[0]["id"], "bfs.discovery")
        self.assertEqual(topics[0]["link_status"], "matched_by_name")
        self.assertTrue(topics[0]["misconceptions"])

    def test_trim_order_micro_then_neighbors_then_card_extensions_then_upstream(self):
        # 1) 微知识点撑爆：先裁微知识点，邻居保留。
        data = _fixture()
        data["micro_topics"] = list(data["micro_topics"]) + [{
            "id": "bfs.discovery", "label": "超长" + "甲" * 6000,
            "misconceptions": [{"id": "x", "claim": "乙" * 6000}],
        }]
        pack = build_knowledge_pack(**data)
        self.assertLessEqual(pack_bytes(pack), MAX_JSON_BYTES)
        self.assertEqual(pack["current"]["micro_topics"], [])
        self.assertTrue(pack["neighbors"])

        # 2) 超长邻居撑爆：裁邻居后先修仍保留。
        data = _fixture()
        data["nodes"][7]["name"] = "深度优先搜索" + "丙" * 4000
        data["resolved_links"] = {}
        pack = build_knowledge_pack(**data)
        self.assertLessEqual(pack_bytes(pack), MAX_JSON_BYTES)
        self.assertEqual(pack["neighbors"], [])
        self.assertTrue(pack["prerequisites"])

        # 3) 卡片扩展字段撑爆：保留 card.tier/summary，去掉扩展字段。
        data = _fixture()
        for node in data["nodes"]:
            if node["id"] in {"bfs", "queue", "traversal", "adj"}:
                node["fact_cards"] = _cards(
                    node["name"], common_errors=["丁" * 160] * 4, exam_tips=["戊" * 120] * 3,
                    quote="实现依赖队列" if node["id"] != "queue" else "队列遵循先进先出",
                )
        pack = build_knowledge_pack(**data)
        self.assertLessEqual(pack_bytes(pack), MAX_JSON_BYTES)
        card = pack["current"]["card"]
        self.assertEqual(card["tier"], "full")
        self.assertTrue(card["summary"])
        self.assertNotIn("common_errors", card)
        self.assertNotIn("exam_tips", card)

        # 4) 超长引文撑爆：从最深/软先修开始裁上游项，证据状态不伪装。
        data = _fixture()
        long_quote = "依" * 900
        data["chunk_texts"] = {**data["chunk_texts"], "151": long_quote, "79": long_quote,
                               "150": long_quote, "149": long_quote}
        for edge in data["edges"]:
            if edge.get("source_chunk_id") in {"151", "79", "150", "149"}:
                edge["evidence_text"] = long_quote if edge["source_chunk_id"] == "151" else edge.get("evidence_text")
        # 让每个先修边都带同一条可核验长引文，逼迫预算裁减上游项。
        for edge in data["edges"]:
            if edge["relationship_name"] in {"依赖", "基于", "使用"} and edge["target"] in {"bfs", "fifo"}:
                edge["evidence_text"] = long_quote
                edge["source_chunk_id"] = "151"
        for item in data["prerequisite_closure"]["closure"]:
            item["evidence_text"] = long_quote
            item["evidence_chunk_id"] = "151"
        pack = build_knowledge_pack(**data)
        self.assertLessEqual(pack_bytes(pack), MAX_JSON_BYTES)
        for item in pack["prerequisites"]:
            self.assertIn(item["evidence"]["status"], {"quoted", "relation_only"})
            if item["evidence"]["status"] == "relation_only":
                self.assertNotIn("quote", item["evidence"])

    def test_counterparts_keep_relation_or_detect_unregistered(self):
        data = _fixture()
        data["nodes"].append({
            "id": "bubble", "uid": "u-bubble", "name": "冒泡排序", "type": "Algorithm",
            "primary_section_uid": "8.3 交换排序",
        })
        data["resolved_links"] = {}
        data["micro_topics"] = []
        data["message"] = "广度优先搜索和冒泡排序有什么区别"
        pack = build_knowledge_pack(**data)
        counterparts = pack["counterparts"]
        self.assertEqual(len(counterparts), 1)
        bubble = counterparts[0]
        self.assertEqual(bubble["node_name"], "冒泡排序")
        self.assertIsNone(bubble["relation"])
        self.assertIsNone(bubble["direction"])
        self.assertEqual(bubble["evidence_status"], "none")

        data["message"] = "广度优先搜索和队列是什么关系"
        pack = build_knowledge_pack(**data)
        queue = next(item for item in pack["counterparts"] if item["node_name"] == "队列")
        self.assertEqual(queue["relation"], "依赖")
        self.assertEqual(queue["direction"], "in")
        self.assertEqual(queue["evidence_status"], "quoted")
        self.assertTrue(any(
            ref.get("kind") == "edge_quote" and ref.get("node_uid") == "u-queue"
            for ref in pack["evidence_refs"]
        ))

        # 子串噪声节点（如“排序”之于“冒泡排序”）不重复进入对照节点。
        data = _fixture()
        data["nodes"].extend([
            {"id": "冒泡排序", "uid": "u-bubble", "name": "冒泡排序", "type": "Algorithm",
             "primary_section_uid": "8.3 交换排序"},
            {"id": "排序", "uid": "u-sort-extra", "name": "排序", "type": "Concept",
             "primary_section_uid": "8.1 排序的基本概念"},
        ])
        data["message"] = "快速排序和冒泡排序有什么区别"
        pack = build_knowledge_pack(**data)
        names = [item["node_name"] for item in pack["counterparts"]]
        self.assertEqual(names, ["冒泡排序"])

    def test_allowed_actions_filtered_and_capped(self):
        data = _fixture()
        pack = build_knowledge_pack(**data)
        self.assertEqual(pack["allowed_actions"],
                         ["explain", "contrast", "prerequisite", "practice", "predict", "recalculate"])
        data["allowed_action_names"] = ["practice", "contrast", "unknown"]
        pack = build_knowledge_pack(**data)
        self.assertEqual(pack["allowed_actions"], ["contrast", "practice"])


class KnowledgePackServiceTests(unittest.IsolatedAsyncioTestCase):
    def _course(self, kg_id=6):
        return SimpleNamespace(course_id=1, course_name="数据结构", kg_id=kg_id)

    async def test_graph_unavailable_when_course_unbound_or_scope_raises(self):
        with patch("app.services.kg_knowledge_pack.LearningRunService._course",
                   new=AsyncMock(return_value=self._course(kg_id=None))):
            pack = await KnowledgePackService().build_for_turn(
                object(), 1, course_id=1, node_uid="u-bfs",
            )
        self.assertEqual(pack["status"], "graph_unavailable")
        self.assertEqual(pack["prerequisites"], [])
        with patch("app.services.kg_knowledge_pack.LearningRunService._course",
                   new=AsyncMock(return_value=self._course())), \
             patch("app.services.kg_knowledge_pack.load_scope",
                   new=AsyncMock(side_effect=RuntimeError("graph_unavailable"))):
            pack = await KnowledgePackService().build_for_turn(
                object(), 1, course_id=1, node_uid="u-bfs",
            )
        self.assertEqual(pack["status"], "graph_unavailable")

    async def test_stale_snapshot_marker_and_snapshot_version(self):
        data = _fixture()
        graph_data = {"nodes": data["nodes"], "edges": data["edges"]}
        scope = ScopeNodes(GraphIdentityIndex(data["nodes"]))
        scope.snapshot_version = "abc123"
        scope.snapshot_source = "stale"
        scope.snapshot_stale = True
        graph = SimpleNamespace(id=6, graph_name="data_structures", status="completed",
                                node_count=10, edge_count=11, chunk_count=6,
                                quality_report={}, updated_at=None)

        class FakeDb:
            async def get(self, model, ident):
                return graph

        with patch("app.services.kg_knowledge_pack.LearningRunService._course",
                   new=AsyncMock(return_value=self._course())), \
             patch("app.services.kg_knowledge_pack.load_scope",
                   new=AsyncMock(return_value=(self._course(), graph_data, scope))), \
             patch("app.services.kg_knowledge_pack.fetch_prerequisite_closure",
                   new=AsyncMock(return_value=data["prerequisite_closure"])), \
             patch("app.services.prerequisite_gap_service.PrerequisiteGapService._mastery_rows",
                   new=AsyncMock(return_value=data["mastery_rows"])), \
             patch("app.services.kg_knowledge_pack.available_probes",
                   new=AsyncMock(return_value=data["probes"])):
            pack = await KnowledgePackService().build_for_turn(
                FakeDb(), 1, course_id=1, node_uid="u-bfs", focus="discovery",
            )
        self.assertEqual(pack["status"], "ok")
        self.assertTrue(pack["graph"]["stale"])
        self.assertTrue(pack["graph"]["snapshot_version"].startswith("sha256:"))
        self.assertEqual(pack["personal"]["status"], "unavailable")

    async def test_build_with_gap_returns_same_gap(self):
        data = _fixture()
        graph_data = {"nodes": data["nodes"], "edges": data["edges"]}
        scope = ScopeNodes(GraphIdentityIndex(data["nodes"]))
        scope.snapshot_stale = False
        graph = SimpleNamespace(id=6, graph_name="data_structures", status="completed",
                                node_count=10, edge_count=11, chunk_count=6,
                                quality_report={}, updated_at=None)

        class FakeDb:
            async def get(self, model, ident):
                return graph

        with patch("app.services.kg_knowledge_pack.LearningRunService._course",
                   new=AsyncMock(return_value=self._course())), \
             patch("app.services.kg_knowledge_pack.load_scope",
                   new=AsyncMock(return_value=(self._course(), graph_data, scope))), \
             patch("app.services.kg_knowledge_pack.fetch_prerequisite_closure",
                   new=AsyncMock(return_value=data["prerequisite_closure"])), \
             patch("app.services.prerequisite_gap_service.PrerequisiteGapService._mastery_rows",
                   new=AsyncMock(return_value=data["mastery_rows"])), \
             patch("app.services.kg_knowledge_pack.available_probes",
                   new=AsyncMock(return_value=data["probes"])):
            pack, gap = await KnowledgePackService().build_with_gap(
                FakeDb(), 1, course_id=1, node_uid="u-bfs", focus="discovery",
            )
        self.assertEqual(pack["status"], "ok")
        self.assertEqual(gap["schema_version"], "prerequisite-gap.v1")
        self.assertEqual(gap["status"], "ok")
        pack_uids = [item["node_uid"] for item in pack["prerequisites"]]
        gap_uids = [item["node_uid"] for item in gap["gaps"]]
        self.assertEqual(pack_uids, gap_uids[:len(pack_uids)])


if __name__ == "__main__":
    unittest.main()
