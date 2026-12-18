"""Running a script and collecting its output, with a timeout that kills the whole process tree."""
from __future__ import annotations

import functools
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from .text import xml_unescape


def _own_python() -> str:
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe" and (exe.parent / "python.exe").exists():
        return str(exe.parent / "python.exe")
    return str(exe)


def _same_env(path: str) -> bool:
    """True when `path` lives inside the environment Shotgun runs in (the .venv)."""
    try:
        p = Path(path).resolve()
        return any(r in p.parents for r in {Path(sys.prefix).resolve(), Path(sys.exec_prefix).resolve()}) \
            and sys.prefix != sys.base_prefix
    except OSError:
        return False


@functools.lru_cache(maxsize=1)
def _auto_python() -> str:
    """A global Python if there is one, else the one Shotgun runs in (the .venv it launched from)."""
    own = _own_python()
    cands = [shutil.which("python"), shutil.which("python3")]
    base = Path(getattr(sys, "_base_executable", "") or "")
    if sys.base_prefix != sys.prefix:
        cands += [str(Path(sys.base_prefix) / "python.exe"), str(Path(sys.base_prefix) / "bin" / "python3"), str(base)]
    for c in cands:
        if not c or not Path(c).is_file() or _same_env(c) or "WindowsApps" in c:
            continue
        try:
            r = subprocess.run([c, "-c", "import sys;print(sys.version_info[0])"], capture_output=True, text=True, timeout=15,
                               creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            if r.returncode == 0 and r.stdout.strip() == "3":
                return c
        except (OSError, subprocess.SubprocessError):
            continue
    return own


_chosen = ""    # the Python the user picked in Settings; "" = automatic


def set_python(path: str):
    """The Python for the AI's scripts, as the user chose it (Settings); "" goes back to automatic."""
    global _chosen
    _chosen = path or ""
    _auto_python.cache_clear()


def auto_python() -> str:
    """The Python scripts use when the user hasn't picked one."""
    return _auto_python()


def python_exe() -> str:
    """The Python for the AI's scripts: the one the user picked, else a global one if there is,
    else the one Shotgun runs in."""
    if _chosen and Path(_chosen).is_file():
        return _chosen
    return _auto_python()


def _version_of(cmd: list, timeout: int = 15) -> str | None:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    except (OSError, subprocess.SubprocessError):
        return None
    out = r.stdout.strip()
    return out if r.returncode == 0 and out else None


def python_version(exe: str) -> str | None:
    """The version of the Python 3 at `exe`, or None when it isn't one that runs."""
    v = _version_of([exe, "-c", "import platform;print(platform.python_version())"])
    return v if v and v.startswith("3.") else None


def powershell_version(exe: str) -> str | None:
    """The version of the PowerShell at `exe` ("powershell", "pwsh" or a path), or None when it doesn't run."""
    return _version_of([exe, "-NoProfile", "-NonInteractive", "-Command", "$PSVersionTable.PSVersion.ToString()"], 20)


def python_candidates() -> list[dict]:
    """The Pythons on this PC that scripts could use: on PATH, listed by the `py` launcher, the base of
    Shotgun's .venv, and the one Shotgun runs in. Each {"path", "version"}; broken ones and the
    Microsoft Store stubs are left out."""
    paths = [shutil.which("python"), shutil.which("python3")]
    py = shutil.which("py")
    if py:
        out = _version_of([py, "-0p"]) or ""
        paths += [m.group(1) for m in re.finditer(r"([A-Za-z]:\\[^\r\n]*?\.exe)\s*$", out, re.M | re.I)]   # the path, not the -V:3.12 tag before it
    if sys.base_prefix != sys.prefix:
        paths += [str(Path(sys.base_prefix) / "python.exe"), str(Path(sys.base_prefix) / "bin" / "python3")]
    paths.append(_own_python())
    found = []
    for c in paths:
        if not c or not Path(c).is_file() or "WindowsApps" in c:
            continue
        try:    # the same file under two names (python.exe, python3.exe, a launcher's copy) is listed once
            if any(os.path.samefile(c, f["path"]) for f in found):
                continue
        except OSError:
            pass
        v = python_version(c)
        if v:
            found.append({"path": str(Path(c)), "version": v})
    return found


def powershell_candidates() -> list[dict]:
    """Windows PowerShell and PowerShell 7 where they're installed: {"value", "path", "version"}, the
    value being what Shotgun runs ("powershell" or "pwsh")."""
    found = []
    for name in ("powershell", "pwsh"):
        path = shutil.which(name)
        v = path and powershell_version(path)
        if v:
            found.append({"value": name, "path": path, "version": v})
    return found


def _clean_clixml(err: str) -> str:
    if not err.lstrip().startswith("#< CLIXML"):
        return err
    parts = re.findall(r'<S S="Error">(.*?)</S>', err, re.S)
    text = "".join(parts).replace("_x000D__x000A_", "\n").replace("_x000A_", "\n")
    return xml_unescape(text)


def run_process(cmd, cwd, timeout, env=None):
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    t0 = time.time()
    p = subprocess.Popen(cmd, cwd=str(cwd), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, env=env, creationflags=flags)
    timed_out = False
    try:
        out, err = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True,
                           creationflags=flags)
        else:
            p.kill()
        out, err = p.communicate()
    dec = lambda b: b.decode("utf-8", "replace").replace("\r\n", "\n")
    return p.returncode, dec(out), _clean_clixml(dec(err)), time.time() - t0, timed_out
