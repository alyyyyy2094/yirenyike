# -*- coding: utf-8 -*-
"""A405 栈题确定性前置：只命中明确 push/pop 序列。"""
import unittest

from app.services.teaching_runtime.p4.preflight import stack_operations_from_message


class StackPreflightTests(unittest.TestCase):
    def test_fixture_sequence_is_expanded(self):
        message = "依次把 A、B、C 压入栈，然后连续出栈两次。第二次出栈的是谁？栈里还剩什么？"
        self.assertEqual(
            stack_operations_from_message(message),
            ["push:A", "push:B", "push:C", "pop", "pop"],
        )

    def test_explicit_push_pop_is_preserved(self):
        self.assertEqual(
            stack_operations_from_message("请按 push:A、push:B、pop 演示"),
            ["push:A", "push:B", "pop"],
        )

    def test_concept_questions_do_not_trigger(self):
        for message in ("BFS 为什么用队列而不是栈？", "栈是什么？", "后进先出是什么意思？"):
            with self.subTest(message=message):
                self.assertIsNone(stack_operations_from_message(message))

    def test_push_without_pop_and_pop_without_push_do_not_trigger(self):
        self.assertIsNone(stack_operations_from_message("把 A、B、C 依次压入栈"))
        self.assertIsNone(stack_operations_from_message("连续出栈两次，第二次是谁？"))


if __name__ == "__main__":
    unittest.main()
