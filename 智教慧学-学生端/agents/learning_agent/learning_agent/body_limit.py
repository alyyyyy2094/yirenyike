"""请求体大小限制的 ASGI 中间件。

`Content-Length` 只能挡住声明了长度的请求；分块传输或错误声明仍可能把
超大正文送进 JSON 解析。本中间件在路由前读取并计数正文，超过上限直接
返回 413，未超限时把已读正文原样回放给下游。
"""
from __future__ import annotations

from starlette.types import ASGIApp, Message, Receive, Scope, Send

_REJECT_BODY = b'{"detail":"\xe8\xaf\xb7\xe6\xb1\x82\xe4\xbd\x93\xe8\xb6\x85\xe8\xbf\x87 Agent \xe4\xb8\x8a\xe9\x99\x90"}'


class BodySizeLimitMiddleware:
    """在 ASGI 层限制请求体字节数，兼容分块请求。

    只处理 HTTP 请求；WebSocket 等其它 scope 直接透传。正文最多缓冲
    ``max_bytes`` 字节，正常教学上下文远低于该值。
    """

    def __init__(self, app: ASGIApp, max_bytes: int):
        self.app = app
        self.max_bytes = max(0, int(max_bytes))

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        declared = self._declared_length(scope)
        if declared is not None and declared > self.max_bytes:
            await self._reject(send)
            return

        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            if message["type"] != "http.request":
                continue
            body.extend(message.get("body", b""))
            if len(body) > self.max_bytes:
                await self._reject(send)
                return
            if not message.get("more_body", False):
                break

        replayed = False

        async def replay() -> Message:
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            # 请求体已回放完，后续 receive 必须交给原始 receive 等待真实断开。
            # 这里不能立即返回 http.disconnect：StreamingResponse 会把它当成客户端
            # 已断开并取消整个流，表现为 200 但 0 行事件，后端误判模型不可用。
            return await receive()

        await self.app(scope, replay, send)

    @staticmethod
    def _declared_length(scope: Scope) -> int | None:
        for key, value in scope.get("headers") or ():
            if key.lower() != b"content-length":
                continue
            try:
                length = int(value)
            except (TypeError, ValueError):
                return 0
            return max(0, length)
        return None

    @staticmethod
    async def _reject(send: Send) -> None:
        await send({
            "type": "http.response.start",
            "status": 413,
            "headers": [
                (b"content-type", b"application/json; charset=utf-8"),
                (b"content-length", str(len(_REJECT_BODY)).encode("ascii")),
            ],
        })
        await send({"type": "http.response.body", "body": _REJECT_BODY})
