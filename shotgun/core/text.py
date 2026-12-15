"""Small text helpers: reading and writing text files with their encoding and line endings,
cutting long output, diffs and human-readable sizes and durations."""
from __future__ import annotations

import codecs
import difflib
from pathlib import Path

from .errors import ActionError


def read_text_file(path: Path):
    """Return (text with \\n newlines, encoding, newline). Raises ActionError if binary."""
    return decode_text(path.read_bytes(), path.name)


def decode_text(data: bytes, name: str):
    """read_text_file for bytes already read (a backup, a file from git)."""
    if data.startswith(codecs.BOM_UTF8):
        enc = "utf-8-sig"
    elif data.startswith(codecs.BOM_UTF16_LE) or data.startswith(codecs.BOM_UTF16_BE):
        enc = "utf-16"
    else:
        if b"\x00" in data[:8192]:
            raise ActionError(f"{name} is a binary file ({len(data):,} bytes); use PY to work with it")
        enc = "utf-8"
    try:
        text = data.decode(enc)
    except UnicodeDecodeError:
        enc = "cp1252"
        try:
            text = data.decode(enc)
        except UnicodeDecodeError:
            enc, text = "latin-1", data.decode("latin-1")
    newline = "\r\n" if "\r\n" in text else "\n"
    return text.replace("\r\n", "\n"), enc, newline


def write_text_file(path: Path, text: str, enc="utf-8", newline="\n"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.replace("\n", newline).encode(enc))


def truncate(s: str, limit: int, saved: str | None = None) -> str:
    """Keep the head and tail of s. With saved (the workspace-relative path of a file holding all of s),
    the cut says which lines are missing and how to READ them."""
    if len(s) <= limit:
        return s
    head, tail = s[: int(limit * 0.6)], s[-int(limit * 0.4):]
    cut = f"{len(s) - len(head) - len(tail):,} characters cut by Shotgun"
    if saved:
        total = s.count("\n") + 1
        first = head.count("\n") + 1                       # the line the cut starts in
        last = total - tail.count("\n")                     # the line the tail starts in
        missing = max(1, last - first + 1)
        fits = max(20, int(limit * 0.9 / (len(s) / total + 8)))    # lines one READ result can show
        cut += (f"; full output ({total} lines) saved: READ path=\"{saved}\" offset={first} "
                f"limit={min(missing, fits)}")
        if missing > fits:
            cut += f", then the next offset, up to line {last}"
    return f"{head}\n... [{cut}] ...\n{tail}"


def unified_diff(old: str, new: str, name: str, max_lines=80) -> str:
    d = list(difflib.unified_diff(old.split("\n"), new.split("\n"), f"a/{name}", f"b/{name}",
                                  lineterm="", n=2))
    if len(d) > max_lines:
        d = d[:max_lines] + [f"... ({len(d) - max_lines} more diff lines)"]
    return "\n".join(d)


def truthy(v) -> bool:
    return str(v).lower() in ("1", "true", "yes", "y")


def human_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def duration(s: float) -> str:
    s = int(s)
    return f"{s}s" if s < 60 else f"{s // 60}m {s % 60:02d}s" if s < 3600 else f"{s // 3600}h {s % 3600 // 60:02d}m"


def xml_unescape(s):
    return (s.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"')
             .replace("&apos;", "'").replace("&amp;", "&"))
