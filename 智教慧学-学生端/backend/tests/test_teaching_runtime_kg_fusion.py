"""Agent 与知识图谱融合接线：小包入参、AnswerBasis 硬校验与路由透传。"""
import unittest
from unittest.mock import AsyncMock

from app.services.teaching_runtime.capabilities.live import LiveCapabilityRouter
from app.services.teaching_runtime.capabilities.router import route_capability
from app.services.teaching_runtime.p4.coordinator import (
    CoordinatorError,
    build_step_input,
    validate_decision,
)
from app.services.teaching_runtime.p4.decisions import TeachingDecision
from app.services.teaching_runtime.p4.state import add_evidence, empty_state


def _state():
    state = empty_state()
    add_evidence(state, kind="tool", ref="state-ev", summary="已有教学证据")
    return state


def _pack(evidence=True, status="ok"):
    return {
        "schema_version": "knowledge-pack.v1",
        "status": status,
        "course_id": 1,
        "graph": {"name": "data_structures", "snapshot_version": "sha256:x", "stale": None},
        "current": {"node_uid": "u-bfs", "node_name": "广度优先搜索", "card": {
            "tier": "full", "summary": "用队列按层扩展",
            "common_errors": ["出队时才标记"], "exam_tips": [],
        }},
        "prerequisites": [],
        "neighbors": [],
        "allowed_actions": ["explain", "contrast", "prerequisite"],
        "evidence_refs": (
            [{"id": "ev:1", "kind": "card_quote", "node_uid": "u-bfs",
              "quote": "实现依赖队列", "chunk_id": "151"}] if evidence else []
        ),
        "personal": None,
        "limits": {"max_json_bytes": 6144},
    }


def _remaining():
    return {"model_calls": 3, "expert_calls": 1, "tool_calls": 4, "steps": 5}


def _respond(**extra):
    return TeachingDecision.model_validate({
        "kind": "respond", "strategy": "contrast", "reply": "两者区别在于……",
        **extra,
    })


