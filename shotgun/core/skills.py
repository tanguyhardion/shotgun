"""The document skills in skills/ (fetched by get_skills.ps1): their list for the prompt, and SKILL."""
from __future__ import annotations

import re

from .constants import ROOT_DIR
from .errors import ActionError

SKILLS_DIR = ROOT_DIR / "skills"
# Skill guides were written for Linux: SKILL's output tells the AI what differs here. Keep it in step
# with prompt_template.md.
WINDOWS_NOTE = (
    "NOTE: skill guides were written for Linux. On this Windows machine: use `python` not `python3`; "
    "Python's zipfile instead of `zip`/`unzip` (repack Office files with the snippet from your Shotgun "
    "instructions, no folder entries); PowerShell instead of bash. scripts/office/soffice.py and "
    "xlsx/scripts/recalc.py do NOT work on Windows (they need Unix sockets): where the guide uses "
    "LibreOffice (recalculate, convert, render to PDF), use Microsoft Office through COM as your Shotgun "
    "instructions describe (LibreOffice only if it's listed under 'This computer' and Office isn't). "
    "Other Python helper scripts (validate.py, merge_runs.py, comment.py, slide_text.py, the pdf form "
    "scripts) work. docx-js / pptxgenjs need Node.js, which you can't install: if it's missing, use "
    "python-docx / python-pptx. Install nothing but pip packages."
)


def list_skills() -> list[str]:
    if not SKILLS_DIR.is_dir():
        return []
    return sorted(d.name.lower() for d in SKILLS_DIR.iterdir() if (d / "SKILL.md").is_file())


def skills_summary() -> str:
    lines = []
    for name in list_skills():
        text = (SKILLS_DIR / name / "SKILL.md").read_text("utf-8", "replace")
        m = re.search(r"^description:\s*(.+)$", text, re.M)
        desc = (m.group(1).strip().strip('"') if m else "")[:220]
        lines.append(f"- {name}: {desc}")
    if not lines:
        return "- (no skills installed; work from the tips above)"
    return "\n".join(lines)


def read_skill(name: str, file: str | None = None):
    """SKILL: (the skill's folder, the file asked for, every file in the folder)."""
    names = list_skills()
    name = name.strip().lower()
    d = (SKILLS_DIR / name).resolve()
    if name not in names or SKILLS_DIR.resolve() not in d.parents:
        raise ActionError(f"no skill named '{name}'. Available: {', '.join(names) or 'none installed'}")
    f = (d / (file or "SKILL.md")).resolve()
    if d not in f.parents or not f.is_file():
        raise ActionError(f"no file {file} in skill {name}")
    files = sorted(p.relative_to(d).as_posix() for p in d.rglob("*")
                   if p.is_file() and "__pycache__" not in p.parts)
    return d, f, files


def file_summary(files: list[str]) -> str:
    """SKILL's file list, short: a schemas folder (dozens of .xsd files the AI never reads) is one entry."""
    out, folders = [], {}
    for f in files:
        parts = f.split("/")
        if "schemas" in parts[:-1]:
            k = "/".join(parts[:parts.index("schemas") + 1]) + "/"
            if k not in folders:
                out.append(k)
            folders[k] = folders.get(k, 0) + 1
        else:
            out.append(f)
    return ", ".join(f"{f} ({folders[f]} schema files)" if f in folders else f for f in out[:80])
