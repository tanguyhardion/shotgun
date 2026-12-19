"""Settings, Advanced: which Python and which PowerShell run the AI's scripts, and the limits on output, time and backups."""
from __future__ import annotations

from pathlib import Path

from .. import core


class ScriptTools:
    """Api mixin: the Python and the PowerShell for scripts. Both are picked from what's found on this PC,
    or any program the user points at; what's chosen is tried before it's kept."""

    def _apply_script_tools(self):
        """Puts the saved choices to use (at startup)."""
        core.set_python(self._cfg.get("python", ""))
        self._settings.powershell = self._cfg.get("powershell") or core.Settings.powershell
        self._settings.outlook = bool(self._cfg.get("outlook", False))
        for name, value in (self._cfg.get("limits") or {}).items():
            if name in core.LIMITS and self._limit_ok(name, value):
                setattr(self._settings, name, value)

    def script_tools(self):
        """What the Advanced settings list: what's chosen (empty: automatic), what's in use, and the
        Pythons and PowerShells found. Starts programs to read their versions, so it takes a moment."""
        return {"python": {"chosen": self._cfg.get("python", ""), "using": core.auto_python(),
                           "found": core.python_candidates()},
                "powershell": {"chosen": self._cfg.get("powershell", ""), "using": self._settings.powershell,
                               "found": core.powershell_candidates()}}

    def _scripts_changed(self):
        core.warm_environment(self._settings, refresh=True)     # the session message names them

    def set_python(self, path: str):
        """Use this Python for scripts ("" = automatic). Answers {"path", "version"} or {"error"}."""
        path = (path or "").strip().strip('"')
        version = None
        if path:
            version = core.python_version(path) if Path(path).is_file() else None
            if not version:
                return {"error": "That isn't a Python 3 that runs."}
        self._set_cfg("python", path)
        core.set_python(path)
        self._scripts_changed()
        return {"path": core.python_exe(), "version": version or core.python_version(core.python_exe()) or ""}

    def set_powershell(self, exe: str):
        """Use this PowerShell for scripts ("" = Windows PowerShell). Answers {"value", "version"} or {"error"}."""
        exe = (exe or "").strip().strip('"')
        version = None
        if exe:
            version = core.powershell_version(exe)
            if not version:
                return {"error": "That isn't a PowerShell that runs."}
        self._set_cfg("powershell", exe)
        self._settings.powershell = exe or core.Settings.powershell
        self._scripts_changed()
        return {"value": self._settings.powershell, "version": version or core.powershell_version(self._settings.powershell) or ""}

    def set_outlook(self, on: bool):
        """Whether MAIL, CALENDAR and DRAFT may reach Outlook. Off by default: what they read goes to the chat."""
        self._settings.outlook = bool(on)
        self._set_cfg("outlook", bool(on))

    def pick_program(self):
        """A file dialog for a program (python.exe, pwsh.exe…): its path, or None."""
        import webview
        res = self._window.create_file_dialog(webview.FileDialog.OPEN, file_types=("Programs (*.exe)", "All files (*.*)"))
        return str(res[0]) if res else None

    # ---- limits
    @staticmethod
    def _limit_ok(name: str, value) -> bool:
        lo, hi = core.LIMITS[name]
        return isinstance(value, int) and not isinstance(value, bool) and lo <= value <= hi

    def limits(self):
        """Each limit: its value now, its default and its range, for the Advanced settings."""
        return {name: {"value": getattr(self._settings, name), "default": getattr(core.Settings, name),
                       "min": lo, "max": hi} for name, (lo, hi) in core.LIMITS.items()}

    def set_limit(self, name: str, value):
        """Changes one limit, for the turns from now on. Answers all the limits, or {"error"}."""
        try:
            value = int(str(value).replace(",", "").replace(" ", "").strip())
        except ValueError:
            return {"error": "Enter a whole number."}
        if name not in core.LIMITS:
            return {"error": "Unknown limit."}
        lo, hi = core.LIMITS[name]
        if not lo <= value <= hi:
            return {"error": f"Between {lo:,} and {hi:,}."}
        # a script's default time can't be longer than the longest the AI may ask for
        s = self._settings
        if name == "default_timeout" and value > s.max_timeout:
            return {"error": f"At most the longest timeout ({s.max_timeout:,})."}
        if name == "max_timeout" and value < s.default_timeout:
            return {"error": f"At least the default timeout ({s.default_timeout:,})."}
        setattr(s, name, value)
        self._set_cfg("limits", {**(self._cfg.get("limits") or {}), name: value})
        return self.limits()

    def reset_limits(self):
        """Back to the defaults."""
        for name in core.LIMITS:
            setattr(self._settings, name, getattr(core.Settings, name))
        self._set_cfg("limits", {})
        return self.limits()
