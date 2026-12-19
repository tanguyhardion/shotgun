"""Tests for shotgun.core. Run from the repository root: python -m unittest discover tests -v"""
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import json
import re
from shotgun import core
from shotgun.core import git as core_git, skills


def block(*lines):
    return "\n".join(["Some prose from the AI.", "````text", "@@ACTIONS", *lines, "@@DONE", "````"])


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.ws = core.Workspace(self.dir)
        self.runner = core.Runner(self.ws, core.Settings(default_timeout=60))
        self.turn = 0

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def run_block(self, *lines):
        self.turn += 1
        text, rec, ok = self.runner.run_turn(core.parse(block(*lines)), self.turn)
        return text, ok


class ProtocolTests(unittest.TestCase):
    def test_every_action_has_a_handler(self):
        # run_turn finds handlers by name: an action the parser accepts needs a do_<kind> method
        missing = [k for k in core.ALL_ACTIONS if not callable(getattr(core.Runner, "do_" + k.lower(), None))]
        self.assertEqual(missing, [])


class ParseTests(unittest.TestCase):
    def test_no_block(self):
        self.assertIsNone(core.parse("just chatting"))

    def test_looks_like_block(self):
        yes = core.looks_like_block
        self.assertTrue(yes(block('@@LIST path="."')))
        self.assertTrue(yes("@@actions\n\n@@READ path=\"a.txt\"\n@@DONE"))
        self.assertTrue(yes("@@ACTIONS\n@@READ path=\"a.txt\""))           # cut off: still reported to the AI
        # ordinary text, prose about the protocol, Shotgun's own output
        self.assertFalse(yes("just some text I copied"))
        self.assertFalse(yes(""))
        self.assertFalse(yes("Write an @@ACTIONS block and end it with @@DONE."))
        self.assertFalse(yes("@@ACTIONS\nthen I'd like you to explain this"))
        self.assertFalse(yes("@@ACTIONS"))
        self.assertFalse(yes(core.MARKER + " RESULTS\n@@ACTIONS\n@@LIST path=\".\"\n@@DONE"))

    def test_actions_and_attrs(self):
        acts = core.parse(block('@@READ path="My Docs/a b.txt" offset=5', "@@GLOB pattern=**/*.py",
                                "@@PY timeout=30", "print(1)", "@@END"))
        self.assertEqual([a.kind for a in acts], ["READ", "GLOB", "PY"])
        self.assertEqual(acts[0].path, "My Docs/a b.txt")
        self.assertEqual(acts[0].attrs["offset"], "5")
        self.assertEqual(acts[2].body, "print(1)")

    def test_done_inside_body_is_content(self):
        acts = core.parse(block('@@WRITE path="x.md"', "  @@DONE is mentioned here", "@@END"))
        self.assertIn("@@DONE", acts[0].body)

    def test_edit_pairs(self):
        acts = core.parse(block('@@EDIT path="a.txt"', "@@OLD", "a", "@@NEW", "b", "@@OLD", "c", "@@NEW", "", "@@END"))
        self.assertEqual(acts[0].edits, [("a", "b"), ("c", "")])

    def test_errors(self):
        for bad in (["@@READ"], ["@@FOO x=1"], ["hello"], ['@@WRITE path="a"', "no end"],
                    ['@@EDIT path="a"', "@@NEW", "x", "@@END"]):
            with self.assertRaises(core.ParseError, msg=bad):
                core.parse(block(*bad))
        with self.assertRaises(core.ParseError):
            core.parse("@@ACTIONS\n@@READ path=a")      # cut off


