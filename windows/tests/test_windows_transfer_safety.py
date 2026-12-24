"""Safety regression tests for Windows DeckLink file transfer, local filesystem, and auth rate limiting."""
from __future__ import annotations

import asyncio
import hashlib
import os
import subprocess
from pathlib import Path

import pytest

from pocketdeck.protocol.file_transfer import (
    CHUNK_SIZE,
    LocalFileSystem,
    TransferProgress,
    move_keeping_both,
)
from pocketdeck.protocol import cpace
from pocketdeck.protocol.framing import (
    CH_AUTH,
    AuthRateLimiter,
    compute_auth_proof,
    pack_file_chunk,
    pack_frame,
    pack_json,
    random_nonce,
    read_frame,
    unpack_json,
)
from pocketdeck.protocol.session import DeckLinkHostServer, SessionCallbacks, connect_decklink


async def _connect_pair(
    host_dir: Path,
    client_dir: Path,
    host_cbs: SessionCallbacks | None = None,
    client_cbs: SessionCallbacks | None = None,
):
    loop = asyncio.get_running_loop()
    host_ref: asyncio.Future = loop.create_future()
    server = DeckLinkHostServer(
        device_id="123456789",
        device_name="Host",
        password_provider=lambda: "111111",
        host="127.0.0.1",
        port=0,
        download_dir=host_dir,
        session_factory=(lambda _peer: host_cbs) if host_cbs is not None else None,
        on_session_started=lambda s: host_ref.set_result(s) if not host_ref.done() else None,
    )
    port = await server.start()
    client = await connect_decklink(
        host="127.0.0.1",
        port=port,
        password="111111",
        client_id="1",
        client_name="Client",
        callbacks=client_cbs or SessionCallbacks(),
        download_dir=client_dir,
    )
    host = await asyncio.wait_for(host_ref, timeout=5.0)
    return host, client, server


async def _wait_until(cond, timeout: float = 5.0) -> None:
    deadline = asyncio.get_running_loop().time() + timeout
    while not cond():
        if asyncio.get_running_loop().time() >= deadline:
            raise TimeoutError("Timed out waiting for condition")
        await asyncio.sleep(0.02)


def test_received_file_keeps_both_dedups_identical_and_preserves_dotfiles(tmp_path: Path) -> None:
    async def _run() -> None:
        host_dir = tmp_path / "host"
        client_dir = tmp_path / "client"
        src_dir = tmp_path / "src"
        host_dir.mkdir()
        client_dir.mkdir()
        src_dir.mkdir()

        (host_dir / "a.tar.gz").write_text("old", encoding="utf-8")
        new_src = src_dir / "a.tar.gz"
        new_src.write_text("new content", encoding="utf-8")

        _, client, server = await _connect_pair(host_dir, client_dir)
        try:
            for _ in range(2):
                res = await client.files.send_items([new_src])
                assert res[0].status == "completed"

            assert (host_dir / "a.tar.gz").read_text(encoding="utf-8") == "old"
            assert (host_dir / "a.tar (2).gz").read_text(encoding="utf-8") == "new content"
            assert (host_dir / "a.tar (3).gz").read_text(encoding="utf-8") == "new content"

            same_dir = tmp_path / "same"
            same_dir.mkdir()
            same_src = same_dir / "a.tar.gz"
            same_src.write_text("old", encoding="utf-8")
            same_res = await client.files.send_items([same_src])
            assert same_res[0].status == "completed"
            assert {p.name for p in host_dir.iterdir()} == {"a.tar.gz", "a.tar (2).gz", "a.tar (3).gz"}

            # Dotfiles without a second dot must stay dotfiles (".nomedia (2)", not " (2).nomedia").
            dot_src = src_dir / ".nomedia"
            dot_src.write_text("dot-1", encoding="utf-8")
            assert (await client.files.send_items([dot_src]))[0].status == "completed"
            dot_src.write_text("dot-2", encoding="utf-8")
            assert (await client.files.send_items([dot_src]))[0].status == "completed"

            assert (host_dir / ".nomedia").read_text(encoding="utf-8") == "dot-1"
            assert (host_dir / ".nomedia (2)").read_text(encoding="utf-8") == "dot-2"
            assert not (host_dir / " (2).nomedia").exists()

            # Direct helper sanity check for move_keeping_both on dotfile.
            tmp_extra = tmp_path / "extra.tmp"
            tmp_extra.write_text("dot-3", encoding="utf-8")
            moved = move_keeping_both(tmp_extra, host_dir / ".nomedia")
            assert moved.name == ".nomedia (3)"
            assert moved.read_text(encoding="utf-8") == "dot-3"
        finally:
            await client.close()
            await server.stop()

    asyncio.run(_run())


