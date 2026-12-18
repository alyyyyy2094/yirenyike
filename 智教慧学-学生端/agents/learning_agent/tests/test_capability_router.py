import json
import unittest
from unittest.mock import AsyncMock

from pydantic import SecretStr

from learning_agent.capability_router import ROUTE_RULES, RouteCapabilityInput, decide_capability_route
from learning_agent.llm_planning import Completion
from learning_agent.settings import ModelSettings
from learning_agent.teaching_step import TeachingStepInput, decide_teaching_step


class CapabilityRouterTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.settings = ModelSettings(api_key=SecretStr("fixture-model"))

    async def _route_with_model_decision(self, message, decision, **kwargs):
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps(decision), 1, 1)
        return await decide_capability_route(
            self.settings,
            RouteCapabilityInput(student_id="101", course_id=10, message=message, **kwargs),
            fake,
        )

    async def test_router_accepts_knowledge_pack_and_forwards_to_model(self):
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps({
            "capability": "tutor", "confidence": 0.9, "reason": "对比讲解",
        }), 1, 1)
        pack = {
            "schema_version": "knowledge-pack.v1", "status": "ok", "course_id": 10,
            "current": {"node_uid": "u-bfs", "node_name": "广度优先搜索"},
            "prerequisites": [], "neighbors": [], "allowed_actions": ["explain"],
            "evidence_refs": [], "personal": None,
        }
        inputs = RouteCapabilityInput(
            student_id="101", course_id=10, message="BFS 和 DFS 有什么区别",
            knowledge_pack=pack,
        )
        result = await decide_capability_route(self.settings, inputs, fake)
        self.assertEqual(result["capability"], "tutor")
        sent = fake.complete.await_args.args[0]
        self.assertIn("knowledge_pack", sent[0]["content"])
        self.assertIn("knowledge_pack", sent[1]["content"])
        self.assertIn("u-bfs", sent[1]["content"])

    def test_router_rejects_invalid_knowledge_pack_shape_or_size(self):
        from pydantic import ValidationError
        with self.assertRaises(ValidationError):
            RouteCapabilityInput(
                student_id="101", course_id=10, message="hi", knowledge_pack="bad",
            )
        with self.assertRaises(ValidationError):
            RouteCapabilityInput(
                student_id="101", course_id=10, message="hi",
                knowledge_pack={"padding": "甲" * 4000},
            )

    async def test_router_old_request_without_pack_does_not_send_pack_field(self):
        fake = AsyncMock()
        fake.complete.return_value = Completion(json.dumps({
            "capability": "tutor", "confidence": 0.9, "reason": "讲解",
        }), 1, 1)
        result = await decide_capability_route(
            self.settings,
            RouteCapabilityInput(student_id="101", course_id=10, message="讲讲 BFS"),
            fake,
        )
        self.assertEqual(result["capability"], "tutor")
        self.assertNotIn("knowledge_pack", fake.complete.await_args.args[0][1]["content"])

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

    async def test_deterministic_continue_task_skips_model(self):
        for message in ("继续刚才的任务", "继续任务"):
            with self.subTest(message=message):
                fake = AsyncMock()
                result = await decide_capability_route(
                    self.settings,
                    RouteCapabilityInput(
                        student_id="101", course_id=10, message=message, has_task=True,
                    ),
                    fake,
                )
                self.assertEqual(result["capability"], "task")
                self.assertEqual(result["route_path"], "deterministic")
                self.assertEqual(result["matched_rules"], ["task_continue_command"])
                self.assertEqual(result["prompt_tokens"], 0)
                fake.complete.assert_not_awaited()

    async def test_deterministic_gate_leaves_ambiguous_and_cross_course_to_model(self):
        cases = (
            ("继续", {"has_task": False}),
            ("继续吧", {"has_task": True}),
            ("继续讲讲这道题", {"has_task": True}),
            ("继续，然后出一道题", {"has_task": True}),
            ("接着刚才那个，讲一下", {"has_task": True}),
            ("继续操作系统任务", {"has_task": True}),
            ("继续英语任务", {"has_task": True}),
            ("刚才那题重新来", {"has_task": True}),
        )
        for message, kwargs in cases:
            with self.subTest(message=message):
                fake = AsyncMock()
                fake.complete.return_value = Completion(json.dumps({
                    "capability": "tutor", "confidence": 0.8,
                }), 1, 1)
                result = await decide_capability_route(
                    self.settings,
                    RouteCapabilityInput(
                        student_id="101", course_id=10, message=message, **kwargs,
                    ),
                    fake,
                )
                self.assertEqual(result["route_path"], "model")
                self.assertEqual(fake.complete.await_count, 1)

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

    def test_route_rule_table_is_unique_and_described(self):
        rule_ids = [rule.rule_id for rule in ROUTE_RULES]
        self.assertEqual(len(rule_ids), len(set(rule_ids)))
        self.assertEqual(rule_ids[0], "no_task_task_downgrade")
        self.assertTrue(all(rule.description for rule in ROUTE_RULES))

    async def test_route_rules_cover_all_fallback_ids(self):
        cases = [
            (
                "no_task_task_downgrade", "暂停任务",
                {"capability": "task", "confidence": 0.8},
                {"has_task": False}, "tutor", True,
            ),
            (
                "answer_request_out_of_task", "直接告诉我答案",
                {"capability": "task", "confidence": 0.8},
                {"has_task": True}, "tutor", False,
            ),
            (
                "exam_answer_guard", "考试中，直接告诉我选哪个",
                {"capability": "tutor", "confidence": 0.8},
                {"has_task": True}, "tutor", False,
            ),
            (
                "out_of_scope_crawler", "帮我写 Python 爬虫",
                {"capability": "plan", "confidence": 0.8},
                {}, "tutor", False,
            ),
            (
                "hint_request_as_practice", "先别告诉我答案，给我个提示",
                {"capability": "tutor", "confidence": 0.8},
                {}, "practice", False,
            ),
            (
                "no_task_formal_control", "退出当前学习",
                {"capability": "tutor", "confidence": 0.8},
                {"has_task": False}, "tutor", True,
            ),
            (
                "practice_hint_limit", "我想先自己算，不要告诉我",
                {"capability": "practice", "confidence": 0.8},
                {}, "practice", False,
            ),
            (
                "practice_guided_request", "带我做一个 BFS 题",
                {"capability": "practice", "confidence": 0.8},
                {}, "practice", False,
            ),
            (
                "tutor_chapter_summary", "总结这一章",
                {"capability": "tutor", "confidence": 0.8},
                {}, "tutor", False,
            ),
            (
                "tutor_no_practice_explain", "我不想做题，你讲讲",
                {"capability": "tutor", "confidence": 0.8},
                {}, "tutor", False,
            ),
            (
                "tutor_textbook_source", "这个教材哪里写了",
                {"capability": "tutor", "confidence": 0.8},
                {}, "tutor", False,
            ),
            (
                "task_explicit_start", "开始学习 BFS",
                {"capability": "tutor", "confidence": 0.8},
                {"has_task": True}, "task", False,
            ),
            (
                "task_continue_command", "接着刚才的继续",
                {"capability": "tutor", "confidence": 0.8},
                {"has_task": True}, "task", False,
            ),
            (
                "demo_explicit_tokens", "画关键路径",
                {"capability": "demo", "confidence": 0.8},
                {}, "demo", False,
            ),
            (
                "demo_missing_graph", "画个深度优先的访问图看看",
                {"capability": "demo", "confidence": 0.8},
                {}, "demo", True,
            ),
            (
                "plan_review_command", "考前帮我安排一次快速回顾",
                {"capability": "plan", "confidence": 0.8},
                {}, "review", False,
            ),
            (
                "tutor_due_review", "昨天学的栈今天要复习吗",
                {"capability": "tutor", "confidence": 0.8},
                {}, "review", False,
            ),
            (
                "review_due_list", "有啥要复习的",
                {"capability": "review", "confidence": 0.8, "needs_clarification": True},
                {}, "review", False,
            ),
            (
                "diagnose_explicit_cue", "我为什么总在递归边界上出错",
                {"capability": "diagnose", "confidence": 0.8, "needs_clarification": True},
                {}, "diagnose", False,
            ),
            (
                "tutor_draw_command", "把这张图画出来",
                {"capability": "tutor", "confidence": 0.8},
                {}, "demo", True,
            ),
            (
                "multi_step_request", "先讲一下再出题",
                {
                    "capability": "tutor", "confidence": 0.8, "needs_clarification": True,
                    "actions": [
                        {"capability": "tutor", "instruction": "先讲一下"},
                        {"capability": "practice", "instruction": "再出一道题"},
                    ],
                },
                {}, "tutor", False,
            ),
            (
                "practice_topic_missing", "来点题",
                {"capability": "practice", "confidence": 0.8},
                {}, "practice", True,
            ),
            (
                "task_retry_last_question", "刚才那题重新来",
                {"capability": "task", "confidence": 0.8},
                {"has_task": True}, "task", False,
            ),
            (
                "casual_prompt", "随便",
                {"capability": "tutor", "confidence": 0.8},
                {}, "tutor", True,
            ),
            (
                "correction_with_context", "不是这个，是那个",
                {"capability": "tutor", "confidence": 0.8},
                {"history": ["学生：上一轮问题", "助教：上一轮回答"]}, "tutor", False,
            ),
            (
                "history_pronoun_followup", "它额外占多少空间",
                {"capability": "tutor", "confidence": 0.8},
                {"history": ["学生：BFS 为什么用队列？"]}, "tutor", False,
            ),
            (
                "task_why_wrong", "为什么错",
                {"capability": "tutor", "confidence": 0.8},
                {"has_task": True}, "tutor", False,
            ),
            (
                "current_capability_continue", "继续",
                {"capability": "demo", "confidence": 0.8},
                {"current": "demo"}, "demo", False,
            ),
            (
                "current_practice_more", "再给我一道",
                {"capability": "practice", "confidence": 0.8},
                {"current": "practice"}, "practice", False,
            ),
            (
                "current_example_present", "继续",
                {"capability": "tutor", "confidence": 0.8},
                {"current_example": {"array": [1, 2]}}, "tutor", False,
            ),
        ]
        seen = set()
        for rule_id, message, decision, kwargs, expected_capability, expected_needs in cases:
            with self.subTest(rule_id=rule_id):
                result = await self._route_with_model_decision(message, decision, **kwargs)
                seen.add(rule_id)
                self.assertIn(rule_id, result["matched_rules"])
                self.assertEqual(result["capability"], expected_capability)
                self.assertEqual(result["needs_clarification"], expected_needs)
                if rule_id in ("hint_request_as_practice", "practice_hint_limit"):
                    self.assertTrue(result["hints_only"])
                if rule_id == "no_task_task_downgrade":
                    self.assertEqual(
                        result["matched_rules"][:2],
                        ["no_task_task_downgrade", "no_task_formal_control"],
                    )
        self.assertEqual(seen, {rule.rule_id for rule in ROUTE_RULES})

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
