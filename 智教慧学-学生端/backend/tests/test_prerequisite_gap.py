"""先修缺口纯函数：闭包、掌握度状态、why/where、相关性与决策。"""
import unittest

from app.services.prerequisite_gap import (
    ClosureItem,
    build_prerequisite_gap,
    build_why_where,
    classify_mastery,
    mastery_confidence,
    resolve_node_by_text,
)


def _node(node_id, uid, name, node_type="Algorithm"):
    return {"id": node_id, "uid": uid, "name": name, "type": node_type}


def _edge(source, target, relationship_name="依赖", **overrides):
    base = {
        "source": source,
        "target": target,
        "relationship_name": relationship_name,
        "layer": "fact",
        "review_status": "reviewed",
        "evidence_text": "教材原文证据",
        "confidence": "high",
    }
    base.update(overrides)
    return base


def _mastery(uid, name, degree, answered):
    return {"node_uid": uid, "node_name": name, "degree": degree, "answered": answered}


NODES = [
    _node("bfs", "uid-bfs", "广度优先搜索"),
    _node("fifo", "uid-fifo", "队列：先进先出", "Concept"),
    _node("linear", "uid-linear", "线性表", "DataStructure"),
    _node("chapter", "uid-6.3", "6.3 图的遍历", "Chapter"),
    _node("dup1", "uid-dup1", "队列", "DataStructure"),
    _node("dup2", "uid-dup2", "队列", "DataStructure"),
    _node("same1", "uid-same", "同名一", "DataStructure"),
    _node("same2", "uid-same", "同名二", "DataStructure"),
]

EDGES = [
    _edge("fifo", "bfs", evidence_text="BFS 用队列保存待访问节点，队首出队决定访问顺序。"),
    _edge("linear", "fifo", evidence_text="先理解线性表，再学队列。"),
    _edge("chapter", "bfs", evidence_text="章节包含关系，不应进入先修闭包。"),
    _edge("linear", "bfs", layer="pedagogy", evidence_text="教学提示，不应作为硬先修。"),
    _edge("linear", "bfs", review_status="draft", evidence_text="未复核，不应作为硬先修。"),
]

PROBES = {
    "uid-fifo": {
        "kind": "queue_fifo",
        "section_uid": "uid-3.3",
        "method": "circular_queue",
        "question_hint": "循环队列容量 3，依次入队 A、B，出队一次，再入队 C，队首到队尾是什么？",
    },
}


def _build(**overrides):
    values = {
        "current_uid": "uid-bfs",
        "focus": "fifo",
        "step": 3,
        "field": "next_vertex",
        "chosen": "D",
        "expected": "C",
        "nodes": NODES,
        "edges": EDGES,
        "mastery_rows": [],
        "probes": PROBES,
    }
    values.update(overrides)
    return build_prerequisite_gap(**values)


def _gap(result, uid):
    return next(gap for gap in result["gaps"] if gap["node_uid"] == uid)


