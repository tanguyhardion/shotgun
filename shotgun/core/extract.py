"""Text extracts of Word, Excel, PowerPoint and PDF files, for READ, GREP and diffs. The Office and
PDF libraries are optional: without them, Word and PowerPoint fall back to their raw XML."""
from __future__ import annotations

import importlib.util
import re
import zipfile
from pathlib import Path

from .constants import IMAGE_EXT, LEGACY_EXT
from .errors import ActionError
from .text import read_text_file, xml_unescape


def extract_lines(path: Path):
    """Return (lines, description) for READ."""
    ext = path.suffix.lower()
    if ext in (".docx", ".docm"):
        return _docx_lines(path)
    if ext in (".xlsx", ".xlsm"):
        return _xlsx_lines(path)
    if ext in (".pptx", ".pptm"):
        return _pptx_lines(path)
    if ext == ".pdf":
        return _pdf_lines(path)
    if ext in LEGACY_EXT:
        raise ActionError(f"{ext} is a legacy binary format; convert a copy first: open it in Office "
                          "through COM and SaveAs docx/xlsx/pptx (or LibreOffice: soffice --headless --convert-to)")
    if ext in IMAGE_EXT:
        size = path.stat().st_size
        desc = f"image, {size:,} bytes"
        if importlib.util.find_spec("PIL"):
            from PIL import Image
            with Image.open(path) as im:
                desc += f", {im.width}x{im.height} px, mode {im.mode}"
        raise ActionError(desc + " (Shotgun can't show images to you; ATTACH it to have the user upload it)")
    text, enc, nl = read_text_file(path)
    lines = text.split("\n")
    if len(lines) > 1 and lines[-1] == "":     # the final newline ends the last line, it isn't one more
        lines.pop()
    return lines, f"text ({enc}, {'CRLF' if nl == chr(13) + chr(10) else 'LF'})"


def _zip_xml_text(path: Path, member_re: str, para_tag: str, text_tag: str, label: str):
    lines = []
    with zipfile.ZipFile(path) as z:
        names = sorted((n for n in z.namelist() if re.fullmatch(member_re, n)),
                       key=lambda n: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", n)])
        for n in names:
            xml = z.read(n).decode("utf-8", "replace")
            if label:
                lines.append(f"== {label} {re.search(r'(\d+)', n.split('/')[-1]).group(1)} ==")
            for chunk in re.split(rf"</{para_tag}>", xml):
                t = "".join(re.findall(rf"<{text_tag}(?:\s[^>]*)?>([^<]*)</{text_tag}>", chunk))
                if t.strip():
                    lines.append(xml_unescape(t))
    return lines


def _docx_lines(path):
    if importlib.util.find_spec("docx"):
        try:
            return _docx_lines_lib(path)
        except Exception as e:
            lines = _zip_xml_text(path, r"word/document\.xml", "w:p", "w:t", "")
            return lines, f"Word text extract from raw XML (python-docx couldn't open it: {e}; read-only view)"
    return (_zip_xml_text(path, r"word/document\.xml", "w:p", "w:t", ""),
            "Word text extract from raw XML (python-docx not installed; read-only view)")


def _docx_lines_lib(path):
    import docx
    d = docx.Document(str(path))
    lines = []
    for i, p in enumerate(d.paragraphs):
        if p.text.strip():
            lines.append(f"[p{i} {p.style.name}] {p.text}")
    for ti, t in enumerate(d.tables):
        lines.append(f"== table {ti} ({len(t.rows)}x{len(t.columns)}) ==")
        for ri, row in enumerate(t.rows):
            lines.append(f"[t{ti} r{ri}] " + " | ".join(c.text.replace("\n", " / ") for c in row.cells))
    return lines, "Word text extract via python-docx (read-only view; [pN] = doc.paragraphs[N])"


def _xlsx_lines(path):
    if not importlib.util.find_spec("openpyxl"):
        return (["(openpyxl is not installed: pip install openpyxl)"]
                + _zip_xml_text(path, r"xl/sharedStrings\.xml", "si", "t", ""),
                "Excel: shared strings only, openpyxl missing")
    import openpyxl
    wf = openpyxl.load_workbook(str(path), read_only=True)
    wv = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
    lines = []
    for name in wf.sheetnames:
        sf, sv = wf[name], wv[name]
        lines.append(f"== sheet '{name}' (dims {sf.calculate_dimension()}) ==")
        for rf, rv in zip(sf.iter_rows(), sv.iter_rows()):
            cells = []
            for cf, cv in zip(rf, rv):
                if cf.value is None or not hasattr(cf, "coordinate"):
                    continue
                if isinstance(cf.value, str) and cf.value.startswith("="):
                    shown = "not calculated yet" if cv.value is None else f"={cv.value}"
                    cells.append(f"{cf.coordinate}: {cf.value} [{shown}]")
                else:
                    cells.append(f"{cf.coordinate}: {cf.value}")
            if cells:
                lines.append("  ".join(cells))
    wf.close()
    wv.close()
    return lines, "Excel extract via openpyxl (read-only view; formulas shown with [=cached value])"


def _pptx_lines(path):
    if importlib.util.find_spec("pptx"):
        try:
            return _pptx_lines_lib(path)
        except Exception as e:
            lines = _zip_xml_text(path, r"ppt/slides/slide\d+\.xml", "a:p", "a:t", "slide")
            return lines, f"PowerPoint text extract from raw XML (python-pptx couldn't open it: {e}; read-only view)"
    return (_zip_xml_text(path, r"ppt/slides/slide\d+\.xml", "a:p", "a:t", "slide"),
            "PowerPoint text extract from raw XML (python-pptx not installed; read-only view)")


def _pptx_lines_lib(path):
    import pptx
    prs = pptx.Presentation(str(path))
    lines = []
    for si, s in enumerate(prs.slides, 1):
        lines.append(f"== slide {si} (layout: {s.slide_layout.name}) ==")
        for sh in s.shapes:
            if sh.has_text_frame and sh.text_frame.text.strip():
                lines.append(f"[{sh.name}] " + sh.text_frame.text.replace("\n", " / "))
            elif getattr(sh, "has_table", False) and sh.has_table:
                for r in sh.table.rows:
                    lines.append(f"[{sh.name} table] " + " | ".join(c.text for c in r.cells))
            else:
                lines.append(f"[{sh.name}] ({sh.shape_type})")
        if s.has_notes_slide and s.notes_slide.notes_text_frame.text.strip():
            lines.append("notes: " + s.notes_slide.notes_text_frame.text.replace("\n", " / "))
    return lines, "PowerPoint extract via python-pptx (read-only view)"


def _pdf_lines(path):
    for mod in ("pdfplumber", "fitz", "pypdf"):
        if not importlib.util.find_spec(mod):
            continue
        lines = []
        if mod == "pdfplumber":
            import pdfplumber
            with pdfplumber.open(str(path)) as pdf:
                pages = [(p.extract_text() or "") for p in pdf.pages]
        elif mod == "fitz":
            import fitz
            with fitz.open(str(path)) as doc:
                pages = [p.get_text() for p in doc]
        else:
            import pypdf
            pages = [(p.extract_text() or "") for p in pypdf.PdfReader(str(path)).pages]
        for n, t in enumerate(pages, 1):
            lines.append(f"== page {n} ==")
            lines.extend(l for l in t.splitlines() if l.strip())
        return lines, f"PDF text extract via {mod} ({len(pages)} pages; read-only view)"
    raise ActionError("no PDF library installed (pip install pypdf or pdfplumber)")
