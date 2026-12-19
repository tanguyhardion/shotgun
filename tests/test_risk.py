"""The script check: what gets flagged, and ordinary Office scripts that must not be."""
import shutil
import tempfile
import unittest
from pathlib import Path

from shotgun import core


class RiskCase(unittest.TestCase):
    kind = "PY"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()

    def tearDown(self):
        self.tmp.cleanup()

    def risks(self, body):
        return core.script_risks(self.root, core.Action(self.kind, {}, body), policy="all")

    def levels(self, body):
        return [l for l, _ in core.script_report(self.root, core.Action(self.kind, {}, body))]

    def assert_flagged(self, *cases):
        for body, word in cases:
            with self.subTest(body=body):
                self.assertIn(word, "\n".join(self.risks(body)))

    def never(self, body):
        """What waits under Never ask: only what writes outside the workspace."""
        return core.script_risks(self.root, core.Action(self.kind, {}, body), policy="never")

    def assert_reads(self, *bodies):
        """Reads outside the workspace: they ask under Ask risky, and run under Never ask."""
        for body in bodies:
            with self.subTest(body=body):
                self.assertEqual(self.never(body), [])
                self.assertIn("reads a path outside the workspace", "\n".join(self.risks(body)))
                self.assertTrue(core.script_risks(self.root, core.Action(self.kind, {}, body), policy="risky"))

    def assert_writes(self, *bodies):
        """Writes outside the workspace (or reads that can't be shown to be only reads): they wait whatever the setting."""
        for body in bodies:
            with self.subTest(body=body):
                self.assertTrue(self.never(body))
                self.assertTrue(core.script_risks(self.root, core.Action(self.kind, {}, body), policy="risky"))

    def assert_clean(self, *bodies):
        for body in bodies:
            with self.subTest(body=body):
                self.assertEqual(self.risks(body), [])