class FileTests(Base):
    def test_write_read_edit(self):
        text, ok = self.run_block('@@WRITE path="src/app.py"', "def f():", "    return 1", "@@END",
                                  '@@READ path="src/app.py"')
        self.assertTrue(ok, text)
        self.assertIn("     2\t    return 1", text)
        self.assertIn("2 lines; showing 1-2", text)            # the final newline isn't one more line
        self.assertNotIn("     3\t", text)
        text, ok = self.run_block('@@EDIT path="src/app.py"', "@@OLD", "    return 1", "@@NEW", "    return 2", "@@END")
        self.assertTrue(ok, text)
        self.assertEqual((self.dir / "src/app.py").read_text(), "def f():\n    return 2\n")
        self.assertIn("+    return 2", text)

    def test_edit_keeps_crlf_and_reports_problems(self):
        (self.dir / "w.txt").write_bytes(b"one\r\ntwo\r\ntwo\r\n")
        text, ok = self.run_block('@@EDIT path="w.txt"', "@@OLD", "one", "@@NEW", "ONE", "@@END")
        self.assertTrue(ok, text)
        self.assertEqual((self.dir / "w.txt").read_bytes(), b"ONE\r\ntwo\r\ntwo\r\n")
        text, ok = self.run_block('@@EDIT path="w.txt"', "@@OLD", "two", "@@NEW", "2", "@@END")
        self.assertFalse(ok)
        self.assertIn("appears 2 times", text)
        text, ok = self.run_block('@@EDIT path="w.txt"', "@@OLD", "  ONE", "@@NEW", "x", "@@END")
        self.assertIn("different indentation", text)

    def test_failure_skips_changes_but_not_reads(self):
        (self.dir / "a.txt").write_text("alpha\n")
        text, ok = self.run_block('@@READ path="missing.txt"', '@@WRITE path="b.txt"', "x", "@@END",
                                  '@@READ path="a.txt"')
        self.assertFalse(ok)
        self.assertIn("[2] WRITE  b.txt  -> SKIPPED (action 1 failed)", text)
        self.assertFalse((self.dir / "b.txt").exists())
        self.assertIn("[3] READ  a.txt  -> ok", text)
        self.assertIn("1\talpha", text)
        self.assertIn("(turn 1: 2/3 actions ran, action 1 failed)", text)

    def test_keep_going(self):
        acts = core.parse('@@ACTIONS keep_going=true\n@@READ path="missing.txt"\n@@WRITE path="b.txt"\nx\n@@END\n'
                          '@@READ path="gone.txt"\n@@DONE')
        self.assertTrue(acts.keep_going)
        self.assertFalse(core.parse(block("@@LIST")).keep_going)
        self.assertTrue(core.looks_like_block("@@ACTIONS keep_going=true\n@@LIST\n@@DONE"))
        self.assertFalse(core.looks_like_block("@@ACTIONS blocks are what you write"))
        text, rec, ok = self.runner.run_turn(acts, 1)
        self.assertFalse(ok)
        self.assertTrue((self.dir / "b.txt").exists())
        self.assertNotIn("SKIPPED", text)
        self.assertIn("3/3 actions ran, actions 1, 3 failed", text)

    def test_read_pattern(self):
        for n in ("a", "b"):
            (self.dir / f"{n}.py").write_text(f"x = '{n}'\n" * 5)
        (self.dir / "c.md").write_text("no\n")
        text, ok = self.run_block('@@READ pattern="*.py" limit=2')
        self.assertTrue(ok, text)
        self.assertIn("2 file(s) match, 2 lines each at most", text)
        self.assertIn("=== a.py:", text)
        self.assertIn("=== b.py:", text)
        self.assertIn("READ with offset=3", text)
        self.assertNotIn("c.md", text)
        text, ok = self.run_block('@@READ pattern="*.nothing"')
        self.assertFalse(ok)
        with self.assertRaises(core.ParseError):
            core.parse(block("@@READ limit=3"))

    def test_grep_context(self):
        (self.dir / "g.txt").write_text("one\ntwo\nHIT a\nfour\nfive\nsix\nseven\nHIT b\nnine\n")
        text, ok = self.run_block('@@GREP pattern="HIT" context=1')
        self.assertTrue(ok, text)
        self.assertIn("2 match(es) in 1 file(s)", text)
        self.assertIn("g.txt-2- two\ng.txt:3: HIT a\ng.txt-4- four\n--\ng.txt-7- seven\ng.txt:8: HIT b\n"
                      "g.txt-9- nine", text)
        text, ok = self.run_block('@@GREP pattern="HIT"')
        self.assertIn("g.txt:3: HIT a\ng.txt:8: HIT b", text)

    def test_path_guard(self):
        for p in ("../evil.txt", "C:/Windows/x.txt", ".shotgun/state.json"):
            text, ok = self.run_block(f'@@WRITE path="{p}"', "x", "@@END")
            self.assertFalse(ok, p)

    def test_long_output_saved_and_readable(self):
        rows = [f"row {n:05d} " + "x" * 40 for n in range(1, 3001)]
        (self.dir / "big.txt").write_text("\n".join(rows), "utf-8")
        text, ok = self.run_block('@@READ path="big.txt" limit=3000')
        self.assertTrue(ok)
        m = re.search(r'saved: READ path="(\.shotgun/out/turn0001_a1\.txt)" offset=(\d+) limit=(\d+), '
                      r'then the next offset, up to line (\d+)', text)
        self.assertIsNotNone(m, text[-2000:])
        saved, off, lim, last = m.group(1), int(m.group(2)), int(m.group(3)), int(m.group(4))
        self.assertNotIn("row 01500", text)               # cut from the chat...
        full = (self.dir / saved).read_text("utf-8").split("\n")
        self.assertIn("row 01500", "\n".join(full))       # ...kept on disk
        self.assertIn(full[off - 1].strip()[-20:], text)  # the cut starts in line `off`...
        self.assertIn(full[last - 1].strip()[-20:], text)  # ...and ends in line `last`
        # READ may open .shotgun/out, and the suggested slice fits in one result, uncut
        text, ok = self.run_block(f'@@READ path="{saved}" offset={off} limit={lim}')
        self.assertTrue(ok, text)
        self.assertNotIn("cut by Shotgun", text)
        self.assertIn(f"row {off:05d}", text)
        # only READ, and only .shotgun/out
        for act in (f'@@DELETE path="{saved}"', '@@READ path=".shotgun/state.json"', '@@LIST path=".shotgun/out"'):
            text, ok = self.run_block(act)
            self.assertFalse(ok, act)
        text, ok = self.run_block(f'@@WRITE path="{saved}"', "x", "@@END")
        self.assertFalse(ok)
        # short outputs save nothing
        self.run_block('@@READ path="big.txt" limit=5')
        self.assertEqual(len(list((self.ws.meta / core.OUT_DIR).iterdir())), 1)

    def test_script_output_saved_and_pruned(self):
        text, ok = self.run_block("@@PY", "for n in range(5000): print('line', n)", "@@END")
        self.assertTrue(ok)
        self.assertIn('.shotgun/out/turn0001_a1_stdout.txt', text)
        self.assertIn("workspace changes: none", text)    # the summary survives the cut
        out = self.ws.meta / core.OUT_DIR
        self.assertIn("line 2500", (out / "turn0001_a1_stdout.txt").read_text("utf-8"))
        for n in range(2, 30):
            (out / f"turn{n:04d}_a1.txt").write_text("x", "utf-8")
        core.prune_snapshots(self.ws)
        self.assertEqual(sorted(f.name[:8] for f in out.iterdir())[0], "turn0010")

    def test_office_write_refused(self):
        text, ok = self.run_block('@@WRITE path="a.docx"', "x", "@@END")
        self.assertIn("use PY", text) if False else self.assertIn("with PY", text)

    def test_list_glob_grep(self):
        (self.dir / "d").mkdir()
        (self.dir / "d/n.md").write_text("hello World\n")
        text, ok = self.run_block("@@LIST", '@@GLOB pattern="**/*.md"', '@@GREP pattern="world" i=true')
        self.assertTrue(ok, text)
        self.assertIn("n.md", text)
        self.assertIn("d/n.md:1: hello World", text)

    def test_docx_and_pptx_fallback_read(self):
        with zipfile.ZipFile(self.dir / "r.docx", "w") as z:
            z.writestr("word/document.xml", "<w:document><w:body><w:p><w:r><w:t>Hello</w:t></w:r>"
                       "<w:r><w:t xml:space=\"preserve\"> &amp; bye</w:t></w:r></w:p></w:body></w:document>")
        with zipfile.ZipFile(self.dir / "s.pptx", "w") as z:
            z.writestr("ppt/slides/slide2.xml", "<p:sld><a:p><a:r><a:t>Second</a:t></a:r></a:p></p:sld>")
            z.writestr("ppt/slides/slide10.xml", "<p:sld><a:p><a:r><a:t>Tenth</a:t></a:r></a:p></p:sld>")
        text, ok = self.run_block('@@READ path="r.docx"', '@@READ path="s.pptx"')
        self.assertTrue(ok, text)
        self.assertIn("Hello & bye", text)
        self.assertLess(text.index("slide 2"), text.index("slide 10"))


