"""原Windows PG只读报告的系统目录字段兼容回归。"""
import unittest

from tools.archive.audit_database import catalog_value


class CatalogValueTests(unittest.TestCase):
    def test_pg_catalog_char_bytes(self):
        self.assertEqual(catalog_value(b"p"), "p")
        self.assertEqual(catalog_value(b"f"), "f")
        self.assertEqual(catalog_value("约束".encode("utf-8")), "约束")

    def test_preserve_numbers_null_and_text(self):
        for value in (None, 0, 12, "vector(512)"):
            self.assertEqual(catalog_value(value), value)

    def test_invalid_encoding_must_not_silently_replace(self):
        with self.assertRaises(UnicodeDecodeError):
            catalog_value(b"\xff")
