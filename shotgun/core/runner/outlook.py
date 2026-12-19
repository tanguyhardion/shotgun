"""MAIL, CALENDAR and DRAFT: Outlook (classic) through COM, see core/outlook.py. Reading is read-only
(it doesn't even mark mail as read); DRAFT saves to Drafts and never sends; MAIL save= writes the
attachments into the workspace, backed up like any file change."""
from __future__ import annotations

from datetime import datetime

from .. import outlook
from ..errors import ActionError
from ..text import human_size, truthy
from .base import int_attr

RESPONSE = {2: "tentative", 4: "declined", 5: "not answered"}
BUSY = {0: "free", 3: "out of office", 4: "elsewhere"}
CLASS = {43: "", 46: "report", 53: "meeting request", 54: "meeting cancelled", 55: "meeting accepted",
         56: "meeting declined", 57: "meeting tentative", 26: "appointment"}


def _rows(data: dict) -> list:
    rows = data.get("rows") or []
    return [rows] if isinstance(rows, dict) else rows      # PowerShell's JSON may give one row bare


class OutlookActions:
    def _outlook(self, request: dict) -> dict:
        if not getattr(self.s, "outlook", False):
            raise ActionError(outlook.OFF)
        return outlook.call(request, self.s.powershell, self.ws.root)

    def _ids(self):
        return outlook.Ids(self.ws.meta)

    # ---- MAIL
    def do_mail(self, a, rec):
        if a.attrs.get("id"):
            return self._read_item(a, rec)
        folder, known = outlook.folder_request(a.attrs.get("folder", "inbox"))
        limit = int_attr(a, "limit", 25, lo=1, hi=200)
        flt = outlook.mail_filter(truthy(a.attrs.get("unread", "false")), a.attrs.get("since", ""),
                                  a.attrs.get("from", ""), a.attrs.get("search", ""))
        data = self._outlook({"op": "list", "folder": folder, "known": known, "filter": flt, "limit": limit})
        ids, rows = self._ids(), _rows(data)
        sent = known in (5, 16, 4)          # Sent, Drafts, Outbox: who it's to matters, not who it's from
        out = [f"{data.get('folder', folder)}: {len(rows)} of {data.get('total', len(rows))}"
               + (" matching" if flt else "") + ", newest first. * = unread"]
        for r in rows:
            k = ids.short(r["entry"], data.get("store", ""), r.get("subject", ""))
            who = ("to " + r.get("to", "")) if sent else r.get("from", "")
            kind = CLASS.get(r.get("cls", 43), "")
            extra = "".join([f"  [{r['att']} att]" if r.get("att") else "", f"  [{kind}]" if kind else ""])
            out.append(f"{k}  {r.get('date', '')}  {'*' if r.get('unread') else ' '} {who[:40]}  |  "
                       f"{(r.get('subject') or '(no subject)')[:120]}{extra}")
        ids.save()
        if not rows:
            out.append("(none)")
        elif len(rows) < (data.get("total") or 0):
            out.append(f"(more: limit= up to 200, or narrow it with since=, from=, search=, unread=true)")
        return True, "\n".join(out)

    # ---- CALENDAR
    def do_calendar(self, a, rec):
        if a.attrs.get("id"):
            return self._read_item(a, rec)
        start, end = outlook.calendar_range(a.attrs.get("from", ""), a.attrs.get("to", ""))
        limit = int_attr(a, "limit", 100, lo=1, hi=300)
        data = self._outlook({"op": "calendar", "from": start.isoformat(), "to": end.isoformat(), "limit": limit})
        ids, rows = self._ids(), _rows(data)
        out = [f"Calendar {start:%a %Y-%m-%d %H:%M} to {end:%a %Y-%m-%d %H:%M}: {len(rows)} events"]
        day = None
        for r in rows:
            k = ids.short(r["entry"], data.get("store", ""), r.get("subject", ""))
            try:
                s, e = datetime.fromisoformat(r["start"]), datetime.fromisoformat(r["end"])
            except (KeyError, ValueError):
                continue
            if s.date() != day:
                day = s.date()
                out.append(f"{s:%a %Y-%m-%d}")
            when = "all day" if r.get("allday") else f"{s:%H:%M}-{e:%H:%M}"
            notes = [x for x in (RESPONSE.get(r.get("response")), BUSY.get(r.get("busy")),
                                 "recurring" if r.get("recurring") else "") if x]
            line = f"  {k}  {when}  {(r.get('subject') or '(no subject)')[:100]}"
            if r.get("location"):
                line += f"  @ {r['location'][:60]}"
            if r.get("organizer"):
                line += f"  (by {r['organizer'][:40]})"
            if notes:
                line += f"  [{', '.join(notes)}]"
            out.append(line)
        ids.save()
        if not rows:
            out.append("(nothing)")
        return True, "\n".join(out)

    # ---- one message or event
    def _read_item(self, a, rec):
        ids = self._ids()
        key = a.attrs["id"]
        long = ids.long(key)
        d = self._outlook({"op": "read", "id": long})
        head = [f"id {key}" + (f"  ({d['folder']})" if d.get("folder") else "")]
        if d.get("start"):
            head += [f"Subject: {d.get('subject', '')}", f"When: {d['start']} to {d.get('end', '')}"]
            for label, k in (("Where", "location"), ("Organizer", "organizer"), ("Required", "required"),
                             ("Optional", "optional")):
                if d.get(k):
                    head.append(f"{label}: {d[k]}")
        else:
            sender = d.get("fromname", "") + (f" <{d['from']}>" if d.get("from") and d.get("from") != d.get("fromname") else "")
            for label, v in (("From", sender), ("To", d.get("to")), ("Cc", d.get("cc")), ("Date", d.get("date")),
                             ("Subject", d.get("subject"))):
                if v:
                    head.append(f"{label}: {v}")
        att = d.get("att") or []
        if att:
            head.append("Attachments: " + ", ".join(f"{x['name']} ({human_size(x.get('size', 0))})" for x in att))
        body = outlook.tidy(d.get("body") or "")
        cut = 0
        if not truthy(a.attrs.get("full", "false")):
            body, cut = outlook.new_text(body)
        text = "\n".join(head) + "\n\n" + (body or "(no text)")
        if cut:
            text += f"\n\n[{cut} lines of quoted earlier messages left out: add full=true to see the thread]"
        if a.attrs.get("save"):
            text += "\n\n" + self._save_attachments(a, rec, long, [x["name"] for x in att])
        ids.save()
        return True, text

    def _save_attachments(self, a, rec, long, names) -> str:
        if not names:
            return "No attachments to save."
        folder = self.ws.resolve(a.attrs["save"])
        if folder.exists() and not folder.is_dir():
            raise ActionError(f"save= must be a folder: {a.attrs['save']} is a file")
        targets, seen = [], set()
        for n in names:
            stem, dot, ext = n.rpartition(".")
            name, i = n, 1
            while name.lower() in seen:
                i += 1
                name = f"{stem} ({i}).{ext}" if dot else f"{n} ({i})"
            seen.add(name.lower())
            targets.append(folder / name)
        if not folder.exists():
            rec.save(folder)
            folder.mkdir(parents=True)
        for t in targets:
            rec.save(t)
        self._outlook({"op": "save", "id": long, "paths": [str(t) for t in targets]})
        rels = [self.ws.rel(t) for t in targets]
        self._changed += rels
        return "Saved attachments: " + ", ".join(rels)

    # ---- DRAFT
    def do_draft(self, a, rec):
        at = a.attrs
        refs = [k for k in ("reply_to", "reply_all", "forward") if at.get(k)]
        if len(refs) > 1:
            raise ActionError("give one of reply_to, reply_all or forward")
        if not refs and not at.get("to"):
            raise ActionError('a new mail needs to="..." (or reply_to=, reply_all=, forward= with an id)')
        if refs and refs[0] == "forward" and not at.get("to"):
            raise ActionError('forward needs to="..."')
        if not refs and not at.get("subject"):
            raise ActionError('a new mail needs subject="..."')
        if not a.body.strip():
            raise ActionError("the draft is empty: write its text between @@DRAFT and @@END")
        paths, rels = [], []
        for p in filter(None, (x.strip() for x in at.get("attach", "").split(";"))):
            full = self.ws.resolve(p)
            if not full.is_file():
                raise ActionError(f"attach: no file {p}")
            paths.append(str(full))
            rels.append(self.ws.rel(full))
        ids = self._ids()
        req = {"op": "draft", "to": at.get("to", ""), "cc": at.get("cc", ""), "subject": at.get("subject", ""),
               "text": a.body.strip(), "html": outlook.html_of(a.body), "attach": paths}
        if refs:
            req["reply"] = ids.long(at[refs[0]])
            req["mode"] = {"reply_to": "one", "reply_all": "all", "forward": "forward"}[refs[0]]
        d = self._outlook(req)
        rec.drafts.append({"entry": d["entry"], "store": d.get("store", ""), "subject": d.get("subject", "")})
        k = ids.short(d["entry"], d.get("store", ""), d.get("subject", ""))
        ids.save()
        lines = [f"Saved in Outlook's Drafts, NOT sent (id {k}). The user checks it and sends it from Outlook.",
                 f"To: {d.get('to', '')}"] + ([f"Cc: {d['cc']}"] if d.get("cc") else []) + [f"Subject: {d.get('subject', '')}"]
        if paths:
            lines.append("Attached: " + ", ".join(rels))
        return True, "\n".join(lines)
