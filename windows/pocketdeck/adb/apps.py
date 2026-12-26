"""Launch Android apps and open web links on a connected device over ADB."""
from __future__ import annotations

import re
import shlex
import unicodedata
from dataclasses import dataclass
from typing import Sequence

from .manager import AdbManager

# Common Android / Google / MIUI / Vietnam apps with readable English + Vietnamese labels.
KNOWN_APPS: dict[str, tuple[str, str]] = {
    "com.android.chrome": ("Chrome", "Trình duyệt"),
    "com.android.settings": ("Settings", "Cài đặt"),
    "com.android.calculator2": ("Calculator", "Máy tính"),
    "com.google.android.calculator": ("Calculator", "Máy tính"),
    "com.miui.calculator": ("Calculator", "Máy tính"),
    "com.android.camera": ("Camera", "Máy ảnh"),
    "com.android.camera2": ("Camera", "Máy ảnh"),
    "com.google.android.GoogleCamera": ("Camera", "Máy ảnh"),
    "com.android.vending": ("Play Store", "CH Play"),
    "com.google.android.youtube": ("YouTube", ""),
    "com.google.android.apps.maps": ("Google Maps", "Bản đồ"),
    "com.google.android.gm": ("Gmail", "Thư"),
    "com.google.android.apps.photos": ("Google Photos", "Ảnh"),
    "com.miui.gallery": ("Gallery", "Thư viện Ảnh"),
    "com.android.deskclock": ("Clock", "Đồng hồ"),
    "com.google.android.deskclock": ("Clock", "Đồng hồ"),
    "com.android.contacts": ("Contacts", "Danh bạ"),
    "com.google.android.contacts": ("Contacts", "Danh bạ"),
    "com.android.dialer": ("Phone", "Điện thoại"),
    "com.google.android.dialer": ("Phone", "Điện thoại"),
    "com.android.mms": ("Messages", "Tin nhắn"),
    "com.google.android.apps.messaging": ("Messages", "Tin nhắn"),
    "com.android.calendar": ("Calendar", "Lịch"),
    "com.google.android.calendar": ("Calendar", "Lịch"),
    "com.android.documentsui": ("Files", "Tệp"),
    "com.google.android.documentsui": ("Files", "Tệp"),
    "com.mi.android.globalFileexplorer": ("Files", "Tệp"),
    "com.miui.notes": ("Notes", "Ghi chú"),
    "com.pocketdeck.android": ("PocketDeck", ""),
    "com.zing.zalo": ("Zalo", ""),
    "com.facebook.katana": ("Facebook", ""),
    "com.facebook.orca": ("Messenger", ""),
    "org.telegram.messenger": ("Telegram", ""),
    "com.whatsapp": ("WhatsApp", ""),
    "com.ss.android.ugc.trill": ("TikTok", ""),
    "com.zhiliaoapp.musically": ("TikTok", ""),
    "com.shopee.vn": ("Shopee", ""),
    "com.grabtaxi.passenger": ("Grab", ""),
    "com.spotify.music": ("Spotify", ""),
}

_PACKAGE_RE = re.compile(r"^[a-zA-Z0-9._]+$")
_ACTIVITY_RE = re.compile(r"^([a-zA-Z0-9._]+)/([a-zA-Z0-9._$]+)$")
_HTTP_URL_RE = re.compile(r"^https?://\S+$", re.IGNORECASE)
_BARE_DOMAIN_RE = re.compile(r"^(?:[\w-]+\.)+[a-z]{2,}(?:[:/?#]\S*)?$", re.IGNORECASE)
_DANGEROUS_SCHEME_RE = re.compile(r"^(?:javascript|file|intent|content|data|vbscript):", re.IGNORECASE)
_GENERIC_TAIL_TOKENS = {"android", "app", "apps", "mobile", "client", "main", "ui", "vn", "global"}
_MAX_URL_LEN = 2048


@dataclass(frozen=True)
class AndroidApp:
    package: str
    label: str
    alt_label: str = ""
    activity: str = ""


def fold(text: str) -> str:
    """Lowercase and strip Vietnamese diacritics for PC-friendly fuzzy matching."""
    normalized = unicodedata.normalize("NFD", (text or "").lower().replace("đ", "d"))
    return "".join(ch for ch in normalized if not unicodedata.combining(ch))


def normalize_url(text: str) -> str | None:
    """Validate and normalize an http(s) URL or bare domain; reject unsafe schemes and control chars."""
    raw = (text or "").strip()
    if not raw or len(raw) > _MAX_URL_LEN:
        return None
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in raw):
        return None
    if _DANGEROUS_SCHEME_RE.match(raw):
        return None
    if _HTTP_URL_RE.fullmatch(raw):
        return raw
    if _BARE_DOMAIN_RE.fullmatch(raw):
        return "https://" + raw
    return None


def _humanize_token(token: str) -> str:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", token)
    spaced = re.sub(r"[._-]+", " ", spaced).strip()
    if not spaced:
        return token
    return " ".join(part if part.isupper() and len(part) <= 4 else part.capitalize() for part in spaced.split())


def derive_label(package: str) -> tuple[str, str]:
    """Return a friendly (label, alt_label) pair for an Android package name."""
    if package in KNOWN_APPS:
        return KNOWN_APPS[package]
    parts = [p for p in (package or "").split(".") if p]
    if not parts:
        return (package, "")
    chosen = parts[-1]
    for part in reversed(parts):
        if part.lower() not in _GENERIC_TAIL_TOKENS:
            chosen = part
            break
    return (_humanize_token(chosen), "")


