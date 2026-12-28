"""The four checks a Sevline webhook passes before it may resume a run.

This is the only inbound path that makes a paused agent act, so it is the one place where a
forged request would turn into a real change to production. The signature covers the
timestamp as well as the body, which is what stops a captured-and-replayed delivery.
"""

from __future__ import annotations

import hashlib
import hmac

from firebreak.api.webhooks import DEDUPE_PREFIX, remember, verify_signature

SECRET = "test-webhook-secret-at-least-32-characters"


def sign(body: bytes, timestamp: str, secret: str = SECRET) -> str:
    digest = hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


class TestSignature:
    def test_a_correctly_signed_delivery_passes(self):
        body, ts = b'{"event":"action.approved"}', "1798457734"
        assert verify_signature(secret=SECRET, timestamp=ts, body=body, signature=sign(body, ts))

    def test_a_tampered_body_fails(self):
        ts = "1798457734"
        signature = sign(b'{"decision":"reject"}', ts)
        assert not verify_signature(
            secret=SECRET, timestamp=ts, body=b'{"decision":"approve"}', signature=signature
        )

    def test_a_replayed_delivery_under_a_new_timestamp_fails(self):
        # The timestamp is inside the MAC, so an attacker cannot take yesterday's signed
        # approval and present it as today's.
        body = b'{"event":"action.approved"}'
        signature = sign(body, "1798457734")
        assert not verify_signature(
            secret=SECRET, timestamp="1798999999", body=body, signature=signature
        )

    def test_the_wrong_secret_fails(self):
        body, ts = b"{}", "1798457734"
        assert not verify_signature(
            secret="a-different-secret-of-sufficient-length",
            timestamp=ts,
            body=body,
            signature=sign(body, ts),
        )

    def test_a_missing_or_malformed_signature_fails_rather_than_raising(self):
        body, ts = b"{}", "1798457734"
        for signature in ("", "sha256=", "nonsense", "sha1=abc"):
            assert not verify_signature(secret=SECRET, timestamp=ts, body=body, signature=signature)


class FakeRedis:
    """Enough of redis to test the dedupe, including a store that refuses."""

    def __init__(self, *, broken: bool = False):
        self.keys: dict[str, str] = {}
        self.broken = broken

    async def set(self, key, value, ex=None, nx=False):
        if self.broken:
            raise ConnectionError("redis is down")
        if nx and key in self.keys:
            return None
        self.keys[key] = value
        return True


class TestDedupe:
    async def test_the_first_delivery_is_new_and_the_second_is_not(self):
        redis = FakeRedis()
        assert await remember(redis, "delivery-1") is True
        assert await remember(redis, "delivery-1") is False
        assert f"{DEDUPE_PREFIX}delivery-1" in redis.keys

    async def test_different_deliveries_do_not_collide(self):
        redis = FakeRedis()
        assert await remember(redis, "delivery-1") is True
        assert await remember(redis, "delivery-2") is True

    async def test_no_redis_treats_the_delivery_as_new(self):
        # The honest failure. Refusing every webhook because the dedupe store is down would
        # mean no approval could ever be acted on; acting twice on an idempotent resume is
        # survivable, because the second resume finds no paused run.
        assert await remember(None, "delivery-1") is True

    async def test_a_broken_redis_also_treats_the_delivery_as_new(self):
        assert await remember(FakeRedis(broken=True), "delivery-1") is True