class PythonRiskTest(RiskCase):
    def test_flagged(self):
        self.assert_flagged(
            ('open(r"C:\\Windows\\x.txt", "w")', "outside the workspace"),
            ('open("../secret.txt")', "outside the workspace"),
            ('import os\nos.listdir("~/Documents")', "outside the workspace"),
            (r'open(r"\\server\share\f.txt")', "outside the workspace"),
            ('open("/tmp/x", "w")', "outside the workspace"),
            ('from pathlib import Path\nPath.home()', "home folder"),
            ('from pathlib import Path\nPath.cwd().parent.glob("*")', "above the workspace"),
            ('import os\nos.environ["TEMP"]', "environment"),
            ('import requests', "network"),
            ('from urllib.request import urlopen', "network"),
            ('import pandas as pd\npd.read_csv("https://x.test/a.csv")', "network"),
            ('import winreg', "registry"),
            ('import shutil\nshutil.rmtree("out")', "deletes"),
            ('import os as o\no.remove("a.txt")', "deletes"),
            ('from os import remove as r\nr("a.txt")', "deletes"),
            ('from pathlib import Path\nPath("a").unlink()', "deletes"),
            ('import subprocess', "starts other programs"),
            ('import os\nos.system("dir")', "starts other programs"),
            ('eval("1+1")', "eval"),
            ('import os\ngetattr(os, "sys" + "tem")("dir")', "getattr"),
            ('import os\nm = os\nm.system("x")', "passes the os module"),
            ('import shutil\nshutil.os.remove("a")', "through another"),
            ('().__class__.__bases__', "internals"),
            ('import ctypes', "Windows directly"),
            ('import helper', "imports helper"),
            ('import sys\nsys.path.insert(0, ".")', "sys.path"),
            ('import win32com.client as w\nw.Dispatch("Outlook.Application")', "Outlook"),
            ('import win32com.client as w\nw.Dispatch(name)', "COM"),
            ('excel.Application.Run("macro")', "macro"),
            ('open(".shotgun/state.json", "w")', "Shotgun's own folder"),
            ('def (:', "couldn't be checked"),
        )

    def test_clean(self):
        inside = str(self.root / "out" / "a.txt")
        self.assert_clean(
            'from pathlib import Path\nprint(sorted(p.name for p in Path(".").glob("*.docx")))',
            f'open(r"{inside}", "w").write("x")',
            'open(".shotgun/out/turn0001_a1.txt").read()',
            'open("sub/../a.txt")',
            'import re\nre.split(r"\\d+|/", "a/b")\nprint("Loading...", "see /w:p/ nodes")',
            'from docx import Document\nd = Document("a.docx")\nfor p in d.paragraphs:\n    p.runs\nd.save("b.docx")',
            'import os, shutil\nos.makedirs("out", exist_ok=True)\nshutil.copy("a", os.path.join("out", "a"))',
            'items = [1]\nitems.remove(1)\n"a".replace("a", "b")',
            'ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"',
            'from pathlib import Path\nimport win32com.client\n'
            'x = win32com.client.DispatchEx("Excel.Application")\n'
            'wb = x.Workbooks.Open(str(Path("s.xlsx").resolve()))\nx.CalculateFull()\nwb.Close(False)\nx.Quit()',
            'import win32com.client\nwb = win32com.client.GetObject(path)',
        )

    def test_lines_and_other_actions(self):
        self.assertEqual(self.risks('x = 1\nimport socket'), ["line 2: imports socket: uses the network"])
        self.assertEqual(core.script_risks(self.root, core.Action("READ", {"path": "a"})), [])

    def test_pip_install_is_named(self):
        body = 'import subprocess, sys\nsubprocess.run([sys.executable, "-m", "pip", "install", "-q", "python-pptx"])'
        self.assertIn("installs Python packages: python-pptx", "\n".join(self.risks(body)))

    def test_reads_outside_run_under_never_ask(self):
        self.assert_reads(
            'print(open(r"C:\\data\\a.txt").read())',
            'import pandas as pd\np = r"C:\\data\\a.csv"\ndf = pd.read_csv(p)',
            'from pathlib import Path\nPath(r"C:\\d\\a.txt").read_text()',
            'from pathlib import Path\nfor f in Path(r"C:\\d").glob("*.xlsx"):\n    print(f.name)\n    open(f).read()',
            'import shutil\nshutil.copy(r"C:\\d\\a.txt", "a.txt")',
            'import os\nopen(os.path.join(r"C:\\d", "a.txt")).read()',
            'import os\nos.listdir("~/Documents")',
            'open("../secret.txt").read()',
        )

    def test_writes_outside_wait_whatever_the_setting(self):
        self.assert_writes(
            'open(r"C:\\data\\a.txt", "w")',
            'p = r"C:\\data\\a.csv"\nopen(p, "w")',
            'from pathlib import Path\nPath(r"C:\\d\\a.txt").write_text("x")',
            'from pathlib import Path\nfor f in Path(r"C:\\d").glob("*"):\n    f.unlink()',
            'import shutil\nshutil.copy("a.txt", r"C:\\d\\a.txt")',
            'import shutil\nshutil.move(r"C:\\d\\a.txt", "a.txt")',
            'from openpyxl import load_workbook\np = r"C:\\d\\a.xlsx"\nwb = load_workbook(p)\nwb.save(p)',
            'import pandas as pd\np = r"C:\\d\\a.csv"\npd.read_csv(p).to_csv(p)',
            'def f(x):\n    open(x, "w")\nf(r"C:\\d\\a.txt")',      # a path handed to the script's own code
            'from pathlib import Path\nPath.home()',
            'from pathlib import Path\nPath.cwd().parent.glob("*")',
            'open("../secret.txt", "a")',
        )

    def test_never_ask_still_runs_the_rest(self):
        for body in ("import requests", "import winreg", 'eval("1")', 'import os\nos.remove("a.txt")'):
            with self.subTest(body=body):
                self.assertEqual(self.never(body), [])

    def test_levels_of_outside_paths(self):
        self.assertEqual(self.levels('open(r"C:\\d\\a.txt").read()'), ["ask"])
        self.assertEqual(self.levels('open(r"C:\\d\\a.txt", "w")'), ["write"])

    def test_levels_and_policy(self):
        self.assertEqual(self.levels('import os\nos.startfile("deck.pptx")'), ["notice"])
        self.assertEqual(self.levels('import os\nos.startfile("setup.exe")'), ["ask"])
        self.assertEqual(self.levels('import os\nos.remove("a.txt")'), ["notice"])
        self.assertEqual(self.levels('import requests'), ["serious"])
        a = core.Action("PY", {}, 'import os\nos.remove("a.txt")\nimport socket')
        self.assertEqual(len(core.script_risks(self.root, a, policy="all")), 2)
        self.assertEqual(len(core.script_risks(self.root, a)), 1)          # the default: notices don't wait
        self.assertEqual(core.script_risks(self.root, a, policy="never"), [])
        self.assertEqual(len(core.script_notes(self.root, a)), 1)


