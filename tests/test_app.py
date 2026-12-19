"""Tests for the window's bridge code that doesn't need a window (stdlib only)."""
import sys
import tempfile
import time
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest import mock

from shotgun import app, core
from shotgun.app import chat, config, delivery
from shotgun.app.clipboard import digest
from shotgun.app.focus import Composer


class PathsTest(unittest.TestCase):
    def test_resources_exist(self):
        # the app finds these relative to the package: a moved file breaks the window, not the tests
        for p in (config.UI, config.ICON, config.CHAT_JS, config.TEMPLATE):
            self.assertTrue(p.is_file(), p)


class ComposerTest(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "win32" and find_spec("clr"), "needs pythonnet on Windows")
    def test_ui_automation_loads(self):
        # a failure here is silent in the app: pasting back just stops finding the message box
        self.assertTrue(Composer()._load())


class DescribeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "a.txt").write_text("one\ntwo\n", "utf-8")
        self.ws = core.Workspace(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def one(self, block):
        return app.describe(self.ws, core.parse("@@ACTIONS\n" + block + "\n@@DONE")[0])

    def test_modes_and_groups(self):
        d = self.one('@@EDIT path="a.txt"\n@@OLD\ntwo\n@@NEW\nTWO\n@@END')
        self.assertEqual((d["mode"], d["group"], d["stats"]), ("diff", "change", "+1 −1"))
        d = self.one('@@WRITE path="new.md"\nx\ny\n@@END')
        self.assertEqual((d["mode"], d["stats"]), ("create", "+2"))
        d = self.one('@@PY\nprint(1)\n@@END')
        self.assertEqual((d["mode"], d["group"], d["lang"]), ("code", "risky", "python"))
        d = self.one('@@READ path="a.txt"')
        self.assertEqual((d["mode"], d["group"], d["target"]), ("info", "read", "a.txt"))

    def test_flags(self):
        self.assertEqual(self.one('@@PY\nprint(1)\n@@END')["flags"], [])
        self.assertIn("network", self.one('@@PY\nimport requests\n@@END')["flags"][0])
        d = self.one('@@PY\nimport os\nos.remove("a")\n@@END')       # a notice: shown, doesn't wait
        self.assertEqual((d["flags"], len(d["notes"])), ([], 1))

    def test_todo(self):
        d = self.one('@@TODO goal="x"\n[x] a\n[ ] b\n@@END')
        self.assertEqual((d["mode"], d["group"], d["stats"], d["head"]), ("todo", "read", "1/2 done", "TASK LIST: x"))
        self.assertEqual(d["target"], "x")
        self.assertEqual(self.one("@@TODO\n[ ] a\n@@END")["target"], "task list")
        self.assertEqual(d["body"], "[x] a\n[ ] b")

    def test_ask_plan_and_background(self):
        d = self.one('@@ASK question="Which?" multi=true\n- a\n- b\n@@END')
        self.assertEqual((d["mode"], d["group"], d["question"], d["options"], d["multi"]),
                         ("ask", "read", "Which?", ["a", "b"], True))
        d = self.one('@@PLAN title="T"\n1. x\n2. y\n@@END')
        self.assertEqual((d["mode"], d["group"], d["target"], d["body"], d["stats"]),
                         ("plan", "read", "T", "1. x\n2. y", "2 lines"))
        d = self.one('@@PY background=true\nprint(1)\n@@END')
        self.assertEqual((d["mode"], d["stats"]), ("code", "1 line, background"))
        self.assertEqual(self.one('@@STOP id="bg1"')["group"], "change")
        self.assertEqual(self.one('@@OUTPUT id="bg1"')["group"], "read")

    def test_tier3_actions(self):
        d = self.one('@@MOVE path="a.txt" to="sub/b.txt"')
        self.assertEqual((d["group"], d["fails"], d["head"]), ("change", False, "MOVE file a.txt  to  sub/b.txt  (undo-able)"))
        (self.root / "b.txt").write_text("x")
        d = self.one('@@COPY path="a.txt" to="b.txt"')
        self.assertTrue(d["fails"])
        self.assertIn("overwrite=true", d["body"])
        self.assertFalse(self.one('@@COPY path="a.txt" to="b.txt" overwrite=true')["fails"])
        self.assertEqual(self.one('@@MKDIR path="x/y"')["group"], "change")
        self.assertTrue(self.one('@@MKDIR path="a.txt"')["fails"])
        d = self.one("@@DIFF")
        self.assertEqual((d["group"], d["mode"]), ("read", "info"))
        self.assertIn("picture", self.one('@@ATTACH path="p.png"')["head"])

    def test_will_fail(self):
        d = self.one('@@EDIT path="missing.txt"\n@@OLD\na\n@@NEW\nb\n@@END')
        self.assertTrue(d["fails"])
        self.assertEqual(d["mode"], "fail")


class FakeWindow:
    def __init__(self, url):
        self.url, self.js = url, []
        self.events = mock.MagicMock()

    def get_current_url(self):
        return self.url

    def load_url(self, url):
        self.url = url

    def run_js(self, js):
        self.js.append(js)
        return "pasted"


class ChatBase(unittest.TestCase):
    """The chat window's bridge, without a window: Api built by hand (its Win32 parts left out)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        patcher = mock.patch.object(config, "CONFIG", Path(self.tmp.name) / "cfg.json")
        patcher.start()
        self.addCleanup(patcher.stop)
        a = self.api = app.Api.__new__(app.Api)
        a._cfg, a._ws, a._pending, a._busy, a._window = {"theme": "light"}, None, None, False, None
        a._block, a._chat, a._chat_hwnd, a._via_chat, a._exiting, a._out = (None, 0.0), None, 0, False, False, ""
        a._block_offered = False
        a._return_to, a._last_clip, a._ready, a._pictures = 0, None, mock.MagicMock(), []
        a._focus, a._clip = mock.MagicMock(), mock.MagicMock()
        a._webview = mock.MagicMock()
        a._webview.create_window.side_effect = lambda title, url, **kw: FakeWindow(url)
        a._load_block = mock.MagicMock()
        a._beep = lambda: None

    def tearDown(self):
        self.tmp.cleanup()


class ChatWindowTest(ChatBase):
    def test_open_needs_and_normalizes_address(self):
        self.assertTrue(self.api.open_chat()["need_url"])
        info = self.api.open_chat("chat.example.com/c/new")
        self.assertEqual(info, {"url": "https://chat.example.com/c/new", "open": True})
        self.assertEqual(self.api._chat.url, "https://chat.example.com/c/new")
        self.assertTrue(self.api._cfg["chat_open"])
        self.assertIn("error", self.api.open_chat("https:// nope"))

    def test_new_chat_opens_the_chat_window_when_closed(self):
        a = self.api
        a._need_ws, a._new_chat, a._status, a._emit = (mock.MagicMock(return_value=True), mock.MagicMock(),
                                                       mock.MagicMock(), mock.MagicMock())
        a._show_chat = mock.MagicMock()
        a.copy_session = mock.MagicMock()
        a._cfg["chat_url"] = "https://chat.example.com/new"
        a.new_chat()                                    # closed: opened on the start page
        self.assertEqual(a._chat.url, "https://chat.example.com/new")
        a.copy_session.assert_not_called()              # Shotgun adds the session itself
        a._chat.url = "https://chat.example.com/c/old"
        a.new_chat()                                    # open: back to the start page, brought forward
        self.assertEqual(a._chat.url, "https://chat.example.com/new")
        a._show_chat.assert_called()
        a._chat, a._cfg["chat_url"] = None, ""
        a.new_chat()                                    # no address: the session is copied
        self.assertIsNone(a._chat)
        a.copy_session.assert_called_once()

    def test_settings_change_the_address_of_an_open_chat(self):
        self.api._emit = mock.MagicMock()
        self.assertIn("error", self.api.set_chat_url("  "))
        self.assertIn("error", self.api.set_chat_url("https:// nope"))
        self.assertEqual(self.api.set_chat_url("chat.example.com"), {"url": "https://chat.example.com", "open": False})
        self.api.open_chat()
        info = self.api.set_chat_url("https://other.example.com/new")
        self.assertEqual(info, {"url": "https://other.example.com/new", "open": True})
        self.assertEqual(self.api._chat.url, "https://other.example.com/new")
        self.assertEqual(config.load_config()["chat_url"], "https://other.example.com/new")
        self.api.set_chat_restore(False)
        self.assertFalse(config.load_config()["chat_restore"])

    def test_theme_choice_is_light_dark_or_system(self):
        for theme in ("dark", "light", "system", "nonsense"):
            self.api.set_theme(theme)
            self.assertEqual(self.api._cfg["theme"], theme if theme != "nonsense" else "system")

    def test_blocks_only_from_the_chat_site(self):
        self.api.open_chat("https://chat.example.com")
        block = "@@ACTIONS\n@@LIST\n@@DONE"
        self.api._chat.url = "https://login.microsoftonline.com/x"
        self.api._from_chat(block)
        self.api._load_block.assert_not_called()
        self.api._chat.url = "https://chat.example.com/c/abc"
        self.api._from_chat(block)
        self.api._load_block.assert_called_once_with(block)
        self.assertTrue(self.api._via_chat)

    def test_repeat(self):
        block = "@@ACTIONS\n@@LIST\n@@DONE"
        self.api._block = (digest(block), 0.0)
        self.api._pending = ["x"]
        self.assertTrue(self.api._repeat(block + "\n"))       # pending: the same block copied as well
        self.api._pending = None
        self.assertFalse(self.api._repeat(block))              # dismissed: may come again
        self.api._block = (digest(block), time.monotonic())
        self.assertTrue(self.api._repeat(block))               # answered just now
        self.assertFalse(self.api._repeat(block.replace("LIST", "READ")))
        # the chat window's watch offers each AI message once: after a block it offered, the same
        # block offered again is a new message (the AI checking on a background process)
        self.assertTrue(self.api._repeat(block, offered=True))   # it was copied: the offer is the same one
        self.api._block_offered = True
        self.assertFalse(self.api._repeat(block, offered=True))
        self.assertTrue(self.api._repeat(block))                 # but copying it as well still isn't

    def test_results_go_into_the_chat(self):
        self.api.open_chat("https://chat.example.com")
        self.api._cfg["back"] = "send"
        self.api._via_chat, self.api._out = True, "### SHOTGUN RESULTS\nok"
        self.api._hand_back()
        js = self.api._chat.js[-1]
        self.assertIn('reply("### SHOTGUN RESULTS\\nok", "send")', js)
        self.assertFalse(self.api._via_chat)
        self.api._focus.activate.assert_not_called()           # no hwnd yet: shown through pywebview


    def test_pictures_go_in_before_the_results(self):
        root = Path(self.tmp.name)
        self.api._ws = core.Workspace(root)
        (root / "page1.png").write_bytes(b"\x89PNG fake")
        (root / "notes.docx").write_bytes(b"x")
        self.api.open_chat("https://chat.example.com")
        self.api._via_chat = True
        with mock.patch.object(delivery.subprocess, "Popen") as popen:
            msg = self.api._attach(root / "page1.png")
            self.assertIn("goes into the chat with these results", msg)
            popen.assert_not_called()
            msg = self.api._attach(root / "notes.docx")       # not a picture: Explorer, for the user to upload
            self.assertIn("Explorer", msg)
            popen.assert_called_once()
        self.api._cfg["back"] = "paste"
        self.api._out = "### SHOTGUN RESULTS"
        self.api._hand_back()
        js = self.api._chat.js
        self.assertIn('picture("iVBOR', js[-2])
        self.assertIn('"page1.png", "image/png"', js[-2])
        self.assertIn("reply(", js[-1])
        # Copy mode: nothing typed into the chat; the picture stays for Copy picture
        self.api._via_chat, self.api._cfg["back"] = True, "copy"
        n = len(js)
        self.api._hand_back()
        self.assertEqual(len(js), n + 1)
        self.assertIn('"copy")', js[-1])

    def test_session_for_a_new_chats_first_message(self):
        root = Path(self.tmp.name) / "ws"
        root.mkdir()
        self.api._ws, self.api._settings = core.Workspace(root), core.Settings()
        self.api._status = mock.MagicMock()
        self.assertEqual(self.api._chat_session(), "")             # no chat window
        self.api.open_chat("https://chat.example.com")
        self.api._cfg["back"] = "copy"                             # whatever the Results setting
        self.api._chat.url = "https://login.example.org/"
        self.assertEqual(self.api._chat_session(), "")             # not the chat site
        self.api._chat.url = "https://chat.example.com/c/new"
        self.api._emit = mock.MagicMock()
        with mock.patch("shotgun.core.session.cached_environment", return_value="Windows"):
            text = chat.ChatBridge(self.api).session()
        self.assertTrue(text.startswith(core.MARKER + " SESSION"))
        self.assertIn(str(root), text)
        self.api._clip.set.assert_not_called()                     # straight into the chat, not the clipboard
        out = [c.args[1] for c in self.api._emit.call_args_list if c.args[0] == "output"]
        self.assertEqual([o["kind"] for o in out], ["session"])    # not "prompt": the page would say "copied"
        self.assertEqual(self.api._ws._state().get("chat_start"), self.api._ws._state().get("turn", 0))

    def test_first_message_names_the_chat_and_rename_search(self):
        root = Path(self.tmp.name) / "ws"
        root.mkdir()
        self.api._ws, self.api._settings = core.Workspace(root), core.Settings()
        self.api._status = self.api._emit = mock.MagicMock()
        self.api.open_chat("https://chat.example.com")
        self.api._chat.url = "https://chat.example.com/c/new"
        with mock.patch("shotgun.core.session.cached_environment", return_value="Windows"):
            chat.ChatBridge(self.api).session("Summarize the Q3 sales\nand email it")
        self.assertEqual(self.api.current_chat()["title"], "Summarize the Q3 sales")
        self.assertEqual(self.api.current_chat()["turns"], 0)
        core.Runner(self.api._ws).run_turn(core.parse('@@ACTIONS title="Q3 summary"\n@@LIST path="."\n@@DONE'),
                                           self.api._ws.next_turn())
        self.assertEqual(self.api.current_chat()["title"], "Q3 summary")
        cid = self.api.current_chat()["id"]
        chats = self.api.rename_chat(cid, "My name")
        self.assertEqual(chats[0]["title"], "My name")
        self.assertEqual(chats[0]["named"], "user")
        self.assertEqual(self.api.search_history("list"), [1])
        self.assertEqual(self.api.search_history("results"), [])    # Shotgun's own header isn't searched
        self.assertEqual(self.api.search_history("task"), [])       # nor its closing line

    def test_continuing_carries_a_real_name_only(self):
        root = Path(self.tmp.name) / "ws"
        root.mkdir()
        ws = self.api._ws = core.Workspace(root)
        self.api._settings = core.Settings()
        self.api._status = self.api._emit = self.api._copy = lambda *a, **k: None
        with mock.patch("shotgun.core.session.cached_environment", return_value="Windows"):
            core.Runner(ws).run_turn(core.parse('@@ACTIONS\n@@WRITE path="a.txt"\nx\n@@END\n@@DONE'), ws.next_turn())
            self.api.copy_handoff()                                  # no real name: "WRITE  a.txt" isn't carried
            self.assertEqual(ws.current_chat()["title"], "New chat")
            core.Runner(ws).run_turn(core.parse('@@ACTIONS title="Real name"\n@@WRITE path="b.txt"\nx\n@@END\n@@DONE'), ws.next_turn())
            self.api.copy_handoff()
            self.assertEqual(ws.current_chat()["title"], "Real name")

    def test_resume_chat_brings_back_its_task_list(self):
        root = Path(self.tmp.name) / "ws"
        root.mkdir()
        ws = self.api._ws = core.Workspace(root)
        self.api._settings, self.api._busy = core.Settings(), False
        self.api._status = self.api._emit = lambda *a: None
        runner = core.Runner(ws)
        runner.run_turn(core.parse('@@ACTIONS\n@@TODO goal="Old task"\n[ ] a step\n@@END\n@@DONE'), ws.next_turn())
        ws.mark_chat_start()
        core.save_todo(ws, {})
        chat_id = next(c["id"] for c in self.api.chat_history() if c["turns"])
        self.assertIn("Old task", self.api.history_turn(1)["results"])
        with mock.patch("shotgun.core.session.cached_environment", return_value="Windows"):
            self.assertTrue(self.api.resume_chat(chat_id))
        self.assertIn("Old task", self.api._out)
        self.assertEqual(core.load_todo(ws)["goal"], "Old task")
        self.assertEqual(ws.chat_id(), 1)                          # a new chat started
        self.assertIsNone(self.api.resume_chat(99))

    def test_copy_picture_stays_in_the_workspace(self):
        root = Path(self.tmp.name)
        self.api._ws = core.Workspace(root)
        self.api._status = lambda *a: None
        self.assertFalse(self.api.copy_picture(str(root.parent / "elsewhere.png")))
        self.api._clip.set_picture.assert_not_called()


if __name__ == "__main__":
    unittest.main()


class ScriptToolsTest(unittest.TestCase):
    """Settings, Advanced: the Python and the PowerShell for scripts."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        for patcher in (mock.patch.object(config, "CONFIG", Path(self.tmp.name) / "cfg.json"),
                        mock.patch.object(core, "warm_environment")):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(core.set_python, "")
        a = self.api = app.Api.__new__(app.Api)
        a._cfg, a._ws, a._settings = {}, None, core.Settings()

    def tearDown(self):
        self.tmp.cleanup()

    def test_python_is_tried_before_it_is_kept(self):
        self.assertIn("error", self.api.set_python(str(Path(self.tmp.name) / "nope.exe")))
        self.assertNotIn("python", self.api._cfg)
        res = self.api.set_python(sys.executable)
        self.assertEqual(res["path"], sys.executable)
        self.assertEqual(core.python_exe(), sys.executable)
        self.assertEqual(config.load_config()["python"], sys.executable)
        self.api.set_python("")
        self.assertEqual(self.api._cfg["python"], "")

    def test_saved_choices_are_applied_at_startup(self):
        self.api._cfg = {"python": sys.executable, "powershell": "pwsh"}
        self.api._apply_script_tools()
        self.assertEqual(core.python_exe(), sys.executable)
        self.assertEqual(self.api._settings.powershell, "pwsh")

    def test_powershell_is_tried_before_it_is_kept(self):
        self.assertIn("error", self.api.set_powershell(str(Path(self.tmp.name) / "nope.exe")))
        self.assertEqual(self.api._settings.powershell, "powershell")
        with mock.patch.object(core, "powershell_version", return_value="7.4.6"):
            res = self.api.set_powershell("pwsh")
        self.assertEqual(res, {"value": "pwsh", "version": "7.4.6"})
        self.assertEqual(self.api._settings.powershell, "pwsh")
        with mock.patch.object(core, "powershell_version", return_value="5.1"):
            self.api.set_powershell("")
        self.assertEqual(self.api._settings.powershell, "powershell")

    def test_launcher_listing_gives_paths_without_the_version_tag(self):
        listing = " -V:3.12 *        C:\\Python312\\python.exe\r\n -V:3.11          C:\\Program Files\\Python311\\python.exe\r\n"
        seen = []
        with mock.patch("shutil.which", side_effect=lambda n: "py.exe" if n == "py" else None), \
                mock.patch.object(core.process, "_version_of", return_value=listing), \
                mock.patch.object(Path, "is_file", lambda p: seen.append(str(p)) or False):
            core.python_candidates()
        self.assertIn("C:\\Python312\\python.exe", seen)
        self.assertIn("C:\\Program Files\\Python311\\python.exe", seen)

    def test_limits_are_checked_saved_and_reset(self):
        for bad in ("abc", "", "1.5"):
            self.assertIn("error", self.api.set_limit("read_limit", bad))
        self.assertIn("error", self.api.set_limit("read_limit", 10))          # under its range
        self.assertIn("error", self.api.set_limit("nonsense", 100))
        self.assertEqual(self.api.set_limit("read_limit", "1,000")["read_limit"]["value"], 1000)
        self.assertEqual(self.api._settings.read_limit, 1000)
        self.assertEqual(config.load_config()["limits"], {"read_limit": 1000})
        # the default time limit never goes past the longest one
        self.assertIn("error", self.api.set_limit("default_timeout", 3000))
        self.assertIn("error", self.api.set_limit("max_timeout", 60))
        self.assertEqual(self.api.set_limit("max_timeout", 3600)["max_timeout"]["value"], 3600)
        self.assertEqual(self.api.set_limit("default_timeout", 3000)["default_timeout"]["value"], 3000)
        self.api.reset_limits()
        self.assertEqual(self.api._settings.read_limit, core.Settings.read_limit)
        self.assertEqual(self.api._cfg["limits"], {})

    def test_saved_limits_are_applied_at_startup_and_bad_ones_ignored(self):
        self.api._cfg = {"limits": {"max_output_chars": 5000, "read_limit": 1, "memory_chars": "9", "nonsense": 3}}
        self.api._apply_script_tools()
        self.assertEqual(self.api._settings.max_output_chars, 5000)
        self.assertEqual(self.api._settings.read_limit, core.Settings.read_limit)
        self.assertEqual(self.api._settings.memory_chars, core.Settings.memory_chars)

    def test_candidates_are_working_pythons(self):
        found = core.python_candidates()
        self.assertTrue(found)
        self.assertTrue(all(c["version"].startswith("3.") and Path(c["path"]).is_file() for c in found))


