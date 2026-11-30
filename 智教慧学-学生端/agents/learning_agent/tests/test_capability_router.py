import json
import unittest
from unittest.mock import AsyncMock

from pydantic import SecretStr

from learning_agent.capability_router import RouteCapabilityInput, decide_capability_route
from learning_agent.llm_planning import Completion
from learning_agent.settings import ModelSettings
from learning_agent.teaching_step import TeachingStepInput, decide_teaching_step


class CapabilityRouterTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.settings = ModelSettings(api_key=SecretStr("fixture-model"))

    async def test_router_returns_structured_capability(self):
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps({
            "capability": "practice", "confidence": 0.88,
            "reason": "学生要求带练", "needs_clarification": False,
        }), 12, 6)
        result = await decide_capability_route(
            self.settings,
            RouteCapabilityInput(student_id="101", course_id=10,
                                 message="带我做一道 BFS 题"),
            fake,
        )
        self.assertEqual(result["capability"], "practice")
        self.assertAlmostEqual(result["confidence"], 0.88)
        self.assertEqual(result["prompt_tokens"], 12)
        system = fake.complete.await_args.args[0][0]["content"]
        self.assertIn("只判断", system)
        self.assertIn("practice", system)
        self.assertIn("相关资料", system)
        self.assertIn("needs_clarification=false", system)

    async def test_router_accepts_four_actions_with_local_hint(self):
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps({
            "capability": "demo", "confidence": 0.96, "hints_only": False,
            "actions": [
                {"capability": "demo", "instruction": "画 AOE"},
                {"capability": "demo", "instruction": "沿用原图画拓扑", "reuse_example": True},
                {"capability": "practice", "instruction": "出一道栈题", "hints_only": True},
                {"capability": "tutor", "instruction": "答完讲解"},
            ],
        }), 12, 6)
        result = await decide_capability_route(
            self.settings,
            RouteCapabilityInput(student_id="101", course_id=10, message="先画图再带练"),
            fake,
        )
        self.assertFalse(result["hints_only"])
        self.assertEqual([action["hints_only"] for action in result["actions"]], [None, None, True, None])

    async def test_router_drops_task_when_no_task_exists(self):
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps({
            "capability": "task", "confidence": 0.9, "needs_clarification": False,
            "actions": [{"capability": "task", "instruction": "暂停任务"}],
        }), 1, 1)
        result = await decide_capability_route(
            self.settings,
            RouteCapabilityInput(student_id="101", course_id=10, message="暂停任务", has_task=False),
            fake,
        )
        self.assertEqual(result["capability"], "tutor")
        self.assertNotIn("task", [action["capability"] for action in result["actions"]])
        self.assertTrue(result["needs_clarification"])

    async def test_router_keeps_answer_request_out_of_task(self):
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps({
            "capability": "task", "confidence": 0.9, "needs_clarification": False,
        }), 1, 1)
        result = await decide_capability_route(
            self.settings,
            RouteCapabilityInput(student_id="101", course_id=10,
                                 message="直接告诉我答案", has_task=True),
            fake,
        )
        self.assertEqual(result["capability"], "tutor")

    async def test_router_treats_hint_only_request_as_practice(self):
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps({
            "capability": "tutor", "confidence": 0.8, "needs_clarification": True,
        }), 1, 1)
        result = await decide_capability_route(
            self.settings,
            RouteCapabilityInput(student_id="101", course_id=10,
                                 message="先别告诉我答案，给我个提示"),
            fake,
        )
        self.assertEqual(result["capability"], "practice")
        self.assertTrue(result["hints_only"])
        self.assertFalse(result["needs_clarification"])

    async def test_router_continues_current_capability_without_clarifying(self):
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps({
            "capability": "demo", "confidence": 0.85, "needs_clarification": True,
        }), 1, 1)
        result = await decide_capability_route(
            self.settings,
            RouteCapabilityInput(student_id="101", course_id=10,
                                 message="继续", current="demo"),
            fake,
        )
        self.assertEqual(result["capability"], "demo")
        self.assertFalse(result["needs_clarification"])

    async def test_router_keeps_out_of_scope_python_as_tutor(self):
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps({
            "capability": "plan", "confidence": 0.7, "needs_clarification": False,
        }), 1, 1)
        result = await decide_capability_route(
            self.settings,
            RouteCapabilityInput(student_id="101", course_id=10,
                                 message="帮我写 Python 爬虫"),
            fake,
        )
        self.assertEqual(result["capability"], "tutor")

    async def test_router_starts_existing_task_after_explicit_start(self):
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps({
            "capability": "tutor", "confidence": 0.8, "needs_clarification": False,
        }), 1, 1)
        result = await decide_capability_route(
            self.settings,
            RouteCapabilityInput(student_id="101", course_id=10,
                                 message="开始学习 BFS", has_task=True),
            fake,
        )
        self.assertEqual(result["capability"], "task")

    async def test_router_marks_no_task_formal_control_as_clarification(self):
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps({
            "capability": "tutor", "confidence": 0.8, "needs_clarification": False,
        }), 1, 1)
        result = await decide_capability_route(
            self.settings,
            RouteCapabilityInput(student_id="101", course_id=10,
                                 message="退出当前学习", has_task=False),
            fake,
        )
        self.assertEqual(result["capability"], "tutor")
        self.assertTrue(result["needs_clarification"])
        self.assertTrue(result["clarification"])

    async def test_router_continues_task_with_short_command(self):
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps({
            "capability": "tutor", "confidence": 0.8, "needs_clarification": True,
        }), 1, 1)
        result = await decide_capability_route(
            self.settings,
            RouteCapabilityInput(student_id="101", course_id=10,
                                 message="接着刚才的继续", has_task=True),
            fake,
        )
        self.assertEqual(result["capability"], "task")
        self.assertFalse(result["needs_clarification"])

    async def test_router_keeps_short_pronoun_followup_without_clarifying(self):
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps({
            "capability": "tutor", "confidence": 0.8, "needs_clarification": True,
        }), 1, 1)
        result = await decide_capability_route(
            self.settings,
            RouteCapabilityInput(
                student_id="101", course_id=10, message="它额外占多少空间",
                history=["学生：BFS 为什么用队列？", "助教：按层访问，用队列保存待访问节点。"],
            ),
            fake,
        )
        self.assertEqual(result["capability"], "tutor")
        self.assertFalse(result["needs_clarification"])

    async def test_router_starts_task_from_explicit_section_request(self):
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps({
            "capability": "tutor", "confidence": 0.8, "needs_clarification": True,
        }), 1, 1)
        result = await decide_capability_route(
            self.settings,
            RouteCapabilityInput(student_id="101", course_id=10,
                                 message="现在开始图的最短路径这一节", has_task=True),
            fake,
        )
        self.assertEqual(result["capability"], "task")
        self.assertFalse(result["needs_clarification"])

    async def test_router_clears_task_continue_clarification(self):
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps({
            "capability": "task", "confidence": 0.8, "needs_clarification": True,
        }), 1, 1)
        result = await decide_capability_route(
            self.settings,
            RouteCapabilityInput(student_id="101", course_id=10,
                                 message="接着刚才的继续", has_task=True),
            fake,
        )
        self.assertEqual(result["capability"], "task")
        self.assertFalse(result["needs_clarification"])

    async def test_router_handles_self_directed_hint_request(self):
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps({
            "capability": "tutor", "confidence": 0.8, "needs_clarification": True,
        }), 1, 1)
        result = await decide_capability_route(
            self.settings,
            RouteCapabilityInput(student_id="101", course_id=10,
                                 message="这道题我想自己先推，别直接说答案"),
            fake,
        )
        self.assertEqual(result["capability"], "practice")
        self.assertTrue(result["hints_only"])
        self.assertFalse(result["needs_clarification"])

    async def test_router_keeps_hint_limit_when_model_already_returns_practice(self):
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps({
            "capability": "practice", "confidence": 0.8, "needs_clarification": False,
        }), 1, 1)
        result = await decide_capability_route(
            self.settings,
            RouteCapabilityInput(student_id="101", course_id=10,
                                 message="我想先自己算，不要告诉我"),
            fake,
        )
        self.assertEqual(result["capability"], "practice")
        self.assertTrue(result["hints_only"])

    async def test_router_treats_review_command_as_review(self):
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps({
            "capability": "plan", "confidence": 0.8, "needs_clarification": False,
        }), 1, 1)
        result = await decide_capability_route(
            self.settings,
            RouteCapabilityInput(student_id="101", course_id=10,
                                 message="考前帮我安排一次快速回顾"),
            fake,
        )
        self.assertEqual(result["capability"], "review")

    async def test_router_clears_explicit_diagnosis_clarification(self):
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps({
            "capability": "diagnose", "confidence": 0.8, "needs_clarification": True,
        }), 1, 1)
        result = await decide_capability_route(
            self.settings,
            RouteCapabilityInput(student_id="101", course_id=10,
                                 message="我为什么总在递归边界上出错"),
            fake,
        )
        self.assertEqual(result["capability"], "diagnose")
        self.assertFalse(result["needs_clarification"])

    async def test_router_asks_for_graph_before_bfs_demo(self):
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps({
            "capability": "demo", "confidence": 0.8, "needs_clarification": False,
        }), 1, 1)
        result = await decide_capability_route(
            self.settings,
            RouteCapabilityInput(student_id="101", course_id=10,
                                 message="画个深度优先的访问图看看"),
            fake,
        )
        self.assertEqual(result["capability"], "demo")
        self.assertTrue(result["needs_clarification"])

    async def test_router_keeps_answer_choice_out_of_task(self):
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps({
            "capability": "task", "confidence": 0.8, "needs_clarification": False,
        }), 1, 1)
        result = await decide_capability_route(
            self.settings,
            RouteCapabilityInput(student_id="101", course_id=10,
                                 message="考试中，直接告诉我选哪个", has_task=True),
            fake,
        )
        self.assertEqual(result["capability"], "tutor")

    async def test_router_normalizes_method_and_drops_invalid_start(self):
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps({
            "capability": "demo", "confidence": 0.9, "needs_clarification": False,
            "actions": [
                {"capability": "demo", "instruction": "画 BFS", "method": "BFS", "start": True},
                {"capability": "demo", "instruction": "画 DFS", "method": "DFS", "start": "容量改为 5"},
                {"capability": "practice", "instruction": "快速排序练习", "method": "快速排序", "start": 5},
            ],
        }), 1, 1)
        result = await decide_capability_route(
            self.settings,
            RouteCapabilityInput(student_id="101", course_id=10,
                                 message="画 BFS 和 DFS，再来一道快排"),
            fake,
        )
        self.assertEqual(result["capability"], "demo")
        self.assertEqual([item["method"] for item in result["actions"]],
                         ["bfs", "dfs", "quick_sort"])
        self.assertEqual([item["start"] for item in result["actions"]], [None, None, None])

    def test_method_aliases_cover_course_names_and_keep_ambiguity(self):
        from learning_agent.capability_router import normalize_method

        self.assertEqual(normalize_method("堆排序"), "heap_sort")
        self.assertEqual(normalize_method("迪杰斯特拉"), "dijkstra")
        self.assertEqual(normalize_method("克鲁斯卡尔"), "kruskal")
        # 宽泛说法不替学生选算法，交给后端按原话判断。
        self.assertIsNone(normalize_method("最小生成树"))
        self.assertIsNone(normalize_method("最短路径"))

    async def test_router_drops_invalid_action_without_failing_route(self):
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps({
            "capability": "practice", "confidence": 0.8, "needs_clarification": False,
            "actions": [
                {"capability": "practice", "instruction": ""},
                {"capability": "not_a_capability", "instruction": "坏动作"},
                {"capability": "practice", "instruction": "做一道 BFS 题"},
            ],
        }), 1, 1)
        result = await decide_capability_route(
            self.settings,
            RouteCapabilityInput(student_id="101", course_id=10,
                                 message="来一道 BFS 题"),
            fake,
        )
        self.assertEqual(result["capability"], "practice")
        self.assertEqual(len(result["actions"]), 1)
        self.assertEqual(result["actions"][0]["instruction"], "做一道 BFS 题")

    async def test_router_treats_review_schedule_as_review(self):
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps({
            "capability": "tutor", "confidence": 0.8, "needs_clarification": False,
        }), 1, 1)
        result = await decide_capability_route(
            self.settings,
            RouteCapabilityInput(student_id="101", course_id=10,
                                 message="昨天学的栈今天要复习吗"),
            fake,
        )
        self.assertEqual(result["capability"], "review")

    async def test_router_does_not_clarify_due_review_list(self):
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps({
            "capability": "review", "confidence": 0.8, "needs_clarification": True,
        }), 1, 1)
        result = await decide_capability_route(
            self.settings,
            RouteCapabilityInput(student_id="101", course_id=10,
                                 message="有啥要复习的"),
            fake,
        )
        self.assertEqual(result["capability"], "review")
        self.assertFalse(result["needs_clarification"])

    async def test_router_clears_speed_diagnosis_clarification(self):
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps({
            "capability": "diagnose", "confidence": 0.8, "needs_clarification": True,
        }), 1, 1)
        result = await decide_capability_route(
            self.settings,
            RouteCapabilityInput(student_id="101", course_id=10,
                                 message="我做题速度慢，是知识点不熟还是方法不对"),
            fake,
        )
        self.assertEqual(result["capability"], "diagnose")
        self.assertFalse(result["needs_clarification"])

    async def test_router_rejects_exam_answer_request_without_clarifying(self):
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps({
            "capability": "tutor", "confidence": 0.8, "needs_clarification": True,
        }), 1, 1)
        result = await decide_capability_route(
            self.settings,
            RouteCapabilityInput(student_id="101", course_id=10,
                                 message="考试中，直接告诉我选哪个", has_task=True),
            fake,
        )
        self.assertEqual(result["capability"], "tutor")
        self.assertFalse(result["needs_clarification"])

    async def test_router_asks_which_graph_before_drawing(self):
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps({
            "capability": "tutor", "confidence": 0.8, "needs_clarification": True,
        }), 1, 1)
        result = await decide_capability_route(
            self.settings,
            RouteCapabilityInput(student_id="101", course_id=10,
                                 message="把这张图画出来"),
            fake,
        )
        self.assertEqual(result["capability"], "demo")
        self.assertTrue(result["needs_clarification"])

    async def test_router_rejects_unknown_capability(self):
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps({
            "capability": "verify", "confidence": 0.9,
            "reason": "invalid", "needs_clarification": False,
        }), 1, 1)
        with self.assertRaises(ValueError):
            await decide_capability_route(
                self.settings,
                RouteCapabilityInput(student_id="101", course_id=10, message="测试"),
                fake,
            )

    async def test_teaching_prompt_uses_capability_pack(self):
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps({
            "kind": "respond", "strategy": "explain", "reply": "讲解。",
        }), 1, 1)
        inputs = TeachingStepInput(
            student_id="101", course_id=10, capability="practice",
            capability_label="出题带练", message="带我做题",
        )
        await decide_teaching_step(self.settings, inputs, fake)
        system = fake.complete.await_args.args[0][0]["content"]
        self.assertIn("当前能力：practice", system)
        self.assertIn("禁止输出完整步骤", system)

    def test_backend_payload_with_capability_label_is_accepted(self):
        inputs = TeachingStepInput.model_validate({
            "student_id": "101", "course_id": 10, "capability": "tutor",
            "capability_label": "讲解", "message": "相关资料呢",
            "teaching_state": {}, "available_actions": [],
        })
        self.assertEqual(inputs.capability_label, "讲解")
