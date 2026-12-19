"""Outlook (classic) through COM, for MAIL, CALENDAR and DRAFT: read mail and the calendar, save drafts.
Nothing here sends: the script has no Send call, and DRAFT only saves to Drafts.

Shotgun runs a fixed PowerShell script (no pywin32 needed), passing the request as base64 JSON and
reading the answer as base64 JSON, so neither quoting nor the console's encoding can mangle them.
Outlook's ids (EntryID, ~140 hex characters) are shortened to 8 characters for the chat; the map back
is kept in .shotgun/outlook_ids.json."""
from __future__ import annotations

import base64
import hashlib
import json
import re
from datetime import date, datetime, timedelta, timezone

from .errors import ActionError
from .process import run_process

IDS_FILE = "outlook_ids.json"
IDS_KEEP = 3000
TIMEOUT = 90
OFF = ("Outlook is turned off in Shotgun. Tell the user that reading mail and the calendar and saving "
       "drafts need Settings > Outlook turned on in Shotgun, and don't try to reach Outlook through PS or PY.")

FOLDERS = {"inbox": 6, "sent": 5, "drafts": 16, "deleted": 3, "outbox": 4, "junk": 23, "calendar": 9}

SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$req = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('__REQ__')) | ConvertFrom-Json
function Out-Answer($o) { [Console]::Out.Write([Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes(($o | ConvertTo-Json -Depth 6 -Compress)))) }
function P($o, $n) { try { $v = $o.$n; if ($null -eq $v) { '' } else { $v } } catch { '' } }
function D($v) { try { if ($v -and $v.Year -lt 4000) { $v.ToString('yyyy-MM-dd HH:mm') } else { '' } } catch { '' } }
function Get-Item2($id) { if ($id.store) { $ns.GetItemFromID($id.entry, $id.store) } else { $ns.GetItemFromID($id.entry) } }
try {
  try { $ol = New-Object -ComObject Outlook.Application }
  catch { Out-Answer @{ error = 'Outlook (classic) is not reachable through COM on this PC. The new Outlook has no COM interface: the user needs classic Outlook installed and set up.' }; exit }
  $ns = $ol.GetNamespace('MAPI')
  switch ($req.op) {
    'list' {
      $parts = @($req.folder -split '/' | Where-Object { $_ })
      if ($req.known) { $f = $ns.GetDefaultFolder([int]$req.known); $parts = @($parts | Select-Object -Skip 1) }
      else { $f = $ns.GetDefaultFolder(6).Parent }
      foreach ($p in $parts) {
        $next = $null
        foreach ($c in $f.Folders) { if ($c.Name -ieq $p) { $next = $c; break } }
        if (-not $next) { Out-Answer @{ error = "no folder '$p' in '$($f.FolderPath)'"; folders = @($f.Folders | ForEach-Object { $_.Name }) }; exit }
        $f = $next
      }
      $items = $f.Items
      if ($req.filter) { $items = $items.Restrict($req.filter) }
      $items.Sort('[ReceivedTime]', $true)
      $rows = @(); $it = $items.GetFirst()
      while ($it -and $rows.Count -lt [int]$req.limit) {
        $rows += @{ entry = (P $it 'EntryID'); date = (D (P $it 'ReceivedTime')); from = (P $it 'SenderName'); to = (P $it 'To');
                    subject = (P $it 'Subject'); unread = [bool](P $it 'UnRead'); att = $(try { [int]$it.Attachments.Count } catch { 0 });
                    cls = [int](P $it 'Class') }
        $it = $items.GetNext()
      }
      Out-Answer @{ folder = $f.FolderPath; store = $f.StoreID; total = $items.Count; rows = $rows }
    }
    'calendar' {
      $f = $ns.GetDefaultFolder(9)
      $items = $f.Items; $items.Sort('[Start]'); $items.IncludeRecurrences = $true
      $from = [datetime]$req.from; $to = [datetime]$req.to
      $items = $items.Restrict("[Start] < '" + $to.ToString('g') + "' AND [End] > '" + $from.ToString('g') + "'")
      $rows = @(); $n = 0; $it = $items.GetFirst()
      while ($it -and $n -lt 1000 -and $rows.Count -lt [int]$req.limit) {
        $n++
        if ($it.Start -lt $to -and $it.End -gt $from) {
          $rows += @{ entry = (P $it 'EntryID'); start = (D $it.Start); end = (D $it.End); subject = (P $it 'Subject');
                      location = (P $it 'Location'); organizer = (P $it 'Organizer'); allday = [bool](P $it 'AllDayEvent');
                      busy = [int](P $it 'BusyStatus'); recurring = [bool](P $it 'IsRecurring'); response = [int](P $it 'ResponseStatus') }
        }
        $it = $items.GetNext()
      }
      Out-Answer @{ store = $f.StoreID; rows = $rows }
    }
    'read' {
      $it = Get-Item2 $req.id
      $att = @(); foreach ($a in $it.Attachments) { $att += @{ name = (P $a 'FileName'); size = [int](P $a 'Size') } }
      $from = P $it 'SenderEmailAddress'
      try { if ($it.SenderEmailType -eq 'EX') { $from = $it.Sender.GetExchangeUser().PrimarySmtpAddress } } catch { }
      Out-Answer @{ cls = [int](P $it 'Class'); subject = (P $it 'Subject'); fromname = (P $it 'SenderName'); from = $from;
                    to = (P $it 'To'); cc = (P $it 'CC'); date = (D (P $it 'ReceivedTime')); body = (P $it 'Body');
                    start = (D (P $it 'Start')); end = (D (P $it 'End')); location = (P $it 'Location'); organizer = (P $it 'Organizer');
                    required = (P $it 'RequiredAttendees'); optional = (P $it 'OptionalAttendees'); att = $att;
                    folder = (P (P $it 'Parent') 'FolderPath') }
    }
    'save' {
      $it = Get-Item2 $req.id; $i = 0
      foreach ($a in $it.Attachments) { if ($i -lt @($req.paths).Count) { $a.SaveAsFile(@($req.paths)[$i]) }; $i++ }
      Out-Answer @{ saved = $i }
    }
    'draft' {
      if ($req.reply) {
        $orig = Get-Item2 $req.reply
        if ($req.mode -eq 'all') { $m = $orig.ReplyAll() } elseif ($req.mode -eq 'forward') { $m = $orig.Forward() } else { $m = $orig.Reply() }
      } else { $m = $ol.CreateItem(0) }
      if ($req.to) { if ($m.To) { $m.To = $m.To + '; ' + $req.to } else { $m.To = $req.to } }
      if ($req.cc) { if ($m.CC) { $m.CC = $m.CC + '; ' + $req.cc } else { $m.CC = $req.cc } }
      if ($req.subject) { $m.Subject = $req.subject }
      if ($m.BodyFormat -eq 2 -and $m.HTMLBody) {
        $h = $m.HTMLBody; $i = $h.IndexOf('>', [Math]::Max(0, $h.IndexOf('<body', [StringComparison]::OrdinalIgnoreCase))) + 1
        if ($i -le 0) { $i = 0 }
        $m.HTMLBody = $h.Substring(0, $i) + $req.html + $h.Substring($i)
      } elseif ($m.Body) { $m.Body = $req.text + "`r`n`r`n" + $m.Body }
      else { $m.Body = $req.text }
      foreach ($p in @($req.attach)) { if ($p) { [void]$m.Attachments.Add($p) } }
      $m.Save()
      Out-Answer @{ entry = $m.EntryID; store = $m.Parent.StoreID; to = (P $m 'To'); cc = (P $m 'CC'); subject = (P $m 'Subject') }
    }
    'delete' {
      $gone = @()
      foreach ($id in @($req.ids)) {
        try { $it = Get-Item2 $id; if ($it.Sent) { $gone += @{ subject = $it.Subject; error = 'it was sent' } } else { $s = $it.Subject; $it.Delete(); $gone += @{ subject = $s } } }
        catch { $gone += @{ subject = $id.subject; error = 'not found: it was sent, moved or deleted already' } }
      }
      Out-Answer @{ done = $gone }
    }
  }
} catch { Out-Answer @{ error = $_.Exception.Message } }
"""


def call(request: dict, powershell: str = "powershell", cwd=".", timeout: int = TIMEOUT) -> dict:
    """Runs one request through Outlook and answers its JSON; raises ActionError for anything that goes wrong."""
    req = base64.b64encode(json.dumps(request).encode("utf-8")).decode()
    script = SCRIPT.replace("__REQ__", req)
    cmd = [powershell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand",
           base64.b64encode(script.encode("utf-16-le")).decode()]
    try:
        code, out, err, _, timed_out = run_process(cmd, cwd, timeout)
    except OSError as e:
        raise ActionError(f"couldn't start {powershell} to reach Outlook: {e}")
    if timed_out:
        raise ActionError(f"Outlook didn't answer within {timeout}s (it may be showing a dialog, or still "
                          "starting: ask the user to open Outlook and try again)")
    try:
        data = json.loads(base64.b64decode(out.strip()).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise ActionError("Outlook gave no answer" + (f": {err.strip()[:500]}" if err.strip() else ""))
    if isinstance(data, dict) and data.get("error"):
        more = f" (folders there: {', '.join(data['folders'])})" if data.get("folders") else ""
        raise ActionError(f"Outlook: {data['error']}{more}")
    return data


# ---- short ids
class Ids:
    """Short ids (8 hex characters) for Outlook's long ones, kept per workspace."""

    def __init__(self, meta):
        self.path = meta / IDS_FILE
        try:
            self.map = json.loads(self.path.read_text("utf-8"))
        except (OSError, ValueError):
            self.map = {}

    def short(self, entry: str, store: str = "", subject: str = "") -> str:
        k = hashlib.sha1(entry.encode()).hexdigest()[:8]
        self.map.pop(k, None)               # most recently used last, so the oldest are dropped first
        self.map[k] = {"entry": entry, "store": store, "subject": subject[:80]}
        return k

    def long(self, short: str) -> dict:
        v = self.map.get(short.strip().lower())
        if not v:
            raise ActionError(f"no message or event with id {short}: use an id from an earlier MAIL or CALENDAR result")
        return v

    def save(self):
        items = list(self.map.items())[-IDS_KEEP:]
        try:
            self.path.write_text(json.dumps(dict(items)), "utf-8")
        except OSError:
            pass


