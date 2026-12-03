"""登录失败限流：5 次/60 秒，成功清空。"""
import unittest
from fastapi import HTTPException

from app.core.login_limiter import (
    clear_login_failures,
    check_login_allowed,
    record_login_failure,
    reset_login_limiter,
)


class LoginLimiterTests(unittest.TestCase):
    def setUp(self):
        reset_login_limiter()

    def tearDown(self):
        reset_login_limiter()

    def test_five_failures_lock_sixth_attempt(self):
        key = "student@example.com|127.0.0.1"
        for _ in range(5):
            check_login_allowed(key)
            record_login_failure(key)
        with self.assertRaises(HTTPException) as context:
            check_login_allowed(key)
        self.assertEqual(context.exception.status_code, 429)
        self.assertIn("Retry-After", context.exception.headers)

    def test_success_clears_failures(self):
        key = "student@example.com|127.0.0.1"
        for _ in range(4):
            record_login_failure(key)
        clear_login_failures(key)
        check_login_allowed(key)
        for _ in range(4):
            record_login_failure(key)
        check_login_allowed(key)

    def test_keys_are_isolated(self):
        for _ in range(5):
            record_login_failure("a@example.com|127.0.0.1")
        check_login_allowed("b@example.com|127.0.0.1")


if __name__ == "__main__":
    unittest.main()
