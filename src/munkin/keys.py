"""Turns Textual key names back into what a terminal sends."""
from enum import Enum

from textual._ansi_sequences import ANSI_SEQUENCES_KEYS

MODIFIERS = {"shift": 1, "alt": 2, "ctrl": 4, "super": 8}
PLAIN = {"enter": "\r", "tab": "\t", "escape": "\x1b", "backspace": "\x7f"}
SPECIAL = {
    "shift+enter": "\x1b\r", "alt+enter": "\x1b\r", "shift+tab": "\x1b[Z", "alt+backspace": "\x1b\x7f", "ctrl+backspace": "\x1b\x7f",
    "alt+left": "\x1bb", "alt+right": "\x1bf",
}
LETTER = {"up": "A", "down": "B", "right": "C", "left": "D", "home": "H", "end": "F", "f1": "P", "f2": "Q", "f3": "R", "f4": "S"}
NUMBER = {"insert": 2, "delete": 3, "pageup": 5, "pagedown": 6, "f5": 15, "f6": 17, "f7": 18, "f8": 19, "f9": 20, "f10": 21, "f11": 23,
          "f12": 24}


class ExtraKey(Enum):
    ALT_ENTER = "alt+enter"
    ALT_BACKSPACE = "alt+backspace"


def fix_key_names() -> None:
    """Textual reads Option+Enter as Enter, which would send a message instead of starting a new line,
    and Option+Backspace as Ctrl+W, which deletes more than one word."""
    ANSI_SEQUENCES_KEYS["\x1b\r"] = ANSI_SEQUENCES_KEYS["\x1b\n"] = (ExtraKey.ALT_ENTER,)
    ANSI_SEQUENCES_KEYS["\x1b\x7f"] = (ExtraKey.ALT_BACKSPACE,)


def encode_key(key: str, character: str | None) -> str:
    if key in PLAIN:
        return PLAIN[key]
    if key in SPECIAL:
        return SPECIAL[key]
    *names, base = key.split("+")
    held = sum(MODIFIERS.get(name, 0) for name in names)
    if base in LETTER:
        if held:
            return f"\x1b[1;{held + 1}{LETTER[base]}"
        return f"\x1b{'O' if base.startswith('f') else '['}{LETTER[base]}"
    if base in NUMBER:
        return f"\x1b[{NUMBER[base]}{f';{held + 1}' if held else ''}~"
    if base in PLAIN:
        return f"\x1b[{ord(PLAIN[base])};{held + 1}u"
    if held & MODIFIERS["super"]:
        return f"\x1b[{ord(base)};{held + 1}u" if len(base) == 1 else ""
    if held & MODIFIERS["alt"] and len(base) == 1:
        return f"\x1b{base.upper() if held & MODIFIERS['shift'] else base}"
    if character:
        return character
    if held == MODIFIERS["ctrl"] and len(base) == 1 and base.isascii() and base.isalpha():
        return chr(ord(base.lower()) - 96)
    return ""