class ScriptTests(Base):
    def test_python_change_detection_and_undo(self):
        (self.dir / "keep.txt").write_text("original")
        text, ok = self.run_block("@@PY", "from pathlib import Path",
                                  "Path('keep.txt').write_text('changed')",
                                  "Path('new.txt').write_text('é')", "print('héllo')", "@@END")
        self.assertTrue(ok, text)
        self.assertIn("héllo", text)
        self.assertIn("created: new.txt", text)
        self.assertIn("modified: keep.txt", text)
        turn, restored, removed, _ = core.undo_last(self.ws)
        self.assertEqual((self.dir / "keep.txt").read_text(), "original")
        self.assertFalse((self.dir / "new.txt").exists())
        self.assertIn("new.txt", removed)

    def test_undo_after_script_leaves_later_work_alone(self):
        (self.dir / "keep.txt").write_text("original")
        (self.dir / "mine.txt").write_text("v1")
        text, ok = self.run_block("@@PY", "open('keep.txt', 'w').write('changed')", "@@END")
        self.assertTrue(ok, text)
        # the user works on after the turn: edits a file the script didn't touch, adds one, and edits
        # the file the script changed
        (self.dir / "mine.txt").write_text("v2")
        (self.dir / "added.txt").write_text("new")
        (self.dir / "keep.txt").write_text("changed, then mine")
        turn, restored, removed, _ = core.undo_last(self.ws)
        self.assertEqual(restored, ["keep.txt"])
        self.assertEqual(removed, [])
        self.assertEqual((self.dir / "keep.txt").read_text(), "original")
        self.assertEqual((self.dir / "mine.txt").read_text(), "v2")
        self.assertEqual((self.dir / "added.txt").read_text(), "new")
        # the user's later version of keep.txt isn't lost
        self.assertEqual((self.ws.meta / f"trash/undo-turn{turn:04d}/keep.txt").read_text(), "changed, then mine")
        self.assertEqual(self.ws.history(), [])                 # undone turns leave the hand-off
        # an EDIT before a script in the same turn is still undone
        text, ok = self.run_block('@@EDIT path="mine.txt"', "@@OLD", "v2", "@@NEW", "v3", "@@END",
                                  "@@PY", "print(1)", "@@END")
        self.assertTrue(ok, text)
        turn, restored, removed, _ = core.undo_last(self.ws)
        self.assertEqual((restored, removed), (["mine.txt"], []))
        self.assertEqual((self.dir / "mine.txt").read_text(), "v2")

    def test_python_error_and_timeout(self):
        text, ok = self.run_block("@@PY", "raise ValueError('boom')", "@@END")
        self.assertFalse(ok)
        self.assertIn("ValueError: boom", text)
        text, ok = self.run_block("@@PY timeout=2", "import time; time.sleep(30)", "@@END")
        self.assertFalse(ok)
        self.assertIn("KILLED", text)

    def test_powershell(self):
        text, ok = self.run_block("@@PS", "Set-Content -Path ps.txt -Value 'ünï'", "Get-Content ps.txt",
                                  "Write-Output (Get-Location).Path", "@@END")
        self.assertTrue(ok, text)
        self.assertIn("ünï", text)
        self.assertIn(str(self.dir), text)
        text, ok = self.run_block("@@PS", "Get-Item does-not-exist.txt", "@@END")
        self.assertFalse(ok, text)
        self.assertIn("does-not-exist", text)
        self.assertNotIn("CLIXML", text)

    def test_delete_and_undo(self):
        (self.dir / "x.txt").write_text("data")
        text, ok = self.run_block('@@DELETE path="x.txt"')
        self.assertTrue(ok, text)
        self.assertFalse((self.dir / "x.txt").exists())
        core.undo_last(self.ws)
        self.assertEqual((self.dir / "x.txt").read_text(), "data")


class SkillAndPromptTests(Base):
    def setUp(self):
        super().setUp()
        self.old = skills.SKILLS_DIR
        skills.SKILLS_DIR = self.dir.parent / (self.dir.name + "_skills")
        (skills.SKILLS_DIR / "docx" / "scripts").mkdir(parents=True)
        (skills.SKILLS_DIR / "docx" / "SKILL.md").write_text("---\nname: docx\ndescription: Word files\n---\nUse pandoc.")
        (skills.SKILLS_DIR / "docx" / "scripts" / "x.py").write_text("")
        (skills.SKILLS_DIR / "docx" / "scripts" / "office" / "schemas" / "iso").mkdir(parents=True)
        for n in ("iso/a.xsd", "b.xsd"):
            (skills.SKILLS_DIR / "docx" / "scripts" / "office" / "schemas" / n).write_text("")

    def tearDown(self):
        shutil.rmtree(skills.SKILLS_DIR, ignore_errors=True)
        skills.SKILLS_DIR = self.old
        super().tearDown()

    def test_skill(self):
        text, ok = self.run_block('@@SKILL name="docx"')
        self.assertTrue(ok, text)
        self.assertIn("Use pandoc.", text)
        self.assertIn("scripts/x.py", text)
        self.assertIn("scripts/office/schemas/ (2 schema files)", text)
        self.assertNotIn("a.xsd", text)
        self.assertIn("Microsoft Office through COM", text)      # the Windows note replaces soffice/recalc
        text, ok = self.run_block('@@SKILL name="nope"')
        self.assertFalse(ok)
        text, ok = self.run_block('@@SKILL name="docx" file="../../etc"')
        self.assertFalse(ok)

    def test_prompt(self):
        p = core.build_session_prompt(self.ws, core.TEMPLATE)
        self.assertTrue(p.startswith(core.MARKER))
        self.assertNotIn("{{", p)
        self.assertIn("- docx: Word files", p)
        self.assertIn("PowerShell 5", p)
        self.assertIn(f"Workspace folder: {self.ws.root}", p)

    def test_instructions_and_session(self):
        tpl = core.TEMPLATE
        text, version = core.build_instructions(tpl)
        self.assertTrue(text.startswith(core.MARKER))
        self.assertNotIn("{{", text)
        self.assertIn(version, text)
        self.assertIn("- docx: Word files", text)
        # nothing about this workspace or machine: it's saved once and reused everywhere
        self.assertNotIn(str(self.ws.root), text)
        self.assertNotIn("PowerShell 5", text)
        self.assertEqual(core.build_instructions(tpl)[1], version)      # stable
        h = core.build_session_header(self.ws, version)
        self.assertTrue(h.startswith(f"{core.MARKER} SESSION"))
        self.assertIn(version, h.splitlines()[0])
        self.assertIn(f"Workspace folder: {self.ws.root}", h)
        self.assertIn("PowerShell 5", h)
        self.assertIn("Microsoft Office (COM): ", h)
        self.assertNotIn("@@ACTIONS", h)
        self.assertIn("## Project memory (SHOTGUN.md)\n(none yet", h)
        (self.dir / "SHOTGUN.md").write_text("# Notes\n- build with make.cmd\n" + "y" * 9000, "utf-8")
        h = core.build_session_header(self.ws, version)
        self.assertIn("- build with make.cmd", h)
        self.assertIn("cut at 8,000 characters", h)
        self.assertNotIn("y" * 8500, h)
        self.assertIn("## Office through COM", text)
        self.assertNotIn("Microsoft Office (COM): ", text)
        # the version follows the template
        alt = skills.SKILLS_DIR / "tpl.md"
        alt.write_text(tpl.read_text("utf-8") + "\nOne more rule.\n", "utf-8")
        self.assertNotEqual(core.build_instructions(alt)[1], version)


