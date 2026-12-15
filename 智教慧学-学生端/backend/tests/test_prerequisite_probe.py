"""先修检查题选择：映射、题面生成与曝光去重入口。"""
import unittest
from unittest.mock import AsyncMock, patch

from app.services.prerequisite_probe import (
    available_probes,
    descriptor_for,
    select_probe,
)


class PrerequisiteProbeTests(unittest.IsolatedAsyncioTestCase):
    def test_primary_descriptor(self):
        descriptor = descriptor_for("图的遍历")
        self.assertIsNotNone(descriptor)
        self.assertEqual(descriptor["topic_key"], "section:6.3")
        self.assertEqual(descriptor["section_code"], "6.3")

    def test_select_probe_generates_answerable_question(self):
        question = select_probe("图的遍历", seen=set())
        self.assertIsNotNone(question)
        self.assertIn(question.key, question.choices)
        self.assertEqual(question.answer(question.key), (question.key,))
        prompt = question.prompt()
        self.assertIn(question.description, prompt)
        self.assertNotIn("正确答案", prompt)

    async def test_available_probes_marks_primary_when_question_exists(self):
        with patch("app.services.learning_general_resources.exposed_rule_variants",
                   new=AsyncMock(return_value=set())):
            probes = await available_probes(None, 1, 1)
        self.assertIn("图的遍历", probes)
        self.assertEqual(probes["图的遍历"]["section_code"], "6.3")

    async def test_available_probes_empty_when_no_question(self):
        with patch("app.services.learning_general_resources.exposed_rule_variants",
                   new=AsyncMock(return_value=set())), \
             patch("app.services.prerequisite_probe.select_probe", return_value=None):
            probes = await available_probes(None, 1, 1)
        self.assertEqual(probes, {})


if __name__ == "__main__":
    unittest.main()