class AnswerBasisValidationTests(unittest.TestCase):
    def test_missing_basis_rejected_when_pack_ok(self):
        with self.assertRaises(CoordinatorError) as ctx:
            validate_decision(
                _respond(), state=_state(), message="A 和 B 有什么区别",
                available_tool_names=set(), remaining=_remaining(), independent_check=False,
                knowledge_pack=_pack(),
            )
        self.assertIn("ANSWER_BASIS", str(ctx.exception))
        self.assertIn("answer_basis", str(ctx.exception))

    def test_graph_verified_requires_pack_evidence_ref(self):
        with self.assertRaises(CoordinatorError) as ctx:
            validate_decision(
                _respond(answer_basis={"mode": "graph_verified", "note": ""}),
                state=_state(), message="A 和 B 有什么区别",
                available_tool_names=set(), remaining=_remaining(), independent_check=False,
                knowledge_pack=_pack(),
            )
        self.assertIn("ANSWER_BASIS", str(ctx.exception))
        validate_decision(
            _respond(
                answer_basis={"mode": "graph_verified", "note": "卡片证据"},
                evidence_refs=["ev:1"],
            ),
            state=_state(), message="A 和 B 有什么区别",
            available_tool_names=set(), remaining=_remaining(), independent_check=False,
            knowledge_pack=_pack(),
        )
        # 只引用 teaching_state 里的证据而没引用小包证据仍不算图谱有据。
        state = _state()
        with self.assertRaises(CoordinatorError):
            validate_decision(
                _respond(
                    answer_basis={"mode": "graph_verified", "note": ""},
                    evidence_refs=["state-ev"],
                ),
                state=state, message="对比", available_tool_names=set(),
                remaining=_remaining(), independent_check=False, knowledge_pack=_pack(),
            )

    def test_unregistered_mode_requires_phrase_and_no_pack_citation(self):
        unregistered = _respond(
            reply="图上没有登记两者的直接关系。图谱未登记，按通用知识说明区别。",
            answer_basis={"mode": "unregistered_relation_general_knowledge", "note": ""},
        )
        validate_decision(
            unregistered, state=_state(), message="A 和 B 有什么关系",
            available_tool_names=set(), remaining=_remaining(), independent_check=False,
            knowledge_pack=_pack(),
        )
        with self.assertRaises(CoordinatorError):
            validate_decision(
                _respond(
                    reply="两者没有直接关系。",
                    answer_basis={"mode": "unregistered_relation_general_knowledge", "note": ""},
                ),
                state=_state(), message="A 和 B 有什么关系",
                available_tool_names=set(), remaining=_remaining(), independent_check=False,
                knowledge_pack=_pack(),
            )
        validate_decision(
            _respond(
                reply="图谱未登记，但引用 ev:1 作为当前概念背景。",
                evidence_refs=["ev:1"],
                answer_basis={"mode": "unregistered_relation_general_knowledge", "note": ""},
            ),
            state=_state(), message="A 和 B 有什么关系",
            available_tool_names=set(), remaining=_remaining(), independent_check=False,
            knowledge_pack=_pack(),
        )
        # 对照节点都没有登记关系时，即使引用了当前概念证据也不能标 graph_verified。
        pack_unregistered = _pack()
        pack_unregistered["counterparts"] = [{
            "node_uid": "u-bubble", "node_name": "冒泡排序", "relation": None,
            "direction": None, "layer": None, "evidence_status": "none",
        }]
        with self.assertRaises(CoordinatorError) as ctx:
            validate_decision(
                _respond(
                    reply="两者区别。", evidence_refs=["ev:1"],
                    answer_basis={"mode": "graph_verified", "note": ""},
                ),
                state=_state(), message="广度优先搜索和冒泡排序有什么区别",
                available_tool_names=set(), remaining=_remaining(), independent_check=False,
                knowledge_pack=pack_unregistered,
            )
        self.assertIn("unregistered", str(ctx.exception))
        validate_decision(
            _respond(
                reply="图谱未登记两者关系，按通用知识对比。",
                answer_basis={"mode": "unregistered_relation_general_knowledge", "note": ""},
            ),
            state=_state(), message="广度优先搜索和冒泡排序有什么区别",
            available_tool_names=set(), remaining=_remaining(), independent_check=False,
            knowledge_pack=pack_unregistered,
        )
        pack_with_relation = _pack()
        pack_with_relation["counterparts"] = [{
            "node_uid": "u-queue", "node_name": "队列", "relation": "依赖",
            "direction": "in", "layer": "fact", "evidence_status": "quoted",
        }]
        with self.assertRaises(CoordinatorError) as ctx:
            validate_decision(
                _respond(
                    reply="图谱未登记两者关系。",
                    answer_basis={"mode": "unregistered_relation_general_knowledge", "note": ""},
                ),
                state=_state(), message="BFS 和队列的关系",
                available_tool_names=set(), remaining=_remaining(), independent_check=False,
                knowledge_pack=pack_with_relation,
            )
        self.assertIn("graph_verified", str(ctx.exception))

    def test_no_basis_only_for_refuse_clarify_or_explicit_no_basis(self):
        refuse = TeachingDecision.model_validate({
            "kind": "refuse", "strategy": "clarify", "reply": "这个请求超出只读范围。",
            "answer_basis": {"mode": "no_basis", "note": ""},
        })
        validate_decision(
            refuse, state=_state(), message="给我答案", available_tool_names=set(),
            remaining=_remaining(), independent_check=False, knowledge_pack=_pack(),
        )
        with self.assertRaises(CoordinatorError):
            validate_decision(
                _respond(answer_basis={"mode": "no_basis", "note": ""}),
                state=_state(), message="对比", available_tool_names=set(),
                remaining=_remaining(), independent_check=False, knowledge_pack=_pack(),
            )
        explicit = _respond(
            reply="无法确认两者关系，暂无依据。",
            answer_basis={"mode": "no_basis", "note": ""},
        )
        validate_decision(
            explicit, state=_state(), message="对比", available_tool_names=set(),
            remaining=_remaining(), independent_check=False, knowledge_pack=_pack(),
        )

    def test_pack_unavailable_allows_omitted_basis_but_not_graph_verified(self):
        validate_decision(
            _respond(), state=_state(), message="对比 A 和 B",
            available_tool_names=set(), remaining=_remaining(), independent_check=False,
            knowledge_pack=_pack(status="graph_unavailable", evidence=False),
        )
        with self.assertRaises(CoordinatorError):
            validate_decision(
                _respond(answer_basis={"mode": "graph_verified", "note": ""}),
                state=_state(), message="对比 A 和 B",
                available_tool_names=set(), remaining=_remaining(), independent_check=False,
                knowledge_pack=_pack(status="graph_unavailable", evidence=False),
            )

    def test_non_required_strategy_may_omit_basis(self):
        decision = TeachingDecision.model_validate({
            "kind": "respond", "strategy": "predict", "reply": "先猜下一步。",
        })
        validate_decision(
            decision, state=_state(), message="先别告诉我", available_tool_names=set(),
            remaining=_remaining(), independent_check=False, knowledge_pack=_pack(),
        )


class KnowledgePackWiringTests(unittest.IsolatedAsyncioTestCase):
    def test_build_step_input_carries_knowledge_pack(self):
        payload = build_step_input(
            state=_state(), message="对比 BFS 和 DFS", last_observation={},
            student_id=1, course_id=1, section_uid="sec", independent_check=False,
            remaining=_remaining(), knowledge_pack=_pack(),
        )
        self.assertEqual(payload["knowledge_pack"]["schema_version"], "knowledge-pack.v1")
        self.assertEqual(payload["knowledge_pack"]["status"], "ok")

    async def test_route_capability_passes_pack_to_port(self):
        class Port:
            def __init__(self):
                self.kwargs = None

            async def route(self, **kwargs):
                self.kwargs = kwargs
                return {"capability": "tutor", "confidence": 0.9, "reason": "讲解"}

        port = Port()
        route = await route_capability(
            student_id=67, course_id=1, message="对比 BFS 和 DFS",
            port=port, knowledge_pack=_pack(),
        )
        self.assertEqual(route.capability, "tutor")
        self.assertEqual(port.kwargs["knowledge_pack"]["status"], "ok")

    async def test_live_router_includes_optional_pack_in_payload(self):
        client = AsyncMock()
        client.route_capability.return_value = {
            "capability": "tutor", "confidence": 0.8, "reason": "ok",
        }
        router = LiveCapabilityRouter(client=client)
        await router.route(
            student_id=67, course_id=1, message="对比 BFS 和 DFS", knowledge_pack=_pack(),
        )
        payload = client.route_capability.await_args.args[1]
        self.assertEqual(payload["knowledge_pack"]["status"], "ok")
        await router.route(student_id=67, course_id=1, message="普通问题")
        self.assertNotIn("knowledge_pack", client.route_capability.await_args.args[1])


if __name__ == "__main__":
    unittest.main()
