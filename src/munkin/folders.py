"""Finds the folder someone means while typing."""
import os
from pathlib import Path

from rich.cells import cell_len

MAX_SHOWN = 200


def short_path(path: str) -> str:
    home = os.path.expanduser("~")
    return f"~{path[len(home):]}" if path == home or path.startswith(home + os.sep) else path


def cut_path(path: str, width: int) -> str:
    """Drops leading folders until the path fits on one line; the end is what tells paths apart."""
    parts = path.split(os.sep)
    while cell_len(path) > width and len(parts) > 1:
        parts = parts[1:]
        path = os.sep.join(["…", *parts])
    return path


def is_path(typed: str) -> bool:
    return typed.startswith(("/", "~"))


def full_path(typed: str) -> str:
    """Without a trailing slash; empty if it is not an existing folder."""
    path = os.path.normpath(os.path.expanduser(typed)) if is_path(typed) else ""
    return path if os.path.isdir(path) else ""


def suggest(typed: str, known: list[str]) -> list[str]:
    """Folders on disk for a path, folders used before for anything else."""
    typed = typed.strip()
    if not is_path(typed):
        words = typed.lower().split()
        return [path for path in known if all(word in path.lower() for word in words)][:MAX_SHOWN]
    here = full_path(typed)
    path = Path(os.path.expanduser(typed))
    # "~/work/" lists what is inside, "~/wo" what starts like this
    parent, start = (path, "") if typed.endswith("/") or typed == "~" else (path.parent, path.name)
    try:
        with os.scandir(parent) as entries:
            inside = sorted(e.name for e in entries if e.name.lower().startswith(start.lower())
                            and (start.startswith(".") or not e.name.startswith(".")) and e.is_dir())
    except OSError:
        inside = []
    found = [here] if here else []
    return [*found, *(p for name in inside if (p := str(parent / name)) not in found)][:MAX_SHOWN]
