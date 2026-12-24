"""DeckLink v2 handshake: published CPace test vectors, wrong passwords, broken shares, and v1 peers."""
from __future__ import annotations

import asyncio
import hashlib
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pocketdeck.protocol import cpace
from pocketdeck.protocol.framing import (
    CH_AUTH,
    AuthenticationError,
    ProtocolError,
    compute_auth_proof,
    pack_frame,
    pack_json,
    read_frame,
    unpack_json,
)
from pocketdeck.protocol.session import DeckLinkHostServer, connect_decklink

H = bytes.fromhex


def test_published_vectors() -> None:
    """draft-irtf-cfrg-cpace-20, appendix B.1."""
    sid = H("7e4b4791d6a8ef019b936c79fb7f2c57")
    ya = H("21b4f4bd9e64ed355c3eb676a28ebedaf6d8f17bdc365995b319097153044080")
    yb = H("848b0779ff415f0af4ea14df9dd1d3c29ac41d836c7808896c4eba19c51ac40a")
    g = cpace.generator(b"Password", b"\x0bA_initiator\x0bB_responder", sid)
    assert g == H("d04bf6d41f6a289632a2e929fa29bebd51092512a7829fdde7d314b62f05a73f")
    share_a, share_b = cpace.scalar_mult(ya, g), cpace.scalar_mult(yb, g)
    assert share_a == H("1d13c89278cdadd826f6d8d7f887701430f8380ddc17611cdd6dc989ce0c9f32")
    assert share_b == H("248cccf6d5cdc3646f0ad593f9e6cef4e69d4945f8372e623512ecea32185623")
    k = cpace.scalar_mult(ya, share_b)
    assert k == cpace.scalar_mult(yb, share_a) == H("5b067effbdc0b2a0e1d907b21ebb25cfedb96a852179a847c37e43ee71322c6b")
    assert cpace.session_secret(sid, k, share_a, b"ADa", share_b, b"ADb") == H(
        "6e19b875f7a561d6b3ca3dbb9ef42ac55de3e717881018204b8922b4d5e53bb2"
        "aa82c300bea7b65d2b671da71922ddf6472301b79bc270adfa8bf413285f2263"
    )


def test_generators_match_kotlin() -> None:
    """Same digest in CPaceTest.kt: both map branches and passwords of 0 to 398 bytes."""
    points = b"".join(cpace.generator(("ă" * n).encode(), b"PocketDeck-v2", bytes(32)) for n in range(200))
    assert hashlib.sha256(points).hexdigest() == "72aa2a71fe7f22bfc234b8e72d7d7e693fbcde3d77d9e898f5e85a1a91cd6942"


LOW_ORDER = [
    "00" * 32,
    "01" + "00" * 31,
    "ec" + "ff" * 30 + "7f",
    "e0eb7a7c3b41b8ae1656e3faf19fc46ada098deb9c32b1fd866205165f49b800",
    "5f9c95bca3508c24b1d0b1559c83ef5b04445cc4581c8e86d8224eddd09f1157",
    "ed" + "ff" * 30 + "7f",
    "ee" + "ff" * 30 + "7f",
]


def test_low_order_points_are_refused() -> None:
    s = H("af46e36bf0527c9d3b16154b82465edd62144c0ac1fc5a18506a2244ba449aff")
    for point in LOW_ORDER:
        with pytest.raises(ValueError):
            cpace.scalar_mult(s, H(point))
    # bit 255 is ignored, as RFC 7748 asks
    assert cpace.scalar_mult(s, H("da" + "ff" * 31)) == H("d8e2c776bbacd510d09fd9278b7edcd25fc5ae9adfba3b6e040e8d3b71b21806")


async def _connect(port: int, password: str):
    return await connect_decklink("127.0.0.1", port, password, "111111111", "PC", timeout=5)


def test_sessions_need_the_password_and_use_the_shared_secret(monkeypatch) -> None:
    sent: list[dict] = []
    monkeypatch.setattr("pocketdeck.protocol.session.pack_json", lambda o: sent.append(o) or pack_json(o))

    async def _run() -> None:
        server = DeckLinkHostServer("123456789", "Host", lambda: " mật khẩu ", host="127.0.0.1", port=0)
        port = await server.start()
        try:
            with pytest.raises(AuthenticationError, match="Sai mật khẩu"):
                await _connect(port, "123456")
            sent.clear()
            await (await _connect(port, "mật khẩu")).close("done")
            hello, auth, ok = sent[:3]
            nonces = H(hello["server_nonce"]), H(auth["client_nonce"])
            # proofs come from the shared CPace secret, not from the password itself
            assert auth["proof"] != compute_auth_proof("mật khẩu", *nonces, "client")
            assert ok["server_proof"] != compute_auth_proof("mật khẩu", *nonces, "server")
        finally:
            await server.stop()

    asyncio.run(_run())


def test_broken_shares_count_as_wrong_guesses() -> None:
    good = {"client_nonce": "11" * 32, "share": "09" + "00" * 31, "proof": "00" * 32}
    bad = [{"share": LOW_ORDER[0]}, {"share": "09"}, {"share": "zz"}, {"client_nonce": "11"}, {"proof": "é"}]

    async def _run() -> None:
        server = DeckLinkHostServer("123456789", "Host", lambda: "123456", host="127.0.0.1", port=0)
        port = await server.start()
        try:
            for change in bad:
                reader, writer = await asyncio.open_connection("127.0.0.1", port)
                await read_frame(reader)
                writer.write(pack_frame(CH_AUTH, 0, pack_json({"op": "auth", **good, **change})))
                _, _, raw = await asyncio.wait_for(read_frame(reader), 5)
                assert unpack_json(raw)["op"] == "auth_fail", change
                writer.close()
            with pytest.raises(AuthenticationError, match="Quá nhiều lần"):
                await _connect(port, "123456")
        finally:
            await server.stop()

    asyncio.run(_run())


def test_older_app_gets_a_clear_message() -> None:
    async def _v1_host(_reader, writer) -> None:
        hello = pack_json({"op": "hello", "version": 1, "server_nonce": "11" * 32})
        writer.write(struct.pack(">2sBBII", b"PD", 1, CH_AUTH, 0, len(hello)) + hello)
        await writer.drain()
        writer.close()

    async def _run() -> None:
        server = await asyncio.start_server(_v1_host, "127.0.0.1", 0)
        async with server:
            with pytest.raises(ProtocolError, match="cập nhật cả hai ứng dụng"):
                await _connect(server.sockets[0].getsockname()[1], "123456")

    asyncio.run(_run())
