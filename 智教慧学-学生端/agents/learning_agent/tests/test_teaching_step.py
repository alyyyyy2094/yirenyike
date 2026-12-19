import unittest
from unittest.mock import AsyncMock, patch

import httpx
from pydantic import SecretStr, ValidationError

from learning_agent.llm_planning import Completion
from learning_agent.service import create_app
from learning_agent.settings import ModelSettings
from learning_agent.teaching_step import PROMPT, TeachingStepInput, decide_teaching_step


PAYLOAD = {
    "student_id": "101",
    "schema_version": "teaching-step/1.0.0",
    "role": "coordinator",
    "course_id": 10,
    "section_uid": "node:6.3",
    "message": "我第 3 步队列写错了",
    "last_observation": {},
    "teaching_state": {
        "goal": {"text": "理解 BFS", "scope": "node:6.3", "version": 1, "status": "confirmed"},
        "constraints": [], "evidence": [
            {"id": "ev1", "kind": "submitted_attempt", "ref": "attempt:1",
             "summary": "第 3 步入队顺序不一致", "captured_at": "2026-11-20T10:00:00+08:00", "version": "1"}],
        "hypotheses": [], "strategy": {}, "budget": {}, "version": 3,
    },
    "available_actions": [{"name": "simulate_example", "description": "复算", "arguments": "{}"}],
    "available_experts": [{"role": "diagnosis", "description": "诊断", "purposes": ["explain_recent_error"]}],
    "budget": {"model_calls_left": 2, "expert_calls_left": 1, "tool_calls_left": 3, "steps_left": 4},
    "permissions": {"independent_check": False, "answer_permission": "material_only", "personalization": True},
}

DECISION = {
    "schema_version": "teaching-step/1.0.0",
    "kind": "wait",
    "strategy": "predict",
    "rationale": "先让学生预测下一次出队节点",
    "evidence_refs": ["ev1"],
    "hypothesis_updates": [],
    "condition_update": None,
    "action": None,
    "expert": None,
    "wait": {"kind": "learner_answer", "prompt": "下一次出队的是谁？",
             "expected_fields": ["node", "queue"], "binding": {}},
    "reply": "",
    "artifact": None,
    "expected_observation": "学生给出下一次出队节点与队列",
}


class TeachingStepTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.settings = ModelSettings(api_key=SecretStr("fixture-model"))

    async def test_coordinator_returns_decision_without_account_identifier(self):
        inputs = TeachingStepInput.model_validate(PAYLOAD)
        fake = AsyncMock()
        fake.complete.return_value = Completion(__import__("json").dumps(DECISION), 30, 12)
        result = await decide_teaching_step(self.settings, inputs, fake)
        self.assertEqual(result["decision"]["kind"], "wait")
        self.assertEqual(result["decision"]["strategy"], "predict")
        self.assertEqual(result["completion_tokens"], 12)
        self.assertNotIn("student_id", fake.complete.await_args.args[0][1]["content"])

    async def test_personalization_context_is_optional_and_sent_to_model(self):
        inputs = TeachingStepInput.model_validate(dict(
            PAYLOAD, personalization_context={
                "weak_nodes": [{"node_name": "BFS", "mastery_band": "weak"}],
                "review_due_total": 2,
            },
            teaching_policy={"max_hint_rung": 2, "recommended_strategy": "verify"},
        ))
        fake = AsyncMock()
        fake.complete.return_value = Completion(__import__("json").dumps(DECISION), 30, 12)
        await decide_teaching_step(self.settings, inputs, fake)
        sent = fake.complete.await_args.args[0][1]["content"]
        self.assertIn("personalization_context", sent)
        self.assertIn("BFS", sent)
        self.assertIn("teaching_policy", sent)
        self.assertIn("max_hint_rung", sent)

    async def test_tool_arguments_json_string_is_normalized(self):
        inputs = TeachingStepInput.model_validate(PAYLOAD)
        fake = AsyncMock()
        decision = dict(
            DECISION, kind="tool", strategy="recalculate", wait=None,
            action={"name": "simulate_example", "arguments": __import__("json").dumps({
                "algorithm": "bfs", "edges": [["A", "B"]], "start": "A",
            })},
        )
        fake.complete.return_value = Completion(__import__("json").dumps(decision), 30, 12)
        result = await decide_teaching_step(self.settings, inputs, fake)
        self.assertEqual(result["decision"]["action"]["arguments"]["algorithm"], "bfs")

    async def test_demo_repair_normalizes_model_tool_key_at_the_transport_boundary(self):
        inputs = TeachingStepInput.model_validate(dict(PAYLOAD, capability="demo", last_observation={"kind": "demo_mismatch"}))
        fake = AsyncMock()
        decision = dict(DECISION, kind="tool", strategy="explain", wait=None, action={"tool": "simulate_example",
                        "arguments": {"algorithm": "merge_sort_full", "values": [7, 1, 6, 3]}})
        fake.complete.return_value = Completion(__import__("json").dumps(decision), 30, 12)
        result = await decide_teaching_step(self.settings, inputs, fake)
        self.assertEqual(result["decision"]["action"]["name"], "simulate_example")
        untouched = inputs.model_copy(update={"last_observation": {}})
        with self.assertRaises(ValidationError):
            await decide_teaching_step(self.settings, untouched, fake)

    async def test_condition_update_aliases_and_trailing_text_are_normalized(self):
        inputs = TeachingStepInput.model_validate(PAYLOAD)
        fake = AsyncMock()
        decision = dict(
            DECISION, kind="respond", strategy="clarify", wait=None, reply="已按新条件处理",
            condition_update={
                "id": "c1", "key": "capacity", "text": "容量改为 5",
                "old_value": 4, "new_value": 5, "source_quote": "容量是 5 不是 4",
            },
        )
        fake.complete.return_value = Completion(
            __import__("json").dumps(decision) + "\n<final>以上是本次决策。</final>", 30, 12)
        result = await decide_teaching_step(self.settings, inputs, fake)
        update = result["decision"]["condition_update"]
        self.assertEqual(update["constraint_id"], "c1")
        self.assertEqual(update["old_value"], "4")
        self.assertEqual(update["new_value"], "5")

    async def test_artifact_top_level_fields_are_folded_into_data(self):
        inputs = TeachingStepInput.model_validate(PAYLOAD)
        fake = AsyncMock()
        decision = dict(
            DECISION, kind="propose", strategy="explain", wait=None,
            artifact={"type": "teaching_response", "title": "层次访问",
                      "content": "队列先进先出", "key_points": ["逐层"],
                      "points": ["先发现先扩展"]},
        )
        fake.complete.return_value = Completion(__import__("json").dumps(decision), 30, 12)
        result = await decide_teaching_step(self.settings, inputs, fake)
        self.assertEqual(result["decision"]["artifact"]["data"]["title"], "层次访问")
        self.assertEqual(result["decision"]["artifact"]["data"]["key_points"], ["逐层"])
        self.assertEqual(result["decision"]["artifact"]["data"]["points"], ["先发现先扩展"])

    async def test_refuse_without_reply_gets_bounded_default_text(self):
        inputs = TeachingStepInput.model_validate(PAYLOAD)
        fake = AsyncMock()
        decision = dict(DECISION, kind="refuse", strategy="clarify", wait=None, reply="")
        fake.complete.return_value = Completion(__import__("json").dumps(decision), 30, 12)
        result = await decide_teaching_step(self.settings, inputs, fake)
        self.assertEqual(result["decision"]["kind"], "refuse")
        self.assertIn("只读范围", result["decision"]["reply"])

    async def test_tool_without_action_but_with_reply_becomes_respond(self):
        inputs = TeachingStepInput.model_validate(PAYLOAD)
        fake = AsyncMock()
        decision = dict(
            DECISION, kind="tool", strategy="recalculate", wait=None, action=None,
            reply="当前工具参数不完整，先保留已有核对结果。",
        )
        fake.complete.return_value = Completion(__import__("json").dumps(decision), 30, 12)
        result = await decide_teaching_step(self.settings, inputs, fake)
        self.assertEqual(result["decision"]["kind"], "respond")

    async def test_none_expected_observation_and_trailing_json_are_tolerated(self):
        inputs = TeachingStepInput.model_validate(PAYLOAD)
        fake = AsyncMock()
        decision = dict(DECISION, expected_observation=None)
        fake.complete.return_value = Completion(
            __import__("json").dumps(decision) + "\n补充说明", 30, 12)
        result = await decide_teaching_step(self.settings, inputs, fake)
        self.assertEqual(result["decision"]["expected_observation"], "")
        inputs = TeachingStepInput.model_validate(PAYLOAD)
        fake = AsyncMock()
        broken = dict(DECISION, kind="submit")
        fake.complete.return_value = Completion(__import__("json").dumps(broken), 30, 12)
        with self.assertRaises(ValidationError):
            await decide_teaching_step(self.settings, inputs, fake)
        missing = dict(DECISION, wait=None)
        fake.complete.return_value = Completion(__import__("json").dumps(missing), 30, 12)
        with self.assertRaises(ValidationError):
            await decide_teaching_step(self.settings, inputs, fake)

    async def test_knowledge_pack_is_optional_and_forwarded_without_student_id(self):
        pack = {
            "schema_version": "knowledge-pack.v1", "status": "ok", "course_id": 10,
            "current": {"node_uid": "u-bfs", "node_name": "广度优先搜索"},
            "prerequisites": [{"node_uid": "u-queue", "node_name": "队列"}],
            "neighbors": [], "allowed_actions": ["explain", "contrast"],
            "evidence_refs": [{"id": "ev:1", "kind": "card_quote",
                               "node_uid": "u-bfs", "quote": "实现依赖队列",
                               "chunk_id": "151"}],
            "personal": None,
        }
        inputs = TeachingStepInput.model_validate(dict(PAYLOAD, knowledge_pack=pack))
        fake = AsyncMock()
        fake.complete.return_value = Completion(__import__("json").dumps(DECISION), 30, 12)
        await decide_teaching_step(self.settings, inputs, fake)
        sent = fake.complete.await_args.args[0][1]["content"]
        self.assertIn("knowledge_pack", sent)
        self.assertIn("u-queue", sent)
        self.assertNotIn('"student_id"', sent)
        # 旧请求不带 knowledge_pack 仍兼容，且不向模型发送该字段。
        legacy = TeachingStepInput.model_validate(PAYLOAD)
        fake2 = AsyncMock()
        fake2.complete.return_value = Completion(__import__("json").dumps(DECISION), 30, 12)
        await decide_teaching_step(self.settings, legacy, fake2)
        self.assertNotIn('"knowledge_pack"', fake2.complete.await_args.args[0][1]["content"])

    def test_invalid_or_oversized_knowledge_pack_rejected(self):
        with self.assertRaises(ValidationError):
            TeachingStepInput.model_validate(dict(PAYLOAD, knowledge_pack="bad"))
        with self.assertRaises(ValidationError):
            TeachingStepInput.model_validate(dict(PAYLOAD, knowledge_pack={"big": "乙" * 4000}))

    async def test_answer_basis_modes_and_strict_fields(self):
        from learning_agent.teaching_step import AnswerBasis, TeachingStepDecision
        for mode in ("graph_verified", "unregistered_relation_general_knowledge", "no_basis"):
            decision = TeachingStepDecision.model_validate(dict(
                DECISION, kind="respond", strategy="contrast", wait=None,
                reply="图谱未登记，以下为通用知识说明。" if mode.startswith("unregistered") else "回答。",
                evidence_refs=["ev:1"] if mode == "graph_verified" else [],
                answer_basis={"mode": mode, "note": "测试"},
            ))
            self.assertEqual(decision.answer_basis.mode, mode)
        with self.assertRaises(ValidationError):
            TeachingStepDecision.model_validate(dict(
                DECISION, kind="respond", strategy="contrast", wait=None, reply="回答。",
                answer_basis={"mode": "freeform", "note": ""},
            ))
        with self.assertRaises(ValidationError):
            TeachingStepDecision.model_validate(dict(
                DECISION, kind="respond", strategy="contrast", wait=None, reply="回答。",
                answer_basis={"mode": "no_basis", "note": "", "extra": True},
            ))
        self.assertEqual(AnswerBasis.model_fields["mode"].annotation.__args__,
                         ("graph_verified", "unregistered_relation_general_knowledge", "no_basis"))

    async def test_delegation_rejects_wrong_service_or_student_before_model(self):
        app = create_app(self.settings, SecretStr("fixture-service"))

        with patch("learning_agent.service.decide_teaching_step", new=AsyncMock(
                return_value={"decision": DECISION})) as delegate:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                for token, student, expected in (("wrong", "101", 401), ("fixture-service", "102", 403),
                                                 ("fixture-service", "101", 200)):
                    response = await client.post("/teaching/step", json=PAYLOAD,
                        headers={"X-Service-Token": token, "X-Student-ID": student})
                    self.assertEqual(response.status_code, expected)
            self.assertEqual(delegate.await_count, 1)


