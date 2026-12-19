"""Files outside the workspace that a script is about to change: the paths it names, and the documents
open in Word, Excel and PowerPoint (which may live in a synced SharePoint or OneDrive folder). They're
backed up before the script runs (TurnRecord.save_outside), so Undo can put them back."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from urllib.parse import unquote, urlparse

from .process import run_process

# A script that may work on a document open in Office: its path isn't in the script, so ask Office.
OFFICE_SCRIPT = re.compile(r"(?i)(Word|Excel|PowerPoint)\.Application|\bGetObject\b|GetActiveObject|win32com|"
                           r"\bDispatch(Ex)?\b|-ComObject")

# Windows PowerShell only: PowerShell 7 has no [Marshal]::GetActiveObject. Doesn't start Office.
_OPEN_DOCUMENTS = r"""
$ErrorActionPreference = 'SilentlyContinue'
$names = New-Object System.Collections.ArrayList
foreach ($app in 'Word.Application', 'Excel.Application', 'PowerPoint.Application') {
  $a = $null
  try { $a = [Runtime.InteropServices.Marshal]::GetActiveObject($app) } catch { continue }
  if (-not $a) { continue }
  $docs = if ($app -like 'Word*') { $a.Documents } elseif ($app -like 'Excel*') { $a.Workbooks } else { $a.Presentations }
  foreach ($d in $docs) { [void]$names.Add([string]$d.FullName) }
}
[Console]::OutputEncoding = [Text.Encoding]::UTF8
ConvertTo-Json -InputObject @($names) -Compress
"""


def mentions_office(body: str) -> bool:
    """Whether a script may be working on a document through Office."""
    return bool(OFFICE_SCRIPT.search(body))


def resolve(root, name: str) -> Path | None:
    """The file a path written in a script stands for: relative to the workspace, ~ and %VAR% expanded.
    None when it isn't an existing file (a folder, or not there yet)."""
    name = (name or "").strip().strip("\"'")
    if not name or len(name) > 400:
        return None
    try:
        p = Path(os.path.expandvars(os.path.expanduser(name)))
        p = p if p.is_absolute() else Path(root) / p
        p = p.resolve()
        return p if p.is_file() else None
    except (OSError, ValueError):
        return None


def inside(root, p: Path) -> bool:
    try:
        p.resolve().relative_to(Path(root).resolve())
        return True
    except ValueError:
        return False


def open_documents(timeout: int = 20) -> list[str]:
    """FullName of every document open in Word, Excel and PowerPoint: a path, or a web address for a
    file in SharePoint or OneDrive. Empty when Office isn't running (or this isn't Windows)."""
    if os.name != "nt":
        return []
    import base64
    enc = base64.b64encode(_OPEN_DOCUMENTS.encode("utf-16-le")).decode()
    try:
        code, out, _, _, _ = run_process(["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", enc],
                                         Path.cwd(), timeout)
        names = json.loads(out.strip() or "[]") if code == 0 else []
    except (OSError, ValueError):
        return []
    return [n for n in names if isinstance(n, str) and n]


def sync_folders() -> list[tuple[str, str]]:
    """(web address, local folder) for each synced OneDrive and SharePoint library, from the registry."""
    if os.name != "nt":
        return []
    try:
        import winreg
        found = []
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\SyncEngines\Providers\OneDrive") as k:
            for i in range(winreg.QueryInfoKey(k)[0]):
                try:
                    with winreg.OpenKey(k, winreg.EnumKey(k, i)) as sub:
                        url = winreg.QueryValueEx(sub, "UrlNamespace")[0]
                        mount = winreg.QueryValueEx(sub, "MountPoint")[0]
                except OSError:
                    continue
                if url and mount:
                    found.append((str(url), str(mount)))
        return found
    except OSError:
        return []


def local_copy(name: str, folders=None) -> Path | None:
    """The copy on this computer of a document named by `name` (a path, or a SharePoint or OneDrive
    address), or None when there isn't one. An address is matched to a synced folder by its start, and
    failing that by its tail (the library's name isn't always in the folder)."""
    if not re.match(r"(?i)https?://", name or ""):
        p = Path(name) if name else None
        return p if p and p.is_file() else None
    url = urlparse(name)
    parts = [unquote(x) for x in url.path.split("/") if x]
    for base, mount in sorted(folders if folders is not None else sync_folders(), key=lambda f: -len(f[0])):
        b = urlparse(base)
        if b.netloc.lower() != url.netloc.lower():
            continue
        bparts = [unquote(x) for x in b.path.split("/") if x]
        if [x.lower() for x in parts[:len(bparts)]] == [x.lower() for x in bparts]:
            rest = parts[len(bparts):]
            if url.netloc.lower().startswith("d.docs.live.net") and rest:
                rest = rest[1:]                         # personal OneDrive: the account's id comes first
            for skip in range(len(rest)):               # (the library's own folder may or may not be in the mount)
                cand = Path(mount, *rest[skip:])
                if cand.is_file():
                    return cand
        for skip in range(len(parts)):                  # by the tail, under any synced folder of that site
            cand = Path(mount, *parts[skip:])
            if skip and cand.is_file():
                return cand
    return None
