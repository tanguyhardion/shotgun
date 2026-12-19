"""What a PS or PY script does that the user should see before it runs: paths outside the workspace,
the network, the registry, deletes, and anything that can't be checked. A flagged script never runs on
its own (see the approval modes) unless the "flagged scripts" setting says otherwise.

Each finding has a level: a notice (reversible or ordinary: opening a document, deleting inside the
workspace), something to ask about (can't be checked, reads outside the workspace), serious (network,
registry, running code built at run time, ending processes) or a write (changes, or might change,
something outside the workspace). The setting decides which levels wait; a write waits whatever it is.

The script is read, never run. That catches mistakes and careless scripts, not one written to get past
the check (a path can be built from pieces at run time), so it is a safety net, not a sandbox. Both
languages work from lists of what is known to be harmless: anything else is flagged.
"""
from __future__ import annotations

import ast
import base64
import json
import ntpath
import re
import subprocess

from .constants import SHOTGUN_DIR, Settings
from .protocol import Action

MAX_FLAGS = 10
NOTICE, ASK, SERIOUS, WRITE = "notice", "ask", "serious", "write"
POLICIES = ("all", "risky", "never")        # what waits: every finding / all but notices / only writes outside the workspace
OUTSIDE = "a path outside the workspace"
OUTSIDE_READ = "reads a path outside the workspace"
OPENS = "opens a file or program"
NETWORK, REGISTRY, DELETES, PROCESS = "uses the network", "uses the registry", "deletes files", "ends a process"
ENVIRONMENT = "reads environment variables, which point outside the workspace"
NOTICE_TEXT = (DELETES, ENVIRONMENT, "uses the system temp folder", OPENS)
SERIOUS_TEXT = (NETWORK, REGISTRY, PROCESS, "runs code", "calls Windows directly", "runs a macro", "runs a program",
                "sends ", "loads a program", "changes macros", "as administrator")
# What Start-Process, os.startfile and explorer may open without asking: documents and ordinary apps.
OPEN_EXT = set(".pptx .ppt .potx .xlsx .xlsm .xls .csv .docx .doc .dotx .pdf .txt .md .png .jpg .jpeg .gif .bmp".split())
OPEN_APPS = {"powerpnt", "winword", "excel", "notepad", "explorer", "mspaint", "code", "onenote", "calc"}


def level_of(why: str) -> str:
    if any(t in why for t in NOTICE_TEXT):
        return NOTICE
    if why.startswith(OUTSIDE_READ):
        return ASK
    if "outside the workspace" in why or "above the workspace" in why or "sends " in why:
        return WRITE            # outside paths not shown to be only read, the home folder, links, sending through COM (.Send)...
    return SERIOUS if any(t in why for t in SERIOUS_TEXT) else ASK


def waits(level: str, policy: str) -> bool:
    """Whether a finding of this level keeps the script from running on its own. Never ask lets
    everything run except what writes outside the workspace."""
    return policy == "all" or (policy == "risky" and level != NOTICE) or level == WRITE


def opens_ok(target: str) -> bool:
    """A document or an ordinary app, by name: what opening is a notice rather than a question."""
    t = target.strip().strip("\"'").replace("/", "\\").rsplit("\\", 1)[-1].lower()
    stem, dot, ext = t.rpartition(".")
    if not dot:
        return t in OPEN_APPS
    return f".{ext}" in OPEN_EXT or (ext == "exe" and stem in OPEN_APPS)

OFFICE_PROGID = re.compile(r"(Word|Excel|PowerPoint)\.Application(\.\d+)?", re.I)
# Methods of COM and .NET objects that reach past the file being worked on.
COM_METHODS = {"run": "runs a macro or a program", "exec": "runs a program", "shell": "runs a program",
               "shellexecute": "runs a program", "send": "sends something", "sendmail": "sends mail",
               "followhyperlink": "opens a link", "vbproject": "changes macros",
               "executeexcel4macro": "runs a macro", "registerxll": "loads a program"}


