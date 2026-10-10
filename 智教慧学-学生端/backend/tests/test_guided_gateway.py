"""引导式问答网关回归：登录契约 / 题目上下文以题库为准 / 判分状态服务端判定 / 答案仅讲解态注入。

mock DB 会话与 httpx 转发，不发真实请求、不调模型（ASGI 模式同 test_chat_profile）。
"""
import test_mastery_batch  # noqa: F401  复用测试环境占位配置
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import unittest

import httpx
from app.core.database import get_db
from app.core.deps import get_current_user
from app.main import app

QUESTION_ROW = SimpleNamespace(
    question_id=26,
    question_description="删除双链表中 p 所指结点，需要执行：p->prior->next = ____",
    question_type="Fill_blanks",
    question_options={"": "填指针表达式"},  # 异常形态也应被归一兜住
    kg_node_name="双链表删除",
    question_answer="p->next,p->prior",
    question_explanation="让 p 的前驱后继绕过 p 互连",
)
QUESTION_OPTIONS_DICT = SimpleNamespace(
    question_id=15,
    question_description="下列出栈序列中不可能得到的是？",
    question_type="single_choice",
    question_options={"A": "4，3，5，2，1", "B": "3，1，4，2，5"},
    kg_node_name="栈",
    question_answer="B",
    question_explanation="B 违反进出栈规则",
)


def _db_session(execute_results):
    """async_session 替身：db.execute 按 side_effect 依次返回结果对象。"""
    db = MagicMock()
    db.execute = AsyncMock(side_effect=execute_results)
    ctx = MagicMock()
    ctx.__aenter__ = AsyncMock(return_value=db)
    ctx.__aexit__ = AsyncMock(return_value=False)
    return ctx


def _question_result(question):
    return SimpleNamespace(scalar_one_or_none=lambda: question)


def _record_result(row):
    return SimpleNamespace(first=lambda: row)


def _capture_stream(captured):
    class Response:
        async def aiter_bytes(self):
            yield b"data: [DONE]\n\n"

    stream_context = MagicMock()
    stream_context.__aenter__ = AsyncMock(return_value=Response())
    stream_context.__aexit__ = AsyncMock(return_value=False)

    def stream(*args, **kwargs):
        captured.append({"args": args, **kwargs})
        return stream_context

    client_context = MagicMock()
    client_context.__aenter__ = AsyncMock(return_value=SimpleNamespace(stream=stream))
    client_context.__aexit__ = AsyncMock(return_value=False)
    return client_context


class GuidedGatewayTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        async def db_override():
            yield MagicMock()
        app.dependency_overrides[get_db] = db_override
        app.dependency_overrides[get_current_user] = lambda: {"id": 7, "user_type": "student"}
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")

    async def asyncTearDown(self):
        app.dependency_overrides.clear()
        await self.client.aclose()

    async def _post(self, payload, execute_results, captured):
        db_ctx = _db_session(execute_results)
        with patch("app.core.database.async_session", return_value=db_ctx), \
             patch("app.api.ai_gateway._build_reader_profile", new=AsyncMock(return_value={})), \
             patch("app.api.ai_gateway._build_stuck_context", new=AsyncMock(return_value=[])), \
             patch("app.api.ai_gateway.httpx.AsyncClient", return_value=_capture_stream(captured)):
            return await self.client.post("/api/ai/chat/guided", json=payload)

    async def test_requires_login(self):
        app.dependency_overrides.pop(get_current_user, None)
        response = await self.client.post("/api/ai/chat/guided", json={"question_id": 26})
        self.assertIn(response.status_code, (401, 403))

    async def test_missing_question_id_400(self):
        captured = []
        response = await self._post({}, [], captured)
        self.assertEqual(response.status_code, 400)

    async def test_question_not_found_404(self):
        captured = []
        response = await self._post(
            {"question_id": 999},
            [_question_result(None)],
            captured,
        )
        self.assertEqual(response.status_code, 404)

    async def test_context_from_db_unsubmitted_no_answer_injection(self):
        """题目上下文以题库为准（客户端伪造字段被忽略）；未提交 + 非 unveil → 不携带答案。"""
        captured = []
        response = await self._post(
            {
                "question_id": 26,
                "question_description": "客户端伪造题干",
                "question_type": "Q_A",  # 客户端伪造题型
                "kg_node_name": "客户端伪造知识点",
                "reference_answer": "客户端伪造答案",
                "student_answer": "我的作答",
                "level": 2,
            },
            [_question_result(QUESTION_ROW), _record_result(None)],
            captured,
        )
        self.assertEqual(response.status_code, 200)
        payload = captured[0]["json"]
        self.assertEqual(payload["question_description"], QUESTION_ROW.question_description)
        self.assertEqual(payload["question_type"], "Fill_blanks")
        self.assertEqual(payload["kg_node_name"], "双链表删除")
        self.assertEqual(payload["judge_status"], "unsubmitted")
        self.assertEqual(payload["level"], 2)
        self.assertEqual(payload["student_answer"], "我的作答")
        self.assertNotIn("reference_answer", payload)
        self.assertNotIn("question_explanation", payload)
        self.assertEqual(payload["reader_profile"], {})
        self.assertEqual(payload["stuck_points"], [])
        self.assertIn("/rag/chat/guided", captured[0]["args"][1])

    async def test_options_dict_normalized(self):
        """题库 options 的 json dict 形态归一为 "A. xxx" 列表（试测发现的形态）。"""
        captured = []
        response = await self._post(
            {"question_id": 15},
            [_question_result(QUESTION_OPTIONS_DICT), _record_result(None)],
            captured,
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            captured[0]["json"]["question_options"],
            ["A. 4，3，5，2，1", "B. 3，1，4，2，5"],
        )

    async def test_judged_failed_from_record_switches_lecture(self):
        """判分状态以做题记录最新行为准（客户端不可自选）：判错 → 讲解态注入参考答案。"""
        captured = []
        response = await self._post(
            {"question_id": 26, "judge_status": "unsubmitted"},  # 客户端伪判不采信
            [_question_result(QUESTION_ROW), _record_result((False, None))],
            captured,
        )
        self.assertEqual(response.status_code, 200)
        payload = captured[0]["json"]
        self.assertEqual(payload["judge_status"], "failed")
        self.assertEqual(payload["reference_answer"], QUESTION_ROW.question_answer)
        self.assertEqual(payload["question_explanation"], QUESTION_ROW.question_explanation)

    async def test_score_based_judgement_threshold(self):
        """主观题口径：do_score >= 6 → passed；< 6 → failed；分数行带答案注入。"""
        captured = []
        await self._post(
            {"question_id": 26},
            [_question_result(QUESTION_ROW), _record_result((None, 7.5))],
            captured,
        )
        self.assertEqual(captured[0]["json"]["judge_status"], "passed")
        self.assertIn("reference_answer", captured[0]["json"])

        await self._post(
            {"question_id": 26},
            [_question_result(QUESTION_ROW), _record_result((None, 3.0))],
            captured,
        )
        self.assertEqual(captured[1]["json"]["judge_status"], "failed")

    async def test_unveil_injects_answer_even_unsubmitted(self):
        """未提交但显式 unveil → 讲解态，注入题库参考答案。"""
        captured = []
        response = await self._post(
            {"question_id": 26, "unveil": True},
            [_question_result(QUESTION_ROW), _record_result(None)],
            captured,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("reference_answer", captured[0]["json"])


if __name__ == "__main__":
    unittest.main()
