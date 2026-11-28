import hashlib
import hmac

import pytest

from app.worker_crypto import (
    constant_time_equal,
    hmac_sha256,
    pbkdf2_sha256,
    sha256_hex,
)


@pytest.mark.asyncio
async def test_local_crypto_fallback_matches_standard_sha256_pbkdf2_and_hmac():
    message = b"speedy-live-worker-crypto-test"
    key = b"worker-test-secret"
    salt = b"0123456789abcdef0123456789abcdef"
    assert await sha256_hex(message) == hashlib.sha256(message).hexdigest()
    assert await pbkdf2_sha256("correct horse battery staple", salt, 10_000) == hashlib.pbkdf2_hmac(
        "sha256", b"correct horse battery staple", salt, 10_000
    ).hex()
    assert await hmac_sha256(key, message) == hmac.new(key, message, hashlib.sha256).digest()


def test_constant_time_compare_matches_and_rejects_different_bytes():
    assert constant_time_equal(b"same", b"same") is True
    assert constant_time_equal(b"same", b"diff") is False
    assert constant_time_equal(b"short", b"longer") is False
