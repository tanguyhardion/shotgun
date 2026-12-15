"""Background processes (PS/PY background=true): they outlive the turn that starts them, not Shotgun."""
from __future__ import annotations

import os
import re
import subprocess
import time

from .constants import BG_MAX, OUT_DIR
from .errors import ActionError
from .text import duration


class Background:
    """Processes started by PS/PY background=true. They outlive the turn that starts them, not
    Shotgun: stop_all() runs when the app closes. Output goes to .shotgun/out/bg_<id>.log, which
    READ can open."""

    def __init__(self):
        self._procs: dict[tuple[str, str], dict] = {}   # (workspace root, id) -> entry

    def _key(self, ws, pid: str):
        return (str(ws.root).lower(), pid.lower())

    def entries(self, ws) -> list[dict]:
        root = str(ws.root).lower()
        return [e for (r, _), e in self._procs.items() if r == root]

    def get(self, ws, pid: str) -> dict | None:
        return self._procs.get(self._key(ws, pid))

    def new_id(self, ws, name: str | None) -> str:
        if name:
            pid = re.sub(r"[^\w.-]+", "-", name.strip())[:40].strip("-.") or "bg"
            e = self.get(ws, pid)
            if e and e["proc"].poll() is None:
                raise ActionError(f'a background process named "{pid}" is still running: '
                                  f'@@STOP id="{pid}" first, or pick another name')
            return pid
        n = 1
        while self.get(ws, f"bg{n}"):
            n += 1
        return f"bg{n}"

    def start(self, ws, pid: str, cmd, label: str, env=None) -> dict:
        running = [e for e in self.entries(ws) if e["proc"].poll() is None]
        if len(running) >= BG_MAX:
            raise ActionError(f"{len(running)} background processes are already running "
                              f"({', '.join(e['id'] for e in running)}); @@STOP one first")
        d = ws.meta / OUT_DIR
        d.mkdir(exist_ok=True)
        log = d / f"bg_{pid}.log"
        flags = (subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP) if os.name == "nt" else 0
        with open(log, "wb") as f:      # the child keeps its own handle
            proc = subprocess.Popen(cmd, cwd=str(ws.root), stdin=subprocess.DEVNULL, stdout=f,
                                    stderr=subprocess.STDOUT, env=env, creationflags=flags)
        e = {"id": pid, "label": label, "proc": proc, "log": log, "start": time.time(), "end": None,
             "pos": 0, "stopped": ""}
        self._procs[self._key(ws, pid)] = e
        return e

    @staticmethod
    def status(e) -> str:
        code = e["proc"].poll()
        if code is None:
            return f"running for {duration(time.time() - e['start'])} (pid {e['proc'].pid})"
        if e["end"] is None:
            e["end"] = time.time()
        how = f"stopped by {e['stopped']}" if e["stopped"] else f"exited with code {code}"
        return f"{how} after {duration(e['end'] - e['start'])}"

    @staticmethod
    def wait(e, secs: float, until: re.Pattern | None = None) -> bool:
        """Wait until the process ends, `until` matches its new output, or secs pass. True if it matched."""
        t_end = time.time() + secs
        while True:
            if until and until.search(Background.peek(e)):
                return True
            if e["proc"].poll() is not None or time.time() >= t_end:
                return bool(until and until.search(Background.peek(e)))
            time.sleep(0.2)

    @staticmethod
    def peek(e) -> str:
        """The output since the last take(), without moving on."""
        try:
            with open(e["log"], "rb") as f:
                f.seek(e["pos"])
                return f.read().decode("utf-8", "replace").replace("\r\n", "\n")
        except OSError:
            return ""

    @staticmethod
    def take(e) -> str:
        """The output since the last take()."""
        try:
            with open(e["log"], "rb") as f:
                f.seek(e["pos"])
                data = f.read()
        except OSError:
            return ""
        e["pos"] += len(data)
        return data.decode("utf-8", "replace").replace("\r\n", "\n")

    @staticmethod
    def kill(e, by: str = "the AI"):
        p = e["proc"]
        if p.poll() is None:
            e["stopped"] = by
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True,
                               creationflags=subprocess.CREATE_NO_WINDOW)
            else:
                p.kill()
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                pass

    def stop(self, ws, pid: str, by: str = "the user") -> bool:
        e = self.get(ws, pid)
        if not e or e["proc"].poll() is not None:
            return False
        self.kill(e, by)
        return True

    def stop_all(self):
        for e in list(self._procs.values()):
            self.kill(e, "Shotgun closing")

    def summary(self, ws) -> list[dict]:
        """For the page: [{id, label, running, status}], newest first."""
        out = []
        for e in sorted(self.entries(ws), key=lambda e: -e["start"]):
            out.append({"id": e["id"], "label": e["label"], "running": e["proc"].poll() is None,
                        "status": self.status(e)})
        return out


BACKGROUND = Background()       # one per app: processes outlive the Runner of the turn that started them
