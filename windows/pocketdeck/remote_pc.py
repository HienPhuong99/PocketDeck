"""Remote PC screen streaming (CH_VIDEO) and input control (CH_CONTROL) with opt-in consent."""
from __future__ import annotations

import asyncio
import ctypes
import logging
import math
import os
import re
import threading
import time
from fractions import Fraction
from typing import Any, Callable, Coroutine

import av
import numpy as np

from .protocol.framing import VIDEO_KIND_CONFIG, VIDEO_KIND_DATA
from .protocol.session import DeckLinkSession

log = logging.getLogger(__name__)

_US = Fraction(1, 1_000_000)

# Windows SendInput constants
_INPUT_MOUSE = 0
_INPUT_KEYBOARD = 1
_MOUSEEVENTF_MOVE = 0x0001
_MOUSEEVENTF_LEFTDOWN = 0x0002
_MOUSEEVENTF_LEFTUP = 0x0004
_MOUSEEVENTF_RIGHTDOWN = 0x0008
_MOUSEEVENTF_RIGHTUP = 0x0010
_MOUSEEVENTF_WHEEL = 0x0800
_MOUSEEVENTF_HWHEEL = 0x1000
_MOUSEEVENTF_VIRTUALDESK = 0x4000
_MOUSEEVENTF_ABSOLUTE = 0x8000

_KEYEVENTF_EXTENDEDKEY = 0x0001
_KEYEVENTF_KEYUP = 0x0002
_KEYEVENTF_UNICODE = 0x0004

_VK_CONTROL = 0x11
_VK_MENU = 0x12  # Alt
_VK_LWIN = 0x5B
_VK_MAP = {
    "back": 0x1B,        # Esc
    "esc": 0x1B,
    "home": _VK_LWIN,    # Start menu
    "enter": 0x0D,
    "backspace": 0x08,
    "delete": 0x2E,
    "tab": 0x09,
    "left": 0x25,
    "up": 0x26,
    "right": 0x27,
    "down": 0x28,
    "page_up": 0x21,
    "page_down": 0x22,
}
_COMBO_MAP = {
    "recents": (_VK_MENU, 0x09),      # Alt+Tab
    "select_all": (_VK_CONTROL, 0x41),  # Ctrl+A
    "copy": (_VK_CONTROL, 0x43),        # Ctrl+C
    "cut": (_VK_CONTROL, 0x58),         # Ctrl+X
    "undo": (_VK_CONTROL, 0x5A),        # Ctrl+Z
}
_EXTENDED_VKS = {0x21, 0x22, 0x25, 0x26, 0x27, 0x28, 0x2E, _VK_LWIN}
_BLOCKED_KEYS = {"lock", "ctrl+alt+del", "ctrl+alt+delete", "win+l"}
_MAX_TEXT_LEN = 2000

if os.name == "nt":
    from ctypes import wintypes

    class _MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", wintypes.LONG),
            ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    class _KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    class _INPUT_UNION(ctypes.Union):
        _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT)]

    class _INPUT(ctypes.Structure):
        _anonymous_ = ("u",)
        _fields_ = [("type", wintypes.DWORD), ("u", _INPUT_UNION)]

    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int]
    _user32.SendInput.restype = wintypes.UINT
    _user32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
else:
    _user32 = None


def _default_metrics(idx: int) -> int:
    if _user32 is None:
        return {0: 1920, 1: 1080, 76: 0, 77: 0, 78: 1920, 79: 1080}.get(idx, 0)
    return int(_user32.GetSystemMetrics(idx))


def _default_send(events: list[dict[str, Any]]) -> None:
    if _user32 is None or not events:
        return
    native: list[_INPUT] = []
    for ev in events:
        if ev["kind"] == "mouse":
            native.append(
                _INPUT(
                    type=_INPUT_MOUSE,
                    mi=_MOUSEINPUT(
                        int(ev.get("dx", 0)),
                        int(ev.get("dy", 0)),
                        int(ev.get("data", 0)) & 0xFFFFFFFF,
                        int(ev["flags"]),
                        0,
                        0,
                    ),
                )
            )
        elif ev["kind"] == "key":
            native.append(
                _INPUT(
                    type=_INPUT_KEYBOARD,
                    ki=_KEYBDINPUT(
                        int(ev.get("vk", 0)),
                        int(ev.get("scan", 0)),
                        int(ev["flags"]),
                        0,
                        0,
                    ),
                )
            )
    arr = (_INPUT * len(native))(*native)
    _user32.SendInput(len(native), arr, ctypes.sizeof(_INPUT))