class _Found:
    def __init__(self, root):
        self.root = ntpath.normcase(ntpath.normpath(str(root)))
        self.items: dict[str, int] = {}         # reason -> first line it shows up on
        self.writes: list[str] = []             # paths outside the workspace that aren't only read

    def add(self, line: int, why: str):
        self.items[why] = min(line, self.items.get(why, line))

    def path(self, line: int, s: str, read=None):
        """Flags a string that, used as a path, leaves the workspace. `read` says (when asked) whether
        everything done with it only reads: that is a question for the user, not a write."""
        s = s.strip()
        if not s or len(s) > 300 or "\n" in s:
            return
        def outside():
            only_read = bool(read and read())
            if not only_read and s not in self.writes:
                self.writes.append(s)
            self.add(line, f"{OUTSIDE_READ if only_read else OUTSIDE}: {s[:90]}")
        if s == "~" or s[:2] in ("~/", "~\\") or re.match(r"%\w+%", s):
            return outside()
        if re.match(r"\\\\[\w.$-]+\\[\w$]|//[\w.-]+/[\w$]", s):
            return outside()          # a network share
        absolute = re.match(r"[A-Za-z]:($|[\\/])", s)
        if not absolute and re.match(r"[\\/](?![\\/])([^\\/:*?\"<>|]{2,}[\\/]|(Users|Windows|ProgramData|Program Files|tmp|temp)\b)", s, re.I):
            return outside()          # from the root of the current drive
        parts = re.split(r"[\\/]", s)
        full = ntpath.normcase(ntpath.normpath(ntpath.join(self.root, s)))
        inside = full == self.root or full.startswith(self.root.rstrip("\\") + "\\")
        if (absolute or ".." in parts) and not inside:
            return outside()
        low = [p.lower() for p in parts]
        if SHOTGUN_DIR in low and low[low.index(SHOTGUN_DIR) + 1:][:1] != ["out"]:
            self.add(line, "touches Shotgun's own folder (backups and history)")

    def result(self) -> list[tuple[str, str]]:
        """(level, "line N: why") for each finding, in line order."""
        out = [(level_of(why), f"line {n}: {why}") for why, n in sorted(self.items.items(), key=lambda i: (i[1], i[0]))]
        if len(out) > MAX_FLAGS:
            rest = out[MAX_FLAGS:]
            top = next((l for l in (WRITE, SERIOUS, ASK) if any(x == l for x, _ in rest)), NOTICE)
            out = out[:MAX_FLAGS] + [(top, f"and {len(rest)} more")]
        return out


# ---- Python

SAFE_MODULES = set("""
    __future__ abc argparse array base64 binascii bisect bz2 calendar codecs collections colorsys
    configparser contextlib copy csv dataclasses datetime decimal difflib enum fnmatch fractions
    functools glob graphlib gzip hashlib heapq html io itertools json locale logging lzma math
    mimetypes numbers operator os pathlib pprint random re secrets shlex shutil sqlite3 statistics
    string struct sys textwrap time tomllib traceback typing unicodedata uuid warnings xml zipfile
    zipimport zlib zoneinfo
    PIL PyPDF2 chardet dateutil defusedxml docx fitz lxml markdown matplotlib numpy openpyxl pandas
    pdf2image pdfplumber pptx pymupdf pypdf pythoncom pywintypes reportlab tabulate win32com xlrd
    xlsxwriter""".split()) - {"zipimport"}
MODULE_WHY = {m: why for why, mods in (
    (NETWORK, "asyncio ftplib http httpx imaplib aiohttp poplib requests smtplib socket ssl telnetlib "
              "urllib urllib3 webbrowser websocket websockets xmlrpc"),
    (REGISTRY, "winreg _winreg"),
    ("starts other programs", "subprocess multiprocessing"),
    ("calls Windows directly", "ctypes _ctypes win32api win32con win32file win32process win32security "
                               "win32service wmi"),
    ("uses the system temp folder, outside the workspace", "tempfile"),
) for m in mods.split()}
BAD_SUBMODULES = {"logging.config", "logging.handlers"}
# Modules that other modules hand out (shutil.os, logging.sys, numpy.ctypeslib).
HIDDEN_MODULES = {"os", "sys", "subprocess", "builtins", "ctypes", "ctypeslib", "importlib", "socket"}
OS_WHY = {**dict.fromkeys("remove unlink rmdir removedirs truncate".split(), DELETES),
          **dict.fromkeys("system popen posix_spawn".split(), "starts other programs"),
          **dict.fromkeys("kill killpg".split(), PROCESS),
          **dict.fromkeys("environ environb getenv expandvars putenv".split(), ENVIRONMENT),
          **dict.fromkeys("symlink link".split(), "creates a link, which can point outside the workspace"),
          "chdir": "changes the current folder"}
BUILTINS = {"eval": "runs code built at run time (eval)", "exec": "runs code built at run time (exec)",
            "compile": "runs code built at run time (compile)", "__import__": "imports a module at run time",
            "globals": "looks names up at run time (globals)", "vars": "looks names up at run time (vars)",
            "__builtins__": "looks names up at run time (__builtins__)",
            "breakpoint": "starts the debugger"}
DISPATCH = {"Dispatch", "DispatchEx", "EnsureDispatch", "DispatchWithEvents", "GetActiveObject", "GetObject",
            "CoCreateInstance"}


# ---- Python: does everything done with a path only read? (outside the workspace, only a write waits
# under Never ask.) A path that isn't clearly only read counts as a write: the safe side.

PY_READ_CALLS = set("""open load_workbook Document Presentation PdfReader PdfFileReader isfile isdir exists lexists
    getsize getmtime getctime getatime samefile stat lstat listdir ZipFile copy copy2 copyfile copytree imread
    fromfile loadtxt genfromtxt load ExcelFile extract_text""".split())
PY_SINKS = {"print", "len", "bool", "repr", "id", "type", "isinstance"}
PY_PATHS = set("""Path PurePath PureWindowsPath PurePosixPath WindowsPath PurePosixPath str fspath join normpath abspath
    realpath dirname basename splitext split relpath normcase joinpath with_name with_suffix with_stem resolve
    absolute as_posix format strip rstrip lstrip replace lower upper""".split())