def parse_query_activities(output: str) -> list[AndroidApp]:
    """Parse `cmd package query-activities ... --brief` lines into unique AndroidApp entries."""
    seen: set[str] = set()
    apps: list[AndroidApp] = []
    for raw_line in (output or "").splitlines():
        token = raw_line.strip()
        match = _ACTIVITY_RE.fullmatch(token)
        if not match:
            continue
        pkg = match.group(1)
        if pkg in seen:
            continue
        seen.add(pkg)
        label, alt_label = derive_label(pkg)
        apps.append(AndroidApp(package=pkg, label=label, alt_label=alt_label, activity=token))
    apps.sort(key=lambda a: (fold(a.label), a.package))
    return apps


def parse_pm_packages(output: str, include_unknown: bool = True) -> list[AndroidApp]:
    """Parse `pm list packages` output as a fallback when query-activities is unavailable."""
    seen: set[str] = set()
    apps: list[AndroidApp] = []
    for raw_line in (output or "").splitlines():
        line = raw_line.strip()
        if not line.startswith("package:"):
            continue
        pkg = line[len("package:") :].strip()
        if not _PACKAGE_RE.fullmatch(pkg) or pkg in seen:
            continue
        if not include_unknown and pkg not in KNOWN_APPS:
            continue
        seen.add(pkg)
        label, alt_label = derive_label(pkg)
        apps.append(AndroidApp(package=pkg, label=label, alt_label=alt_label, activity=""))
    apps.sort(key=lambda a: (fold(a.label), a.package))
    return apps


def match_apps(apps: Sequence[AndroidApp], query: str, recent: Sequence[str] = ()) -> list[AndroidApp]:
    """Filter and rank apps using accent-insensitive matching; prefer recent apps when query is empty."""
    want = fold((query or "").strip())
    recent_list = list(recent)
    recent_index = {pkg: idx for idx, pkg in enumerate(recent_list)}

    if not want:
        return sorted(
            apps,
            key=lambda a: (recent_index.get(a.package, len(recent_list)), fold(a.label), a.package),
        )

    ranked: list[tuple[int, str, AndroidApp]] = []
    for app in apps:
        names = [fold(n) for n in (app.label, app.alt_label) if n]
        pkg_folded = fold(app.package)
        best: int | None = None
        for name in names:
            if name.startswith(want):
                rank = 0
            elif f" {want}" in name:
                rank = 1
            elif want in name:
                rank = 2
            else:
                continue
            if best is None or rank < best:
                best = rank
        if best is None and want in pkg_folded:
            best = 3
        if best is not None:
            ranked.append((best, fold(app.label), app))

    ranked.sort(key=lambda item: (item[0], item[1], item[2].package))
    return [item[2] for item in ranked]


def list_launchable_apps(adb: AdbManager, serial: str) -> list[AndroidApp]:
    """Query launchable Android apps via ADB, falling back to `pm list packages` if needed."""
    cmd = (
        "cmd package query-activities "
        "-a android.intent.action.MAIN -c android.intent.category.LAUNCHER --brief"
    )
    proc = adb.run(["shell", cmd], serial=serial, timeout=15.0, check=False)
    apps = parse_query_activities(proc.stdout.decode("utf-8", "replace"))
    if apps:
        return apps

    merged: dict[str, AndroidApp] = {}
    p3 = adb.run(["shell", "pm list packages -3"], serial=serial, timeout=15.0, check=False)
    for app in parse_pm_packages(p3.stdout.decode("utf-8", "replace"), include_unknown=True):
        merged[app.package] = app

    ps = adb.run(["shell", "pm list packages -s"], serial=serial, timeout=15.0, check=False)
    for app in parse_pm_packages(ps.stdout.decode("utf-8", "replace"), include_unknown=False):
        merged.setdefault(app.package, app)

    return sorted(merged.values(), key=lambda a: (fold(a.label), a.package))


def launch_app(adb: AdbManager, serial: str, package: str, activity: str = "") -> None:
    """Launch an Android app strictly validating package/activity names against shell injection."""
    pkg = (package or "").strip()
    act = (activity or "").strip()
    if not _PACKAGE_RE.fullmatch(pkg):
        raise ValueError(f"Tên package không hợp lệ: {package!r}")
    if act:
        match = _ACTIVITY_RE.fullmatch(act)
        if not match or match.group(1) != pkg:
            raise ValueError(f"Tên activity không hợp lệ: {activity!r}")
        proc = adb.run(["shell", f"am start -n {shlex.quote(act)}"], serial=serial, timeout=10.0, check=False)
        combined = (
            proc.stdout.decode("utf-8", "replace") + "\n" + proc.stderr.decode("utf-8", "replace")
        )
        if proc.returncode == 0 and "Error:" not in combined and "Exception" not in combined:
            return

    adb.run(
        ["shell", f"monkey -p {shlex.quote(pkg)} -c android.intent.category.LAUNCHER 1"],
        serial=serial,
        timeout=10.0,
        check=True,
    )


def open_url(adb: AdbManager, serial: str, url: str) -> str:
    """Open a validated http/https URL on the Android device via ACTION_VIEW."""
    safe = normalize_url(url)
    if safe is None:
        raise ValueError("Địa chỉ web không hợp lệ")
    adb.run(
        ["shell", f"am start -a android.intent.action.VIEW -d {shlex.quote(safe)}"],
        serial=serial,
        timeout=10.0,
        check=True,
    )
    return safe
