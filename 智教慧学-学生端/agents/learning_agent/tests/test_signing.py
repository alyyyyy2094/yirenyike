"""请求签名、时间窗和 nonce 防重放。"""
import unittest

from learning_agent.signing import (
    MemoryNonceStore, RequestSignatureVerifier, compute_signature,
)


def headers_for(secret: str, method: str, path: str, body: bytes, *, timestamp: int,
                nonce: str = "0123456789abcdef") -> dict[str, str]:
    return {
        "x-agent-timestamp": str(timestamp),
        "x-agent-nonce": nonce,
        "x-agent-signature": compute_signature(secret, method, path, str(timestamp), nonce, body),
    }


class SignatureTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.secret = "fixture-signing-secret"
        self.body = b'{"message":"hello"}'
        self.verifier = RequestSignatureVerifier(
            self.secret, skew_seconds=300, nonce_store=MemoryNonceStore(ttl_seconds=600),
        )

    async def test_valid_signature_is_accepted_once(self):
        headers = headers_for(self.secret, "POST", "/route-capability", self.body, timestamp=1000)
        ok, reason = await self.verifier.verify(
            "POST", "/route-capability", headers, self.body, now=1000,
        )
        self.assertTrue(ok, reason)
        self.assertEqual(reason, "ok")

    async def test_replay_is_rejected(self):
        headers = headers_for(self.secret, "POST", "/route-capability", self.body, timestamp=1000)
        ok, _ = await self.verifier.verify(
            "POST", "/route-capability", headers, self.body, now=1000,
        )
        self.assertTrue(ok)
        ok, reason = await self.verifier.verify(
            "POST", "/route-capability", headers, self.body, now=1000,
        )
        self.assertFalse(ok)
        self.assertEqual(reason, "replay")

    async def test_tampered_body_or_path_is_rejected(self):
        headers = headers_for(self.secret, "POST", "/route-capability", self.body, timestamp=1000)
        for path, body in (("/route-capability", b'{"message":"changed"}'),
                           ("/v2/plan", self.body)):
            ok, reason = await self.verifier.verify("POST", path, headers, body, now=1000)
            self.assertFalse(ok, (path, body))
            self.assertEqual(reason, "bad_signature")

    async def test_stale_timestamp_and_bad_nonce_are_rejected(self):
        stale = headers_for(self.secret, "POST", "/route-capability", self.body, timestamp=1000)
        ok, reason = await self.verifier.verify(
            "POST", "/route-capability", stale, self.body, now=1400,
        )
        self.assertFalse(ok)
        self.assertEqual(reason, "stale_timestamp")
        bad_nonce = headers_for(self.secret, "POST", "/route-capability", self.body,
                                timestamp=1000, nonce="short")
        ok, reason = await self.verifier.verify(
            "POST", "/route-capability", bad_nonce, self.body, now=1000,
        )
        self.assertFalse(ok)
        self.assertEqual(reason, "bad_nonce")

    async def test_missing_headers_and_disabled_secret(self):
        ok, reason = await self.verifier.verify("POST", "/route-capability", {}, self.body, now=1000)
        self.assertFalse(ok)
        self.assertEqual(reason, "missing_headers")
        disabled = RequestSignatureVerifier("")
        ok, reason = await disabled.verify("POST", "/route-capability", {}, self.body, now=1000)
        self.assertTrue(ok)
        self.assertEqual(reason, "disabled")