class PrerequisiteGapTests(unittest.TestCase):
    def test_positive_fifo_weak(self):
        result = _build(mastery_rows=[_mastery("uid-fifo", "队列：先进先出", 1.2, 2)])
        self.assertEqual(result["status"], "ok")
        fifo = _gap(result, "uid-fifo")
        self.assertEqual(fifo["depth"], 1)
        self.assertEqual(fifo["mastery"]["status"], "weak")
        self.assertEqual(fifo["confidence"], "high")
        self.assertEqual(fifo["relevance"], "direct")
        self.assertTrue(fifo["probe"]["available"])
        self.assertTrue(fifo["why"]["available"])
        self.assertTrue(fifo["where"]["available"])
        self.assertEqual(result["decision"]["recommended"], "probe_prerequisite")
        self.assertFalse(result["writes_mastery"])
        self.assertEqual(result["gaps"][0]["node_uid"], "uid-fifo")

    def test_mastered_negative(self):
        result = _build(mastery_rows=[_mastery("uid-fifo", "队列：先进先出", 4.5, 5)])
        fifo = _gap(result, "uid-fifo")
        self.assertEqual(fifo["mastery"]["status"], "mastered")
        self.assertEqual(result["decision"]["recommended"], "keep_current")

    def test_unseen_is_not_weak(self):
        result = _build(mastery_rows=[])
        fifo = _gap(result, "uid-fifo")
        self.assertEqual(fifo["mastery"]["status"], "unseen")
        self.assertEqual(fifo["confidence"], "low")
        self.assertNotIn("weak", [gap["mastery"]["status"] for gap in result["gaps"]])
        self.assertEqual(result["decision"]["recommended"], "explain_only")

    def test_unseen_without_probe_still_not_weak(self):
        result = _build(mastery_rows=[], probes={})
        self.assertEqual(_gap(result, "uid-fifo")["mastery"]["status"], "unseen")
        self.assertEqual(result["decision"]["recommended"], "explain_only")
        self.assertIn("未确认", result["decision"]["reason"])

    def test_ambiguous_current_by_name(self):
        result = _build(current_uid=None, current_name="队列")
        self.assertEqual(result["status"], "ambiguous")
        self.assertEqual(result["gaps"], [])

    def test_ambiguous_current_by_uid(self):
        result = _build(current_uid="uid-same", current_name=None)
        self.assertEqual(result["status"], "ambiguous")
        self.assertEqual(result["gaps"], [])

    def test_ambiguous_mastery_is_not_guessed(self):
        result = _build(mastery_rows=[
            _mastery("uid-x", "队列：先进先出", 1.0, 2),
            _mastery("uid-y", "队列：先进先出", 4.0, 4),
        ])
        fifo = _gap(result, "uid-fifo")
        self.assertEqual(fifo["mastery"]["status"], "ambiguous")
        self.assertEqual(len(fifo["mastery"]["candidates"]), 2)
        self.assertEqual(result["decision"]["recommended"], "keep_current")

    def test_uid_first_mastery(self):
        result = _build(mastery_rows=[
            _mastery("uid-fifo", "队列：先进先出", 1.2, 2),
            _mastery("uid-other", "队列：先进先出", 4.9, 9),
        ])
        self.assertEqual(_gap(result, "uid-fifo")["mastery"]["status"], "weak")

    def test_pedagogy_and_unreviewed_edges_are_excluded(self):
        result = _build(mastery_rows=[_mastery("uid-fifo", "队列：先进先出", 1.2, 2)])
        linear = _gap(result, "uid-linear")
        self.assertEqual(linear["depth"], 2)
        self.assertFalse(any(gap["node_uid"] == "uid-6.3" for gap in result["gaps"]))

    def test_direction_is_upstream_only(self):
        nodes = [_node("a", "uid-a", "A"), _node("b", "uid-b", "B")]
        forward = build_prerequisite_gap(
            current_uid="uid-b", nodes=nodes,
            edges=[_edge("a", "b")], mastery_rows=[],
        )
        self.assertEqual([gap["node_uid"] for gap in forward["gaps"]], ["uid-a"])
        reverse = build_prerequisite_gap(
            current_uid="uid-a", nodes=nodes,
            edges=[_edge("a", "b")], mastery_rows=[],
        )
        self.assertEqual(reverse["status"], "no_prerequisite_edges")

    def test_depth_limit(self):
        nodes = [
            _node("top", "uid-top", "Top"),
            _node("mid", "uid-mid", "Mid"),
            _node("deep", "uid-deep", "Deep"),
            _node("root", "uid-root", "Root"),
        ]
        edges = [_edge("mid", "top"), _edge("deep", "mid"), _edge("root", "deep")]
        shallow = build_prerequisite_gap(
            current_uid="uid-top", nodes=nodes, edges=edges, mastery_rows=[], max_depth=2,
        )
        self.assertEqual({gap["node_uid"]: gap["depth"] for gap in shallow["gaps"]},
                         {"uid-mid": 1, "uid-deep": 2})
        deeper = build_prerequisite_gap(
            current_uid="uid-top", nodes=nodes, edges=edges, mastery_rows=[], max_depth=3,
        )
        self.assertEqual({gap["node_uid"]: gap["depth"] for gap in deeper["gaps"]},
                         {"uid-mid": 1, "uid-deep": 2, "uid-root": 3})

    def test_cycle_does_not_loop(self):
        nodes = [_node("a", "uid-a", "A"), _node("b", "uid-b", "B")]
        result = build_prerequisite_gap(
            current_uid="uid-a", nodes=nodes,
            edges=[_edge("a", "b"), _edge("b", "a")], mastery_rows=[],
        )
        self.assertEqual([gap["node_uid"] for gap in result["gaps"]], ["uid-b"])

    def test_relevance_gate_discovery(self):
        result = _build(focus="discovery", mastery_rows=[_mastery("uid-fifo", "队列：先进先出", 1.2, 2)])
        fifo = _gap(result, "uid-fifo")
        self.assertEqual(fifo["relevance"], "related")
        self.assertEqual(result["decision"]["recommended"], "keep_current")

    def test_depth_two_confidence_medium(self):
        nodes = [
            _node("top", "uid-top", "Top"),
            _node("mid", "uid-mid", "Mid"),
            _node("deep", "uid-deep", "Deep"),
        ]
        result = build_prerequisite_gap(
            current_uid="uid-top", nodes=nodes,
            edges=[_edge("mid", "top"), _edge("deep", "mid")],
            mastery_rows=[_mastery("uid-deep", "Deep", 1.0, 2)],
        )
        deep = _gap(result, "uid-deep")
        self.assertEqual(deep["depth"], 2)
        self.assertEqual(deep["confidence"], "medium")

    def test_no_prerequisite_edges(self):
        result = _build(current_uid="uid-dup1")
        self.assertEqual(result["status"], "no_prerequisite_edges")

    def test_identity_unresolved(self):
        result = _build(current_uid="uid-missing")
        self.assertEqual(result["status"], "identity_unresolved")

    def _soft_graph(self):
        nodes = [
            _node("bfs", "uid-bfs", "广度优先搜索"),
            _node("queue", "uid-queue", "队列", "DataStructure"),
            _node("fifo", "uid-fifo", "先进先出", "Principle"),
            _node("traversal", "uid-traversal", "图的遍历", "Concept"),
            _node("mark", "uid-mark", "访问标记数组", "DataStructure"),
        ]
        edges = [
            _edge("traversal", "bfs",
                  evidence_text="先理解图的遍历与访问标记，再学按层入队的广度优先搜索。"),
            _edge("bfs", "queue", relationship_name="使用",
                  evidence_text="层次遍历依赖队列保存待访问元素。"),
            _edge("queue", "fifo", relationship_name="基于",
                  evidence_text="队列遵循先进先出（FIFO）原则。"),
            _edge("bfs", "mark", relationship_name="使用",
                  evidence_text="遍历需设访问标记数组防止重复访问。"),
        ]
        return nodes, edges

    def test_soft_usage_and_base_chain_from_bfs_to_fifo(self):
        nodes, edges = self._soft_graph()
        result = build_prerequisite_gap(
            current_uid="uid-bfs", focus="fifo", nodes=nodes, edges=edges,
            mastery_rows=[
                _mastery("uid-queue", "队列", 2.34, 4),
                _mastery("uid-fifo", "先进先出", 2.34, 3),
            ],
            probes={"uid-fifo": {
                "kind": "queue_fifo", "section_code": "3.3", "topic_key": "section:3.3",
            }},
        )
        fifo = _gap(result, "uid-fifo")
        self.assertEqual(fifo["depth"], 2)
        self.assertEqual(fifo["relation"], "基于")
        self.assertEqual(fifo["relation_kind"], "soft")
        self.assertEqual(fifo["strength"], "soft")
        self.assertTrue(fifo["path_soft"])
        self.assertEqual(fifo["mastery"]["status"], "weak")
        self.assertEqual(fifo["confidence"], "medium")
        self.assertEqual(fifo["relevance"], "direct")
        self.assertEqual(result["decision"]["recommended"], "probe_prerequisite")
        self.assertEqual(result["decision"]["node_uid"], "uid-fifo")
        self.assertEqual(result["gaps"][0]["node_uid"], "uid-fifo")

    def test_soft_direction_does_not_reverse(self):
        nodes, edges = self._soft_graph()
        result = build_prerequisite_gap(
            current_uid="uid-queue", focus=None, nodes=nodes, edges=edges, mastery_rows=[],
        )
        names = {gap["node_uid"] for gap in result["gaps"]}
        self.assertIn("uid-fifo", names)
        self.assertNotIn("uid-bfs", names)
        fifo = _gap(result, "uid-fifo")
        self.assertEqual(fifo["depth"], 1)
        self.assertEqual(fifo["relation"], "基于")
        self.assertTrue(fifo["path_soft"])

    def test_soft_confidence_capped_medium(self):
        nodes, _ = self._soft_graph()
        edges = [_edge(
            "bfs", "queue", relationship_name="使用",
            evidence_text="队列按队首出队，先进先出。",
        )]
        result = build_prerequisite_gap(
            current_uid="uid-bfs", focus="fifo", nodes=nodes, edges=edges,
            mastery_rows=[_mastery("uid-queue", "队列", 2.34, 4)],
        )
        queue = _gap(result, "uid-queue")
        self.assertEqual(queue["confidence"], "medium")
        self.assertEqual(queue["strength"], "soft")
        self.assertEqual(queue["relation"], "使用")

    def test_hard_preferred_over_soft_same_depth(self):
        nodes, edges = self._soft_graph()
        result = build_prerequisite_gap(
            current_uid="uid-bfs", focus="discovery", nodes=nodes, edges=edges,
            mastery_rows=[
                _mastery("uid-traversal", "图的遍历", 2.21, 4),
                _mastery("uid-mark", "访问标记数组", 2.14, 4),
            ],
            probes={
                "uid-traversal": {"kind": "graph_traversal", "section_code": "6.3"},
                "uid-mark": {"kind": "graph_traversal", "section_code": "6.3"},
            },
        )
        self.assertEqual(result["gaps"][0]["node_uid"], "uid-traversal")
        self.assertEqual(result["decision"]["recommended"], "probe_prerequisite")
        self.assertEqual(result["decision"]["node_uid"], "uid-traversal")

    def test_hard_unseen_not_overridden_by_soft_weak(self):
        nodes, _ = self._soft_graph()
        edges = [
            _edge("traversal", "bfs", evidence_text="先理解访问标记。"),
            _edge("bfs", "mark", relationship_name="使用", evidence_text="访问标记数组。"),
        ]
        result = build_prerequisite_gap(
            current_uid="uid-bfs", focus="discovery", nodes=nodes, edges=edges,
            mastery_rows=[_mastery("uid-mark", "访问标记数组", 2.14, 4)],
            probes={"uid-mark": {"kind": "graph_traversal", "section_code": "6.3"}},
        )
        self.assertEqual(result["decision"]["recommended"], "explain_only")
        self.assertIn("未确认", result["decision"]["reason"])
        self.assertEqual(result["decision"]["node_uid"], "uid-traversal")

    def test_resolve_node_by_text_prefers_longest_unique_name(self):
        nodes = [
            _node("short", "uid-short", "BFS"),
            _node("long", "uid-long", "广度优先搜索"),
            _node("chapter", "uid-ch", "6.3 图的遍历", "Chapter"),
        ]
        node = resolve_node_by_text(nodes, "我 BFS 广度优先搜索第 3 步错了")
        self.assertEqual(node["uid"], "uid-long")
        self.assertIsNone(resolve_node_by_text(nodes, "无关文本"))

    def test_classify_mastery(self):
        self.assertEqual(classify_mastery(0.0, 0), "unseen")
        self.assertEqual(classify_mastery(2.4, 3), "weak")
        self.assertEqual(classify_mastery(2.5, 3), "developing")
        self.assertEqual(classify_mastery(3.5, 3), "mastered")

    def test_confidence_matrix(self):
        self.assertEqual(mastery_confidence(1, "weak", 2), "high")
        self.assertEqual(mastery_confidence(1, "weak", 2, path_soft=True), "medium")
        self.assertEqual(mastery_confidence(1, "weak", 1), "medium")
        self.assertEqual(mastery_confidence(2, "weak", 2), "medium")
        self.assertEqual(mastery_confidence(3, "weak", 5), "low")
        self.assertEqual(mastery_confidence(1, "unseen", 0), "low")

    def test_why_where_unavailable_without_evidence_or_deviation(self):
        item = ClosureItem(
            node_id="x", node_uid="ux", node_name="前置", depth=1,
            relation="依赖", layer="fact", review_status="reviewed",
            description="", evidence_text="", evidence_chunk_id="",
        )
        why, where, what_if = build_why_where(
            item, current_name="当前", focus=None,
            step=None, field=None, chosen=None, expected=None,
        )
        self.assertEqual(why, {"available": False, "text": ""})
        self.assertFalse(where["available"])
        self.assertFalse(what_if["available"])

    def test_where_uses_first_deviation(self):
        item = ClosureItem(
            node_id="x", node_uid="ux", node_name="队列", depth=1,
            relation="依赖", layer="fact", review_status="reviewed",
            description="", evidence_text="教材证据", evidence_chunk_id="",
        )
        why, where, _ = build_why_where(
            item, current_name="广度优先搜索", focus="fifo",
            step=3, field="next_vertex", chosen="D", expected="C",
        )
        self.assertTrue(why["available"])
        self.assertTrue(where["available"])
        self.assertIn("第 3 步", where["text"])
        self.assertIn("C", where["text"])


if __name__ == "__main__":
    unittest.main()
