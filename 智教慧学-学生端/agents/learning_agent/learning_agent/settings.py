"""本地规划模型配置；凭据不进入输入、输出或调用记录。"""
from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import dotenv_values
from pydantic import Field, SecretStr, model_validator

from .shared import Contract, Identifier


class ModelSettings(Contract):
    base_url: str = "https://api.deepseek.com"
    model: Identifier = "deepseek-flash"
    api_key: SecretStr = Field(default_factory=lambda: SecretStr(""), repr=False)
    timeout_seconds: float = Field(default=30.0, ge=1, le=60)
    max_output_tokens: int = Field(default=2048, ge=256, le=8192)

    @model_validator(mode="after")
    def validate_url(self):
        parts = urlsplit(self.base_url)
        if not parts.hostname or parts.username or parts.password or parts.query or parts.fragment:
            raise ValueError("模型地址必须是没有凭据和查询参数的服务根地址")
        if parts.scheme != "https" and not (parts.scheme == "http" and parts.hostname in ("127.0.0.1", "localhost", "::1")):
            raise ValueError("模型地址使用 HTTPS；本机测试仅允许回环 HTTP")
        return self

    @classmethod
    def from_environment(cls, env_file: Path | None = None):
        values = dict(dotenv_values(env_file, interpolate=False)) if env_file is not None else {}
        values.update(os.environ)
        return cls(
            base_url=values.get("DEEPSEEK_BASE_URL") or "https://api.deepseek.com",
            model=values.get("DEEPSEEK_MODEL") or "deepseek-flash",
            api_key=SecretStr(values.get("DEEPSEEK_API_KEY") or ""),
            timeout_seconds=float(values.get("PLANNING_TIMEOUT_SECONDS") or "30"),
            max_output_tokens=int(values.get("PLANNING_MAX_OUTPUT_TOKENS") or "2048"),
        )
