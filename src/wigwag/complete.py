"""What `/` and `@` offer while a prompt is typed: skills and commands, agents, folders to run in, and files to mention."""
import os
import re
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from .folders import short_path

MAX_FILES = 200
# Built-in commands that are a prompt. Others, such as /rename, need a session that is open
BUILTIN_PROMPTS = {"init", "code-review", "security-review", "simplify"}


@dataclass(frozen=True)
class Entry:
    name: str
    about: str = ""
    aliases: tuple[str, ...] = ()


@dataclass(frozen=True)
class Catalog:
    """What Claude Code knows in one folder."""
    commands: tuple[Entry, ...] = ()
    agents: tuple[Entry, ...] = ()


class Kind(StrEnum):
    COMMAND = "command"
    AGENT = "agent"
    FOLDER = "folder"
    FILE = "file"


@dataclass(frozen=True)
class Suggestion:
    kind: Kind
    value: str
    label: str
    about: str = ""


@dataclass(frozen=True)
class Token:
    start: int
    text: str


def read_catalog(answer: dict) -> Catalog:
    """From the answer Claude Code gives to `initialize`. Anything unexpected is left out."""
    def entries(key: str) -> tuple[Entry, ...]:
        found = {}
        for item in answer.get(key) or []:
            name = item.get("name", "")
            if not name or name.startswith("_") or item.get("builtin") and name not in BUILTIN_PROMPTS:
                continue
            about = item.get("menuDescription") or item.get("description") or ""
            found.setdefault(name, Entry(name, " ".join(about.split()), tuple(item.get("aliases") or ())))
        return tuple(found.values())
    return Catalog(entries("commands"), entries("agents"))


def token_at(line: str, column: int) -> Token | None:
    """The word with `/` or `@` in front that ends at the cursor."""
    found = re.search(r"(?:^|\s)([/@]\S*)$", line[:column])
    return Token(found.start(1), found[1]) if found else None


def rank(typed: str, entry: Entry) -> int | None:
    """Lower is better, None does not match."""
    typed, name = typed.lower(), entry.name.lower()
    # "plugin:skill" is also found by the name of the skill
    if name.startswith(typed):
        return 0
    if name.split(":")[-1].startswith(typed):
        return 1
    if any(alias.lower().startswith(typed) for alias in entry.aliases):
        return 2
    return 3 if typed in name else None


def best(typed: str, entries: tuple[Entry, ...]) -> list[Entry]:
    ranked = [(found, entry.name.lower(), entry) for entry in entries if (found := rank(typed, entry)) is not None]
    return [entry for _, _, entry in sorted(ranked, key=lambda item: item[:2])]


def repositories_in(folder: str) -> list[str]:
    try:
        with os.scandir(folder) as entries:
            return sorted(e.path for e in entries if e.is_dir() and os.path.exists(os.path.join(e.path, ".git")))
    except OSError:
        return []


def files_in(folder: str, typed: str) -> list[str]:
    """Relative paths that start as typed, folders with a slash at the end."""
    parent, start = os.path.split(typed)
    try:
        with os.scandir(Path(folder) / os.path.expanduser(parent)) as entries:
            found = sorted((not e.is_dir(), e.name) for e in entries
                           if e.name.lower().startswith(start.lower()) and (start.startswith(".") or not e.name.startswith("."))
                           and " " not in e.name)
    except OSError:
        return []
    return [os.path.join(parent, name) + ("" if is_file else "/") for is_file, name in found[:MAX_FILES]]


def suggest(token: Token, catalog: Catalog, folder: str, known: list[str]) -> list[Suggestion]:
    typed = token.text[1:]
    if token.text.startswith("/"):
        return [Suggestion(Kind.COMMAND, e.name, f"/{e.name}", e.about) for e in best(typed, catalog.commands)]
    agents = [Suggestion(Kind.AGENT, e.name, f"@{e.name}", e.about) for e in best(typed, catalog.agents)]
    places = [p for p in dict.fromkeys([*known, *repositories_in(folder)]) if p != folder]
    folders = [Suggestion(Kind.FOLDER, p, f"@{Path(p).name}", short_path(p)) for p in places
               if Path(p).name.lower().startswith(typed.lower())]
    files = [Suggestion(Kind.FILE, f, f"@{f}") for f in files_in(folder, typed)]
    return [*folders, *agents, *files]