PY_ITERABLES = {"glob", "iglob", "rglob", "iterdir", "list", "sorted", "tuple", "set", "reversed", "iter"}
PY_ATTR_OK = {"name", "stem", "suffix", "suffixes", "parts", "drive", "anchor", "root"}
PY_ATTR_PATH = {"parent", "parents"}
PY_READ_METHODS = {"read_text", "read_bytes", "exists", "is_file", "is_dir", "is_symlink", "is_absolute", "stat",
                   "lstat", "samefile", "open", "owner", "group", "match", "is_relative_to", "relative_to"}
PY_READ_KEYWORDS = {"path", "filename", "io", "filepath_or_buffer", "file", "fname", "src", "f"}


def _mode_reads(call: ast.Call, index: int) -> bool:
    """open(), ZipFile() and Path.open() without a writing mode (w, a, x or +)."""
    mode = call.args[index] if len(call.args) > index else next((k.value for k in call.keywords if k.arg == "mode"), None)
    if mode is None:
        return True
    return isinstance(mode, ast.Constant) and isinstance(mode.value, str) and not set(mode.value) & set("wax+")


class _Reads:
    """Follows a path through the script (to a variable, a Path(), a join, a loop) to its uses."""

    def __init__(self, tree):
        self.parents = {id(c): n for n in ast.walk(tree) for c in ast.iter_child_nodes(n)}
        self.loads: dict[str, list] = {}
        for n in ast.walk(tree):
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load):
                self.loads.setdefault(n.id, []).append(n)

    def only(self, node, seen=None) -> bool:
        """True when everything done with `node`'s value only reads."""
        seen = set() if seen is None else seen
        if id(node) in seen:
            return True
        seen.add(id(node))
        parent = self.parents.get(id(node))
        return parent is not None and self._use(node, parent, seen)

    def _named(self, target, seen) -> bool:
        return isinstance(target, ast.Name) and all(self.only(n, seen) for n in self.loads.get(target.id, []))

    def _call_name(self, call: ast.Call) -> str:
        f = call.func
        return f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")

    def _use(self, node, p, seen) -> bool:
        if isinstance(p, ast.Expr):
            return True
        if isinstance(p, ast.keyword):
            call = self.parents.get(id(p))
            if not isinstance(call, ast.Call):
                return False
            name = self._call_name(call)
            if name in PY_PATHS or name in PY_ITERABLES:
                return self.only(call, seen)
            return (name in PY_READ_CALLS or name.startswith("read_")) and p.arg in PY_READ_KEYWORDS
        if isinstance(p, ast.Call):
            if node is p.func:
                return False
            name = self._call_name(p)
            index = next((i for i, a in enumerate(p.args) if a is node), -1)
            if name in PY_PATHS or name in PY_ITERABLES:
                return self.only(p, seen)
            if name in PY_SINKS:
                return True
            if name in PY_READ_CALLS or name.startswith("read_"):
                if index != 0:
                    return False
                return _mode_reads(p, 1) if name in ("open", "ZipFile") else True
            return False
        if isinstance(p, ast.BinOp):
            return isinstance(p.op, (ast.Div, ast.Add, ast.Mod)) and self.only(p, seen)
        if isinstance(p, (ast.JoinedStr, ast.FormattedValue, ast.List, ast.Tuple, ast.Set, ast.Subscript, ast.Starred)):
            return self.only(p, seen) if not isinstance(p, ast.Subscript) or node is p.value else True
        if isinstance(p, ast.IfExp):
            return True if node is p.test else self.only(p, seen)
        if isinstance(p, (ast.Compare, ast.BoolOp, ast.UnaryOp)):
            return True
        if isinstance(p, ast.Attribute):
            if p.attr in PY_ATTR_OK:
                return True
            if p.attr in PY_ATTR_PATH:
                return self.only(p, seen)
            call = self.parents.get(id(p))
            if not (isinstance(call, ast.Call) and call.func is p):
                return False
            if p.attr in PY_PATHS or p.attr in PY_ITERABLES:
                return self.only(call, seen)
            if p.attr in PY_READ_METHODS:
                return _mode_reads(call, 0) if p.attr == "open" else True
            return False
        if isinstance(p, ast.Assign):
            return node is p.value and all(self._named(t, seen) for t in p.targets)
        if isinstance(p, (ast.AnnAssign, ast.NamedExpr)):
            return node is p.value and self._named(p.target, seen)
        if isinstance(p, ast.For):
            return node is p.iter and self._named(p.target, seen)
        if isinstance(p, ast.comprehension):
            return True if node is not p.iter else self._named(p.target, seen)
        if isinstance(p, (ast.ListComp, ast.SetComp, ast.GeneratorExp)):
            return self.only(p, seen)
        return False