def test_connection_loss_ends_incoming_and_paused_outgoing_transfers(tmp_path: Path) -> None:
    async def _run() -> None:
        host_dir = tmp_path / "host"
        client_dir = tmp_path / "client"
        src_dir = tmp_path / "src"
        host_dir.mkdir()
        client_dir.mkdir()
        src_dir.mkdir()

        host_statuses: list[tuple[str, str, str]] = []
        client_statuses: list[tuple[str, str, str]] = []
        paused_once = False
        host_active = asyncio.Event()
        client_ref: list = []

        def _on_host_prog(p: TransferProgress) -> None:
            host_statuses.append((p.xfer_id, p.direction, p.status))
            if p.direction == "receive" and p.status == "active":
                host_active.set()

        def _on_client_prog(p: TransferProgress) -> None:
            nonlocal paused_once
            client_statuses.append((p.xfer_id, p.direction, p.status))
            if not paused_once and p.direction == "send" and p.status == "active" and client_ref:
                paused_once = True
                client_ref[0].files.pause_transfer(p.xfer_id)

        host, client, server = await _connect_pair(
            host_dir,
            client_dir,
            host_cbs=SessionCallbacks(on_transfer_progress=_on_host_prog),
            client_cbs=SessionCallbacks(on_transfer_progress=_on_client_prog),
        )
        client_ref.append(client)
        try:
            big = src_dir / "big.bin"
            big.write_bytes(b"\x55" * (20 * CHUNK_SIZE))

            incoming_id = "cd" * 16
            await client.files.handle_control(
                {"op": "xfer_offer", "xfer_id": incoming_id, "rel_path": "in.bin", "size": 9}
            )
            send_task = asyncio.create_task(client.files.send_items([big]))
            await asyncio.wait_for(host_active.wait(), timeout=5.0)
            await _wait_until(lambda: any(d == "send" and s == "paused" for _, d, s in client_statuses))

            await host.close("simulated_drop")
            sent = await asyncio.wait_for(send_task, timeout=5.0)
            assert sent[0].status == "error"
            assert sent[0].error

            await _wait_until(
                lambda: any(xid == incoming_id and s == "error" for xid, _, s in client_statuses)
            )
            assert any(d == "receive" and s == "error" for _, d, s in host_statuses)
        finally:
            await client.close()
            await server.stop()

    asyncio.run(_run())


def test_too_much_data_and_disk_write_error_fail_only_that_file(tmp_path: Path) -> None:
    class _FailingWriter:
        def write(self, _data: bytes) -> int:
            raise OSError("Simulated disk full")

        def flush(self) -> None:
            pass

        def close(self) -> None:
            pass

    async def _run() -> None:
        host_dir = tmp_path / "host"
        client_dir = tmp_path / "client"
        src_dir = tmp_path / "src"
        host_dir.mkdir()
        client_dir.mkdir()
        src_dir.mkdir()

        host, client, server = await _connect_pair(host_dir, client_dir)
        try:
            # 1. Oversized chunk fails only transfer A.
            id_a = "aa" * 16
            await host.files.handle_control({"op": "xfer_offer", "xfer_id": id_a, "rel_path": "a.bin", "size": 3})
            await host.files.handle_data(pack_file_chunk(bytes.fromhex(id_a), 0, b"0123456789"))
            prog_a = next(p for p in host.files.all_transfers() if p.xfer_id == id_a)
            assert prog_a.status == "error"
            assert "3" in prog_a.error

            # 2. Disk write error fails only transfer B.
            id_b = "bb" * 16
            uid_b = bytes.fromhex(id_b)
            await host.files.handle_control({"op": "xfer_offer", "xfer_id": id_b, "rel_path": "b.bin", "size": 5})
            inc_b = host.files._incoming[uid_b]
            inc_b.fh.close()
            inc_b.fh = _FailingWriter()
            await host.files.handle_data(pack_file_chunk(uid_b, 0, b"hello"))
            prog_b = next(p for p in host.files.all_transfers() if p.xfer_id == id_b)
            assert prog_b.status == "error"
            assert "disk full" in prog_b.error.lower()

            # 3. Valid transfer C on the exact same session succeeds cleanly.
            ok_src = src_dir / "ok.txt"
            ok_data = b"still alive"
            ok_src.write_bytes(ok_data)
            res = await client.files.send_items([ok_src])
            assert res[0].status == "completed"
            saved = host_dir / "ok.txt"
            assert saved.read_bytes() == ok_data
            assert hashlib.sha256(saved.read_bytes()).hexdigest() == hashlib.sha256(ok_data).hexdigest()
        finally:
            await client.close()
            await server.stop()

    asyncio.run(_run())