class RunAnswersTest(unittest.TestCase):
    """Api.run: the page's answers reach the actions; None means the user skipped the question."""

    def setUp(self):
        a = self.api = app.Api.__new__(app.Api)
        a._lock, a._busy, a._settings, a._pictures, a._cfg = mock.MagicMock(), False, None, [], {}
        a._ws = mock.MagicMock()
        a._ws.next_turn.return_value = 1
        a._emit = a._status = mock.MagicMock()
        ask = '@@ASK question="{}"\n- a\n- b\n@@END\n'
        a._pending = core.parse("@@ACTIONS\n" + ask.format("One?") + ask.format("Two?") + "@@DONE")
        self.ran = []
        runner = mock.MagicMock()
        runner.return_value.run_turn.side_effect = lambda acts, turn, progress: self.ran.extend(acts) or ("x", None, True)
        sync = mock.MagicMock(side_effect=lambda target, daemon: mock.MagicMock(start=target))
        patches = [mock.patch.object(app.api.core, "Runner", runner), mock.patch.object(app.api.threading, "Thread", sync)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        a._todo = a._send_procs = a._copy = a._hand_back = mock.MagicMock()

    def test_needs_every_question_answered_or_skipped(self):
        self.assertFalse(self.api.run({0: "a"}))
        self.assertFalse(self.api.run({0: "a", 1: "  "}))
        self.assertEqual(self.ran, [])

    def test_skipped_question(self):
        self.assertTrue(self.api.run({"0": "b", "1": None}))
        self.assertEqual([(x.answer, x.skipped) for x in self.ran], [("b", False), (None, True)])


class MalformedTest(unittest.TestCase):
    """An AI stuck on a malformed block would loop on its own with Send: past a few in a row, the
    error stays on the clipboard for the user instead of going back."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        a = self.api = app.Api.__new__(app.Api)
        a._ws, a._settings, a._cfg, a._lock = core.Workspace(Path(self.tmp.name)), core.Settings(), {}, mock.MagicMock()
        a._malformed, a._pending, a._via_chat, a._return_to, a._return_title = 0, None, True, 0, ""
        a._status = a._emit = mock.MagicMock()
        a._copy, a._hand_back, a._attention = mock.MagicMock(), mock.MagicMock(), mock.MagicMock()

    def test_stops_handing_back_after_a_few_in_a_row(self):
        bad = "@@ACTIONS\nLIST .\n@@DONE"
        for _ in range(config.MALFORMED_MAX - 1):
            self.api._load_block(bad)
        self.assertEqual(self.api._hand_back.call_count, config.MALFORMED_MAX - 1)
        self.api._load_block(bad)
        self.assertEqual(self.api._hand_back.call_count, config.MALFORMED_MAX - 1)   # not sent back this time
        self.api._attention.assert_called_once()
        self.assertFalse(self.api._via_chat)
        self.assertEqual(self.api._copy.call_args.args[2], "error")    # still on the clipboard
        # a good block starts the count again
        with mock.patch.object(self.api, "_mode", return_value=config.MODES[0], create=True), \
                mock.patch.object(self.api, "_policy", return_value="risky", create=True):
            self.api._load_block('@@ACTIONS\n@@LIST path="."\n@@DONE')
        self.assertEqual(self.api._malformed, 0)


class WorkspacePrefsTest(unittest.TestCase):
    """Approval, Results and Flagged scripts are remembered per workspace."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dirs = []
        for n in ("a", "b"):
            d = Path(self._tmp.name) / n
            d.mkdir()
            self.dirs.append(core.Workspace(d))
        a = self.api = app.Api.__new__(app.Api)
        a._cfg = {}
        a._ws = self.dirs[0]
        patch = mock.patch.object(app.api, "save_config")
        patch.start()
        self.addCleanup(patch.stop)

    def test_each_workspace_keeps_its_own(self):
        a = self.api
        a.set_mode(2)
        a.set_back(1)
        a.set_flagged(0)
        a._ws = self.dirs[1]
        a.set_mode(1)
        self.assertEqual(a._prefs()["mode"], 1)
        a._ws = self.dirs[0]
        self.assertEqual(a._prefs(), {"mode": 2, "back": 1, "flagged": 0})

    def test_a_new_workspace_starts_with_the_last_choice(self):
        a = self.api
        a.set_mode(2)
        a._ws = self.dirs[1]
        self.assertEqual(a._prefs()["mode"], 2)
        a.set_mode(0)
        a._ws = self.dirs[0]
        self.assertEqual(a._prefs()["mode"], 2)     # its own is kept


class DataToolsTest(unittest.TestCase):
    """Settings, Data: the space the records take, and clearing them."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.ws = core.Workspace(Path(self._tmp.name))
        m = self.ws.meta
        (m / "snapshots" / "turn0001").mkdir(parents=True)
        (m / "snapshots" / "turn0001" / "a.bak").write_bytes(b"x" * 100)
        (m / "out").mkdir(exist_ok=True)
        (m / "out" / "turn0001_all.txt").write_bytes(b"y" * 50)
        (m / "history.json").write_text("[]", "utf-8")
        (m / "state.json").write_text('{"turn": 3}', "utf-8")
        a = self.api = app.Api.__new__(app.Api)
        a._ws = self.ws
        a._busy = False
        a._pending = None
        a._emit = mock.Mock()

    def test_usage_counts_each_kind(self):
        u = self.api.data_usage()
        self.assertEqual(u["snapshots"], 100)
        self.assertEqual(u["out"], 50)
        self.assertEqual(u["trash"], 0)

    def test_clear_one_kind_leaves_the_rest(self):
        res = self.api.clear_data("snapshots")
        self.assertEqual(res["snapshots"], 0)
        self.assertEqual(res["out"], 50)
        self.assertTrue((self.ws.meta / "state.json").exists())     # the turn counter stays

    def test_clearing_history_refreshes_the_page(self):
        self.api.clear_data("history")
        self.assertFalse((self.ws.meta / "history.json").exists())
        self.api._emit.assert_called()

    def test_refused_while_a_turn_runs_or_for_an_unknown_kind(self):
        self.api._busy = True
        self.assertIn("error", self.api.clear_data("out"))
        self.api._busy = False
        self.assertIn("error", self.api.clear_data("state"))
        self.assertEqual(self.api.data_usage()["out"], 50)

    def test_output_of_a_running_process_is_kept(self):
        log = self.ws.meta / "out" / "bg_srv.log"
        log.write_bytes(b"z")
        live = mock.Mock(); live.poll.return_value = None
        with mock.patch.object(core.BACKGROUND, "entries", return_value=[{"log": log, "proc": live}]):
            self.api.clear_data("out")
        self.assertTrue(log.exists())
        self.assertFalse((self.ws.meta / "out" / "turn0001_all.txt").exists())


class VersionTest(unittest.TestCase):
    def test_version_is_semver_and_reaches_the_page(self):
        import re
        import shotgun
        self.assertRegex(shotgun.__version__, r"^\d+\.\d+\.\d+$")
        a = app.Api.__new__(app.Api)
        a._ready = mock.Mock()
        a._cfg = {}
        a._ws = None
        a._settings = core.Settings()
        with mock.patch.object(app.Api, "_chat_info", return_value={"url": "", "open": False}), \
             mock.patch.object(app.Api, "_theme", return_value="light"), \
             mock.patch.object(app.Api, "_proc_list", return_value=[]):
            self.assertEqual(a.init()["version"], shotgun.__version__)


class FakeFocus:
    """Windows' focus, as a script: whose tab is showing, whether the user is typing, what was typed."""

    def __init__(self, title="Chat - Chrome", calm=True):
        self.shown, self.calm, self.typed, self.activated = title, calm, [], []

    def title(self, hwnd): return self.shown
    def wait_idle(self, *a, **k): return self.calm
    def activate(self, hwnd): self.activated.append(hwnd); return True
    def current(self): return 7
    def keys(self, *combos, pause=0.25): self.typed.append((combos, pause))


class HandBackToTheBrowserTest(unittest.TestCase):
    """Results going back to the chat in the user's own browser: never into another tab, never over their
    typing, and not before a big paste has gone in."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        a = self.api = app.Api.__new__(app.Api)
        a._ws = core.Workspace(Path(self._tmp.name))
        a._cfg = {"back": "send"}
        a._via_chat, a._return_to, a._return_title, a._pictures = False, 7, "Chat - Chrome", []
        a._block, a._out = (None, 0.0), "result"
        a._focus = self.focus = FakeFocus()
        a._composer = mock.Mock(focus=mock.Mock(return_value=True))
        a._status, a._beep, a._attention, a._paste_pictures = mock.Mock(), mock.Mock(), mock.Mock(), mock.Mock(return_value=False)

    def run_back(self):
        with mock.patch.object(delivery.time, "sleep"):
            self.api._hand_back()

    def test_the_same_tab_gets_the_results(self):
        self.run_back()
        self.assertEqual(len(self.focus.typed), 2)                 # Ctrl+V, then Enter

    def test_an_unread_count_in_the_title_is_still_the_same_tab(self):
        self.focus.shown = "(2) Chat - Chrome"
        self.run_back()
        self.assertEqual(len(self.focus.typed), 2)

    def test_another_tab_gets_nothing(self):
        self.focus.shown = "Inbox - Mail - Chrome"
        self.run_back()
        self.assertEqual(self.focus.typed, [])
        self.assertIn("another tab", self.api._status.call_args.args[0])
        self.api._composer.focus.assert_not_called()

    def test_a_big_result_gets_longer_before_enter(self):
        self.api._out = "x" * 40_000
        self.run_back()
        (paste, pause), (enter, _) = self.focus.typed
        self.assertEqual(paste, ((0x11, 0x56),))
        self.assertGreaterEqual(pause, 2.2)
        self.assertEqual(enter, ((0x0D,),))
        self.focus.typed.clear()
        self.api._out, self.api._return_to, self.api._return_title = "short", 7, "Chat - Chrome"
        self.run_back()
        self.assertLess(self.focus.typed[0][1], 0.3)

    def test_nothing_is_done_while_the_user_is_typing(self):
        self.focus.calm = False
        self.run_back()
        self.assertEqual(self.focus.activated, [])
        self.assertEqual(self.focus.typed, [])
        self.assertIn("typing", self.api._status.call_args.args[0])

    def test_same_tab_comparison(self):
        self.assertTrue(delivery.same_tab("Chat", "(3) chat "))
        self.assertTrue(delivery.same_tab("Chat", "● Chat"))
        self.assertFalse(delivery.same_tab("Chat", "Mail"))


class AttentionTest(unittest.TestCase):
    def test_a_block_to_review_doesnt_take_the_keyboard_from_typing(self):
        a = app.Api.__new__(app.Api)
        a._window, a._hwnd, a._beep = mock.Mock(), 5, mock.Mock()
        a._focus = FakeFocus(calm=False)
        with mock.patch.object(delivery.threading, "Timer"):
            a._attention()
        self.assertEqual(a._focus.activated, [])
        a._focus.calm = True
        a._attention()
        self.assertEqual(a._focus.activated, [5])


class SoundAndForwardTest(unittest.TestCase):
    """Two Settings switches: the beep, and the chat window coming forward when results are sent."""

    def api(self, **cfg):
        a = app.Api.__new__(app.Api)
        a._cfg = dict(cfg)
        return a

    def test_the_beep_can_be_turned_off(self):
        fake = mock.Mock()
        with mock.patch.dict(sys.modules, {"winsound": fake}):
            self.api(sound=False)._beep()
            fake.MessageBeep.assert_not_called()
            self.api()._beep()                                  # on unless turned off
            fake.MessageBeep.assert_called_once()

    def test_init_reports_both(self):
        a = self.api()
        a._set_cfg = lambda k, v: a._cfg.__setitem__(k, v)
        a.set_sound(False)
        a.set_chat_forward(False)
        self.assertEqual((a._cfg["sound"], a._cfg["chat_forward"]), (False, False))


class ChatForwardTest(ChatBase):
    def go(self, back, forward):
        self.api.open_chat("https://chat.example.com")
        self.api._cfg.update(back=back, chat_forward=forward)
        self.api._via_chat, self.api._out = True, "### SHOTGUN RESULTS\nok"
        self.api._focus.wait_idle.return_value = True
        self.api._show_chat = mock.MagicMock()
        self.api._hand_back()
        return self.api._show_chat.called

    def test_send_leaves_the_window_when_asked(self):
        self.assertFalse(self.go("send", False))
        self.assertTrue(self.go("send", True))

    def test_copy_and_paste_always_bring_it_forward(self):
        self.assertTrue(self.go("copy", False))
        self.assertTrue(self.go("paste", False))
