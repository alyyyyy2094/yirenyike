"""计划生成网关：未生成、校验未保存和真实存储故障不能混报。"""
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import test_mastery_batch  # noqa: F401
from app.api.ai_gateway import learning_plan


class PlanGenerationStateTests(unittest.IsolatedAsyncioTestCase):
    async def call(self, result, saved=None, failure=None):
        request = SimpleNamespace(json=AsyncMock(return_value={'stu_id': 1}), state=SimpleNamespace(user={'id': 1}))
        db = SimpleNamespace(scalars=AsyncMock(return_value=SimpleNamespace(all=lambda: [])))

        class Session:
            async def __aenter__(self):
                return db

            async def __aexit__(self, *args):
                return False

        client = SimpleNamespace(post=AsyncMock(return_value=SimpleNamespace(json=lambda: result)))

        class Client:
            async def __aenter__(self):
                return client

            async def __aexit__(self, *args):
                return False

        saver = AsyncMock(return_value=saved or {'plans_saved': 0, 'items_saved': 0}, side_effect=failure)
        with patch('app.core.database.async_session', return_value=Session()), \
             patch('app.services.plan_service.PlanService.pending_nodes', AsyncMock(return_value=[])), \
             patch('app.services.plan_service.PlanService.save_generated', saver), \
             patch('app.api.ai_gateway.httpx.AsyncClient', return_value=Client()):
            response = await learning_plan(request, current_user={'id': 1})
        return response, saver

    async def test_missing_dimension_is_not_generation_or_storage_failure(self):
        subject = {'course_id': 1, 'status': 'insufficient', 'plan': None,
                   'error': 'insufficient', 'missing_dimensions': ['学生端 AI 分析内容']}
        result, saver = await self.call({'subjects': [subject], 'error': None})
        self.assertEqual(result['plan_persisted']['reason'], 'not_generated')
        self.assertFalse(result['plan_persisted']['saved'])
        self.assertEqual(result['subjects'][0], subject)
        saver.assert_not_awaited()

    async def test_subject_database_error_does_not_attempt_save(self):
        result, saver = await self.call({'subjects': [{'status': 'db_error', 'plan': None}], 'error': None})
        self.assertEqual(result['plan_persisted']['reason'], 'not_generated')
        saver.assert_not_awaited()

    async def test_invalid_generated_plan_retains_text_and_reports_validation(self):
        subject = {'course_id': 1, 'status': 'ok', 'plan': {'overall_goal': '仍可显示的规划'}}
        result, saver = await self.call({'subjects': [subject], 'error': None})
        self.assertEqual(result['plan_persisted']['reason'], 'validation_failed')
        self.assertEqual(result['subjects'][0]['plan']['overall_goal'], '仍可显示的规划')
        saver.assert_awaited_once()

    async def test_actual_save_error_is_distinct_and_keeps_generated_content(self):
        result, _ = await self.call({'subjects': [{'status': 'ok', 'plan': {'overall_goal': '原生成内容'}}]},
                                    failure=RuntimeError('db down'))
        self.assertEqual(result['plan_persisted']['reason'], 'storage_error')
        self.assertEqual(result['subjects'][0]['plan']['overall_goal'], '原生成内容')

    async def test_success_reports_saved_without_failure_reason(self):
        result, _ = await self.call({'subjects': [{'status': 'ok', 'plan': {}}]},
                                    saved={'plans_saved': 1, 'items_saved': 3})
        self.assertEqual(result['plan_persisted'], {'saved': True, 'plans': 1, 'items': 3, 'reason': None})
