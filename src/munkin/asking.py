"""What the terminal can do. Asked once, before the app takes over the keyboard: later the answer would be read as keys."""
import os
import re
import select
import sys
import termios
import time
import tty
from dataclasses import dataclass

REPLY_SECONDS = 0.5
BACKGROUND = b"\x1b]11;?\x1b\\"
# One pixel that is not shown, and the size of a character
PICTURES = b"\x1b_Gi=31,s=1,v=1,a=q,t=d,f=24;AAAA\x1b\\\x1b[16t"
# Every terminal answers this one, so a terminal that ignores the others does not cost the full wait
LAST = b"\x1b[c"


@dataclass(frozen=True)
class Pictures:
    """The terminal shows pictures (Kitty graphics protocol)."""
    # Width and height of a character in pixels, if the terminal said
    cell: tuple[int, int] | None = None


def may_show_pictures(env: dict[str, str]) -> bool:
    # tmux and screen swallow them, and macOS Terminal prints the question
    return not (env.get("TMUX") or env.get("STY") or env.get("TERM", "").startswith(("tmux", "screen"))
                or env.get("TERM_PROGRAM") == "Apple_Terminal")


def draws_small_blocks(env: dict[str, str]) -> bool:
    """These draw six blocks in a character themselves. Elsewhere the font may not have them."""
    return env.get("TERM_PROGRAM", "").lower() in ("ghostty", "wezterm", "kitty") or env.get("TERM") in ("xterm-kitty", "xterm-ghostty")


def ask() -> str:
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        return ""
    keyboard = sys.stdin.fileno()
    saved = termios.tcgetattr(keyboard)
    reply = ""
    try:
        tty.setcbreak(keyboard)
        os.write(sys.stdout.fileno(), BACKGROUND + (PICTURES if may_show_pictures(dict(os.environ)) else b"") + LAST)
        end = time.monotonic() + REPLY_SECONDS
        while not re.search(r"\x1b\[\?[\d;]*c", reply) and (left := end - time.monotonic()) > 0:
            if select.select([keyboard], [], [], left)[0]:
                reply += os.read(keyboard, 1024).decode(errors="ignore")
    finally:
        termios.tcsetattr(keyboard, termios.TCSAFLUSH, saved)
    return reply


def read(reply: str) -> Pictures | None:
    if "\x1b_Gi=31;OK" not in reply:
        return None
    cell = re.search(r"\x1b\[6;([1-9]\d*);([1-9]\d*)t", reply)
    return Pictures((int(cell[2]), int(cell[1])) if cell else None)
