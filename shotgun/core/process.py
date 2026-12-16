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
def python_exe() -> str:
    """The Python for the AI's scripts: a global one if there is, else the one Shotgun runs in (the .venv it launched from)."""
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