def _python(found: _Found, body: str):
    try:
        tree = ast.parse(body)
    except (SyntaxError, ValueError) as e:
        return found.add(getattr(e, "lineno", None) or 1, "couldn't be checked: Shotgun can't parse it")
    aliases: dict[str, str] = {}            # local name -> the module or module member it stands for

    def module(line, name):
        top = name.split(".")[0]
        if top not in SAFE_MODULES or name in BAD_SUBMODULES:
            why = MODULE_WHY.get(top, "can't be checked")
            found.add(line, f"imports {name}: {why}")

    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                module(n.lineno, a.name)
                aliases[a.asname or a.name.split(".")[0]] = a.name if a.asname else a.name.split(".")[0]
        elif isinstance(n, ast.ImportFrom):
            mod = n.module or "."
            module(n.lineno, mod)
            for a in n.names:
                if a.name == "*" and mod.split(".")[0] in ("os", "shutil", "sys"):
                    found.add(n.lineno, f"imports everything from {mod}: can't be checked")
                elif a.name in HIDDEN_MODULES or f"{mod}.{a.name}" in BAD_SUBMODULES:
                    found.add(n.lineno, f"imports {a.name} from {mod}: can't be checked")
                aliases[a.asname or a.name] = f"{mod}.{a.name}"

    bases = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    reads = _Reads(tree)
    for n in ast.walk(tree):
        line = getattr(n, "lineno", 1)
        if isinstance(n, ast.Constant) and isinstance(n.value, (str, bytes)):
            found.path(line, n.value if isinstance(n.value, str) else n.value.decode("utf-8", "replace"),
                       read=lambda n=n: reads.only(n))
        elif isinstance(n, ast.Name):
            real = aliases.get(n.id, "")
            if n.id in BUILTINS:
                found.add(line, BUILTINS[n.id])
            elif real in ("os", "shutil", "sys") and id(n) not in bases:
                found.add(line, f"passes the {real} module around: can't be checked")
            elif real.startswith("os.") and real[3:] in OS_WHY:
                found.add(line, OS_WHY[real[3:]])
            elif real.startswith("os.") and real[3:].startswith(("exec", "spawn")):
                found.add(line, "starts other programs")
            elif real == "shutil.rmtree":
                found.add(line, DELETES)
        elif isinstance(n, ast.Attribute):
            base = aliases.get(n.value.id, "") if isinstance(n.value, ast.Name) else ""
            if base == "os" and (n.attr in OS_WHY or n.attr.startswith(("exec", "spawn"))):
                found.add(line, OS_WHY.get(n.attr, "starts other programs"))
            elif base == "sys" and n.attr in ("modules", "path", "_getframe", "meta_path"):
                found.add(line, f"changes or searches what Python loads (sys.{n.attr})")
            elif n.attr in ("unlink", "rmdir", "rmtree"):
                found.add(line, DELETES)
            elif n.attr in ("home", "expanduser"):
                found.add(line, "uses your home folder, outside the workspace")
            elif n.attr in ("parent", "parents") and _is_cwd(n.value):
                found.add(line, "goes above the workspace folder")
            elif n.attr in HIDDEN_MODULES:
                found.add(line, f"reaches the {n.attr} module through another: can't be checked")
            elif n.attr.startswith("__") and n.attr not in ("__name__", "__doc__", "__init__", "__file__"):
                found.add(line, f"uses Python internals ({n.attr}): can't be checked")
            elif n.attr.lower() in COM_METHODS and n.attr[:1].isupper():
                found.add(line, f"{COM_METHODS[n.attr.lower()]} (.{n.attr})")
        elif isinstance(n, ast.Call):
            _python_call(found, n, aliases)


def _is_cwd(n) -> bool:
    """Path.cwd(), os.getcwd(), Path() or Path(".")."""
    if not isinstance(n, ast.Call):
        return False
    name = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
    if name in ("cwd", "getcwd"):
        return True
    return name == "Path" and (not n.args or (isinstance(n.args[0], ast.Constant) and n.args[0].value == "."))


