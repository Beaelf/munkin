"""User settings, and the small amount of state the app remembers between runs."""
import json
import os
import re
import shlex
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

CONFIG_FILE = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "munkin" / "config.toml"
STATE_FILE = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "munkin" / "state.json"

# ABC-123 or #123
DEFAULT_TICKET_PATTERN = r"[A-Z][A-Z0-9]+-\d+|(?<![\w&/])#\d+\b"
# "name" or "plugin:name", with or without the slash
SKILL_PATTERN = re.compile(r"/?([\w.-]+(?::[\w.-]+)?)")


class ConfigError(Exception):
    pass


@dataclass
class Config:
    ticket_pattern: re.Pattern = field(default_factory=lambda: re.compile(DEFAULT_TICKET_PATTERN, re.I))
    # "en", "zh", or empty to follow the system
    language: str = ""
    # "light", "dark", or empty to ask the terminal
    theme: str = ""
    # What the `m` key sends: a text or "/skill"; empty means the built-in text
    restate_prompt: str = ""
    # Looks up how a ticket stands. "{ticket}" is replaced, or the ticket comes last
    ticket_command: str = ""
    # When a session needs me, is done or failed
    notifications: bool = True
    # The effects and the animal at the top left
    animal: bool = True


def split_command(command: str) -> list[str]:
    try:
        return shlex.split(command)
    except ValueError:
        # A quote is missing
        return []


def load_config(path: Path = CONFIG_FILE) -> Config:
    if not path.exists():
        return Config()
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
        config = Config(re.compile(raw.get("ticket_pattern", DEFAULT_TICKET_PATTERN), re.I), raw.get("language", ""), raw.get("theme", ""))
        for name in ("animal", "notifications"):
            setattr(config, name, raw.get(name, True))
            if not isinstance(getattr(config, name), bool):
                raise ConfigError(f"{path}: {name} is true or false")
        config.ticket_command = raw.get("ticket_command", "")
        if not isinstance(config.ticket_command, str) or "ticket_command" in raw and not split_command(config.ticket_command):
            raise ConfigError(f"{path}: ticket_command is a command, such as \"my-ticket {{ticket}}\"")
        if prompt_file := raw.get("restate_prompt_file"):
            config.restate_prompt = (path.parent / Path(prompt_file).expanduser()).read_text(encoding="utf-8")
        if skill := raw.get("restate_skill"):
            if prompt_file:
                raise ConfigError(f"{path}: use restate_skill or restate_prompt_file, not both")
            if not (match := SKILL_PATTERN.fullmatch(skill)):
                raise ConfigError(f"{path}: restate_skill is the name of a skill, such as \"plain-words\"")
            config.restate_prompt = f"/{match[1]}"
    except (OSError, tomllib.TOMLDecodeError, re.error, TypeError) as error:
        raise ConfigError(f"{path}: {error}") from error
    return config


class State:
    """What the app remembers between runs."""

    def __init__(self, path: Path = STATE_FILE) -> None:
        self.path = path
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw = {}
        raw = raw if isinstance(raw, dict) else {}

        def read(key: str, kind: type):
            return raw[key] if isinstance(raw.get(key), kind) else kind()
        # Session id -> the message the user said is not a question
        self.dismissed: dict[str, str] = read("dismissed", dict)
        # Session id -> what it looked like when archived; once that changes the session is shown again
        self.archived: dict[str, str] = read("archived", dict)
        # Session id, short and full -> name of the group it was put into
        self.groups: dict[str, str] = read("groups", dict)
        # Sessions kept at the top, and the order of all of them as moved by hand
        self.pinned: list[str] = [i for i in read("pinned", list) if isinstance(i, str)]
        self.places: list[str] = [i for i in read("places", list) if isinstance(i, str)]
        # Where sessions were started, the latest first
        self.folders: list[str] = read("folders", list)
        self.grouping: str = read("grouping", str)
        self.order: str = read("order", str)
        # Empty for the one of this year
        self.animal: str = read("animal", str)
        # Empty follows the sessions
        self.effect: str = read("effect", str)
        # Names of the last deleted sessions, each with the number of its colour
        gone = [n for n in read("gone", list) if isinstance(n, list) and list(map(type, n)) == [str, int]]
        self.gone: list[tuple[str, int]] = [(name, colour) for name, colour in gone]
        # Ids of folded headers
        self.folded: set[str] = set(read("folded", list))

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {"dismissed": self.dismissed, "archived": self.archived, "groups": self.groups, "folders": self.folders,
                "pinned": self.pinned, "places": self.places,
                "grouping": self.grouping, "order": self.order, "animal": self.animal, "effect": self.effect,
                "gone": self.gone, "folded": sorted(self.folded)}
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(data), encoding="utf-8")
        temporary.replace(self.path)
