"""Tests for MAIL, CALENDAR and DRAFT. Outlook itself is never reached: core.outlook.call is replaced."""
import json
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from shotgun import core
from shotgun.app.describe import describe
from shotgun.core import outlook, risk

ENTRY = "00000000ABCDEF" * 10


def block(*lines):
    return "\n".join(["@@ACTIONS", *lines, "@@DONE"])


class FakeOutlook:
    """Answers like the PowerShell script would, and keeps the requests."""

    def __init__(self):
        self.requests = []

    def __call__(self, req, powershell="powershell", cwd=".", timeout=0):
        self.requests.append(req)
        op = req["op"]
        if op == "list":
            return {"folder": "\\\\me\\Inbox", "store": "S", "total": 40, "rows": [
                {"entry": ENTRY, "date": "2026-12-18 14:02", "from": "Alice Martin", "to": "me",
                 "subject": "Q3 figures", "unread": True, "att": 2, "cls": 43},
                {"entry": ENTRY + "1", "date": "2026-12-17 09:00", "from": "Bob", "to": "me",
                 "subject": "Lunch", "unread": False, "att": 0, "cls": 53}]}
        if op == "calendar":
            return {"store": "S", "rows": {"entry": ENTRY, "start": "2026-12-21 09:00", "end": "2026-12-21 10:00",
                                           "subject": "Standup", "location": "Room 4", "organizer": "Alice",
                                           "allday": False, "busy": 2, "recurring": True, "response": 2}}
        if op == "read":
            return {"cls": 43, "subject": "Q3 figures", "fromname": "Alice Martin", "from": "alice@corp.com",
                    "to": "me", "cc": "", "date": "2026-12-18 14:02", "folder": "\\\\me\\Inbox",
                    "att": [{"name": "q3.xlsx", "size": 20480}, {"name": "q3.xlsx", "size": 10}],
                    "body": "Hi,\r\n\r\nNumbers attached.\r\n\r\nAlice\r\n\r\nFrom: Me\r\nSent: Monday\r\nTo: Alice\r\n\r\nold text"}
        if op == "save":
            for p in req["paths"]:
                Path(p).write_text("x")
            return {"saved": len(req["paths"])}
        if op == "draft":
            return {"entry": "DRAFT" + ENTRY, "store": "S", "to": req["to"] or "alice@corp.com", "cc": req["cc"],
                    "subject": req["subject"] or "RE: Q3 figures"}
        if op == "delete":
            return {"done": [{"subject": "RE: Q3 figures"}]}
        raise AssertionError(op)


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.ws = core.Workspace(self.dir)
        self.fake = FakeOutlook()
        p = mock.patch.object(outlook, "call", self.fake)
        p.start()
        self.addCleanup(p.stop)
        self.runner = core.Runner(self.ws, core.Settings(outlook=True))
        self.turn = 0

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def run_block(self, *lines, runner=None):
        self.turn += 1
        text, rec, ok = (runner or self.runner).run_turn(core.parse(block(*lines)), self.turn)
        return text, ok


class ParseTests(unittest.TestCase):
    def test_kinds(self):
        acts = core.parse(block('@@MAIL unread=true since="7d"', '@@MAIL id="abc"', '@@CALENDAR from="today"',
                                '@@DRAFT reply_to="abc"', "Hi", "@@END"))
        self.assertEqual([a.kind for a in acts], ["MAIL", "MAIL", "CALENDAR", "DRAFT"])
        self.assertEqual(acts[3].body, "Hi")
        self.assertEqual(acts[0].label(), "MAIL  inbox  (unread=true since=7d)")
        self.assertEqual(acts[2].label(), "CALENDAR  today to +7 days")
        self.assertEqual(acts[3].label(), "DRAFT  reply to abc")

    def test_empty_draft_and_save_without_id(self):
        with self.assertRaises(core.ParseError):
            core.parse(block('@@DRAFT to="a@b.c"', "@@END"))
        with self.assertRaises(core.ParseError):
            core.parse(block('@@MAIL save="att"'))

    def test_read_only(self):
        mail, save, cal, draft = core.parse(block('@@MAIL', '@@MAIL id="a" save="x"', '@@CALENDAR',
                                                  '@@DRAFT to="a"', "x", "@@END"))
        self.assertTrue(core.is_read_only(mail))
        self.assertTrue(core.is_read_only(cal))
        self.assertFalse(core.is_read_only(save))
        self.assertFalse(core.is_read_only(draft))
        core.parse(block("@@PLAN", "1. read mail", "@@END", "@@MAIL", "@@CALENDAR"))   # fine in a plan
        for extra in ('@@MAIL id="a" save="x"', '@@DRAFT to="a"\nx\n@@END'):
            with self.assertRaises(core.ParseError):
                core.parse(block("@@PLAN", "1. x", "@@END", *extra.split("\n")))


