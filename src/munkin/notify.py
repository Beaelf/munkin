"""Notifications of the system, for when you look at another window.

A terminal that can show them is asked first: a click then leads back to this window. Otherwise the system is.
"""
import os
import re
import shutil
import subprocess
import sys

TITLE = "munkin"
MAX_LENGTH = 200
SCRIPT = ("on run argv", "display notification (item 2 of argv) with title (item 1 of argv)", "end run")


def clean(text: str) -> str:
    """One line, and nothing a terminal could take for a command."""
    text = " ".join(re.sub(r"[\x00-\x1f\x7f-\x9f]+", " ", text).split())
    return text if len(text) <= MAX_LENGTH else f"{text[:MAX_LENGTH - 1]}…"


def sequence(title: str, body: str, env: dict[str, str]) -> str:
    """What makes the terminal show it, or nothing if it is not known to."""
    title, body, program = clean(title), clean(body), env.get("TERM_PROGRAM", "").lower()
    if env.get("TMUX") or env.get("STY"):
        # They swallow it
        return ""
    if "kitty" in env.get("TERM", "") and "ghostty" not in program:
        return f"\x1b]99;i=1:d=0;{title}\x1b\\\x1b]99;i=1:d=1:p=body;{body}\x1b\\"
    if program in ("ghostty", "wezterm"):
        return f"\x1b]777;notify;{title.replace(';', ',')};{body}\x1b\\"
    if program == "iterm.app":
        return f"\x1b]9;{title}: {body}\x07"
    return ""


def show_with_system(title: str, body: str) -> None:
    title, body = clean(title), clean(body)
    if sys.platform == "darwin":
        # As arguments, so that nothing in a name is run as a script. A leading space, as a dash would be read as an option
        command = ["osascript", *(part for line in SCRIPT for part in ("-e", line)), f" {title}", f" {body}"]
    elif shutil.which("notify-send"):
        command = ["notify-send", "--app-name", TITLE, "--", title, body]
    else:
        return
    try:
        subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        pass


def terminal_sequence(title: str, body: str) -> str:
    return sequence(title, body, dict(os.environ))
