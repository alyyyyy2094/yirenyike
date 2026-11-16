"""偏好到提示词/规划的消费回归：模型替身，不调用外网或业务库。"""
import asyncio
from datetime import date
import json
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from app.agent.preference_prompt import chat_preference_prompt
from app.schemas.preferences import ChatPreferences
from app.schemas.chat import QuickChatRequest, DeepChatRequest, GuidedChatRequest
from app.api.chat import quick_chat_stream, deep_chat_stream, guided_chat_stream, QUICK_ANSWER_GUARD
from app.agent.context import current_preferences
from app.agent.schemas import AgentChatRequest
from app.agent.router import agent_chat_stream
from app.agent.orchestrator import AgentOrchestrator


async def drain(response):
    return ''.join([part if isinstance(part, str) else part.decode() async for part in response.body_iterator])


class PreferencePromptTests(unittest.IsolatedAsyncioTestCase):
    async def test_quick_deep_guided_use_same_style_and_keep_explicit_guard(self):
        pref = ChatPreferences(explanation_style='example', strictness='socratic')
        captured = []
        async def stream(messages, **kwargs):
            captured.append(messages)
            yield {'content': 'ok'}
        llm = SimpleNamespace(stream=stream)
        with patch('app.api.chat.LLMClient', return_value=llm), \
             patch('app.api.chat._retrieve_textbook_context', AsyncMock(return_value='')):
            await drain(await quick_chat_stream(QuickChatRequest(message='栈是什么', preferences=pref, answer_guard=True)))
            await drain(await deep_chat_stream(DeepChatRequest(question='栈是什么', preferences=pref)))
            await drain(await guided_chat_stream(GuidedChatRequest(question_description='栈是什么', preferences=pref)))
        for messages in captured:
            self.assertIn('数据结构例子', messages[0]['content'])
            self.assertIn('有针对性的问题', messages[0]['content'])
            self.assertIn('不得改变当前回答模式', messages[0]['content'])
        self.assertTrue(captured[0][0]['content'].endswith(QUICK_ANSWER_GUARD))
        self.assertIn('学生已明确选择多例子', captured[0][0]['content'])
        self.assertIn('快答保持首句结论', captured[0][0]['content'])
        self.assertEqual(chat_preference_prompt(None), '')
        self.assertNotEqual(chat_preference_prompt(pref), chat_preference_prompt(ChatPreferences(explanation_style='exam')))

    async def test_agent_context_isolated_and_reset_after_success_and_error(self):
        captured = []
        class Agent:
            async def run(self, message, *args):
                await asyncio.sleep(0)
                text = AgentOrchestrator._build_system_prompt()
                captured.append((message, current_preferences.get().explanation_style, text))
                if message == '故障':
                    raise RuntimeError('仅用于验收')
                yield {'event': 'message', 'content': 'ok'}
        async def run(message, style):
            response = await agent_chat_stream(AgentChatRequest(user_id=7, message=message,
                preferences=ChatPreferences(explanation_style=style)))
            await drain(response)
            self.assertIsNone(current_preferences.get())
        with patch('app.agent.router.LLMClient', MagicMock()), \
             patch('app.agent.router.AgentOrchestrator', return_value=Agent()), \
             patch('app.agent.orchestrator.ToolRegistry.get_definitions', return_value=[]):
            await asyncio.gather(run('例子', 'example'), run('考试', 'exam'), run('故障', 'neutral'))
        self.assertEqual({m: s for m, s, _ in captured}, {'例子': 'example', '考试': 'exam', '故障': 'neutral'})
        self.assertIn('具体的数据结构例子', next(t for m, _, t in captured if m == '例子'))
        self.assertIn('考点、易错条件', next(t for m, _, t in captured if m == '考试'))


