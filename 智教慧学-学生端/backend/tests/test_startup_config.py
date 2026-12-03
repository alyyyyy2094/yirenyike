"""启动配置与 .env.example 基线测试。"""
import unittest
from pathlib import Path
from unittest.mock import patch

from app.core.config import Settings, settings, validate_startup_config

ENV_EXAMPLE = Path(__file__).resolve().parents[2] / ".env.example"


class StartupConfigTests(unittest.TestCase):
    def test_env_example_contains_required_runtime_fields(self):
        text = ENV_EXAMPLE.read_text(encoding="utf-8")
        for key in (
            "DEBUG=",
            "CORS_ORIGINS=",
            "DATABASE_URL=",
            "JWT_SECRET_KEY=",
            "AI_SERVICE_URL=",
            "AI_SERVICE_TOKEN=",
            "SERVICE_TOKEN=",
            "AGE_HOST=",
        ):
            self.assertIn(key, text, key)

    def test_env_example_is_loadable_after_local_model_fields_removed(self):
        loaded = Settings(_env_file=ENV_EXAMPLE)
        self.assertIn("http://localhost:8008", loaded.CORS_ORIGINS)
        self.assertEqual(loaded.AI_SERVICE_TOKEN, loaded.SERVICE_TOKEN)

    def test_cors_origins_accepts_comma_separated_values(self):
        loaded = Settings(
            _env_file=None,
            CORS_ORIGINS="http://localhost:8008, http://127.0.0.1:8008",
        )
        self.assertEqual(
            loaded.CORS_ORIGINS,
            ["http://localhost:8008", "http://127.0.0.1:8008"],
        )

    def test_cors_origins_accepts_json_values(self):
        loaded = Settings(
            _env_file=None,
            CORS_ORIGINS='["http://localhost:8008"]',
        )
        self.assertEqual(loaded.CORS_ORIGINS, ["http://localhost:8008"])

    def test_startup_config_rejects_mismatched_service_tokens(self):
        with patch.object(settings, "AI_SERVICE_TOKEN", "token-a"), \
             patch.object(settings, "SERVICE_TOKEN", "token-b"), \
             patch.object(settings, "CORS_ORIGINS", ["http://localhost:8008"]):
            with self.assertRaises(RuntimeError) as context:
                validate_startup_config()
        self.assertIn("必须一致", str(context.exception))

    def test_default_jwt_secret_is_rejected_even_in_debug(self):
        with patch.object(settings, "JWT_SECRET_KEY", "change-me-in-production"), \
             patch.object(settings, "AI_SERVICE_TOKEN", "ci-service-token"), \
             patch.object(settings, "SERVICE_TOKEN", "ci-service-token"), \
             patch.object(settings, "CORS_ORIGINS", ["http://localhost:8008"]):
            with self.assertRaises(RuntimeError) as context:
                validate_startup_config()
        self.assertIn("默认占位值", str(context.exception))

    def test_production_requires_long_jwt_and_service_tokens(self):
        with patch.object(settings, "DEBUG", False), \
             patch.object(settings, "JWT_SECRET_KEY", "short-secret"), \
             patch.object(settings, "AI_SERVICE_TOKEN", "x" * 40), \
             patch.object(settings, "SERVICE_TOKEN", "x" * 40), \
             patch.object(settings, "CORS_ORIGINS", ["http://localhost:8008"]):
            with self.assertRaises(RuntimeError) as context:
                validate_startup_config()
        self.assertIn("JWT_SECRET_KEY", str(context.exception))

        with patch.object(settings, "DEBUG", False), \
             patch.object(settings, "JWT_SECRET_KEY", "j" * 40), \
             patch.object(settings, "AI_SERVICE_TOKEN", "short"), \
             patch.object(settings, "SERVICE_TOKEN", "short"), \
             patch.object(settings, "CORS_ORIGINS", ["http://localhost:8008"]):
            with self.assertRaises(RuntimeError) as context:
                validate_startup_config()
        self.assertIn("AI_SERVICE_TOKEN", str(context.exception))

    def test_startup_config_rejects_empty_service_token(self):
        with patch.object(settings, "AI_SERVICE_TOKEN", "token-a"), \
             patch.object(settings, "SERVICE_TOKEN", ""), \
             patch.object(settings, "CORS_ORIGINS", ["http://localhost:8008"]):
            with self.assertRaises(RuntimeError) as context:
                validate_startup_config()
        self.assertIn("不能为空", str(context.exception))

    def test_current_test_environment_passes_startup_check(self):
        # conftest 已提供同一组 CI 占位服务令牌与默认 CORS。
        validate_startup_config()


if __name__ == "__main__":
    unittest.main()
