"""进程内学生限流：窗口内计数、不同学生隔离、0 表示关闭。"""
import unittest

from learning_agent.rate_limit import StudentRateLimiter


class RateLimiterTests(unittest.TestCase):
    def test_limit_and_isolation(self):
        limiter = StudentRateLimiter(2)
        self.assertTrue(limiter.allow("101"))
        self.assertTrue(limiter.allow("101"))
        self.assertFalse(limiter.allow("101"))
        self.assertTrue(limiter.allow("102"))

    def test_zero_disables(self):
        limiter = StudentRateLimiter(0)
        for _ in range(100):
            self.assertTrue(limiter.allow("101"))

    def test_clear_resets_window(self):
        limiter = StudentRateLimiter(1)
        self.assertTrue(limiter.allow("101"))
        self.assertFalse(limiter.allow("101"))
        limiter.clear()
        self.assertTrue(limiter.allow("101"))


if __name__ == "__main__":
    unittest.main()