class TodoAndHandoffTests(Base):
    TODO = ('@@TODO goal="Ship the report"', "[x] read the data", "- [>] write summary.md", "3. [ ] export",
            "@@END")

    def run_block(self, *lines):        # numbered like the app does, through state.json
        text, rec, ok = self.runner.run_turn(core.parse(block(*lines)), self.ws.next_turn())
        return text, ok

    def test_todo_parse_and_label(self):
        a = core.parse(block(*self.TODO))[0]
        self.assertEqual(a.label(), "TODO  1/3 done")
        self.assertEqual([i["state"] for i in core.parse_todo(a.body)], ["done", "doing", "todo"])
        self.assertEqual(core.parse_todo("plain step\n\n[X] Done")[0], {"text": "plain step", "state": "todo"})
        self.assertIn("TODO", core.READ_ONLY)        # changes no file: runs in auto read-only, and after a failure

    def test_todo_rides_along_until_done(self):
        text, ok = self.run_block(*self.TODO)
        self.assertTrue(ok)
        self.assertIn("Task list (1/3 done), goal: Ship the report\n[x] read the data\n[>] write summary.md", text)
        self.assertEqual(text.count("Task list ("), 1)          # not twice in the turn that set it
        text, _ = self.run_block('@@LIST path="."')
        self.assertIn("### Task list (1/3 done)", text)         # later turns carry it
        # a later list without goal= keeps the goal; a failure doesn't stop TODO
        text, ok = self.run_block('@@READ path="missing.txt"', "@@TODO", "[x] a", "[x] b", "@@END")
        self.assertFalse(ok)
        self.assertNotIn("SKIPPED", text)
        self.assertEqual(core.load_todo(self.ws)["goal"], "Ship the report")
        text, _ = self.run_block('@@LIST path="."')
        self.assertNotIn("Task list", text)                     # all done: no longer sent
        self.run_block("@@TODO", "@@END")
        self.assertEqual(core.load_todo(self.ws), {"goal": "", "items": []})
        text, ok = self.run_block("@@TODO", *[f"[ ] step {n}" for n in range(31)], "@@END")
        self.assertFalse(ok)
        self.assertIn("keep it to 30", text)

    def test_preview(self):
        self.assertTrue(core.preview(self.ws, core.parse(block(*self.TODO))[0]).startswith(
            "TASK LIST: Ship the report\n\n[x] read the data"))

    def test_history_and_handoff(self):
        self.run_block('@@WRITE path="old.txt"', "from an earlier chat", "@@END")
        self.ws.mark_chat_start()                               # Copy session: a new chat starts
        self.run_block(*self.TODO)
        self.run_block('@@WRITE path="summary.md"', "# Summary", "@@END",
                       "@@PY", "open('out.csv', 'w').write('a')", "@@END")
        self.run_block('@@READ path="nope.txt"')
        self.assertEqual(self.ws.next_turn(), 5)                # the turn counter survives chat starts
        turns = self.ws.chat_turns()
        self.assertEqual([t["turn"] for t in turns], [2, 3, 4])
        self.assertEqual(turns[1]["changed"], ["summary.md", "out.csv"])
        h = core.build_handoff(self.ws, "v123456")
        self.assertTrue(h.startswith(f"{core.MARKER} SESSION (instructions version v123456)"))
        self.assertIn("## Continuing a task from an earlier chat", h)
        h = h[h.index("## Continuing"):]
        self.assertIn("Task list (1/3 done), goal: Ship the report\n[x] read the data\n[>] write summary.md", h)
        self.assertIn("Files changed in that chat: summary.md, out.csv", h)
        self.assertNotIn("old.txt", h)                          # changed before the chat started
        self.assertIn("- turn 4: READ  nope.txt FAILED", h)
        self.assertNotIn('reply "Ready."', h)
        # the history: every chat, the latest first, with each turn's block and results
        chats = self.ws.chats()
        self.assertEqual([(c["id"], c["current"], c["title"]) for c in chats],
                         [(1, True, "Ship the report"), (0, False, "WRITE  old.txt")])
        self.assertEqual(chats[0]["changed"], ["summary.md", "out.csv"])
        d = self.ws.turn_detail(3)
        self.assertTrue(d["block"].startswith("@@ACTIONS") and d["block"].endswith("@@DONE"))
        self.assertIn("RESULTS (turn 3", d["results"])
        self.assertEqual(d["todo"]["goal"], "Ship the report")
        # picking up the earlier chat
        r = core.build_handoff(self.ws, "v1", chat=0)
        r = r[r.index("## Continuing"):]
        self.assertIn("picks up an earlier chat", r)
        self.assertIn("Files changed in that chat: old.txt", r)
        self.assertNotIn("summary.md", r)
        self.assertEqual(core.chat_todo(self.ws, 0), {"goal": "", "items": []})
        # the next chat starts empty
        self.ws.mark_chat_start()
        self.assertIn("No turns were run in that chat.", core.build_handoff(self.ws, "v1"))
        core.undo_last(self.ws)                                 # an undone turn leaves the history
        self.assertIsNone(self.ws.turn_detail(3))


