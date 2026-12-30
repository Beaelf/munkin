"""Conversations that are no longer in the list. Deleting a session keeps its conversation, and so do others you had before."""
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from . import claude

TAIL = 64 * 1024
# Written by scripts that call Claude Code, not by a person
SCRIPTED = "sdk"


@dataclass(frozen=True)
class Past:
    session_id: str
    name: str
    cwd: str
    project: str
    since: datetime


def read(path: Path) -> Past | None:
    """The end of the file is enough: Claude Code repeats the name and the last prompt there."""
    size = path.stat().st_size
    with path.open("rb") as file:
        file.seek(max(0, size - TAIL))
        lines = file.read().splitlines()
    found: dict[str, str] = {}
    for line in reversed(lines):
        try:
            entry = json.loads(line)
        except ValueError:
            # The first line is usually cut in half
            continue
        if not isinstance(entry, dict):
            continue
        for key in ("customTitle", "agentName", "aiTitle", "lastPrompt", "cwd", "entrypoint"):
            if isinstance(entry.get(key), str):
                found.setdefault(key, entry[key])
    if found.get("entrypoint", "").startswith(SCRIPTED) or not found.get("cwd"):
        return None
    name = next((found[key] for key in ("customTitle", "agentName", "aiTitle", "lastPrompt") if found.get(key, "").strip()), "")
    if not name:
        return None
    since = datetime.fromtimestamp(path.stat().st_mtime).astimezone()
    return Past(path.stem, claude.name_of(name.strip()), found["cwd"], claude.find_project(found["cwd"]), since)


def list_past() -> list[Past]:
    """The latest first, without those in the list or open in another terminal."""
    shown = claude.open_ids()
    found = []
    for path in (claude.CONFIG_DIR / "projects").glob("*/*.jsonl"):
        if path.stem in shown:
            continue
        try:
            past = read(path)
        except OSError:
            continue
        if past:
            found.append(past)
    return sorted(found, key=lambda one: one.since, reverse=True)
