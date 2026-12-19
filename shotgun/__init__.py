"""Shotgun: lets a web-only AI work on local files, Claude Code style.

    core/       the logic, standard library only: parse blocks, run them, undo, build prompts
    app/        the pywebview window and its bridge to the page in ui/
    tk_app.py   the basic Tkinter window, used when pywebview is missing
    resources/  the AI's instructions template and the script injected into the chat window

Run it with `python -m shotgun` (--debug opens the WebView devtools).
"""

# Shown next to the title. Bump it with every change: the last number for a small one, the middle for a
# bigger feature, the first for a huge change (see CLAUDE.md).
__version__ = "0.1.1"
