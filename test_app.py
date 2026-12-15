"""Tests for the window's bridge code that doesn't need a window (stdlib only)."""
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import shotgun_core as core
import shotgun_app as app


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
        self.assertEqual((d["mode"], d["stats"]), ("code", "1 lines, background"))
        self.assertEqual(self.one('@@STOP id="bg1"')["group"], "change")
        self.assertEqual(self.one('@@OUTPUT id="bg1"')["group"], "read")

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


class ChatWindowTest(unittest.TestCase):
    """The chat window's bridge, without a window: Api built by hand (its Win32 parts left out)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        patcher = mock.patch.object(app, "CONFIG", Path(self.tmp.name) / "cfg.json")
        patcher.start()
        self.addCleanup(patcher.stop)
        a = self.api = app.Api.__new__(app.Api)
        a._cfg, a._ws, a._pending, a._busy, a._window = {"theme": "light"}, None, None, False, None
        a._block, a._chat, a._chat_hwnd, a._via_chat, a._exiting, a._out = (None, 0.0), None, 0, False, False, ""
        a._return_to, a._last_clip, a._ready = 0, None, mock.MagicMock()
        a._focus, a._clip = mock.MagicMock(), mock.MagicMock()
        a._webview = mock.MagicMock()
        a._webview.create_window.side_effect = lambda title, url, **kw: FakeWindow(url)
        a._load_block = mock.MagicMock()
        a._beep = lambda: None

    def tearDown(self):
        self.tmp.cleanup()

    def test_open_needs_and_normalizes_address(self):
        self.assertTrue(self.api.open_chat()["need_url"])
        info = self.api.open_chat("chat.example.com/c/new")
        self.assertEqual(info, {"url": "https://chat.example.com/c/new", "open": True})
        self.assertEqual(self.api._chat.url, "https://chat.example.com/c/new")
        self.assertTrue(self.api._cfg["chat_open"])
        self.assertIn("error", self.api.open_chat("https:// nope"))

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
        self.api._block = (app._hash(block), 0.0)
        self.api._pending = ["x"]
        self.assertTrue(self.api._repeat(block + "\n"))       # pending: the same block copied as well
        self.api._pending = None
        self.assertFalse(self.api._repeat(block))              # dismissed: may come again
        self.api._block = (app._hash(block), time.monotonic())
        self.assertTrue(self.api._repeat(block))               # answered just now
        self.assertFalse(self.api._repeat(block.replace("LIST", "READ")))

    def test_results_go_into_the_chat(self):
        self.api.open_chat("https://chat.example.com")
        self.api._cfg["back"] = "send"
        self.api._via_chat, self.api._out = True, "### SHOTGUN RESULTS\nok"
        self.api._hand_back()
        js = self.api._chat.js[-1]
        self.assertIn('reply("### SHOTGUN RESULTS\\nok", "send")', js)
        self.assertFalse(self.api._via_chat)
        self.api._focus.activate.assert_not_called()           # no hwnd yet: shown through pywebview


if __name__ == "__main__":
    unittest.main()