class ChatNameTests(Base):
    def test_title_attribute_names_the_chat(self):
        acts = core.parse('@@ACTIONS title="  Fix the  revenue   formula " keep_going=true\n@@LIST path="."\n@@DONE')
        self.assertEqual(acts.title, "Fix the revenue formula")
        self.assertEqual(core.parse("@@ACTIONS\n@@LIST path=\".\"\n@@DONE").title, "")

    def run_titled(self, title):
        self.turn = self.ws.next_turn()
        acts = core.parse(f'@@ACTIONS title="{title}"\n@@WRITE path="w{self.turn}.txt"\nx\n@@END\n@@DONE')
        self.runner.run_turn(acts, self.turn)

    def test_names_and_who_wins(self):
        ws = self.ws
        self.assertEqual(ws.name_chat(0, "First message of the user, which goes on and on and on for far too long", "message"), True)
        name, by = ws.chat_name(0)
        self.assertLessEqual(len(name), core.workspace.NAME_MAX)
        self.assertTrue(name.endswith("\u2026") and by == "message")
        self.assertFalse(ws.name_chat(0, "Other message", "message"))     # first wins
        self.run_titled("The AI's name")                                  # the AI beats the first message
        self.assertEqual(ws.chat_name(0), ("The AI's name", "ai"))
        self.run_titled("Second try")
        self.assertEqual(ws.chat_name(0)[0], "The AI's name")             # first AI name stays
        ws.name_chat(0, "Mine", "user")
        self.assertEqual(ws.chat_name(0), ("Mine", "user"))
        self.run_titled("Again")
        self.assertEqual(ws.chat_name(0)[0], "Mine")                      # the user's name stays
        self.assertEqual(ws.chats()[0]["title"], "Mine")
        ws.name_chat(0, "  ", "user")                                     # empty: takes it away
        self.assertEqual(ws.chat_name(0), ("", ""))
        self.assertEqual(ws.chats()[0]["title"], "WRITE  w1.txt")         # falls back to the first action

    def test_a_restarted_empty_chat_loses_its_name_and_old_names_are_pruned(self):
        ws = self.ws
        c = ws.mark_chat_start()
        ws.name_chat(c, "Draft", "message")
        self.assertEqual(ws.current_chat()["title"], "Draft")
        self.assertEqual([x["title"] for x in ws.chats()], ["Draft"])      # listed before its first turn
        self.assertEqual(ws.mark_chat_start(), c)                          # copied the session again: same chat
        self.assertEqual(ws.current_chat()["title"], "New chat")
        self.run_titled("Kept")
        ws.mark_chat_start()
        self.assertEqual(ws.chat_name(0), ("Kept", "ai"))
        core.undo_last(self.ws)                                            # its only turn leaves
        self.assertEqual(ws.chat_name(0), ("", ""))

    def test_search_turns_and_dates(self):
        (self.dir / "a.txt").write_text("quarterly revenue\n", "utf-8")
        self.run_block('@@READ path="a.txt"')
        self.run_block('@@LIST path="."')
        self.assertEqual(self.ws.search_turns("REVENUE"), [1])
        self.assertEqual(self.ws.search_turns("a.txt"), [1, 2])             # the block or the results
        self.assertEqual(self.ws.search_turns("nothing like this"), [])
        self.assertEqual(self.ws.search_turns(""), [])
        t = self.ws.chats()[0]["turns"][0]["time"]
        self.assertRegex(t, r"^\d{4}-\d\d-\d\d \d\d:\d\d$")

    def test_blocks_with_a_title_are_still_blocks(self):
        self.assertTrue(core.looks_like_block('````text\n@@ACTIONS title="Fix the revenue formula" keep_going=true\n@@LIST path="."\n@@DONE\n````'))

    def test_search_leaves_out_shotguns_own_words(self):
        self.run_block('@@LIST path="."')
        for own in ("results", "task", "continue", "actions", "done"):
            self.assertEqual(self.ws.search_turns(own), [], own)
        self.assertEqual(self.ws.search_turns("list"), [1])

    def test_names_live_in_their_own_file(self):
        self.ws.name_chat(0, "Mine", "user")
        self.assertNotIn("names", self.ws._state())
        self.assertEqual(json.loads((self.dir / ".shotgun" / "chats.json").read_text("utf-8"))["0"]["name"], "Mine")

    def test_short_name(self):
        self.assertEqual(core.short_name("\n\n  Hello   world \nsecond line"), "Hello world")
        self.assertEqual(core.short_name(""), "")


