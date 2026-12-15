"""Running a script and collecting its output, with a timeout that kills the whole process tree."""
from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from pathlib import Path

from .text import xml_unescape


def python_exe() -> str:
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe" and (exe.parent / "python.exe").exists():
        return str(exe.parent / "python.exe")
    return str(exe)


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