def test_malformed_xfer_id_and_negative_size_do_not_crash_session(tmp_path: Path) -> None:
    async def _run() -> None:
        host_dir = tmp_path / "host"
        client_dir = tmp_path / "client"
        src_dir = tmp_path / "src"
        host_dir.mkdir()
        client_dir.mkdir()
        src_dir.mkdir()

        host, client, server = await _connect_pair(host_dir, client_dir)
        try:
            bad_id = "z" * 32
            for op in ("xfer_offer", "xfer_eof", "xfer_error", "xfer_cancel"):
                await host.files.handle_control({"op": op, "xfer_id": bad_id, "rel_path": "bad.bin", "size": 1})

            neg_id = "ee" * 16
            await host.files.handle_control({"op": "xfer_offer", "xfer_id": neg_id, "rel_path": "neg.bin", "size": -5})
            assert bytes.fromhex(neg_id) not in host.files._incoming

            bad_mtime_id = "ff" * 16
            await host.files.handle_control(
                {"op": "xfer_offer", "xfer_id": bad_mtime_id, "rel_path": "bad_mtime.bin", "size": 2, "mtime": "hong"}
            )
            assert bytes.fromhex(bad_mtime_id) not in host.files._incoming

            nan_mtime_id = "11" * 16
            await host.files.handle_control(
                {"op": "xfer_offer", "xfer_id": nan_mtime_id, "rel_path": "nan.bin", "size": 2, "mtime": float("nan")}
            )
            assert bytes.fromhex(nan_mtime_id) not in host.files._incoming

            ok_src = src_dir / "after_bad.txt"
            ok_src.write_text("ok", encoding="utf-8")
            res = await client.files.send_items([ok_src])
            assert res[0].status == "completed"
            assert (host_dir / "after_bad.txt").read_text(encoding="utf-8") == "ok"
        finally:
            await client.close()
            await server.stop()

    asyncio.run(_run())


def test_auth_rate_limiter_holds_across_preopened_connections_and_caps_pending() -> None:
    limiter = AuthRateLimiter(max_failures=5, window_sec=60.0, lockout_sec=60.0)
    calls = 0

    def _fail() -> bool:
        nonlocal calls
        calls += 1
        return False

    def _pass() -> bool:
        nonlocal calls
        calls += 1
        return True

    for i in range(5):
        assert limiter.attempt("ip1", _fail, now=float(i)) is False
    assert limiter.attempt("ip1", _pass, now=6.0) is None
    assert calls == 5  # locked IP must not even evaluate the password check
    assert limiter.attempt("ip2", _pass, now=6.0) is True

    async def _run() -> None:
        server = DeckLinkHostServer(
            device_id="123456789",
            device_name="Host",
            password_provider=lambda: "000030",
            host="127.0.0.1",
            port=0,
        )
        port = await server.start()
        conns = []
        try:
            for _ in range(40):
                conns.append(await asyncio.open_connection("127.0.0.1", port))

            accepted: list[int] = []
            for guess, (reader, writer) in enumerate(conns):
                try:
                    ch, _, raw_hello = await asyncio.wait_for(read_frame(reader, expected_seq=0), timeout=2.0)
                    if ch != CH_AUTH:
                        continue
                    hello = unpack_json(raw_hello)
                    if hello.get("op") != "hello":
                        continue
                    c_nonce = random_nonce()
                    s_nonce = bytes.fromhex(str(hello["server_nonce"]))
                    s_share = bytes.fromhex(str(hello["share"]))
                    scalar, c_share = cpace.new_share(f"{guess:06d}", s_nonce)
                    point = cpace.scalar_mult(scalar, s_share)
                    secret = cpace.session_secret(s_nonce, point, c_share, c_nonce, s_share, s_nonce)
                    proof = compute_auth_proof(secret, s_nonce, c_nonce, "client")
                    auth = {"op": "auth", "client_nonce": c_nonce.hex(), "share": c_share.hex(), "proof": proof}
                    writer.write(pack_frame(CH_AUTH, 0, pack_json(auth)))
                    await writer.drain()
                    _, _, raw_resp = await asyncio.wait_for(read_frame(reader, expected_seq=1), timeout=2.0)
                    if unpack_json(raw_resp).get("op") == "auth_ok":
                        accepted.append(guess)
                except Exception:
                    continue

            assert accepted == []
            assert not server._pending_auth
        finally:
            for _, writer in conns:
                writer.close()
            await server.stop()

    asyncio.run(_run())