def _pip_install(args: ast.List) -> str:
    """The packages of a command line like ["python", "-m", "pip", "install", "x"], else ''."""
    words = [e.value for e in args.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
    if "pip" in words and "install" in words:
        return " ".join(w for w in words[words.index("install") + 1:] if not w.startswith("-"))[:80] or "?"
    return ""


def _python_call(found: _Found, n: ast.Call, aliases):
    f = n.func
    name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
    name = aliases.get(name, name).split(".")[-1]
    first = n.args[0] if n.args else None
    text = first.value if isinstance(first, ast.Constant) and isinstance(first.value, str) else None
    if name == "getattr" and len(n.args) > 1:
        attr = n.args[1]
        module = isinstance(first, ast.Name) and first.id in aliases
        if module or not isinstance(attr, ast.Constant) or str(attr.value).startswith("_"):
            found.add(n.lineno, "looks names up at run time (getattr): can't be checked")
    elif name in DISPATCH:
        # GetObject(path) attaches to a file the user has open; the path is checked like any other
        by_path = name == "GetObject" and (text is None or re.search(r"\.\w{3,4}$", text))
        if not by_path and not (text and OFFICE_PROGID.fullmatch(text)):
            found.add(n.lineno, f"controls another program through COM: {text or 'named at run time'}")
    elif (name.startswith("read_") or name == "urlopen") and text and re.match(r"(https?|ftp)://", text, re.I):
        found.add(n.lineno, NETWORK)
    elif isinstance(first, ast.List) and _pip_install(first):
        found.add(n.lineno, "installs Python packages: " + _pip_install(first))
    elif name == "startfile":
        if text is not None and opens_ok(text):
            found.add(n.lineno, f"{OPENS}: {text[:60]}")
        else:
            found.add(n.lineno, f"starts other programs: {(text or 'named at run time')[:60]}")
    elif name == "read_pickle":
        found.add(n.lineno, "loads a pickle, which can run code")


# ---- PowerShell

# Parses the script (without running it) with PowerShell's own parser and prints what's in it.
_PS_WALKER = r"""
$ErrorActionPreference = 'Stop'
$src = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String([Console]::In.ReadToEnd()))
$tokens = $null; $errors = $null
$tree = [System.Management.Automation.Language.Parser]::ParseInput($src, [ref]$tokens, [ref]$errors)
$out = New-Object System.Collections.ArrayList
# What is done with a node's value, from the node up: the commands that take it, the variable it is put in...
function Chain($n) {
  $steps = New-Object System.Collections.ArrayList
  $cur = $n; $param = $null
  for ($hops = 0; $hops -lt 16; $hops++) {
    $p = $cur.Parent
    if ($null -eq $p) { break }
    $t = $p.GetType().Name
    if ($t -eq 'CommandAst') {
      $els = @($p.CommandElements)
      if ([object]::ReferenceEquals($els[0], $cur)) { [void]$steps.Add(@{ x = 1 }); return $steps }
      $pos = 0; $prev = $null
      for ($i = 1; $i -lt $els.Count; $i++) {
        $e = $els[$i]
        if ([object]::ReferenceEquals($e, $cur)) { break }
        if ($e.GetType().Name -eq 'CommandParameterAst') { if ($e.Argument) { $prev = $null } else { $prev = $e.ParameterName } }
        elseif ($prev) { $prev = $null }
        else { $pos++ }
      }
      $pr = if ($param) { $param } else { $prev }
      [void]$steps.Add(@{ c = $p.GetCommandName(); param = $pr; pos = $pos })
      $param = $null
    }
    elseif ($t -eq 'CommandParameterAst') { $param = $p.ParameterName }
    elseif ($t -eq 'AssignmentStatementAst') {
      if ([object]::ReferenceEquals($p.Left, $cur)) { [void]$steps.Add(@{ t = 1 }) }
      elseif ($p.Left.GetType().Name -eq 'VariableExpressionAst') { [void]$steps.Add(@{ a = $p.Left.VariablePath.UserPath }) }
      else { [void]$steps.Add(@{ x = 1 }) }
      return $steps
    }
    elseif ($t -eq 'PipelineAst') {
      $els = @($p.PipelineElements); $i = 0
      while ($i -lt $els.Count -and -not [object]::ReferenceEquals($els[$i], $cur)) { $i++ }
      if ($i + 1 -lt $els.Count) {
        $next = $els[$i + 1]
        if ($next.GetType().Name -eq 'CommandAst') { [void]$steps.Add(@{ c = $next.GetCommandName(); param = $null; pos = 0; piped = 1 }) }
        else { [void]$steps.Add(@{ x = 1 }) }
        return $steps
      }
    }
    elseif ($t -eq 'InvokeMemberExpressionAst' -or $t -eq 'MemberExpressionAst') {
      $m = $null; if ($p.Member.GetType().Name -eq 'StringConstantExpressionAst') { $m = $p.Member.Value }
      [void]$steps.Add(@{ m = $m })
    }
    elseif ($t -eq 'ForEachStatementAst') {
      if ([object]::ReferenceEquals($p.Condition, $cur)) { [void]$steps.Add(@{ fe = $p.Variable.VariablePath.UserPath }) }
      return $steps
    }
    elseif ($t -in 'ReturnStatementAst', 'HashtableAst', 'ThrowStatementAst', 'ParameterAst', 'FileRedirectionAst', 'MergingRedirectionAst', 'FunctionDefinitionAst', 'ExitStatementAst', 'AttributeAst') {
      [void]$steps.Add(@{ x = 1 }); return $steps
    }
    $cur = $p
  }
  return $steps
}
function Put($kind, $node, $data) { $data.k = $kind; $data.line = $node.Extent.StartLineNumber; [void]$out.Add($data) }
foreach ($e in $errors) { Put 'error' $e @{} }
foreach ($u in $tree.UsingStatements) { Put 'using' $u @{} }
foreach ($n in $tree.FindAll({ $true }, $true)) {
  switch ($n.GetType().Name) {
    'CommandAst' {
      $parts = @($n.CommandElements)
      if ($parts[0].GetType().Name -eq 'ScriptBlockExpressionAst') { break }
      $rest = @(foreach ($p in ($parts | Select-Object -Skip 1)) {
        if ($p.GetType().Name -eq 'CommandParameterAst') { '-' + $p.ParameterName; if ($p.Argument) { $p.Argument.Extent.Text.Trim("'`"") } }
        elseif ($p.GetType().Name -eq 'StringConstantExpressionAst') { $p.Value }
        else { $p.Extent.Text } })
      Put 'cmd' $n @{ name = $n.GetCommandName(); args = $rest }
    }
    'FunctionDefinitionAst' { Put 'function' $n @{ name = $n.Name } }
    'StringConstantExpressionAst' { Put 'str' $n @{ v = $n.Value; ctx = @(Chain $n) } }
    'ExpandableStringExpressionAst' { Put 'str' $n @{ v = $n.Value; ctx = @(Chain $n) } }
    'VariableExpressionAst' { Put 'var' $n @{ name = $n.VariablePath.UserPath; splat = $n.Splatted; ctx = @(Chain $n) } }
    'ConvertExpressionAst' { Put 'cast' $n @{ type = $n.Type.TypeName.FullName } }
    { $_ -in 'MemberExpressionAst', 'InvokeMemberExpressionAst' } {
      $type = $null; if ($n.Expression.GetType().Name -eq 'TypeExpressionAst') { $type = $n.Expression.TypeName.FullName }
      $name = $null; if ($n.Member.GetType().Name -eq 'StringConstantExpressionAst') { $name = $n.Member.Value }
      Put 'member' $n @{ type = $type; name = $name; call = ($n.GetType().Name -eq 'InvokeMemberExpressionAst') }
    }
  }
}
[Console]::OutputEncoding = [Text.Encoding]::UTF8
ConvertTo-Json -InputObject @($out) -Depth 6 -Compress
"""

SAFE_COMMANDS = set("""
    add-content add-member clear-variable compare-object compress-archive convertfrom-csv
    convertfrom-json convertfrom-stringdata convertto-csv convertto-json copy-item expand-archive
    export-csv foreach-object format-list format-table format-wide get-childitem get-content get-date
    get-filehash get-item get-itemproperty get-location get-member get-process get-unique group-object
    import-csv join-path measure-object move-item new-item new-object new-timespan out-file out-host
    out-null out-string pop-location push-location rename-item resolve-path select-object select-string
    set-content set-location set-strictmode set-variable sort-object split-path start-sleep tee-object
    test-path where-object write-error write-host write-output write-progress write-verbose write-warning
    ? % ac cat cd chdir copy cp cpi dir echo epcsv fl foreach ft fw gc gci gi gl gm gp group gps gu
    ipcsv ls md measure mi mkdir move mv ni popd ps pushd pwd ren rni rvpa sc select set sl sleep sls
    sort tee type where write""".split())
COMMAND_WHY = {c: why for why, names in (
    (DELETES, "remove-item rm del erase rd ri rmdir clear-content clc clear-item cli remove-itemproperty rp "
              "clear-recyclebin format-volume clear-disk"),
    (NETWORK, "invoke-webrequest invoke-restmethod iwr irm curl wget curl.exe start-bitstransfer "
              "send-mailmessage test-netconnection test-connection ping resolve-dnsname ftp ssh scp"),
    (REGISTRY, "reg reg.exe regedit set-itemproperty sp new-itemproperty"),
    (PROCESS, "stop-process spps kill taskkill stop-service"),
    ("runs code built at run time", "invoke-expression iex invoke-command icm"),
) for c in names.split()}
OPEN_COMMANDS = {"start-process", "start", "saps", "invoke-item", "ii", "explorer", "explorer.exe"}
SAFE_TYPES = set("""
    array bool byte char console convert datetime decimal double float gc guid int int32 int64 long math
    regex string stringcomparison timespan globalization.cultureinfo io.compression.zipfile
    io.compression.compressionlevel io.directory io.file io.fileinfo io.path io.searchoption
    runtime.interopservices.marshal text.encoding text.regularexpressions.regex text.utf8encoding
    text.stringbuilder""".split())
SAFE_NEW = re.compile(r"(system\.)?(text\.(stringbuilder|utf8encoding)|collections\..+|io\.stream(reader|writer)"
                      r"|globalization\.cultureinfo|object|psobject)", re.I)
BAD_CASTS = {"scriptblock", "type", "wmi", "wmiclass", "wmisearcher", "adsi", "adsisearcher"}
BAD_METHODS = {**COM_METHODS, "delete": DELETES, "deletefile": DELETES, "deletefolder": DELETES,
               "kill": PROCESS, "terminate": PROCESS, "invoke": "runs code through a method",
               "invokemember": "runs code through a method", "invokescript": "runs code through a method",
               "newscriptblock": "runs code built at run time", "create": "starts something through a method",
               "gettype": "looks types up at run time", "downloadstring": NETWORK, "downloadfile": NETWORK}
BAD_VARS = {"home", "profile", "pshome", "executioncontext"}
PS_DRIVES = re.compile(r"(?i)(registry::|(hklm|hkcu|hkcr|hku|hkcc):)")


# What a path does in a command, a method or a variable (see Chain in the walker): True when it only reads.
PS_SINKS = set("write-host write-output write-verbose write-warning write-error write-progress out-host echo".split())
PS_PASS = set("join-path split-path resolve-path convert-path get-childitem gci ls dir get-item gi".split())
PS_READS = set("get-content gc cat type test-path import-csv ipcsv select-string sls get-filehash get-itemproperty "
               "gp get-acl".split())
PS_COPIES = set("copy-item cp cpi copy".split())
PS_PIPED = set("sort-object sort select-object select measure-object measure group-object group format-table ft "
               "format-list fl format-wide fw out-string convertto-json convertto-csv get-unique gu".split())
PS_MEMBER_READS = set("readalltext readalllines readallbytes exists openread getlastwritetime getcreationtime "
                      "getlength name basename extension length lastwritetime creationtime".split())
PS_MEMBER_PASS = set("combine getfullpath getdirectoryname getfilename getfilenamewithoutextension getextension "
                     "changeextension trim trimend trimstart replace tolower toupper tostring substring getfiles "
                     "getdirectories enumeratefiles enumeratedirectories fullname directoryname".split())


def _ps_only_reads(chain, uses: dict, seen: set) -> bool:
    """Whether everything the walker's chain says is done with a path only reads."""
    for st in [chain] if isinstance(chain, dict) else chain or []:
        if "t" in st:                               # the variable being assigned, not a use of it
            return True
        if "x" in st:
            return False
        if "a" in st or "fe" in st:                 # put in a variable, or looped over: look at its uses
            name = str(st.get("a") or st.get("fe")).lower()
            if name in seen:
                return True
            seen.add(name)
            return all(_ps_only_reads(c, uses, seen) for c in uses.get(name, []))
        if "m" in st:
            low = (st["m"] or "").lower()
            if low in PS_MEMBER_READS:
                return True
            if low in PS_MEMBER_PASS:
                continue
            return False
        low = re.sub(r"^microsoft\.powershell\.\w+\\", "", (st.get("c") or "").lower())
        piped, param, pos = st.get("piped"), (st.get("param") or "").lower(), st.get("pos") or 0
        if low in PS_COPIES:                        # the source reads, the destination writes
            return not piped and (param in ("path", "literalpath") or (not param and pos == 0))
        if low in PS_PASS:
            continue
        if low in PS_READS or low in PS_SINKS or (piped and low in PS_PIPED):
            return True
        return False
    return True


def _parse_powershell(body: str, exe: str) -> list | None:
    """The script's parts, or None when PowerShell couldn't parse it for us."""
    enc = base64.b64encode(_PS_WALKER.encode("utf-16-le")).decode()
    try:
        p = subprocess.run([exe, "-NoProfile", "-NonInteractive", "-EncodedCommand", enc],
                           input=base64.b64encode(body.encode("utf-8")), capture_output=True, timeout=30,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return json.loads(p.stdout.decode("utf-8-sig")) if p.returncode == 0 else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _powershell(found: _Found, body: str, exe: str):
    nodes = _parse_powershell(body, exe)
    if nodes is None:
        return found.add(1, "couldn't be checked: PowerShell didn't parse it")
    own = {n["name"].lower() for n in nodes if n["k"] == "function"}
    uses: dict[str, list] = {}
    for n in nodes:
        if n["k"] == "var":
            uses.setdefault(n["name"].lower(), []).append(n.get("ctx"))
    for n in nodes:
        k, line = n["k"], n["line"]
        if k == "error":
            found.add(line, "couldn't be checked: it has syntax errors")
        elif k == "using":
            found.add(line, "loads a module or an assembly (using)")
        elif k == "cmd":
            _command(found, line, n["name"], [str(a) for a in n["args"] or []], own)
        elif k == "str":
            if PS_DRIVES.match(n["v"].strip()):
                found.add(line, REGISTRY)
            elif re.match(r"(?i)(env|cert|wsman):", n["v"].strip()):
                found.add(line, ENVIRONMENT)
            else:
                found.path(line, n["v"], read=lambda n=n: _ps_only_reads(n.get("ctx"), uses, set()))
        elif k == "var":
            var = n["name"].lower()
            if var.startswith("env:"):
                found.add(line, ENVIRONMENT)
            elif var in BAD_VARS:
                found.add(line, f"${n['name']} points outside the workspace")
            if n["splat"]:
                found.add(line, f"passes parameters from a variable (@{n['name']}): can't be checked")
        elif k == "cast" and n["type"].lower().split(".")[-1].rstrip("[]") in BAD_CASTS:
            found.add(line, f"can't be checked: [{n['type']}]")
        elif k == "member":
            _member(found, line, n)


def _command(found: _Found, line: int, name, args: list, own: set):
    if not name:
        return found.add(line, "runs a command named at run time: can't be checked")
    low = re.sub(r"^microsoft\.powershell\.\w+\\", "", name.lower())
    if low in own:
        return
    lower_args = [a.lower() for a in args]
    if low in ("pip", "pip3", "pip.exe", "python", "python3", "py", "python.exe") and "install" in lower_args \
            and (low.startswith("pip") or "pip" in lower_args):
        names = " ".join(a for a in args[lower_args.index("install") + 1:] if not a.startswith("-"))[:80]
        return found.add(line, "installs Python packages: " + (names or "?"))
    if low in OPEN_COMMANDS:
        return _opens(found, line, low, args)
    if low in COMMAND_WHY:
        return found.add(line, f"{COMMAND_WHY[low]} ({name})")
    if low not in SAFE_COMMANDS:
        return found.add(line, f"runs {name[:60]}, which can't be checked")
    lower = [a.lower() for a in args]
    if low in ("set-location", "cd", "chdir", "sl", "push-location", "pushd") and any(a in ("\\", "/") for a in args):
        found.add(line, "goes to the root of the drive, outside the workspace")
    elif low in ("new-item", "ni") and {"symboliclink", "junction", "hardlink"} & set(lower):
        found.add(line, "creates a link, which can point outside the workspace")
    elif low in ("foreach-object", "foreach", "%") and args and lower[0] in BAD_METHODS:
        found.add(line, f"{BAD_METHODS[lower[0]]} ({args[0]})")
    elif low == "new-object":
        com = any(a.startswith("-com") for a in lower)
        values = [a for i, a in enumerate(args)
                  if not a.startswith("-") and not (i and lower[i - 1].startswith(("-arg", "-prop")))]
        what = values[0] if values else ""
        if com and not OFFICE_PROGID.fullmatch(what):
            found.add(line, f"controls another program through COM: {what or 'named at run time'}")
        elif not com and not SAFE_NEW.fullmatch(what):
            found.add(line, f"creates a {what[:60] or 'object named at run time'}, which can't be checked")


def _opens(found: _Found, line: int, low: str, args: list):
    """Start-Process, Invoke-Item, explorer: a document or an ordinary app is a notice; anything else
    (an unknown program, a link, as administrator) is a question."""
    lower = [a.lower() for a in args]
    if "-verb" in lower and lower[lower.index("-verb") + 1:][:1] == ["runas"]:
        return found.add(line, "starts a program as administrator")
    if "-filepath" in lower and lower.index("-filepath") + 1 < len(args):
        target = args[lower.index("-filepath") + 1]
    else:
        target = next((a for a in args if not a.startswith("-")), "")
    target = re.sub(r"^/select,", "", target, flags=re.I)
    if target and opens_ok(target) and not re.match(r"[a-z]+://", target, re.I):
        found.add(line, f"{OPENS}: {target[:60]}")
    else:
        found.add(line, f"starts other programs: {target[:60] or 'named at run time'}")


def _member(found: _Found, line: int, n: dict):
    name, call = n["name"], n["call"]
    if name is None:
        if call:
            found.add(line, "calls a method named at run time: can't be checked")
        return
    low = name.lower()
    if n["type"]:
        kind = re.sub(r"^system\.", "", n["type"].lower())
        if kind == "io.path" and low == "gettemppath":
            found.add(line, "uses the system temp folder, outside the workspace")
        elif kind == "runtime.interopservices.marshal" and "releasecomobject" not in low:
            found.add(line, f"calls Windows directly ([{n['type']}]::{name})")
        elif kind not in SAFE_TYPES and not kind.startswith("collections."):
            why = (NETWORK if kind.startswith("net.") else REGISTRY if "registry" in kind
                   else ENVIRONMENT if kind == "environment" else "can't be checked")
            found.add(line, f"{why} ([{n['type']}]::{name})")
    if call and low in BAD_METHODS:
        found.add(line, f"{BAD_METHODS[low]} (.{name})")
    elif low in ("vbproject", "invokecommand"):
        found.add(line, f"runs code or changes macros (.{name})")


def _check(root, a: Action, powershell: str) -> _Found:
    found = _Found(root)
    try:
        if a.kind == "PY":
            _python(found, a.body)
        else:
            _powershell(found, a.body, powershell)
    except Exception as e:                  # a check that breaks must never let the script through
        found.add(1, f"couldn't be checked ({type(e).__name__})")
    return found


def script_report(root, a: Action, powershell: str = Settings.powershell) -> list[tuple[str, str]]:
    """Everything worth knowing about a PS or PY action, as (level, "line N: reason"), the lines being
    the script's. Empty for a script that looks harmless and for every other action."""
    if a.kind not in ("PS", "PY"):
        return []
    return _check(root, a, powershell).result()


def script_outside(root, a: Action, powershell: str = Settings.powershell) -> list[str]:
    """The paths outside the workspace that a script names and doesn't only read, as written in it
    (so they can be backed up before it runs). Empty for every other action."""
    if a.kind not in ("PS", "PY"):
        return []
    return list(_check(root, a, powershell).writes)


def script_risks(root, a: Action, powershell: str = Settings.powershell, policy: str = "risky") -> list[str]:
    """Why a PS or PY action shouldn't run without the user looking at it, as "line N: reason",
    under the flagged-scripts policy (see POLICIES); the rest are in script_notes."""
    return [t for l, t in script_report(root, a, powershell) if waits(l, policy)]


def script_notes(root, a: Action, powershell: str = Settings.powershell, policy: str = "risky") -> list[str]:
    """What script_risks leaves out under the policy: shown in the review, doesn't stop the script."""
    return [t for l, t in script_report(root, a, powershell) if not waits(l, policy)]