class AskAndPlanTests(Base):
    ASK = ['@@ASK question="Which template?"', "- report_2025.docx", "2. report_2024.docx", "@@END"]

    def test_parse_ask(self):
        a = core.parse(block(*self.ASK))[0]
        self.assertEqual(a.options, ["report_2025.docx", "report_2024.docx"])
        self.assertEqual(a.label(), "ASK  Which template?")
        self.assertTrue(core.needs_user([a]))
        self.assertIn(a.kind, core.READ_ONLY)
        with self.assertRaisesRegex(core.ParseError, 'needs question='):
            core.parse(block("@@ASK", "x", "@@END"))
        with self.assertRaisesRegex(core.ParseError, "at most 8"):
            core.parse(block('@@ASK question="q"', *[f"o{i}" for i in range(9)], "@@END"))
        self.assertEqual(core.parse(block('@@ASK question="Name?"', "@@END"))[0].options, [])
        self.assertTrue(core.preview(self.ws, a).startswith("QUESTION: Which template?\n\nreport_2025.docx"))

    def test_run_ask(self):
        acts = core.parse(block(*self.ASK, '@@LIST path="."'))
        acts[0].answer = "report_2024.docx"
        text, ok, = self.runner.run_turn(acts, 1)[::2]
        self.assertTrue(ok)
        self.assertIn("[1] ASK  Which template?  -> ok\nThe user answered: report_2024.docx", text)
        # unanswered (the Tk window, say): a failure that tells the AI to ask in prose
        text, ok = self.run_block(*self.ASK)
        self.assertFalse(ok)
        self.assertIn("ask it in your reply instead", text)
        # skipped: not a failure, and the AI goes on without it
        acts = core.parse(block(*self.ASK))
        acts[0].skipped = True
        text, _, ok = self.runner.run_turn(acts, 2)
        self.assertTrue(ok)
        self.assertIn("[1] ASK  Which template?  -> ok\nThe user skipped this question", text)

    def test_plan(self):
        plan = ['@@PLAN title="Restructure"', "1. move files", "2. fix imports", "@@END"]
        acts = core.parse(block(*plan, '@@TODO', "[ ] move files", "@@END", '@@READ path="."'))
        self.assertEqual(acts[0].label(), "PLAN  Restructure")
        self.assertEqual(core.parse(block("@@PLAN", "# Do it", "1. x", "@@END"))[0].label(), "PLAN  Do it")
        self.assertTrue(core.preview(self.ws, acts[0]).startswith("PLAN: Restructure\n\n1. move files"))
        acts[0].answer = "skip step 2"
        text, _, ok = self.runner.run_turn(acts, 1)
        self.assertTrue(ok)
        self.assertIn("The user APPROVED the plan.\nUser's note: skip step 2", text)
        with self.assertRaisesRegex(core.ParseError, "can't be in the same block as @@PLAN"):
            core.parse(block(*plan, '@@WRITE path="a.txt"', "x", "@@END"))
        with self.assertRaisesRegex(core.ParseError, "one @@PLAN per block"):
            core.parse(block(*plan, *plan))
        with self.assertRaisesRegex(core.ParseError, "@@PLAN is empty"):
            core.parse(block("@@PLAN", "@@END"))
        self.assertIn("did NOT approve your plan", core.rejection_message("too big", plan=True))
        self.assertIn("REJECTED this action block", core.rejection_message("no"))


class BackgroundTests(Base):
    def setUp(self):
        super().setUp()
        self.bg = core.Background()
        self.runner = core.Runner(self.ws, core.Settings(default_timeout=60), background=self.bg)

    def tearDown(self):
        self.bg.stop_all()
        super().tearDown()

    def test_start_output_stop(self):
        text, ok = self.run_block('@@PY background=true name="srv" wait=20 until="ready"',
                                  "import time", "print('ready', flush=True)",
                                  "for i in range(600):", "    print('tick', i, flush=True); time.sleep(0.05)", "@@END")
        self.assertTrue(ok, text)
        self.assertIn('started in the background as id="srv"; it is still running', text)
        self.assertIn("until='ready': matched", text)
        self.assertIn('full log: READ path=".shotgun/out/bg_srv.log"', text)
        self.assertEqual([p["id"] for p in self.bg.summary(self.ws)], ["srv"])
        self.assertTrue(self.bg.summary(self.ws)[0]["running"])
        # the same name can't start twice while it runs
        text, ok = self.run_block('@@PY background=true name="srv"', "print(1)", "@@END")
        self.assertFalse(ok)
        self.assertIn('"srv" is still running', text)
        text, ok = self.run_block('@@OUTPUT id="srv" wait=20 until="tick 5\\b"')
        self.assertTrue(ok, text)
        self.assertIn("matched", text)
        self.assertIn("tick 5", text)
        self.assertNotIn("ready", text.split("new output:")[1])     # only what's new since the last look
        text, _ = self.run_block("@@OUTPUT")
        self.assertIn("srv: running for", text)
        text, ok = self.run_block('@@STOP id="srv"')
        self.assertTrue(ok)
        self.assertIn("stopped. srv: stopped by the AI after", text)
        self.assertFalse(self.bg.summary(self.ws)[0]["running"])
        log, _ = self.run_block('@@READ path=".shotgun/out/bg_srv.log"')
        self.assertIn("ready", log)
        text, ok = self.run_block('@@OUTPUT id="nope"')
        self.assertFalse(ok)
        self.assertIn("known: srv", text)

    def test_ends_by_itself_and_ids(self):
        text, ok = self.run_block("@@PY background=true wait=20", "import sys; print('bye'); sys.exit(3)", "@@END")
        self.assertFalse(ok)        # it ended with an error before the wait was over
        self.assertIn('id="bg1"; it has already ended', text)
        self.assertIn("exited with code 3", text)
        self.assertIn("bye", text)
        text, ok = self.run_block("@@PY background=true wait=20", "print('ok')", "@@END")
        self.assertTrue(ok)
        self.assertIn('id="bg2"', text)
        self.assertIn("RUN Python in the background", core.preview(self.ws, core.parse(
            block("@@PY background=true", "x", "@@END"))[0]))

    def test_limit_and_user_stop(self):
        for i in range(core.BG_MAX):
            _, ok = self.run_block("@@PY background=true wait=0", "import time; time.sleep(60)", "@@END")
            self.assertTrue(ok)
        text, ok = self.run_block("@@PY background=true wait=0", "print(1)", "@@END")
        self.assertFalse(ok)
        self.assertIn("STOP one first", text)
        self.assertTrue(self.bg.stop(self.ws, "bg1"))
        self.assertFalse(self.bg.stop(self.ws, "bg1"))
        text, _ = self.run_block('@@OUTPUT id="bg1"')
        self.assertIn("stopped by the user", text)
        # another workspace sees none of them
        (self.dir / "sub").mkdir()
        other = core.Workspace(self.dir / "sub")
        self.assertEqual(self.bg.summary(other), [])


def make_docx(path, *paras):
    """A minimal .docx that both python-docx and the raw-XML fallback can read."""
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    body = "".join(f"<w:p><w:r><w:t>{t}</w:t></w:r></w:p>" for t in paras)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-'
                   'officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr("_rels/.rels",
                   '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/'
                   'relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/'
                   '2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr("word/document.xml", f'<?xml version="1.0"?><w:document {ns}><w:body>{body}</w:body></w:document>')


