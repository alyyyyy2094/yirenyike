"""模型 JSON 解析：围栏、重复键、前后说明和容量上限。"""
import unittest

from learning_agent.json_parse import parse_json_object


class JsonParseTests(unittest.TestCase):
    def test_fenced_json_is_accepted(self):
        self.assertEqual(parse_json_object('```json\n{"a": 1}\n```'), {"a": 1})

    def test_prose_around_object_is_accepted(self):
        self.assertEqual(parse_json_object('结果如下：{"a": 2} 请核对'), {"a": 2})

    def test_duplicate_keys_are_rejected(self):
        with self.assertRaises(ValueError):
            parse_json_object('{"a": 1, "a": 2}')

    def test_non_object_root_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_json_object("[1, 2]")

    def test_oversize_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_json_object('{"a": "' + "x" * 100 + '"}', max_chars=20)


if __name__ == "__main__":
    unittest.main()