def test_local_fs_delete_and_rename_safety(tmp_path: Path) -> None:
    async def _run() -> None:
        fs = LocalFileSystem()
        drive_root = tmp_path.anchor
        with pytest.raises(PermissionError):
            await fs.delete(drive_root)
        with pytest.raises(FileNotFoundError):
            await fs.delete(str(tmp_path / "missing.txt"))

        a = tmp_path / "a.txt"
        b = tmp_path / "b.txt"
        a.write_text("a", encoding="utf-8")
        b.write_text("b", encoding="utf-8")

        # Renaming onto a distinct existing file must fail and leave both untouched.
        with pytest.raises(FileExistsError):
            await fs.rename(str(a), "b.txt")
        assert a.read_text(encoding="utf-8") == "a"
        assert b.read_text(encoding="utf-8") == "b"

        # Case-only rename of the exact same file succeeds on case-insensitive FS.
        renamed = await fs.rename(str(a), "A.txt")
        assert Path(renamed).name == "A.txt"
        assert Path(renamed).read_text(encoding="utf-8") == "a"

        # If a distinct file with differing case exists (case-sensitive FS), rename must refuse.
        if os.name != "nt":
            lower = tmp_path / "case.txt"
            upper = tmp_path / "CASE.txt"
            lower.write_text("lower", encoding="utf-8")
            upper.write_text("upper", encoding="utf-8")
            with pytest.raises(FileExistsError):
                await fs.rename(str(lower), "CASE.txt")
            assert lower.read_text(encoding="utf-8") == "lower"
            assert upper.read_text(encoding="utf-8") == "upper"

        # If symlinks are allowed on this OS/account, deleting a symlink-to-dir unlinks only the link.
        real_dir = tmp_path / "real_dir"
        real_dir.mkdir()
        keep_file = real_dir / "keep.txt"
        keep_file.write_text("safe", encoding="utf-8")
        link_dir = tmp_path / "link_dir"
        try:
            link_dir.symlink_to(real_dir, target_is_directory=True)
        except OSError:
            pass
        else:
            await fs.delete(str(link_dir))
            assert not link_dir.exists() and not link_dir.is_symlink()
            assert keep_file.read_text(encoding="utf-8") == "safe"

    asyncio.run(_run())


def test_seven_authenticated_sessions_from_same_ip_stay_open(tmp_path: Path) -> None:
    async def _run() -> None:
        server = DeckLinkHostServer(
            device_id="123456789",
            device_name="Host",
            password_provider=lambda: "111111",
            host="127.0.0.1",
            port=0,
            download_dir=tmp_path / "host",
        )
        port = await server.start()
        clients = []
        try:
            for idx in range(7):
                cdir = tmp_path / f"c{idx}"
                cdir.mkdir()
                sess = await connect_decklink(
                    host="127.0.0.1",
                    port=port,
                    password="111111",
                    client_id=str(idx),
                    client_name=f"Client {idx}",
                    download_dir=cdir,
                )
                clients.append(sess)
            assert len(clients) == 7
            assert all(not c.is_closed for c in clients)
            assert not server._pending_auth
        finally:
            for c in clients:
                await c.close()
            await server.stop()

    asyncio.run(_run())


@pytest.mark.skipif(os.name != "nt", reason="Windows junction test")
def test_windows_junction_delete_keeps_target_files(tmp_path: Path) -> None:
    async def _run() -> None:
        fs = LocalFileSystem()
        target = tmp_path / "that"
        target.mkdir()
        keep = target / "anh.jpg"
        keep.write_text("do-not-delete", encoding="utf-8")

        direct = tmp_path / "loi-tat"
        res1 = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(direct), str(target)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert res1.returncode == 0, res1.stderr + res1.stdout
        await fs.delete(str(direct))
        assert not direct.exists()
        assert keep.read_text(encoding="utf-8") == "do-not-delete"

        wrapper = tmp_path / "wrapper"
        wrapper.mkdir()
        nested = wrapper / "inside"
        res2 = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(nested), str(target)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert res2.returncode == 0, res2.stderr + res2.stdout
        await fs.delete(str(wrapper))
        assert not wrapper.exists()
        assert keep.read_text(encoding="utf-8") == "do-not-delete"

    asyncio.run(_run())
