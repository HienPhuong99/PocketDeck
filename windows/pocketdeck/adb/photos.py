"""Read-only photo and video sync from Android over ADB with local history."""
from __future__ import annotations

import datetime
import json
import logging
import os
import posixpath
import re
import shlex
import shutil
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence

from .manager import AdbManager

log = logging.getLogger(__name__)

MEDIA_DIRS = ("/sdcard/DCIM", "/sdcard/Pictures", "/sdcard/Movies")
PHOTO_EXTS = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".dng", ".gif"}
VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".3gp", ".webm", ".m4v"}
MEDIA_EXTS = PHOTO_EXTS | VIDEO_EXTS
KEEP_FREE_BYTES = 500 << 20  # Leave at least 500 MiB free on PC disk
PULL_TIMEOUT = 6 * 3600.0
NEW, ALL = "new", "all"
PERIODS = (
    ("Chưa chép về PC", NEW),
    ("7 ngày qua", 7),
    ("30 ngày qua", 30),
    ("Tất cả", ALL),
)

_WINDOWS_BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_WINDOWS_RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


@dataclass(frozen=True)
class MediaItem:
    path: str
    size: int
    mtime: float
    name: str
    is_video: bool

    @property
    def taken(self) -> datetime.datetime:
        return datetime.datetime.fromtimestamp(self.mtime).astimezone()


@dataclass
class CopyResult:
    copied: list[Path]
    skipped: int
    missed: int
    stopped: bool = False


class CopyStopped(Exception):
    """Raised internally when the user cancels a copy operation."""


class PhotoError(Exception):
    """User-facing error raised when photo sync cannot proceed."""


def clean_filename(name: str) -> str:
    """Sanitize a filename so it is always safe on Windows."""
    base = posixpath.basename((name or "").replace("\\", "/"))
    cleaned = _WINDOWS_BAD_CHARS.sub("_", base).strip(" .")
    if not cleaned or cleaned in (".", ".."):
        return "media_file"
    stem, ext = os.path.splitext(cleaned)
    if stem.upper() in _WINDOWS_RESERVED:
        cleaned = f"{stem}_{ext}"
    return cleaned


def parse_media_stat_lines(output: str) -> list[MediaItem]:
    """Parse `size|mtime|full_path` lines emitted by `find ... -exec stat -c '%s|%Y|%n'`."""
    items: list[MediaItem] = []
    seen: set[str] = set()
    for raw_line in (output or "").splitlines():
        line = raw_line.strip()
        if not line or "|" not in line:
            continue
        parts = line.split("|", 2)
        if len(parts) != 3:
            continue
        size_s, mtime_s, full_path = parts
        norm_path = full_path.replace("\\", "/")
        segments = [seg for seg in norm_path.split("/") if seg]
        if not segments or any(seg.startswith(".") for seg in segments):
            continue
        if norm_path in seen:
            continue
        name = segments[-1]
        ext = posixpath.splitext(name)[1].lower()
        if ext not in MEDIA_EXTS:
            continue
        try:
            size = int(size_s)
            mtime = float(mtime_s)
        except ValueError:
            continue
        if size < 0 or mtime < 0:
            continue
        seen.add(norm_path)
        items.append(
            MediaItem(
                path=norm_path,
                size=size,
                mtime=mtime,
                name=name,
                is_video=ext in VIDEO_EXTS,
            )
        )
    items.sort(key=lambda item: (item.mtime, item.path), reverse=True)
    return items


def target_path(folder: Path, item: MediaItem) -> tuple[Path, bool]:
    """Return (destination_path, already_on_disk). Organizes files by YYYY-MM."""
    safe_name = clean_filename(item.name)
    stem, ext = os.path.splitext(safe_name)
    month_dir = Path(folder) / item.taken.strftime("%Y-%m")
    n = 1
    while True:
        candidate = month_dir / (safe_name if n == 1 else f"{stem} ({n}){ext}")
        try:
            st = candidate.stat()
        except OSError:
            return candidate, False
        if st.st_size == item.size and abs(st.st_mtime - item.mtime) <= 2.0:
            return candidate, True
        n += 1