def _scan_code(vk: int) -> int:
    if _user32 is None or not vk:
        return 0
    return int(_user32.MapVirtualKeyW(vk, 0))


def _vk_pair(vk: int) -> list[dict[str, Any]]:
    ext = _KEYEVENTF_EXTENDEDKEY if vk in _EXTENDED_VKS else 0
    sc = _scan_code(vk)
    return [
        {"kind": "key", "vk": vk, "scan": sc, "flags": ext},
        {"kind": "key", "vk": vk, "scan": sc, "flags": ext | _KEYEVENTF_KEYUP},
    ]


class PcInputController:
    """Translates DeckLink CH_CONTROL messages into Windows mouse/keyboard events safely."""

    def __init__(
        self,
        rect_fn: Callable[[], tuple[int, int, int, int]] | None = None,
        metrics_fn: Callable[[int], int] | None = None,
        send_fn: Callable[[list[dict[str, Any]]], None] | None = None,
    ):
        self._metrics = metrics_fn or _default_metrics
        self._rect_fn = rect_fn or (lambda: (0, 0, max(1, self._metrics(0)), max(1, self._metrics(1))))
        self._send = send_fn or _default_send
        self._lock = threading.RLock()
        self._left_down = False
        self._right_down = False

    def _norm_to_abs(self, nx: float, ny: float) -> tuple[int, int] | None:
        try:
            fx, fy = float(nx), float(ny)
        except (TypeError, ValueError):
            return None
        if not (math.isfinite(fx) and math.isfinite(fy)):
            return None
        fx = max(0.0, min(1.0, fx))
        fy = max(0.0, min(1.0, fy))
        rx, ry, rw, rh = self._rect_fn()
        px = rx + min(max(int(fx * rw), 0), max(0, rw - 1))
        py = ry + min(max(int(fy * rh), 0), max(0, rh - 1))
        vx, vy = self._metrics(76), self._metrics(77)
        vw, vh = max(1, self._metrics(78)), max(1, self._metrics(79))
        ax = ((px - vx) * 65536 + 32768) // vw
        ay = ((py - vy) * 65536 + 32768) // vh
        return ax, ay

    def _move_event(self, msg: dict[str, Any]) -> dict[str, Any] | None:
        if "nx" not in msg or "ny" not in msg:
            return None
        pos = self._norm_to_abs(msg["nx"], msg["ny"])
        if pos is None:
            return None
        return {
            "kind": "mouse",
            "dx": pos[0],
            "dy": pos[1],
            "flags": _MOUSEEVENTF_MOVE | _MOUSEEVENTF_ABSOLUTE | _MOUSEEVENTF_VIRTUALDESK,
        }

    def handle_control_message(self, msg: dict[str, Any]) -> bool:
        if not isinstance(msg, dict):
            return False
        action = str(msg.get("action") or "").strip().lower()
        if not action:
            return False

        events: list[dict[str, Any]] = []
        with self._lock:
            if action == "touch_down":
                mv = self._move_event(msg)
                if mv is None:
                    return False
                events.append(mv)
                if not self._left_down:
                    self._left_down = True
                    events.append({"kind": "mouse", "flags": _MOUSEEVENTF_LEFTDOWN})
            elif action == "touch_move":
                mv = self._move_event(msg)
                if mv is None:
                    return False
                events.append(mv)
            elif action == "touch_up":
                mv = self._move_event(msg)
                if mv is not None:
                    events.append(mv)
                if self._left_down:
                    self._left_down = False
                    events.append({"kind": "mouse", "flags": _MOUSEEVENTF_LEFTUP})
            elif action == "right_click":
                mv = self._move_event(msg)
                if mv is not None:
                    events.append(mv)
                events.append({"kind": "mouse", "flags": _MOUSEEVENTF_RIGHTDOWN})
                events.append({"kind": "mouse", "flags": _MOUSEEVENTF_RIGHTUP})
            elif action == "scroll":
                mv = self._move_event(msg)
                if mv is not None:
                    events.append(mv)
                try:
                    vscroll = float(msg.get("vscroll") or 0.0)
                    hscroll = float(msg.get("hscroll") or 0.0)
                except (TypeError, ValueError):
                    return False
                if not (math.isfinite(vscroll) and math.isfinite(hscroll)):
                    return False
                dy = max(-4800, min(4800, int(round(vscroll * 120.0))))
                dx = max(-4800, min(4800, int(round(hscroll * 120.0))))
                if dy:
                    events.append({"kind": "mouse", "flags": _MOUSEEVENTF_WHEEL, "data": dy})
                if dx:
                    events.append({"kind": "mouse", "flags": _MOUSEEVENTF_HWHEEL, "data": dx})
            elif action == "text":
                raw_text = str(msg.get("text") or "")[:_MAX_TEXT_LEN]
                if not raw_text:
                    return False
                for ch in raw_text.replace("\r\n", "\n").replace("\r", "\n"):
                    if ch == "\n":
                        events.extend(_vk_pair(_VK_MAP["enter"]))
                    elif ch == "\t":
                        events.extend(_vk_pair(_VK_MAP["tab"]))
                    elif ch >= " " and ch != "\x7f":
                        utf16 = ch.encode("utf-16-le", "ignore")
                        units = [int.from_bytes(utf16[i : i + 2], "little") for i in range(0, len(utf16), 2)]
                        for u in units:
                            events.append({"kind": "key", "vk": 0, "scan": u, "flags": _KEYEVENTF_UNICODE})
                        for u in units:
                            events.append({"kind": "key", "vk": 0, "scan": u, "flags": _KEYEVENTF_UNICODE | _KEYEVENTF_KEYUP})
            elif action == "key":
                key_name = str(msg.get("key") or "").strip().lower()
                if not key_name or key_name in _BLOCKED_KEYS:
                    return False
                if key_name in _COMBO_MAP:
                    mod_vk, key_vk = _COMBO_MAP[key_name]
                    mod_pair = _vk_pair(mod_vk)
                    events.append(mod_pair[0])
                    events.extend(_vk_pair(key_vk))
                    events.append(mod_pair[1])
                elif key_name in _VK_MAP:
                    events.extend(_vk_pair(_VK_MAP[key_name]))
                else:
                    return False
            else:
                return False

        if not events:
            return False
        for i in range(0, len(events), 200):
            self._send(events[i : i + 200])
        return True

    def release_all(self) -> None:
        events: list[dict[str, Any]] = []
        with self._lock:
            if self._left_down:
                self._left_down = False
                events.append({"kind": "mouse", "flags": _MOUSEEVENTF_LEFTUP})
            if self._right_down:
                self._right_down = False
                events.append({"kind": "mouse", "flags": _MOUSEEVENTF_RIGHTUP})
        if events:
            self._send(events)


