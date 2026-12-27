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
    model_proxy: str | None = Field(default=None, repr=False)
    model: Identifier = "deepseek-flash"
    api_key: SecretStr = Field(default_factory=lambda: SecretStr(""), repr=False)
    timeout_seconds: float = Field(default=30.0, ge=1, le=60)
    max_output_tokens: int = Field(default=4096, ge=256, le=8192)
    visual_timeout_seconds: float = Field(default=120.0, ge=1, le=120)
    visual_plan_max_output_tokens: int = Field(default=1024, ge=128, le=4096)
    visual_max_output_tokens: int = Field(default=24576, ge=512, le=100000)
    visual_rate_limit_per_minute: int = Field(default=10, ge=0, le=600)
    # W14 有状态反馈实验端点；默认关闭，不改变既有 /visual-apps 调用链。
    visual_loop_experiment_enabled: bool = False
    # 结构化决策默认低温度；讲解类调用可在单次请求里覆盖。
    temperature: float = Field(default=0.2, ge=0, le=2)
    top_p: float | None = Field(default=None, ge=0, le=1)
    # 单个 Agent 进程同时向上游发起的模型请求上限；等待超时按 MODEL_BUSY 失败关闭。
    max_concurrency: int = Field(default=16, ge=1, le=128)
    # 仅对 429/5xx 等可重试状态做有界指数退避；流式正文一旦发布不再重试。
    max_retries: int = Field(default=2, ge=0, le=3)
    retry_base_seconds: float = Field(default=0.5, ge=0.1, le=5)
    # 进程内按学生分钟级限流；0 表示关闭。多实例部署时按实例计数。
    rate_limit_per_minute: int = Field(default=30, ge=0, le=600)
    # 路由短 TTL 缓存；0 表示关闭。多实例部署时按实例计数。
    route_cache_ttl_seconds: int = Field(default=0, ge=0, le=3600)
    route_cache_max_entries: int = Field(default=256, ge=1, le=4096)
    agent_enabled: bool = True
    # 请求体上限只用于防御异常大载荷，正常教学上下文远低于该值。
    max_request_bytes: int = Field(default=512_000, ge=16_384, le=8_000_000)
    # 部署时写入构建标识，供 /version 与发布核对使用；不参与业务判断。
    build_id: str = Field(default="unknown", min_length=1, max_length=80)
    # 服务间请求签名；留空时只校验服务令牌，兼容本机/旧部署。
    signing_secret: SecretStr = Field(default_factory=lambda: SecretStr(""), repr=False)
    signature_skew_seconds: int = Field(default=300, ge=30, le=3600)
    signing_nonce_ttl_seconds: int = Field(default=600, ge=60, le=86400)
    # 多实例 shared nonce；为空时使用进程内去重。
    signing_nonce_redis_url: str = ""

    @model_validator(mode="after")
    def validate_signing(self):
        if self.signing_nonce_ttl_seconds < self.signature_skew_seconds * 2:
            raise ValueError("nonce TTL 必须至少等于签名时间窗的两倍")
        return self

    @model_validator(mode="after")
    def validate_url(self):
        if self.model_proxy:
            from ipaddress import IPv4Address
            proxy = urlsplit(self.model_proxy)
            if (proxy.scheme != "http" or not proxy.hostname or proxy.port != 18504
                    or not IPv4Address(proxy.hostname).is_private or proxy.username is not None
                    or proxy.path or proxy.query or proxy.fragment
                    or urlsplit(self.base_url).hostname != "api.deepseek.com"):
                raise ValueError("模型隧道仅允许指定私网转发地址和 DeepSeek 服务")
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
        top_p = values.get("PLANNING_TOP_P")
        return cls(
            base_url=values.get("DEEPSEEK_BASE_URL") or "https://api.deepseek.com",
            model_proxy=values.get("PLANNING_MODEL_PROXY") or None,
            model=values.get("DEEPSEEK_MODEL") or "deepseek-flash",
            api_key=SecretStr(values.get("DEEPSEEK_API_KEY") or ""),
            timeout_seconds=float(values.get("PLANNING_TIMEOUT_SECONDS") or "30"),
            max_output_tokens=int(values.get("PLANNING_MAX_OUTPUT_TOKENS") or "4096"),
            visual_timeout_seconds=float(values.get("PLANNING_VISUAL_TIMEOUT_SECONDS") or "120"),
            visual_plan_max_output_tokens=int(values.get("PLANNING_VISUAL_PLAN_MAX_OUTPUT_TOKENS") or "1024"),
            visual_max_output_tokens=int(values.get("PLANNING_VISUAL_MAX_OUTPUT_TOKENS") or "24576"),
            visual_rate_limit_per_minute=int(values.get("PLANNING_VISUAL_RATE_LIMIT_PER_MINUTE") or "10"),
            visual_loop_experiment_enabled=(values.get("PLANNING_VISUAL_LOOP_EXPERIMENT") or "false")
            .strip().lower() not in {"0", "false", "no", "off"},
            temperature=float(values.get("PLANNING_TEMPERATURE") or "0.2"),
            top_p=float(top_p) if top_p not in (None, "") else None,
            max_concurrency=int(values.get("PLANNING_MAX_CONCURRENCY") or "16"),
            max_retries=int(values.get("PLANNING_MAX_RETRIES") or "2"),
            retry_base_seconds=float(values.get("PLANNING_RETRY_BASE_SECONDS") or "0.5"),
            rate_limit_per_minute=int(values.get("PLANNING_RATE_LIMIT_PER_MINUTE") or "30"),
            route_cache_ttl_seconds=int(values.get("PLANNING_ROUTE_CACHE_TTL_SECONDS") or "0"),
            route_cache_max_entries=int(values.get("PLANNING_ROUTE_CACHE_MAX_ENTRIES") or "256"),
            agent_enabled=(values.get("PLANNING_AGENT_ENABLED") or "true").strip().lower()
            not in {"0", "false", "no", "off"},
            max_request_bytes=int(values.get("PLANNING_MAX_REQUEST_BYTES") or "512000"),
            build_id=values.get("PLANNING_BUILD_ID") or "unknown",
            signing_secret=SecretStr(values.get("PLANNING_SIGNING_SECRET") or ""),
            signature_skew_seconds=int(values.get("PLANNING_SIGNATURE_SKEW_SECONDS") or "300"),
            signing_nonce_ttl_seconds=int(values.get("PLANNING_SIGNING_NONCE_TTL_SECONDS") or "600"),
            signing_nonce_redis_url=values.get("PLANNING_SIGNING_NONCE_REDIS_URL") or "",
        )