class PromptScopeTests(unittest.TestCase):
    def test_challenge_requires_prior_evidence(self):
        self.assertIn("缺少上轮证据时不得声称已核实或直接认错", PROMPT)
        self.assertIn("没有当前快照时只说明条件", PROMPT)
        self.assertIn("继承可确认的结构与其他约束", PROMPT)

    def test_fact_card_prompt_only_expands_the_asked_fields(self):
        self.assertIn("只回答被问到的部分", PROMPT)
        self.assertIn("只选与当前问题直接相关的字段", PROMPT)
        self.assertIn("只给答案，不附 chunk_id", PROMPT)
        self.assertIn("审校与来源状态保存在回合元数据中", PROMPT)
        self.assertNotIn(
            "用 cards 的 conditions/complexity/steps/invariants/common_errors 组织回答",
            PROMPT,
        )

    def test_kg_fusion_prompt_rules_are_present(self):
        self.assertIn("knowledge_pack 是后端已核验的小包", PROMPT)
        self.assertIn("不得创造包外的节点、关系、原句或动作", PROMPT)
        self.assertIn("relation_only 只能说", PROMPT)
        self.assertIn("unseen 不得说", PROMPT)
        self.assertIn("answer_basis", PROMPT)
        self.assertIn("图谱未登记", PROMPT)