def extract_annexb_sps_pps(annexb: bytes) -> bytes:
    """Extract SPS (type 7) and PPS (type 8) NAL units as Annex-B bytes for MediaCodec config."""
    if not annexb:
        return b""
    parts = [n for n in re.split(rb"\x00{2,}\x01", annexb) if n]
    config_nals: list[bytes] = []
    for nal in parts:
        nal_type = nal[0] & 0x1F
        if nal_type in (7, 8):
            config_nals.append(b"\x00\x00\x00\x01" + nal)
    return b"".join(config_nals)


def _default_frame_grabber() -> np.ndarray | None:
    try:
        from PIL import ImageGrab

        img = ImageGrab.grab().convert("RGB")
        return np.asarray(img, dtype=np.uint8)
    except Exception as exc:
        log.debug("Screen grab failed: %s", exc)
        return None


class PcScreenStreamer:
    """Captures the PC screen, encodes low-latency H.264 Annex-B, and streams it over DeckLink CH_VIDEO."""

    def __init__(
        self,
        send_video_coro_fn: Callable[[int, int, int, int, bytes], Coroutine[Any, Any, Any]],
        loop: asyncio.AbstractEventLoop,
        max_height: int = 1080,
        fps: int = 20,
        bitrate_bps: int = 4_000_000,
        frame_grabber: Callable[[], np.ndarray | None] | None = None,
    ):
        self._send_video_coro = send_video_coro_fn
        self._loop = loop
        self.max_height = max(120, int(max_height))
        self.fps = max(1, min(60, int(fps)))
        self.bitrate_bps = max(500_000, int(bitrate_bps))
        self._grab = frame_grabber or _default_frame_grabber
        self._stop_evt = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_evt.clear()
        self._thread = threading.Thread(target=self._run, name="pocketdeck-pc-streamer", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_evt.set()
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=3.0)
        self._thread = None

    def _emit_packet(self, kind: int, pts_us: int, w: int, h: int, data: bytes) -> None:
        if self._stop_evt.is_set() or not self._loop.is_running():
            return
        try:
            fut = asyncio.run_coroutine_threadsafe(self._send_video_coro(kind, pts_us, w, h, data), self._loop)
            fut.result(timeout=2.0)
        except Exception:
            pass

    def _run(self) -> None:
        encoder = None
        enc_size: tuple[int, int] = (0, 0)
        sent_config = False
        interval = 1.0 / self.fps
        t0 = time.monotonic()

        while not self._stop_evt.is_set():
            tick = time.monotonic()
            rgb = self._grab()
            if rgb is None or rgb.ndim != 3 or rgb.shape[2] < 3:
                self._stop_evt.wait(0.25)
                continue

            src_h, src_w = int(rgb.shape[0]), int(rgb.shape[1])
            scale = min(1.0, self.max_height / max(1, src_h))
            out_w = max(16, int(src_w * scale) // 2 * 2)
            out_h = max(16, int(src_h * scale) // 2 * 2)

            if encoder is None or enc_size != (out_w, out_h):
                encoder = av.CodecContext.create("libx264", "w")
                encoder.width = out_w
                encoder.height = out_h
                encoder.pix_fmt = "yuv420p"
                encoder.time_base = _US
                encoder.framerate = self.fps
                encoder.gop_size = self.fps * 2
                encoder.max_b_frames = 0
                encoder.bit_rate = self.bitrate_bps
                encoder.options = {
                    "preset": "ultrafast",
                    "tune": "zerolatency",
                    "x264-params": "repeat-headers=1",
                }
                enc_size = (out_w, out_h)
                sent_config = False

            frame = av.VideoFrame.from_ndarray(np.ascontiguousarray(rgb[:, :, :3]), format="rgb24")
            frame = frame.reformat(width=out_w, height=out_h, format="yuv420p")
            pts_us = int((time.monotonic() - t0) * 1_000_000)
            frame.time_base = _US
            frame.pts = pts_us

            try:
                packets = encoder.encode(frame)
            except Exception as exc:
                log.debug("PC H.264 encode failed: %s", exc)
                self._stop_evt.wait(0.2)
                continue

            for pkt in packets:
                raw = bytes(pkt)
                if not sent_config or pkt.is_keyframe:
                    sps_pps = extract_annexb_sps_pps(raw)
                    if sps_pps:
                        self._emit_packet(VIDEO_KIND_CONFIG, pts_us, out_w, out_h, sps_pps)
                        sent_config = True
                self._emit_packet(VIDEO_KIND_DATA, pts_us, out_w, out_h, raw)

            elapsed = time.monotonic() - tick
            remaining = interval - elapsed
            if remaining > 0.002:
                self._stop_evt.wait(remaining)


class PcRemoteController:
    """Gates inbound phone-to-PC screen sharing & input control behind explicit user consent."""

    def __init__(
        self,
        input_ctrl: PcInputController | None = None,
        frame_grabber: Callable[[], np.ndarray | None] | None = None,
    ):
        self.input_ctrl = input_ctrl or PcInputController()
        self._frame_grabber = frame_grabber
        self._approved_session: DeckLinkSession | None = None
        self._streamer: PcScreenStreamer | None = None

    @property
    def active_session(self) -> DeckLinkSession | None:
        return self._approved_session

    def primary_screen_size(self) -> tuple[int, int]:
        return max(1, _default_metrics(0)), max(1, _default_metrics(1))

    def approve_and_start(
        self,
        session: DeckLinkSession,
        loop: asyncio.AbstractEventLoop,
        max_height: int = 1080,
        fps: int = 20,
        bitrate_bps: int = 4_000_000,
    ) -> None:
        self.stop(send_bye=False)
        self._approved_session = session
        streamer = PcScreenStreamer(
            send_video_coro_fn=session.send_video,
            loop=loop,
            max_height=max_height,
            fps=fps,
            bitrate_bps=bitrate_bps,
            frame_grabber=self._frame_grabber,
        )
        self._streamer = streamer
        streamer.start()

    def handle_control(self, session: DeckLinkSession | None, msg: dict[str, Any]) -> bool:
        if session is None or session is not self._approved_session or session.is_closed:
            return False
        return self.input_ctrl.handle_control_message(msg)

    def stop_if_session(self, session: DeckLinkSession | None) -> bool:
        if session is None or session is not self._approved_session:
            return False
        self.stop(send_bye=False)
        return True

    def stop(self, send_bye: bool = False, loop: asyncio.AbstractEventLoop | None = None) -> None:
        streamer, self._streamer = self._streamer, None
        sess, self._approved_session = self._approved_session, None
        if streamer is not None:
            streamer.stop()
        self.input_ctrl.release_all()
        if send_bye and sess is not None and not sess.is_closed and loop is not None and loop.is_running():
            async def _hangup() -> None:
                try:
                    await asyncio.wait_for(sess.send_control("bye"), timeout=0.5)
                except Exception:
                    pass
                await sess.close("pc_stopped_control")

            asyncio.run_coroutine_threadsafe(_hangup(), loop)
