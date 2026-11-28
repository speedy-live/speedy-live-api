"""Cryptographic primitives with Cloudflare Web Crypto and local-test fallback.

Cloudflare Workers exposes Web Crypto through Python's JS FFI. Using it avoids
OpenSSL-dependent hashlib PBKDF2/HMAC calls inside the Pyodide Worker runtime.
"""
import hashlib
import hmac


def _js_bytes(data: bytes):
    from js import Uint8Array
    view = Uint8Array.new(len(data))
    for index, value in enumerate(data):
        view[index] = value
    return view


def _js_options(value: dict):
    from js import Object
    options = Object.new()
    for key, item in value.items():
        if isinstance(item, bytes):
            item = _js_bytes(item)
        setattr(options, key, item)
    return options


def _js_array(values):
    from js import Array
    result = Array.new()
    for value in values:
        result.push(value)
    return result


async def sha256_digest(data: bytes) -> bytes:
    try:
        from js import Uint8Array, crypto
    except ImportError:
        return hashlib.sha256(data).digest()
    result = await crypto.subtle.digest("SHA-256", _js_bytes(data))
    return bytes(Uint8Array.new(result).to_py())


async def sha256_hex(data: bytes) -> str:
    return (await sha256_digest(data)).hex()


async def pbkdf2_sha256(password: str, salt: bytes, iterations: int = 310_000) -> str:
    try:
        from js import Uint8Array, crypto
    except ImportError:
        return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations).hex()
    key = await crypto.subtle.importKey(
        "raw", _js_bytes(password.encode()), "PBKDF2", False, _js_array(["deriveBits"])
    )
    algorithm = _js_options({
        "name": "PBKDF2",
        "salt": _js_bytes(salt),
        "iterations": iterations,
        "hash": "SHA-256",
    })
    result = await crypto.subtle.deriveBits(algorithm, key, 256)
    return bytes(Uint8Array.new(result).to_py()).hex()


async def hmac_sha256(key_bytes: bytes, message: bytes) -> bytes:
    try:
        from js import Uint8Array, crypto
    except ImportError:
        return hmac.new(key_bytes, message, hashlib.sha256).digest()
    key = await crypto.subtle.importKey(
        "raw",
        _js_bytes(key_bytes),
        _js_options({"name": "HMAC", "hash": "SHA-256"}),
        False,
        _js_array(["sign"]),
    )
    signature = await crypto.subtle.sign("HMAC", key, _js_bytes(message))
    return bytes(Uint8Array.new(signature).to_py())


def constant_time_equal(left: bytes, right: bytes) -> bool:
    if len(left) != len(right):
        return False
    difference = 0
    for a, b in zip(left, right):
        difference |= a ^ b
    return difference == 0