class HelperTests(unittest.TestCase):
    def test_filter(self):
        self.assertEqual(outlook.mail_filter(), "")
        f = outlook.mail_filter(unread=True, sender="O'Neil", search="50%")
        self.assertTrue(f.startswith("@SQL="))
        self.assertIn('"urn:schemas:httpmail:read" = 0', f)
        self.assertIn("O''Neil", f)
        self.assertIn("'%50%'", f)
        week = outlook.mail_filter(since="7d")
        day = (datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=7))
        self.assertIn(day.astimezone().astimezone(__import__("datetime").timezone.utc).strftime("%Y-%m-%d %H:%M"), week)
        with self.assertRaises(core.ActionError):
            outlook.mail_filter(since="last week")

    def test_folders(self):
        self.assertEqual(outlook.folder_request(""), ("inbox", 6))
        self.assertEqual(outlook.folder_request("Sent"), ("Sent", 5))
        self.assertEqual(outlook.folder_request("\\Inbox\\Projects\\"), ("Inbox/Projects", 6))
        self.assertEqual(outlook.folder_request("Archive/2025"), ("Archive/2025", 0))

    def test_calendar_range(self):
        a, b = outlook.calendar_range("2026-12-21", "2026-12-21")
        self.assertEqual((a, b), (datetime(2026, 12, 21), datetime(2026, 12, 22)))
        a, b = outlook.calendar_range("2026-12-21 09:00", "")
        self.assertEqual(b - a, timedelta(days=7))
        with self.assertRaises(core.ActionError):
            outlook.calendar_range("2026-12-21", "2026-12-01")
        with self.assertRaises(core.ActionError):
            outlook.calendar_range("2026-01-01", "2026-12-01")

    def test_new_text(self):
        body = "Thanks!\n\nAlice\n\n-----Original Message-----\nFrom: Bob\nold"
        self.assertEqual(outlook.new_text(body), ("Thanks!\n\nAlice", 3))
        fr = "Merci\n\nDe : Bob\nEnvoyé : lundi\nÀ : Alice\nancien"
        self.assertEqual(outlook.new_text(fr)[0], "Merci")
        self.assertEqual(outlook.new_text("Ok\n\nOn Mon, 1 Dec 2026, Bob wrote:\n> hi\n> there")[0], "Ok")
        self.assertEqual(outlook.new_text("See below\n> a\n> b")[0], "See below")
        plain = "From: the team, all good.\nnext line"         # "From:" that isn't a header block
        self.assertEqual(outlook.new_text(plain), (plain, 0))

    def test_html_of(self):
        self.assertEqual(outlook.html_of("Hi <Bob>,\n\nline1\nline2"),
                         "<p>Hi &lt;Bob&gt;,</p><p>line1<br>line2</p><p></p>")

    def test_ids(self):
        d = Path(tempfile.mkdtemp())
        try:
            ids = outlook.Ids(d)
            k = ids.short(ENTRY, "S", "Q3")
            self.assertEqual(len(k), 8)
            self.assertEqual(k, ids.short(ENTRY))
            ids.save()
            self.assertEqual(outlook.Ids(d).long(k.upper())["entry"], ENTRY)
            with self.assertRaises(core.ActionError):
                outlook.Ids(d).long("nothere")
        finally:
            shutil.rmtree(d)

    def test_script_has_no_send(self):
        # the whole promise: the script Shotgun runs can't send mail
        self.assertNotRegex(outlook.SCRIPT, r"(?i)\.send\b|sendmail|\.Display\(")

    def test_call_decodes_and_reports(self):
        import base64
        ans = lambda o: (0, base64.b64encode(json.dumps(o).encode()).decode(), "", 0.1, False)
        with mock.patch.object(outlook, "run_process", return_value=ans({"rows": []})) as rp:
            self.assertEqual(outlook.call({"op": "list"}), {"rows": []})
            self.assertIn("-EncodedCommand", rp.call_args[0][0])
        with mock.patch.object(outlook, "run_process", return_value=ans({"error": "nope", "folders": ["A"]})):
            with self.assertRaisesRegex(core.ActionError, "nope.*A"):
                outlook.call({"op": "list"})
        with mock.patch.object(outlook, "run_process", return_value=(1, "", "boom", 0.1, False)):
            with self.assertRaisesRegex(core.ActionError, "boom"):
                outlook.call({"op": "list"})
        with mock.patch.object(outlook, "run_process", return_value=(1, "", "", 90, True)):
            with self.assertRaisesRegex(core.ActionError, "didn't answer"):
                outlook.call({"op": "list"})