class PhotoSyncIndex:
    """Remembers media items already copied from each Android device serial."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._records: dict[str, dict[str, object]] = {}
        self.load()

    @staticmethod
    def make_key(serial: str, item: MediaItem) -> str:
        return f"{serial}|{item.path}|{item.size}|{int(item.mtime)}"

    def load(self) -> None:
        self._records = {}
        if not self.path.is_file():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                self._records = {
                    str(k): v for k, v in raw.items() if isinstance(v, dict)
                }
        except Exception as exc:
            log.warning("Could not read photo sync index %s: %s", self.path, exc)
            self._records = {}

    def is_recorded(self, serial: str, item: MediaItem) -> bool:
        return self.make_key(serial, item) in self._records

    def record(self, serial: str, item: MediaItem, saved_to: Path) -> None:
        self._records[self.make_key(serial, item)] = {
            "saved_to": str(saved_to),
            "copied_at": time.time(),
        }

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_name(f".{self.path.name}.tmp")
            tmp.write_text(json.dumps(self._records, indent=2, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.path)
        except OSError as exc:
            log.warning("Could not save photo sync index %s: %s", self.path, exc)


def list_media(adb: AdbManager, serial: str, roots: Sequence[str] = MEDIA_DIRS) -> list[MediaItem]:
    """Read-only scan of photos and videos inside Android media directories."""
    quoted_roots = " ".join(shlex.quote(r) for r in roots)
    script_plus = (
        f"for d in {quoted_roots}; do "
        '[ -d "$d" ] && find "$d" -type f ! -path \'*/.*\' -exec stat -c \'%s|%Y|%n\' {} + 2>/dev/null; '
        "done"
    )
    proc = adb.run(["shell", script_plus], serial=serial, timeout=30.0, check=False)
    out = proc.stdout.decode("utf-8", "replace")
    if not out.strip() and proc.returncode != 0:
        script_semi = (
            f"for d in {quoted_roots}; do "
            '[ -d "$d" ] && find "$d" -type f ! -path \'*/.*\' -exec stat -c \'%s|%Y|%n\' {} \\; 2>/dev/null; '
            "done"
        )
        proc = adb.run(["shell", script_semi], serial=serial, timeout=60.0, check=False)
        out = proc.stdout.decode("utf-8", "replace")
    return parse_media_stat_lines(out)


def copy_media(
    adb: AdbManager,
    serial: str,
    items: Sequence[MediaItem],
    dest_folder: Path,
    index: PhotoSyncIndex | None = None,
    progress: Callable[[int, int, str], None] | None = None,
    stopped: Callable[[], bool] | None = None,
    keep_free: int = KEEP_FREE_BYTES,
) -> CopyResult:
    """Pull media items from Android (strictly read-only on device) without overwriting PC files."""
    dest_root = Path(dest_folder)
    total_bytes = sum(max(0, item.size) for item in items)
    todo: list[tuple[MediaItem, Path, bool]] = [(item, *target_path(dest_root, item)) for item in items]

    try:
        dest_root.mkdir(parents=True, exist_ok=True)
        free_bytes = shutil.disk_usage(dest_root).free - max(0, keep_free)
    except OSError as exc:
        raise PhotoError(f"Không truy cập được thư mục lưu trên PC: {exc.strerror or exc}") from exc

    needed_bytes = sum(max(0, item.size) for item, _dst, exists in todo if not exists)
    if needed_bytes > free_bytes:
        raise PhotoError("Ổ đĩa trên PC không đủ dung lượng trống.")

    copied: list[Path] = []
    skipped = 0
    missed = 0
    done_bytes = 0

    for item, _initial_dst, already in todo:
        if stopped is not None and stopped():
            return CopyResult(copied=copied, skipped=skipped, missed=missed, stopped=True)
        if already:
            skipped += 1
            done_bytes += max(0, item.size)
            if index is not None:
                index.record(serial, item, _initial_dst)
            if progress is not None:
                progress(done_bytes, total_bytes, item.name)
            continue

        dst, already_now = target_path(dest_root, item)
        if already_now:
            skipped += 1
            done_bytes += max(0, item.size)
            if index is not None:
                index.record(serial, item, dst)
            if progress is not None:
                progress(done_bytes, total_bytes, item.name)
            continue

        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise PhotoError(f"Không tạo được thư mục lưu trên PC: {exc.strerror or exc}") from exc

        part = dst.with_name(f".{dst.name}.{uuid.uuid4().hex[:8]}.part")
        try:
            adb.run(["pull", item.path, str(part)], serial=serial, timeout=PULL_TIMEOUT, check=True)
            if stopped is not None and stopped():
                return CopyResult(copied=copied, skipped=skipped, missed=missed, stopped=True)
            if not part.is_file():
                raise RuntimeError("Không thấy tệp sau khi kéo từ điện thoại")
            try:
                os.utime(part, (item.mtime, item.mtime))
            except OSError:
                pass
            final_dst, exists_final = target_path(dest_root, item)
            if exists_final:
                skipped += 1
                if index is not None:
                    index.record(serial, item, final_dst)
            else:
                part.rename(final_dst)
                copied.append(final_dst)
                if index is not None:
                    index.record(serial, item, final_dst)
                    index.save()
            done_bytes += max(0, item.size)
            if progress is not None:
                progress(done_bytes, total_bytes, item.name)
        except Exception as exc:
            log.warning("Failed to pull media %s: %s", item.path, exc)
            missed += 1
            done_bytes += max(0, item.size)
            if progress is not None:
                progress(done_bytes, total_bytes, item.name)
        finally:
            try:
                part.unlink(missing_ok=True)
            except OSError:
                pass

    if index is not None and skipped:
        index.save()
    return CopyResult(copied=copied, skipped=skipped, missed=missed, stopped=False)