# ---- requests from the action's attributes
def _local_day(s: str, what: str) -> datetime:
    s = s.strip().lower()
    today = date.today()
    if s == "today":
        d = today
    elif s == "tomorrow":
        d = today + timedelta(days=1)
    elif s == "yesterday":
        d = today - timedelta(days=1)
    elif m := re.fullmatch(r"([+-]?\d+)d", s):
        d = today + timedelta(days=int(m.group(1)))
    else:
        try:
            return datetime.fromisoformat(s)
        except ValueError:
            raise ActionError(f'{what} must be a date: 2026-12-01, "2026-12-01 14:00", today, tomorrow, or a '
                              'number of days from today like -7d or 14d')
    return datetime(d.year, d.month, d.day)


def mail_filter(unread=False, since="", sender="", search="") -> str:
    """A DASL filter for Items.Restrict (works whatever the PC's language, unlike Outlook's Jet syntax)."""
    q = lambda s: s.replace("'", "''").replace("%", "")
    parts = []
    if unread:
        parts.append('"urn:schemas:httpmail:read" = 0')
    if since:
        s = since.strip().lower()
        d = _local_day("-" + s if re.fullmatch(r"\d+d", s) else s, "since")     # since=7d: the last 7 days
        utc = d.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M")
        parts.append(f'"urn:schemas:httpmail:datereceived" >= \'{utc}\'')
    if sender:
        s = q(sender)
        parts.append(f'("urn:schemas:httpmail:fromname" LIKE \'%{s}%\' OR '
                     f'"urn:schemas:httpmail:fromemail" LIKE \'%{s}%\')')
    if search:
        s = q(search)
        parts.append(f'("urn:schemas:httpmail:subject" LIKE \'%{s}%\' OR '
                     f'"urn:schemas:httpmail:textdescription" LIKE \'%{s}%\')')
    return "@SQL=" + " AND ".join(parts) if parts else ""


