"""服务间请求签名与防重放。

backend 用共享密钥对「方法 + 路径 + 时间戳 + nonce + 请求体哈希」做 HMAC-SHA256；
Agent 在业务端点上校验签名、时间窗和 nonce。签名头不包含密钥或正文。

多实例部署时把 ``PLANNING_SIGNING_NONCE_REDIS_URL`` 指向共享 Redis，nonce 去重
才能跨实例生效；未配置时退化为进程内去重，只适合单实例。
"""
from __future__ import annotations

import hashlib
import hmac
import re
import time
import uuid
from collections.abc import Mapping
from threading import Lock

TIMESTAMP_HEADER = "x-agent-timestamp"
NONCE_HEADER = "x-agent-nonce"
SIGNATURE_HEADER = "x-agent-signature"
SIGNATURE_EXEMPT_PATHS = frozenset({
    "/health", "/version", "/ready", "/metrics", "/capabilities",
})
_NONCE_RE = re.compile(r"^[A-Za-z0-9_-]{16,128}$")

try:  # Redis 只在显式配置共享 nonce 时需要；本地单实例不安装也能运行。
    from redis.asyncio import Redis
except ImportError:  # pragma: no cover - 由部署依赖保证
    Redis = None  # type: ignore[assignment,misc]


def body_sha256(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def canonical_request(method: str, path: str, timestamp: str, nonce: str, body: bytes) -> bytes:
    """固定格式；双端必须逐字节一致，不能加入未声明的字段。"""
    return (
        f"{method.upper()}\n{path}\n{timestamp}\n{nonce}\n{body_sha256(body)}\n"
    ).encode("utf-8")


def compute_signature(secret: str, method: str, path: str, timestamp: str,
                      nonce: str, body: bytes) -> str:
    return hmac.new(
        secret.encode("utf-8"),
        canonical_request(method, path, timestamp, nonce, body),
        hashlib.sha256,
    ).hexdigest()


def signature_headers(secret: str, method: str, path: str, body: bytes, *,
                      timestamp: int | None = None, nonce: str | None = None) -> dict[str, str]:
    """压测/本地工具用；生产 backend 使用自己的同名实现。"""
    if not secret:
        return {}
    sent_at = str(int(time.time()) if timestamp is None else int(timestamp))
    value = nonce or uuid.uuid4().hex
    return {
        "X-Agent-Timestamp": sent_at,
        "X-Agent-Nonce": value,
        "X-Agent-Signature": compute_signature(secret, method, path, sent_at, value, body),
    }


class MemoryNonceStore:
    """进程内有界 nonce 去重；多实例时不能单独保证全局防重放。"""

    def __init__(self, ttl_seconds: int = 600, max_entries: int = 100_000):
        self.ttl_seconds = max(60, int(ttl_seconds))
        self.max_entries = max(1, int(max_entries))
        self._seen: dict[str, float] = {}
        self._lock = Lock()

    async def consume(self, nonce: str, now: float | None = None) -> bool:
        current = time.time() if now is None else float(now)
        with self._lock:
            expired = [key for key, expiry in self._seen.items() if expiry <= current]
            for key in expired:
                self._seen.pop(key, None)
            if nonce in self._seen:
                return False
            if len(self._seen) >= self.max_entries:
                # 极端流量下丢弃最早的一批，保证内存有界；仍只影响长尾。
                for key in list(self._seen)[: max(1, self.max_entries // 10)]:
                    self._seen.pop(key, None)
            self._seen[nonce] = current + self.ttl_seconds
            return True

    async def aclose(self) -> None:
        return None


class RedisNonceStore:
    """共享 Redis nonce 去重；SET NX EX 保证同一 nonce 只成功一次。"""

    def __init__(self, url: str, ttl_seconds: int = 600, prefix: str = "learning_agent:nonce:"):
        if Redis is None:
            raise RuntimeError("配置了 PLANNING_SIGNING_NONCE_REDIS_URL，但未安装 redis 依赖")
        self.ttl_seconds = max(60, int(ttl_seconds))
        self.prefix = prefix
        self._client = Redis.from_url(url, decode_responses=True)

    async def consume(self, nonce: str, now: float | None = None) -> bool:
        # now 只用于测试；Redis 的过期时间由 EX 控制，不依赖本机时钟。
        return bool(await self._client.set(
            self.prefix + nonce, "1", nx=True, ex=self.ttl_seconds,
        ))

    async def aclose(self) -> None:
        await self._client.aclose()


class RequestSignatureVerifier:
    def __init__(self, secret: str, *, skew_seconds: int = 300,
                 nonce_store: MemoryNonceStore | RedisNonceStore | None = None):
        self.secret = secret
        self.skew_seconds = max(30, int(skew_seconds))
        self.nonce_store = nonce_store or MemoryNonceStore(ttl_seconds=self.skew_seconds * 2)

    @property
    def enabled(self) -> bool:
        return bool(self.secret)

    async def verify(self, method: str, path: str, headers: Mapping[str, str],
                     body: bytes, *, now: float | None = None) -> tuple[bool, str]:
        if not self.enabled:
            return True, "disabled"
        timestamp = str(headers.get(TIMESTAMP_HEADER, "")).strip()
        nonce = str(headers.get(NONCE_HEADER, "")).strip()
        provided = str(headers.get(SIGNATURE_HEADER, "")).strip()
        if not timestamp or not nonce or not provided:
            return False, "missing_headers"
        if not _NONCE_RE.fullmatch(nonce):
            return False, "bad_nonce"
        try:
            sent_at = int(timestamp)
        except ValueError:
            return False, "bad_timestamp"
        current = time.time() if now is None else float(now)
        if abs(current - sent_at) > self.skew_seconds:
            return False, "stale_timestamp"
        expected = compute_signature(self.secret, method, path, timestamp, nonce, body)
        if not hmac.compare_digest(provided, expected):
            return False, "bad_signature"
        if not await self.nonce_store.consume(nonce, now=current):
            return False, "replay"
        return True, "ok"
