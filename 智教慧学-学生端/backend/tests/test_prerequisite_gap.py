"""先修缺口纯函数：消费 AI 闭包结果后的掌握度、why/where、相关性与决策。"""
import unittest

from app.services.prerequisite_gap import (
    ClosureItem,
    build_prerequisite_gap,
    build_why_where,
    classify_mastery,
    closure_from_result,
    mastery_confidence,
    resolve_node_by_text,
)


def _closure_item(
    uid, name, *, depth=1, relation="依赖", relation_kind="hard",
    path_soft=False, evidence_text="教材原文证据", layer="fact",
    review_status="reviewed", chunk_id="",
):
    return {
        "node_id": uid,
        "node_uid": uid,
        "node_name": name,
        "depth": depth,
        "relation": relation,
        "layer": layer,
        "review_status": review_status,
        "description": "",
        "evidence_text": evidence_text,
        "evidence_chunk_id": chunk_id,
        "relation_kind": relation_kind,
        "path_soft": path_soft,
    }


def _closure_result(
    *,
    status="ok",
    message="",
    current_uid="uid-bfs",
    current_name="广度优先搜索",
    closure=None,
):
    return {
        "schema_version": "prerequisite-closure.v1",
        "status": status,
        "message": message,
        "current": {
            "node_id": current_uid,
            "node_uid": current_uid,
            "node_name": current_name,
        },
        "closure": list(closure or []),
    }


def _mastery(uid, name, degree, answered):
    return {"node_uid": uid, "node_name": name, "degree": degree, "answered": answered}


PROBES = {
    "uid-fifo": {
        "kind": "queue_fifo",
        "section_uid": "uid-3.3",
        "method": "circular_queue",
        "question_hint": "循环队列容量 3，依次入队 A、B，出队一次，再入队 C，队首到队尾是什么？",
    },
}

BASE_CLOSURE = [
    _closure_item("uid-fifo", "队列：先进先出",
                  evidence_text="BFS 用队列保存待访问节点，队首出队决定访问顺序。"),
    _closure_item("uid-linear", "线性表", depth=2, evidence_text="先理解线性表，再学队列。"),
]


def _build(**overrides):
    values = {
        "closure_result": _closure_result(closure=BASE_CLOSURE),
        "focus": "fifo",
        "step": 3,
        "field": "next_vertex",
        "chosen": "D",
        "expected": "C",
        "mastery_rows": [],
        "probes": PROBES,
    }
    values.update(overrides)
    return build_prerequisite_gap(**values)


def _gap(result, uid):
    return next(gap for gap in result["gaps"] if gap["node_uid"] == uid)


def _soft_closure():
    return [
        _closure_item("uid-traversal", "图的遍历", evidence_text="先理解图的遍历与访问标记。"),
        _closure_item("uid-queue", "队列", relation="使用", relation_kind="soft",
                      path_soft=True, evidence_text="BFS 使用队列保存待访问元素。"),
        _closure_item("uid-fifo", "先进先出", depth=2, relation="基于", relation_kind="soft",
                      path_soft=True, evidence_text="队列遵循先进先出（FIFO）原则。"),
        _closure_item("uid-mark", "访问标记数组", relation="使用", relation_kind="soft",
                      path_soft=True, evidence_text="遍历需设访问标记数组防止重复访问。"),
    ]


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

    def test_status_passthrough_and_empty_closure(self):
        ambiguous = _build(closure_result=_closure_result(status="ambiguous"))
        self.assertEqual(ambiguous["status"], "ambiguous")
        self.assertEqual(ambiguous["gaps"], [])
        self.assertIn("同名", ambiguous["message"])
        unresolved = _build(closure_result=_closure_result(status="identity_unresolved"))
        self.assertEqual(unresolved["status"], "identity_unresolved")
        self.assertIn("身份", unresolved["message"])
        no_edges = _build(closure_result=_closure_result(status="no_prerequisite_edges"))
        self.assertEqual(no_edges["status"], "no_prerequisite_edges")
        empty = _build(closure_result=_closure_result(closure=[]))
        self.assertEqual(empty["status"], "no_prerequisite_edges")
        unavailable = _build(closure_result=_closure_result(status="graph_unavailable"))
        self.assertEqual(unavailable["status"], "graph_unavailable")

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

    def test_relevance_gate_discovery(self):
        result = _build(focus="discovery", mastery_rows=[_mastery("uid-fifo", "队列：先进先出", 1.2, 2)])
        fifo = _gap(result, "uid-fifo")
        self.assertEqual(fifo["relevance"], "related")
        self.assertEqual(result["decision"]["recommended"], "keep_current")

    def test_depth_two_confidence_medium(self):
        closure = [_closure_item("uid-deep", "Deep", depth=2)]
        result = _build(
            closure_result=_closure_result(closure=closure),
            mastery_rows=[_mastery("uid-deep", "Deep", 1.0, 2)],
        )
        deep = _gap(result, "uid-deep")
        self.assertEqual(deep["depth"], 2)
        self.assertEqual(deep["confidence"], "medium")

    def test_soft_usage_and_base_chain_from_bfs_to_fifo(self):
        result = _build(
            closure_result=_closure_result(closure=_soft_closure()),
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

    def test_soft_confidence_capped_medium(self):
        closure = [_closure_item(
            "uid-queue", "队列", relation="使用", relation_kind="soft",
            path_soft=True, evidence_text="队列按队首出队，先进先出。",
        )]
        result = _build(
            closure_result=_closure_result(closure=closure),
            mastery_rows=[_mastery("uid-queue", "队列", 2.34, 4)],
        )
        queue = _gap(result, "uid-queue")
        self.assertEqual(queue["confidence"], "medium")
        self.assertEqual(queue["strength"], "soft")
        self.assertEqual(queue["relation"], "使用")

    def test_hard_preferred_over_soft_same_depth(self):
        result = _build(
            closure_result=_closure_result(closure=_soft_closure()),
            focus="discovery",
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
        closure = [
            _closure_item("uid-traversal", "图的遍历", evidence_text="先理解访问标记。"),
            _closure_item("uid-mark", "访问标记数组", relation="使用", relation_kind="soft",
                          path_soft=True, evidence_text="访问标记数组。"),
        ]
        result = _build(
            closure_result=_closure_result(closure=closure),
            focus="discovery",
            mastery_rows=[_mastery("uid-mark", "访问标记数组", 2.14, 4)],
            probes={"uid-mark": {"kind": "graph_traversal", "section_code": "6.3"}},
        )
        self.assertEqual(result["decision"]["recommended"], "explain_only")
        self.assertIn("未确认", result["decision"]["reason"])
        self.assertEqual(result["decision"]["node_uid"], "uid-traversal")

    def test_closure_from_result_and_resolve_node_by_text(self):
        items = closure_from_result(_closure_result(closure=BASE_CLOSURE))
        self.assertEqual([item.node_uid for item in items], ["uid-fifo", "uid-linear"])
        nodes = [
            {"id": "short", "uid": "uid-short", "name": "BFS", "type": "Algorithm"},
            {"id": "long", "uid": "uid-long", "name": "广度优先搜索", "type": "Algorithm"},
            {"id": "chapter", "uid": "uid-ch", "name": "6.3 图的遍历", "type": "Chapter"},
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
