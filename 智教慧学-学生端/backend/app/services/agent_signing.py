"""backend 侧 Agent 请求签名；与 Agent 的 ``signing.py`` 共用同一格式。"""
from __future__ import annotations

import hashlib
import hmac
import time
import uuid


def body_sha256(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def canonical_request(method: str, path: str, timestamp: str, nonce: str, body: bytes) -> bytes:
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
    if not secret:
        return {}
    sent_at = str(int(time.time()) if timestamp is None else int(timestamp))
    value = nonce or uuid.uuid4().hex
    signature = compute_signature(secret, method, path, sent_at, value, body)
    return {
        "X-Agent-Timestamp": sent_at,
        "X-Agent-Nonce": value,
        "X-Agent-Signature": signature,
    }
