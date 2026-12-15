"""Tests for the window's bridge code that doesn't need a window (stdlib only)."""
import tempfile
import unittest
from pathlib import Path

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


if __name__ == "__main__":
    unittest.main()
