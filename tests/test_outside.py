"""Files outside the workspace that a script changes: backed up before it runs, restored by Undo."""
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from shotgun import core
from shotgun.core import outside


def block(*lines):
    return "\n".join(["```", "@@ACTIONS", *lines, "@@DONE", "```"])


class OutsideBackupTest(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)
        (self.base / "ws").mkdir()
        (self.base / "elsewhere").mkdir()
        self.ws = core.Workspace(self.base / "ws")
        self.runner = core.Runner(self.ws, core.Settings(default_timeout=60))
        self.target = self.base / "elsewhere" / "report.txt"
        self.target.write_text("original", "utf-8")
        self.turn = 0

    def run_py(self, body):
        self.turn += 1
        text, rec, ok = self.runner.run_turn(core.parse(block("@@PY", body, "@@END")), self.turn)
        return text

    def test_a_script_that_writes_outside_can_be_undone(self):
        text = self.run_py(f"open({str(self.target)!r}, 'w').write('changed')")
        self.assertEqual(self.target.read_text("utf-8"), "changed")
        # the results say so: "workspace changes: none" alone reads as if nothing changed
        self.assertIn(f"outside the workspace: changed {self.target}", text)
        turn, restored, removed, blocked = core.undo_last(self.ws)
        self.assertEqual(self.target.read_text("utf-8"), "original")
        self.assertIn(str(self.target), restored)
        self.assertEqual(blocked, [])
        # what undo replaced is in the trash
        kept = list((self.ws.meta / "trash" / f"undo-turn{turn:04d}" / "outside").glob("*report.txt"))
        self.assertEqual([k.read_text("utf-8") for k in kept], ["changed"])

    def test_a_file_that_was_only_read_is_not_kept(self):
        self.run_py(f"print(open({str(self.target)!r}).read())")
        self.assertFalse(list((self.ws.meta / "snapshots").glob("turn*/outside/*")))

    def test_a_script_that_changes_nothing_leaves_no_backup(self):
        text = self.run_py(f"open({str(self.target)!r}, 'w').write('original')")
        self.assertNotIn("outside the workspace:", text)
        self.assertFalse(list((self.ws.meta / "snapshots").glob("turn*/outside/*")))

    def test_a_locked_file_is_kept_for_the_user_and_reported(self):
        self.run_py(f"open({str(self.target)!r}, 'w').write('changed')")
        real = shutil.copy2

        def locked(src, dst, *a, **k):
            if Path(dst) == self.target:
                raise PermissionError(13, "in use")
            return real(src, dst, *a, **k)

        with mock.patch.object(shutil, "copy2", locked):
            turn, restored, removed, blocked = core.undo_last(self.ws)
        self.assertEqual([p for p, _ in blocked], [str(self.target)])
        self.assertEqual(Path(blocked[0][1]).read_text("utf-8"), "original")      # the earlier version, kept
        self.assertEqual(self.target.read_text("utf-8"), "changed")
        self.assertIn("NOT restored", core.undo_message(turn, restored, removed, blocked))

    def test_a_file_over_the_limit_is_noted_not_backed_up(self):
        s = core.Settings(default_timeout=60, snapshot_limit_mb=10)
        rec = core.TurnRecord(self.ws, 1)
        with mock.patch.object(Path, "stat", return_value=mock.Mock(st_size=11 * 1024 * 1024)):
            note = rec.save_outside(self.target, s.snapshot_limit_mb)
        self.assertIn("over the 10 MB", note)
        self.assertEqual(rec.outside, {})

    def test_open_office_documents_are_backed_up(self):
        doc = self.base / "elsewhere" / "deck.pptx"
        doc.write_bytes(b"old deck")
        body = ("import win32com.client\n"
                f"p = win32com.client.GetObject({str(doc)!r})\n"
                f"open({str(doc)!r}, 'wb').write(b'new deck')")
        with mock.patch.object(outside, "open_documents", return_value=[str(doc)]):
            self.run_py(body)
        core.undo_last(self.ws)
        self.assertEqual(doc.read_bytes(), b"old deck")

    def test_a_document_with_no_copy_here_is_noted(self):
        url = "https://contoso.sharepoint.com/sites/team/Shared Documents/plan.xlsx"
        body = f"import win32com.client\nx = win32com.client.GetActiveObject('Excel.Application')\nprint('plan.xlsx')"
        with mock.patch.object(outside, "open_documents", return_value=[url]), \
             mock.patch.object(outside, "sync_folders", return_value=[]):
            text = self.run_py(body)
        self.assertIn("no copy on this computer", text)


class SyncedCopyTest(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)

    def make(self, *parts):
        p = self.base.joinpath(*parts)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x")
        return p

    def test_a_path_is_itself(self):
        p = self.make("a", "b.docx")
        self.assertEqual(outside.local_copy(str(p)), p)
        self.assertIsNone(outside.local_copy(str(self.base / "nope.docx")))

    def test_a_sharepoint_address_maps_to_the_synced_folder(self):
        p = self.make("Contoso", "Team - Docs", "Reports", "Q3 plan.xlsx")
        folders = [("https://contoso.sharepoint.com/sites/team/Shared Documents",
                    str(self.base / "Contoso" / "Team - Docs"))]
        url = "https://contoso.sharepoint.com/sites/team/Shared%20Documents/Reports/Q3%20plan.xlsx"
        self.assertEqual(outside.local_copy(url, folders), p)

    def test_personal_onedrive_skips_the_account_id(self):
        p = self.make("OneDrive", "Documents", "cv.docx")
        folders = [("https://d.docs.live.net", str(self.base / "OneDrive"))]
        self.assertEqual(outside.local_copy("https://d.docs.live.net/1a2b3c/Documents/cv.docx", folders), p)

    def test_an_address_with_no_synced_folder_has_no_copy(self):
        self.assertIsNone(outside.local_copy("https://contoso.sharepoint.com/sites/x/Docs/a.docx", []))

    def test_office_scripts_are_recognised(self):
        for body in ("import win32com.client", "$x = New-Object -ComObject Excel.Application",
                     "[Runtime.InteropServices.Marshal]::GetActiveObject('Word.Application')"):
            self.assertTrue(outside.mentions_office(body), body)
        self.assertFalse(outside.mentions_office("print('hi')"))


if __name__ == "__main__":
    unittest.main()
