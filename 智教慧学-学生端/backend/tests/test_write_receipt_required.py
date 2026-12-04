"""写入口幂等：生产默认拒绝无 Idempotency-Key，过渡开关才放行。"""
from __future__ import annotations

import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app.core.config import settings
from app.schemas.learning_receipt import require_write_receipt


class WriteReceiptRequiredTests(unittest.TestCase):
    def test_production_rejects_missing_key(self):
        with patch.object(settings, "ALLOW_LEGACY_WRITE_WITHOUT_RECEIPT", False):
            with self.assertRaises(HTTPException) as caught:
                require_write_receipt(None)
            self.assertEqual(caught.exception.status_code, 422)
            self.assertIn("Idempotency-Key", caught.exception.detail)

    def test_legacy_switch_allows_missing_key(self):
        with patch.object(settings, "ALLOW_LEGACY_WRITE_WITHOUT_RECEIPT", True):
            self.assertIsNone(require_write_receipt(None))

    def test_existing_key_is_returned(self):
        with patch.object(settings, "ALLOW_LEGACY_WRITE_WITHOUT_RECEIPT", False):
            self.assertEqual(require_write_receipt("request-123"), "request-123")