class RunTests(Base):
    def test_off_by_default(self):
        text, ok = self.run_block("@@MAIL", runner=core.Runner(self.ws, core.Settings()))
        self.assertFalse(ok)
        self.assertIn("Outlook is turned off", text)
        self.assertEqual(self.fake.requests, [])

    def test_list(self):
        text, ok = self.run_block('@@MAIL unread=true limit=2')
        self.assertTrue(ok, text)
        req = self.fake.requests[0]
        self.assertEqual((req["folder"], req["known"], req["limit"]), ("inbox", 6, 2))
        self.assertIn("2 of 40 matching", text)
        k = outlook.Ids(self.ws.meta).short(ENTRY)
        self.assertIn(f"{k}  2026-12-18 14:02  * Alice Martin  |  Q3 figures  [2 att]", text)
        self.assertIn("[meeting request]", text)
        self.assertIn("(more:", text)

    def test_calendar_single_row(self):
        text, ok = self.run_block('@@CALENDAR from="2026-12-21" to="2026-12-21"')
        self.assertTrue(ok, text)
        self.assertIn("Mon 2026-12-21", text)
        self.assertIn("09:00-10:00  Standup  @ Room 4  (by Alice)  [tentative, recurring]", text)

    def test_read_trims_thread_and_saves_attachments(self):
        self.run_block("@@MAIL")
        k = outlook.Ids(self.ws.meta).short(ENTRY)
        text, ok = self.run_block(f'@@MAIL id="{k}" save="att"')
        self.assertTrue(ok, text)
        self.assertIn("From: Alice Martin <alice@corp.com>", text)
        self.assertIn("Numbers attached.", text)
        self.assertNotIn("old text", text)
        self.assertIn("full=true", text)
        self.assertIn("Saved attachments: att/q3.xlsx, att/q3 (2).xlsx", text)
        self.assertTrue((self.dir / "att" / "q3 (2).xlsx").is_file())
        turn, restored, removed, blocked = core.undo_last(self.ws)
        self.assertFalse((self.dir / "att").exists())
        text, ok = self.run_block('@@MAIL id="nothere"')
        self.assertIn("no message or event with id", text)

    def test_draft_and_undo(self):
        self.run_block("@@MAIL")
        k = outlook.Ids(self.ws.meta).short(ENTRY)
        (self.dir / "deck.pdf").write_text("x")
        text, ok = self.run_block(f'@@DRAFT reply_all="{k}" cc="bob@corp.com" attach="deck.pdf"', "Hi Alice,", "",
                                  "Done.", "@@END")
        self.assertTrue(ok, text)
        req = self.fake.requests[-1]
        self.assertEqual((req["mode"], req["reply"]["entry"], req["cc"]), ("all", ENTRY, "bob@corp.com"))
        self.assertEqual(req["attach"], [str(self.dir / "deck.pdf")])
        self.assertEqual(req["html"], "<p>Hi Alice,</p><p>Done.</p><p></p>")
        self.assertIn("NOT sent", text)
        turn, restored, removed, blocked = core.undo_last(self.ws)
        self.assertEqual(self.fake.requests[-1]["op"], "delete")
        self.assertEqual(self.fake.requests[-1]["ids"][0]["entry"], "DRAFT" + ENTRY)
        self.assertEqual(removed, ['Outlook draft "RE: Q3 figures" (moved to Deleted Items)'])

    def test_draft_checks(self):
        for attrs in ('cc="a"', 'to="a"', 'forward="x"', 'reply_to="x" forward="y"', 'to="a" subject="s" attach="no.pdf"'):
            text, ok = self.run_block(f"@@DRAFT {attrs}", "text", "@@END")
            self.assertFalse(ok, attrs)
        self.assertEqual([r for r in self.fake.requests if r["op"] == "draft"], [])

    def test_failed_read_doesnt_stop_reads(self):
        text, ok = self.run_block('@@MAIL id="nothere"', "@@CALENDAR")
        self.assertIn("[2] CALENDAR", text)
        self.assertNotIn("SKIPPED", text)


class AppTests(Base):
    def test_describe(self):
        mail, save, draft = core.parse(block("@@MAIL", '@@MAIL id="a" save="att"', '@@DRAFT to="a@b.c" subject="Hi"',
                                             "Hello", "@@END"))
        self.assertEqual(describe(self.ws, mail)["group"], "read")
        self.assertEqual(describe(self.ws, save)["group"], "change")
        d = describe(self.ws, draft)
        self.assertEqual((d["group"], d["mode"], d["target"]), ("change", "mail", "to a@b.c: Hi"))
        self.assertEqual(d["body"], "to = a@b.c\nsubject = Hi\n\nHello")

    def test_session_header(self):
        on = core.build_session_header(self.ws, "v", core.Settings(outlook=True))
        self.assertIn("Outlook: on", on)
        self.assertIn("Outlook: off", core.build_session_header(self.ws, "v", core.Settings()))

    def test_template_documents_actions(self):
        for kind in ("@@MAIL", "@@CALENDAR", "@@DRAFT"):
            self.assertIn(kind, core.TEMPLATE.read_text("utf-8"))


class RiskTests(unittest.TestCase):
    def test_sending_always_waits(self):
        self.assertEqual(risk.level_of("sends mail"), risk.WRITE)
        self.assertTrue(risk.waits(risk.level_of("sends something"), "never"))


if __name__ == "__main__":
    unittest.main()
