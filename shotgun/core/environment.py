"""What this computer has: Office, LibreOffice, Python libraries and tools, for the session message."""
from __future__ import annotations

import importlib.util
import os
import platform
import shutil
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


def detect_environment(settings: Settings | None = None) -> str:
    s = settings or Settings()
    libs = [("docx", "python-docx"), ("openpyxl", "openpyxl"), ("pptx", "python-pptx"),
            ("pdfplumber", "pdfplumber"), ("pypdf", "pypdf"), ("fitz", "PyMuPDF (fitz)"),
            ("pandas", "pandas"), ("PIL", "Pillow"), ("reportlab", "reportlab"),
            ("matplotlib", "matplotlib"), ("pdf2image", "pdf2image"), ("win32com", "pywin32 (win32com)")]
    have = [n for m, n in libs if importlib.util.find_spec(m)]
    missing = [n for m, n in libs if not importlib.util.find_spec(m)]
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
        f"- PowerShell {ps_ver} ({s.powershell}.exe)",
        f"- Python {platform.python_version()} at {python_exe()}",
        f"- Python libraries installed: {', '.join(have) or 'none'}",
        f"- Not installed: {', '.join(missing) or 'none'}",
        "- Other tools: " + "; ".join(f"{k}: {v if v else 'not found'}" for k, v in tools.items()),
    ])
