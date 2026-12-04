"""启动配置与登录限流回归：默认密钥、CORS 解析、明文密码回退和失败窗口。"""
from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from pydantic import ValidationError

from app.core.config import Settings, is_strong_secret
from app.core.login_rate_limit import (
    check_login_allowed,
    clear_login_failures,
    login_rate_keys,
    record_login_failure,
    reset_login_rate_limit,
)
from app.core.security import verify_password

STRONG = "0123456789abcdef" * 2
WEAK = "change-me-in-production"
BASE = {
    "AI_SERVICE_URL": "http://127.0.0.1:8001",
    "AI_SERVICE_TOKEN": STRONG,
    "SERVICE_TOKEN": STRONG,
    "JWT_SECRET_KEY": STRONG,
    "AGE_HOST": "127.0.0.1",
    "AGE_PORT": "5432",
    "AGE_DB": "chuma",
    "AGE_USER": "chuma",
    "AGE_PASSWORD": "chuma",
    "AGE_GRAPH_NAME": "",
}


def make_settings(**overrides):
    env = {**BASE, **overrides}
    with patch.dict(os.environ, env, clear=True):
        return Settings(_env_file=None)


class StartupConfigTests(unittest.TestCase):
    def test_production_rejects_weak_or_missing_secrets(self):
        with self.assertRaises(ValidationError):
            make_settings(DEBUG="false", JWT_SECRET_KEY=WEAK)
        with self.assertRaises(ValidationError):
            make_settings(DEBUG="false", AI_SERVICE_TOKEN="short")
        with self.assertRaises(ValidationError):
            make_settings(DEBUG="false", SERVICE_TOKEN="")

    def test_debug_allows_placeholder_but_not_empty(self):
        settings = make_settings(DEBUG="true", JWT_SECRET_KEY=WEAK, AI_SERVICE_TOKEN=WEAK,
                                 SERVICE_TOKEN=WEAK)
        self.assertTrue(settings.DEBUG)
        self.assertEqual(
            set(settings.weak_secret_fields()),
            {"JWT_SECRET_KEY", "AI_SERVICE_TOKEN", "SERVICE_TOKEN"},
        )
        with self.assertRaises(ValidationError):
            make_settings(DEBUG="true", AI_SERVICE_TOKEN="")

    def test_cors_accepts_comma_and_json(self):
        self.assertEqual(
            make_settings(CORS_ORIGINS="http://a:8008, http://b:8008").CORS_ORIGINS,
            ["http://a:8008", "http://b:8008"],
        )
        self.assertEqual(
            make_settings(CORS_ORIGINS='["http://a:8008"]').CORS_ORIGINS,
            ["http://a:8008"],
        )

    def test_strong_secret_rejects_public_placeholders(self):
        self.assertTrue(is_strong_secret(STRONG))
        for value in (WEAK, "dev-only-change-me-use-openssl-rand-hex-32", "short", ""):
            self.assertFalse(is_strong_secret(value), value)


class LoginRateLimitTests(unittest.TestCase):
    def setUp(self):
        reset_login_rate_limit()

    def tearDown(self):
        reset_login_rate_limit()

    def test_five_failures_block_then_success_clears(self):
        keys = login_rate_keys("User@Example.com", "127.0.0.1")
        now = 1000.0
        for index in range(5):
            self.assertEqual(check_login_allowed(keys, now + index), 0)
            record_login_failure(keys, now + index)
        self.assertGreaterEqual(check_login_allowed(keys, now + 5), 55)
        clear_login_failures(keys)
        self.assertEqual(check_login_allowed(keys, now + 6), 0)

    def test_window_expiry_releases_limit(self):
        keys = login_rate_keys("user@example.com", None)
        for index in range(5):
            record_login_failure(keys, 1000.0 + index)
        self.assertGreater(check_login_allowed(keys, 1004.0), 0)
        self.assertEqual(check_login_allowed(keys, 1061.0), 0)


class PasswordFallbackTests(unittest.TestCase):
    def test_plaintext_never_matches(self):
        self.assertFalse(verify_password("plain", "plain"))
        self.assertFalse(verify_password("", ""))
        self.assertFalse(verify_password("secret1", "not-a-hash"))


if __name__ == "__main__":
    unittest.main()
