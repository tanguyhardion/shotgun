"""Getting Shotgun's answer back to the AI: focus back to the chat, paste (and send) the results,
and the pictures ATTACH puts in the chat before them."""
from __future__ import annotations

import re
import subprocess
import threading
import time
from pathlib import Path

from .clipboard import digest, picture_data
from .config import BACK, MIME, PICTURE_MAX, PICTURES_PER_TURN


def same_tab(before: str, now: str) -> bool:
    """Whether a browser window's title is still the one it had when the block was copied. A count of
    unread messages or a dot in front ("(2) Chat") doesn't make it another tab."""
    def plain(t):
        return re.sub(r"^(\(\d+\)|[●•*])\s*", "", t or "").strip().lower()
    return plain(before) == plain(now)


class Delivery:
    """Api mixin: handing results back to the chat."""

    def _paste_wait(self) -> float:
        """Seconds to let the page take a paste before Enter: a big result takes a rich editor a while."""
        return 0.25 + min(len(self._out or ""), 80_000) / 20_000

    def _attention(self):
        """Something needs the user here: take the keyboard (so Ctrl+Enter works at once), unless they're
        typing somewhere else: their keystrokes would land here."""
        w = self._window
        if not w:
            return
        calm = self._focus.wait_idle()
        if not (calm and self._hwnd and self._focus.activate(self._hwnd)):
            try:    # no focus (they're typing, or Windows refused it): at least show the window above the others
                w.restore()
                w.on_top = True
                threading.Timer(0.4, lambda: setattr(w, "on_top", False)).start()
            except Exception:
                pass
        self._beep()

    def _hand_back(self):
        """Shotgun's answer is on the clipboard: go back to the chat the block came from, ready
        for Ctrl+V. Without one (block pasted into Shotgun), come forward instead."""
        if self._via_chat:
            self._via_chat = False
            if self._chat_reply():
                return
        target, self._return_to = self._return_to, 0
        title, self._return_title = self._return_title, ""
        if target and not self._focus.wait_idle():
            # they're typing somewhere else: don't take the keyboard or type for them
            self._status("Results are on the clipboard. You were typing, so Shotgun didn't switch: go back to the "
                         "chat and press Ctrl+V.", "idle")
            self._beep()
            return
        if not (target and self._focus.activate(target)):
            self._attention()
            return
        back = self._back()
        self._block = (self._block[0], time.monotonic())
        time.sleep(0.15)                           # the chat window settles after taking focus
        now = self._focus.title(target)
        if title and not same_tab(title, now):
            # another tab is showing: typing here would go into whatever page it is
            self._status("Results are on the clipboard. The browser is on another tab than the chat "
                         f"(\u201c{title[:40]}\u201d), so Shotgun typed nothing: go to the chat and press Ctrl+V.", "idle")
            self._beep()
            return
        # Copying the block moved the keyboard to the chat's copy button: put it back in the message
        # box, so Ctrl+V works (and Enter can't press that button again).
        if self._focus.current() == target and self._composer.focus(target) is False:
            if back != BACK[0]:
                self._status("Results are on the clipboard. Click the chat's message box and press Ctrl+V.", "idle")
        elif back != BACK[0] and self._focus.current() == target:   # never type into a window the user switched to
            ctrl_v, enter = (0x11, 0x56), (0x0D,)
            wait = self._paste_wait()
            if self._paste_pictures():
                self._focus.keys(ctrl_v)
                if back == "send":
                    time.sleep(2.5 + wait - 0.25)  # the pictures upload, and the text goes in, before Send works
                    if self._focus.current() == target:
                        self._focus.keys(enter)
            elif back == "send":
                self._focus.keys(ctrl_v, pause=wait)
                self._focus.keys(enter)
            else:
                self._focus.keys(ctrl_v)
        self._beep()

    def _attach(self, path: Path) -> str:
        """ATTACH: an image goes into the chat with the results (pasted before them); any other file,
        or a picture Shotgun can't paste, is shown in Explorer for the user to upload."""
        rel = self._ws.rel(path)
        ext = path.suffix.lower()
        chat = self._chat is not None and self._via_chat
        if ext in MIME and path.stat().st_size <= PICTURE_MAX and (chat or picture_data(path)):
            if path in self._pictures:
                return f"the picture {rel} is already going into the chat with these results"
            if len(self._pictures) >= PICTURES_PER_TURN:
                return (f"NOT attached: the chat takes at most {PICTURES_PER_TURN} pictures per message and this "
                        f"turn already has {PICTURES_PER_TURN}. ATTACH {rel} again in your next message.")
            self._pictures.append(path)
            return (f"the picture {rel} goes into the chat with these results; if you don't see it, the user "
                    "couldn't paste it (they can upload it themselves)")
        subprocess.Popen(["explorer", "/select,", str(path)])
        return f"showed {rel} to the user in Explorer, to upload to the chat; wait for the upload"

    def copy_picture(self, path: str) -> bool:
        """The Results view's Copy picture button: an attached image onto the clipboard."""
        p = Path(path)
        if not self._ws or self._ws.root not in p.parents:
            return False
        data = picture_data(p)
        if data and self._clip.set_picture(*data):
            self._status("Picture copied: paste it into the chat with Ctrl+V.", "ok")
            return True
        self._status("Couldn't put that picture on the clipboard: upload it from Explorer.", "error")
        subprocess.Popen(["explorer", "/select,", str(p)])
        return False

    def _paste_pictures(self) -> bool:
        """Paste the turn's pictures into the focused message box, then put the results back on the
        clipboard. True if any went in."""
        n = 0
        for p in self._pictures:
            data = picture_data(p)
            if data and self._clip.set_picture(*data):
                self._focus.keys((0x11, 0x56))
                time.sleep(0.8)                    # the page reads the clipboard before it changes again
                n += 1
        if self._pictures:
            self._clip.set(self._out)
            self._last_clip = digest(self._out)
        return n > 0