@unittest.skipUnless(shutil.which("powershell"), "needs PowerShell")
class PowerShellRiskTest(RiskCase):
    kind = "PS"

    def test_flagged(self):
        self.assert_flagged(
            (r"Get-Content C:\Windows\win.ini", "outside the workspace"),
            (r"Copy-Item a.txt ..\a.txt", "outside the workspace"),
            (r"'x' > \\server\share\a.txt", "outside the workspace"),
            (r"cd \; Get-ChildItem", "root of the drive"),
            ('Get-Content "$env:USERPROFILE\\x"', "environment"),
            ("Get-ChildItem $HOME", "outside the workspace"),
            ("Remove-Item out -Recurse -Force", "deletes"),
            ("ls *.tmp | rm", "deletes"),
            ("Get-ChildItem | % { $_.Delete() }", "deletes"),
            ('[System.IO.File]::Delete("a.txt")', "deletes"),
            ("Invoke-WebRequest https://x.test", "network"),
            ("(New-Object System.Net.WebClient).DownloadString($u)", "can't be checked"),
            (r"Set-ItemProperty HKCU:\Software\x -Name a -Value 1", "registry"),
            (r"Get-ChildItem HKLM:\SOFTWARE", "registry"),
            ("Stop-Process -Name excel", "ends a process"),
            ("iex $code", "run time"),
            ("& $exe", "named at run time"),
            ("python helper.py", "runs python"),
            (r". .\lib.ps1", "can't be checked"),
            ("New-Object -ComObject WScript.Shell", "COM"),
            ("New-Object -ComObject Outlook.Application", "Outlook"),
            ('[Environment]::GetFolderPath("Desktop")', "environment"),
            ("New-Item -ItemType Junction -Path j -Target x", "link"),
            ("Get-Content @p", "from a variable"),
            ("if (", "syntax errors"),
        )

    def test_reads_outside_run_under_never_ask(self):
        self.assert_reads(
            r"Get-Content C:\data\a.txt",
            '$p = "C:\\data\\a.txt"\nGet-Content $p',
            'Get-Content (Join-Path "C:\\data" "a.txt")',
            r"Copy-Item C:\data\a.txt a.txt",
            r"Copy-Item -Path C:\data\a.txt -Destination out.txt",
            r"Import-Csv C:\data\a.csv | Export-Csv out.csv",
            r"Get-ChildItem C:\data | Sort-Object Name",
            'foreach ($f in Get-ChildItem "C:\\data") { Get-Content $f.FullName }',
            '[IO.File]::ReadAllText("C:\\data\\a.txt")',
            'if (Test-Path "C:\\data\\a.txt") { "yes" }',
        )

    def test_writes_outside_wait_whatever_the_setting(self):
        self.assert_writes(
            r"Set-Content C:\data\a.txt 'x'",
            r"'x' | Out-File C:\data\a.txt",
            r"'x' > \\server\share\a.txt",
            r"Copy-Item a.txt C:\data\a.txt",
            r"Remove-Item C:\data\a.txt",
            r"Get-ChildItem C:\data | Remove-Item",
            'foreach ($f in Get-ChildItem "C:\\data") { Remove-Item $f.FullName }',
            r"Get-ChildItem C:\data | ForEach-Object { Remove-Item $_ }",
            '[IO.File]::WriteAllText("C:\\data\\a.txt", "x")',
            r"Set-Location C:\data",
            r"Copy-Item a.txt ..\a.txt",
            "Get-ChildItem $HOME",
        )

    def test_never_ask_still_runs_the_rest(self):
        for body in ("Invoke-WebRequest https://x.test", "Remove-Item out -Recurse", "iex $code"):
            with self.subTest(body=body):
                self.assertEqual(self.never(body), [])

    def test_pip_install_is_named(self):
        for body in ("python -m pip install python-pptx", "pip install -q python-pptx"):
            with self.subTest(body=body):
                self.assertIn("installs Python packages: python-pptx", "\n".join(self.risks(body)))

    def test_opening_is_a_notice(self):
        self.assertEqual(self.levels('Start-Process "deck.pptx"'), ["notice"])
        self.assertEqual(self.levels("Start-Process -FilePath powerpnt -ArgumentList 'a.pptx'"), ["notice"])
        self.assertEqual(self.levels("Invoke-Item report.xlsx"), ["notice"])
        self.assertEqual(self.levels("Start-Process setup.exe"), ["ask"])
        self.assertEqual(self.levels("Start-Process https://x.test"), ["ask"])
        self.assertEqual(self.levels("Start-Process x -Verb RunAs"), ["serious"])
        self.assertEqual(self.levels("Remove-Item a.txt"), ["notice"])
        self.assertEqual(self.levels("Invoke-WebRequest https://x.test"), ["serious"])

    def test_clean(self):
        self.assert_clean(
            "Get-ChildItem -Recurse -Filter *.pdf | Select-Object FullName, Length",
            "$x = New-Object -ComObject Excel.Application\n"
            "try { $x.Visible=$false; $x.DisplayAlerts=$false; $x.AutomationSecurity=3\n"
            '  $wb = $x.Workbooks.Open((Resolve-Path "sales.xlsx").Path); $x.CalculateFull(); $wb.Save(); $wb.Close($false) }\n'
            "finally { $x.Quit(); [void][Runtime.InteropServices.Marshal]::ReleaseComObject($x) }",
            "function Show($f) { Write-Host $f }\nGet-ChildItem | ForEach-Object { Show $_.Name }",
            "$n = [math]::Round(1.5); [string]::Join(',', @(1, 2)); (Get-Content a.txt) -split '/'",
        )


if __name__ == "__main__":
    unittest.main()