def folder_request(folder: str) -> tuple[str, int]:
    """'inbox', 'Inbox/Projects', 'sent'... -> (path, the default folder's number or 0)."""
    folder = (folder or "inbox").replace("\\", "/").strip("/ ")
    first = folder.split("/", 1)[0].lower()
    return folder, FOLDERS.get(first, 0)


def calendar_range(start: str, end: str) -> tuple[datetime, datetime]:
    """from/to -> local times; a `to` without a time takes in that whole day."""
    a = _local_day(start or "today", "from")
    b = _local_day(end, "to") if end else a + timedelta(days=7)
    if end and (b.hour, b.minute, b.second) == (0, 0, 0):
        b += timedelta(days=1)
    if b <= a:
        raise ActionError("to must be after from")
    if (b - a).days > 92:
        raise ActionError("at most 92 days at once")
    return a, b


# ---- reading a message for the chat: the new text only
QUOTE_START = re.compile(
    r"^\s*(?:-{2,}\s*(?:Original Message|Message d'origine|Ursprüngliche Nachricht|Mensaje original)\s*-{2,}"
    r"|_{10,}"
    r"|(?:From|De|Von|Da)\s*:.+"            # an Outlook header block: From:/Sent: (De :/Envoyé :...)
    r"|On .{5,200} wrote:"
    r"|Le .{5,200} a écrit\s*:)\s*$", re.I)
HEADER_NEXT = re.compile(r"^\s*(?:Sent|Envoyé|Gesendet|Inviato|Enviado|Date|To|À)\s*:", re.I)


def new_text(body: str) -> tuple[str, int]:
    """The message's own text, without the quoted thread under it: (text, lines cut)."""
    lines = body.replace("\r\n", "\n").split("\n")
    for i, l in enumerate(lines):
        if i == 0:
            continue
        if QUOTE_START.match(l):
            if re.match(r"^\s*(?:From|De|Von|Da)\s*:", l, re.I):
                nxt = next((x for x in lines[i + 1:i + 4] if x.strip()), "")
                if not HEADER_NEXT.match(nxt):
                    continue
            rest = len(lines) - i
            return "\n".join(lines[:i]).rstrip(), rest
        if l.startswith(">") and all(x.startswith(">") or not x.strip() for x in lines[i:]):
            return "\n".join(lines[:i]).rstrip(), len(lines) - i
    return body.rstrip(), 0


def tidy(text: str) -> str:
    """Outlook's plain text has runs of blank lines and trailing spaces: squeeze them for the chat."""
    text = re.sub(r"[ \t\u00a0]+\n", "\n", text.replace("\r\n", "\n"))
    text = re.sub(r"<(?:https?|mailto):[^>\s]{40,}>", "<link>", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def html_of(text: str) -> str:
    """The AI's plain text as HTML paragraphs, to go above a reply's quoted thread."""
    import html
    paras = [p for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]
    return "".join("<p>" + html.escape(p).replace("\n", "<br>") + "</p>" for p in paras) + "<p></p>"
