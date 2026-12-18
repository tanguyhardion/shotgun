"""What this computer has: Office, LibreOffice, Python libraries and tools, for the session message."""
from __future__ import annotations

import importlib.util
import os
import platform
import shutil
import threading
from pathlib import Path

from .constants import Settings
from .process import python_exe, run_process


def find_soffice():
    p = shutil.which("soffice")
    if p:
        return p
    for base in (os.environ.get("ProgramFiles", r"C:\Program Files"),
                 os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")):
        c = Path(base) / "LibreOffice" / "program" / "soffice.exe"
        if c.exists():
            return str(c)
    return None


OFFICE_APPS = (("Word", "Word.Application"), ("Excel", "Excel.Application"), ("PowerPoint", "PowerPoint.Application"))


def find_office() -> str | None:
    """The Microsoft Office apps registered for COM automation, e.g. "Word, Excel, PowerPoint (16)"."""
    try:
        import winreg
    except ImportError:
        return None
    found, ver = [], ""
    for name, progid in OFFICE_APPS:
        try:
            winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, progid + r"\CLSID"))
        except OSError:
            continue
        found.append(name)
        try:
            ver = ver or winreg.QueryValue(winreg.HKEY_CLASSES_ROOT, progid + r"\CurVer").rsplit(".", 1)[-1]
        except OSError:
            pass
    return f"{', '.join(found)}{f' ({ver})' if ver else ''}" if found else None


def _installed_modules(mods: list[str], py: str) -> set[str]:
    """Which modules the script interpreter `py` can import (asks it; falls back to this process)."""
    code = "import importlib.util as u,sys;print(' '.join(m for m in sys.argv[1:] if u.find_spec(m)))"
    try:
        c, out, _, _, _ = run_process([py, "-c", code, *mods], Path.cwd(), 30)
        if c == 0:
            return set(out.split())
    except OSError:
        pass
    return {m for m in mods if importlib.util.find_spec(m)}


def _python_version(py: str) -> str:
    try:
        c, out, _, _, _ = run_process([py, "-c", "import platform;print(platform.python_version())"], Path.cwd(), 15)
        if c == 0 and out.strip():
            return out.strip()
    except OSError:
        pass
    return platform.python_version()


def detect_environment(settings: Settings | None = None) -> str:
    s = settings or Settings()
    libs = [("docx", "python-docx"), ("openpyxl", "openpyxl"), ("pptx", "python-pptx"),
            ("pdfplumber", "pdfplumber"), ("pypdf", "pypdf"), ("fitz", "PyMuPDF (fitz)"),
            ("pandas", "pandas"), ("PIL", "Pillow"), ("reportlab", "reportlab"),
            ("matplotlib", "matplotlib"), ("pdf2image", "pdf2image"), ("win32com", "pywin32 (win32com)")]
    py = python_exe()
    found = _installed_modules([m for m, _ in libs], py)
    have = [n for m, n in libs if m in found]
    missing = [n for m, n in libs if m not in found]
    ps_ver = "unknown"
    try:
        code, out, _, _, _ = run_process([s.powershell, "-NoProfile", "-NonInteractive", "-Command",
                                          "$PSVersionTable.PSVersion.ToString()"], Path.cwd(), 15)
        ps_ver = out.strip() or ps_ver
    except OSError:
        pass
    tools = {"Microsoft Office (COM)": find_office(), "LibreOffice (soffice)": find_soffice(), "pandoc": shutil.which("pandoc"),
             "pdftoppm (Poppler)": shutil.which("pdftoppm"), "tesseract (OCR)": shutil.which("tesseract"),
             "git": shutil.which("git"), "Node.js": shutil.which("node")}
    return "\n".join([
        f"- OS: Windows {platform.release()} (build {platform.version()}). No Linux tools, no WSL.",
        f"- PowerShell {ps_ver} ({s.powershell if s.powershell.lower().endswith('.exe') else s.powershell + '.exe'})",
        f"- Python {_python_version(py)} at {py}",
        f"- Python libraries installed: {', '.join(have) or 'none'}",
        f"- Not installed: {', '.join(missing) or 'none'}",
        "- Other tools: " + "; ".join(f"{k}: {v if v else 'not found'}" for k, v in tools.items()),
    ])


_cache: dict = {"key": None, "text": ""}
_cache_lock = threading.Lock()


def cached_environment(settings: Settings | None = None, refresh: bool = False) -> str:
    """detect_environment, remembered: the checks start programs, so they take seconds, and the answer only
    changes when the setup does (the key: the PowerShell setting, the script Python, PATH). Concurrent
    callers wait for one run instead of starting their own. refresh=True re-checks, e.g. after a pip install."""
    s = settings or Settings()
    with _cache_lock:
        key = (s.powershell, python_exe(), os.environ.get("PATH", ""))
        if refresh or _cache["key"] != key:
            _cache["text"], _cache["key"] = detect_environment(s), key
        return _cache["text"]


def warm_environment(settings: Settings | None = None, refresh: bool = False):
    """Run cached_environment in the background, silently, so the next session message doesn't wait for it."""
    def work():
        try:
            cached_environment(settings, refresh)
        except Exception:
            pass        # the session message runs the check itself and reports what fails
    threading.Thread(target=work, daemon=True).start()
