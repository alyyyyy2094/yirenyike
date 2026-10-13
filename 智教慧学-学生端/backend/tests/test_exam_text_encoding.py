import unittest
import test_mastery_batch
from app.api.exam_gateway import _decode_paper_text


class PaperEncodingTests(unittest.TestCase):
    def test_chinese_formula_preserved_from_redis(self):
        text='栈：后进先出；∞；n³；图A→B'
        self.assertEqual(_decode_paper_text(text.encode('utf-8')),text)
        self.assertEqual(_decode_paper_text(text),text)

    def test_invalid_utf8_not_silently_replaced(self):
        with self.assertRaises(UnicodeDecodeError):
            _decode_paper_text(b'\xff')
