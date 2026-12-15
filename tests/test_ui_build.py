"""ui/ is the committed build of web/: this fails when web/ changed and nobody rebuilt it.
Fix: cd web; npm ci; npm run build. Then commit web/ and ui/ together."""
import hashlib
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
# What the page is built from. Keep in step with SOURCES in web/vite.config.ts.
SOURCES = ["index.html", "package.json", "package-lock.json", "tsconfig.json", "vite.config.ts", "src", "public"]


def source_hash() -> str:
    """The same hash as sourceHash() in web/vite.config.ts."""
    files = []
    for s in SOURCES:
        p = WEB / s
        files += [f for f in p.rglob("*") if f.is_file()] if p.is_dir() else [p]
    h = hashlib.sha256()
    for rel in sorted(f.relative_to(WEB).as_posix() for f in files):
        h.update(rel.encode("utf-8") + b"\0")
        h.update((WEB / rel).read_bytes().replace(b"\r\n", b"\n"))
        h.update(b"\0")
    return h.hexdigest()


class UiBuildTest(unittest.TestCase):
    def test_ui_is_built_from_the_current_sources(self):
        stamp = ROOT / "ui" / "build.json"
        self.assertTrue(stamp.is_file(), "ui/build.json is missing: rebuild the page (cd web; npm run build)")
        built = json.loads(stamp.read_text("utf-8"))["source"]
        self.assertEqual(built, source_hash(), "ui/ is older than web/: rebuild it (cd web; npm ci; npm run build)")


if __name__ == "__main__":
    unittest.main()
