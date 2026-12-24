"""CPace password-authenticated key exchange, suite CPACE-X25519-SHA512 (draft-irtf-cfrg-cpace-20).

The byte-for-byte twin is `android/.../protocol/CPace.kt`.
"""
from __future__ import annotations

import hashlib
import secrets

from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey

_DSI = b"CPace255"
_P = 2**255 - 19
_A = 486662
CHANNEL = b"PocketDeck-v2"


def _lv(*parts: bytes) -> bytes:
    """Concatenate parts, each behind its LEB128 length."""
    out = bytearray()
    for part in parts:
        n = len(part)
        while n > 127:
            out.append(n & 127 | 128)
            n >>= 7
        out.append(n)
        out += part
    return bytes(out)


def generator(password: bytes, channel: bytes, sid: bytes) -> bytes:
    """Map the password to a curve point (Elligator2)."""
    # ponytail: Python integers are not constant-time. Timing it over Wi-Fi is not practical; use a
    # native Elligator2 if one ships with `cryptography`.
    pad = bytes(max(0, 128 - 1 - len(_lv(password)) - len(_lv(_DSI))))
    digest = hashlib.sha512(_lv(_DSI, password, pad, channel, sid)).digest()
    r = int.from_bytes(digest[:32], "little") % 2**255
    x = -_A * pow(1 + 2 * r * r, -1, _P) % _P
    if pow(x * (x * x + _A * x + 1), (_P - 1) // 2, _P) == _P - 1:
        x = (-x - _A) % _P
    return x.to_bytes(32, "little")


def scalar_mult(scalar: bytes, point: bytes) -> bytes:
    """X25519; raises ValueError for a point of the wrong size or one that gives the all-zero result."""
    return X25519PrivateKey.from_private_bytes(scalar).exchange(X25519PublicKey.from_public_bytes(point))


def new_share(password: str, sid: bytes) -> tuple[bytes, bytes]:
    """Return (secret scalar, public share) for one connection."""
    scalar = secrets.token_bytes(32)
    return scalar, scalar_mult(scalar, generator(password.strip().encode("utf-8"), CHANNEL, sid))


def session_secret(
    sid: bytes, shared_point: bytes, client_share: bytes, client_data: bytes, server_share: bytes, server_data: bytes
) -> bytes:
    """The 64-byte ISK: equal on both sides only when both used the same password."""
    transcript = _lv(client_share, client_data) + _lv(server_share, server_data)
    return hashlib.sha512(_lv(_DSI + b"_ISK", sid, shared_point) + transcript).digest()