class Tier3Tests(Base):
    def test_grep_office(self):
        make_docx(self.dir / "r.docx", "Budget for 2025", "Nothing here")
        make_docx(self.dir / "~$r.docx", "Budget lock file")
        (self.dir / "bad.xlsx").write_bytes(b"not a zip")
        (self.dir / "n.md").write_text("budget in text\n")
        text, ok = self.run_block('@@GREP pattern="budget" i=true')
        self.assertTrue(ok, text)
        self.assertRegex(text, r"r\.docx:1: .*Budget for 2025")
        self.assertIn("n.md:1: budget in text", text)
        self.assertNotIn("lock file", text)
        self.assertIn("READ's text extract", text)
        self.assertIn("couldn't extract text from: bad.xlsx", text)

    def test_parse_move_copy_mkdir(self):
        acts = core.parse(block('@@MOVE path="a.txt" to="b/a.txt"', '@@COPY path="a" to="c" overwrite=true',
                                '@@MKDIR path="x/y"', '@@DIFF'))
        self.assertEqual([a.kind for a in acts], ["MOVE", "COPY", "MKDIR", "DIFF"])
        for bad in ('@@MOVE path="a.txt"', '@@COPY to="b"', "@@MKDIR"):
            with self.assertRaises(core.ParseError, msg=bad):
                core.parse(block(bad))
        self.assertIn("DIFF", core.READ_ONLY)
        self.assertNotIn("MOVE", core.READ_ONLY)

    def test_move_copy_mkdir_and_undo(self):
        (self.dir / "a.txt").write_text("A")
        (self.dir / "d").mkdir()
        (self.dir / "d/f.txt").write_text("F")
        (self.dir / "taken.txt").write_text("T")
        text, ok = self.run_block('@@MOVE path="a.txt" to="new/deep/a2.txt"', '@@COPY path="d" to="d2"',
                                  '@@MKDIR path="e/f"', '@@COPY path="d/f.txt" to="e"')
        self.assertTrue(ok, text)
        self.assertEqual((self.dir / "new/deep/a2.txt").read_text(), "A")
        self.assertFalse((self.dir / "a.txt").exists())
        self.assertEqual((self.dir / "d2/f.txt").read_text(), "F")
        self.assertTrue((self.dir / "e/f").is_dir())
        self.assertEqual((self.dir / "e/f.txt").read_text(), "F")     # into an existing folder
        core.undo_last(self.ws)
        self.assertEqual((self.dir / "a.txt").read_text(), "A")
        for gone in ("new", "d2", "e"):
            self.assertFalse((self.dir / gone).exists(), gone)
        # refusals: existing destination, into itself, outside, the reserved folder
        text, ok = self.run_block('@@MOVE path="d/f.txt" to="taken.txt"')
        self.assertFalse(ok)
        self.assertIn("overwrite=true", text)
        for bad in ('@@COPY path="d" to="d/sub"', '@@MOVE path="d" to="../x"', '@@COPY path="d" to=".shotgun/x"',
                    '@@MKDIR path="taken.txt"'):
            text, ok = self.run_block(bad)
            self.assertFalse(ok, bad)
        text, ok = self.run_block('@@MOVE path="d/f.txt" to="taken.txt" overwrite=true')
        self.assertTrue(ok, text)
        self.assertEqual((self.dir / "taken.txt").read_text(), "F")
        core.undo_last(self.ws)
        self.assertEqual((self.dir / "taken.txt").read_text(), "T")
        self.assertEqual((self.dir / "d/f.txt").read_text(), "F")
        # only the letter case changes
        text, ok = self.run_block('@@MOVE path="taken.txt" to="Taken.TXT"')
        self.assertTrue(ok, text)
        self.assertIn("moved taken.txt to Taken.TXT", text)
        self.assertIn("Taken.TXT", [p.name for p in self.dir.iterdir()])
        core.undo_last(self.ws)
        self.assertIn("taken.txt", [p.name for p in self.dir.iterdir()])

    def test_script_diff(self):
        (self.dir / "a.txt").write_text("one\ntwo\nthree\n")
        make_docx(self.dir / "r.docx", "Old title")
        text, ok = self.run_block(
            '@@EDIT path="a.txt"', "@@OLD", "one", "@@NEW", "ONE", "@@END",
            "@@PY", "from pathlib import Path", "import zipfile",
            "p = Path('a.txt'); p.write_text(p.read_text().replace('three', 'THREE'))",
            "z = zipfile.ZipFile('r.docx'); parts = {n: z.read(n) for n in z.namelist()}; z.close()",
            "parts['word/document.xml'] = parts['word/document.xml'].replace(b'Old title', b'New title')",
            "with zipfile.ZipFile('r.docx', 'w') as z:", "    [z.writestr(n, d) for n, d in parts.items()]",
            "Path('new.bin').write_bytes(b'\\0' * 10)", "@@END")
        self.assertTrue(ok, text)
        script = text[text.index("[2] PY"):]
        self.assertIn("changes in modified files:", script)
        self.assertIn("-three", script)
        self.assertIn("+THREE", script)
        self.assertNotIn("-one", script)            # the EDIT before the script isn't the script's change
        self.assertIn("(text extract)", script)
        self.assertRegex(script, r"\+.*New title")

    def test_diff_from_backups(self):
        (self.dir / "a.txt").write_text("one\n")
        (self.dir / "gone.txt").write_text("bye\n")
        self.ws.mark_chat_start()
        self.run_block('@@EDIT path="a.txt"', "@@OLD", "one", "@@NEW", "uno", "@@END",
                       '@@WRITE path="n/new.md"', "fresh", "@@END", '@@DELETE path="gone.txt"')
        self.run_block("@@PY", "open('a.txt', 'a').write('dos\\n')", "@@END")
        with mock.patch.object(core_git, "in_git_repo", return_value=False):
            text, ok = self.run_block("@@DIFF")
        self.assertTrue(ok, text)
        self.assertIn("since the start of this chat (from Shotgun's backups)", text)
        self.assertIn("modified: a.txt", text)
        self.assertIn("created: n/new.md", text)
        self.assertIn("deleted: gone.txt", text)
        self.assertIn("-one", text)
        self.assertIn("+uno", text)
        self.assertIn("+dos", text)
        self.assertIn("+fresh", text)
        with mock.patch.object(core_git, "in_git_repo", return_value=False):
            text, ok = self.run_block('@@DIFF since=2')
            self.assertNotIn("+uno", text)
            self.assertIn("+dos", text)
            text, ok = self.run_block('@@DIFF path="n"')
            self.assertIn("created: n/new.md", text)
            self.assertNotIn("a.txt", text.split("\n", 2)[1])
        while self.ws._state().get("turn", 0) < self.turn:
            self.ws.next_turn()
        self.ws.mark_chat_start()
        with mock.patch.object(core_git, "in_git_repo", return_value=False):
            text, ok = self.run_block("@@DIFF")
        self.assertIn(": none", text)
        # this turn's own changes, before it ends: an EDIT, and a file a script made
        (self.dir / "b.txt").write_text("x\n")
        with mock.patch.object(core_git, "in_git_repo", return_value=False):
            text, ok = self.run_block('@@EDIT path="b.txt"', "@@OLD", "x", "@@NEW", "y", "@@END",
                                      "@@PY", "open('s.txt', 'w').write('z')", "@@END", "@@DIFF")
            self.assertIn("modified: b.txt", text)
            self.assertIn("created: s.txt", text)
            self.assertIn("+y", text)
            text, ok = self.run_block('@@EDIT path="b.txt"', "@@OLD", "y", "@@NEW", "w", "@@END",
                                      f'@@DIFF since={self.turn + 1}')
            self.assertIn("-y", text)
            self.assertIn("+w", text)


@unittest.skipUnless(shutil.which("git"), "git not installed")
class GitTests(Base):
    def git(self, *args):
        import subprocess
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=self.dir,
                       check=True, capture_output=True)

    def test_no_repo(self):
        with mock.patch.object(core_git, "in_git_repo", return_value=False):
            self.assertEqual(core.git_section(self.ws), "")

    def test_section_and_diff(self):
        self.git("init", "-q", "-b", "main")
        (self.dir / ".gitignore").write_text(".shotgun/\n")
        (self.dir / "a.txt").write_text("one\n")
        make_docx(self.dir / "r.docx", "Old title")
        self.git("add", ".")
        self.git("commit", "-q", "-m", "first commit")
        (self.dir / "a.txt").write_text("two\n")
        make_docx(self.dir / "r.docx", "New title")
        (self.dir / "u.txt").write_text("untracked\n")
        sec = core.git_section(self.ws)
        self.assertIn("Branch: main", sec)
        self.assertIn("M a.txt", sec)
        self.assertIn("?? u.txt", sec)
        self.assertIn("first commit", sec)
        text, ok = self.run_block("@@DIFF")
        self.assertTrue(ok, text)
        self.assertIn("since the last commit (git)", text)
        self.assertIn("modified: a.txt, r.docx", text)
        self.assertIn("created: u.txt", text)
        self.assertIn("+two", text)
        self.assertRegex(text, r"\+.*New title")
        text, ok = self.run_block('@@DIFF since="chat"')
        self.assertIn("from Shotgun's backups", text)
        _, version = core.build_instructions(core.TEMPLATE)
        self.assertIn("## Git", core.build_session_header(self.ws, version))

    def test_empty_repo(self):
        self.git("init", "-q")
        (self.dir / "a.txt").write_text("one\n")
        text, ok = self.run_block("@@DIFF")
        self.assertTrue(ok, text)
        self.assertIn("no commits yet", text)
        self.assertIn("created: a.txt", text)


class OfficeDetectionTests(unittest.TestCase):
    def test_environment_is_checked_once_until_refreshed_or_the_setup_changes(self):
        from shotgun.core import environment as env
        env._cache.update(key=None, text="")
        with mock.patch.object(env, "detect_environment", side_effect=["one", "two", "three"]) as d, \
                mock.patch.object(env, "python_exe", return_value="py"):
            self.assertEqual(core.cached_environment(), "one")
            self.assertEqual(core.cached_environment(), "one")
            self.assertEqual(d.call_count, 1)
            self.assertEqual(core.cached_environment(refresh=True), "two")
            with mock.patch.dict("os.environ", {"PATH": "elsewhere"}):
                self.assertEqual(core.cached_environment(), "three")
        env._cache.update(key=None, text="")

    def test_find_office(self):
        import winreg
        keys = {r"Excel.Application\CLSID", r"Word.Application\CLSID"}

        def open_key(root, sub):
            if sub not in keys:
                raise OSError(sub)
            return winreg.HKEY_CLASSES_ROOT

        def query(root, sub):
            if sub == r"Word.Application\CurVer":
                return "Word.Application.16"
            raise OSError(sub)

        with mock.patch.object(winreg, "OpenKey", open_key), mock.patch.object(winreg, "CloseKey", lambda k: None), \
                mock.patch.object(winreg, "QueryValue", query):
            self.assertEqual(core.find_office(), "Word, Excel (16)")
        keys.clear()
        with mock.patch.object(winreg, "OpenKey", open_key):
            self.assertIsNone(core.find_office())



class RenameTest(unittest.TestCase):
    """The app was called Sidecar: what it left behind still works."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()

    def test_old_clipboard_output_is_not_parsed(self):
        block = "@@ACTIONS\n@@LIST\n@@DONE"
        self.assertTrue(core.looks_like_block(block))
        self.assertFalse(core.looks_like_block("### SIDECAR RESULTS\n" + block))

    def test_old_folder_is_migrated_and_still_undoes(self):
        backup = self.root / ".sidecar" / "snapshots" / "turn0001" / "files" / "a.txt"
        backup.parent.mkdir(parents=True)
        backup.write_text("before", "utf-8")
        (backup.parents[1] / "record.json").write_text(json.dumps(
            {"turn": 1, "saved": {"a.txt": str(backup)}, "prescan": [],
             "had_prescan": False, "full_snapshot": False}), "utf-8")
        (self.root / "a.txt").write_text("after", "utf-8")
        ws = core.Workspace(self.root)
        self.assertFalse((self.root / ".sidecar").exists())
        core.undo_last(ws)
        self.assertEqual((self.root / "a.txt").read_text("utf-8"), "before")

    def test_both_folders_stay_off_limits(self):
        ws = core.Workspace(self.root)
        for path in (".shotgun/state.json", ".sidecar/state.json"):
            with self.assertRaises(core.ActionError):
                ws.resolve(path)

if __name__ == "__main__":
    unittest.main()
