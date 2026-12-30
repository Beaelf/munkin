"""Everything that talks to Claude Code: its commands, and the files it keeps on disk.

The session list and its state come from `claude agents --json`, the supported interface.
Files under the config directory only add detail. They are not a stable interface, so every
read of them may come back empty and nothing else may depend on them.
"""
import json
import os
import re
import subprocess
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from pathlib import Path

from . import complete
from .complete import Catalog

CONFIG_DIR = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
COMMAND_TIMEOUT = 30
# The last message is always near the end; transcripts can be hundreds of MB
TRANSCRIPT_TAIL = 512 * 1024
PULL_LINK = re.compile(r"https://[\w.-]+/[\w./-]+?/(pull|merge_requests)/(\d+)")
QUESTION_DIALOG = "input needed"


class ClaudeError(Exception):
    pass


class Status(StrEnum):
    WAITING = "waiting"
    # Reported as done, but the last message asks something
    MAYBE = "maybe"
    WORKING = "working"
    DONE = "done"
    FAILED = "failed"
    STOPPED = "stopped"


STATUS_OF_STATE = {
    "blocked": Status.WAITING, "working": Status.WORKING, "done": Status.DONE,
    "failed": Status.FAILED, "stopped": Status.STOPPED,
}
# Of a new session, taken from what it is told to do
NAME_LENGTH = 40
NEEDS_ME = (Status.WAITING, Status.MAYBE)


@dataclass(frozen=True)
class Message:
    id: str = ""
    text: str = ""

    @property
    def asks(self) -> bool:
        """Whether the closing lines contain a question. Code blocks are ignored."""
        prose = re.sub(r"```.*?(```|\Z)", "", self.text, flags=re.S)
        closing = [line for line in prose.splitlines() if line.strip()][-3:]
        return any(re.search(r"[?？][\s*_)）」”\"]*$", line) for line in closing)


@dataclass
class Session:
    id: str
    session_id: str
    name: str
    cwd: str
    status: Status
    # Its process is running, so attaching does not have to restart it
    live: bool = False
    waiting_for: str = ""
    since: datetime | None = None
    detail: str = ""
    message: Message = field(default_factory=Message)
    # Directory of the repository; the same for all its worktrees
    project: str = ""
    # Links to the pull requests it opened
    pulls: tuple[str, ...] = ()
    # What it was started with, the agent it runs as, and what it reported at the end
    prompt: str = ""
    agent: str = ""
    result: str = ""
    # A command that runs without Claude. What is typed into it goes to the program
    is_shell: bool = False

    def __post_init__(self) -> None:
        self.project = self.project or self.cwd

    @property
    def needs_me(self) -> bool:
        return self.status in NEEDS_ME


def run(*args: str, cwd: str | None = None) -> str:
    try:
        done = subprocess.run(["claude", *args], cwd=cwd, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, timeout=COMMAND_TIMEOUT)
    except FileNotFoundError as error:
        raise ClaudeError(str(error)) from error
    except subprocess.TimeoutExpired as error:
        raise ClaudeError(f"claude {args[0]}: no answer after {COMMAND_TIMEOUT}s") from error
    if done.returncode:
        raise ClaudeError((done.stderr or done.stdout).strip() or f"claude {args[0]} failed")
    return done.stdout


def read_job(short_id: str) -> dict:
    try:
        job = json.loads((CONFIG_DIR / "jobs" / short_id / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return job if isinstance(job, dict) else {}


def job_pulls(job: dict) -> tuple[str, ...]:
    children = job.get("children")
    links = [c.get("href") for c in children if isinstance(c, dict)] if isinstance(children, list) else []
    return tuple(dict.fromkeys(link for link in links if isinstance(link, str) and PULL_LINK.fullmatch(link)))


def job_agent(job: dict) -> str:
    flags = job.get("respawnFlags")
    flags = flags if isinstance(flags, list) else []
    return next((str(name) for flag, name in zip(flags, flags[1:], strict=False) if flag == "--agent"), "")


def message_text(entry: dict) -> str:
    content = (entry.get("message") or {}).get("content")
    if isinstance(content, str):
        return content
    blocks = content if isinstance(content, list) else []
    return "\n\n".join(b["text"] for b in blocks if isinstance(b, dict) and b.get("type") == "text")


class Transcripts:
    """Last assistant message of each session, re-read only when the file changes."""

    def __init__(self) -> None:
        self.paths: dict[str, Path] = {}
        self.cache: dict[Path, tuple[int, Message]] = {}

    def last_message(self, session_id: str) -> Message:
        path = self.paths.get(session_id) or next((CONFIG_DIR / "projects").glob(f"*/{session_id}.jsonl"), None)
        if not path:
            return Message()
        self.paths[session_id] = path
        try:
            size = path.stat().st_size
            if path not in self.cache or self.cache[path][0] != size:
                self.cache[path] = (size, self.read(path, size))
        except OSError:
            return Message()
        return self.cache[path][1]

    @staticmethod
    def read(path: Path, size: int) -> Message:
        with path.open("rb") as file:
            file.seek(max(0, size - TRANSCRIPT_TAIL))
            lines = file.read().splitlines()
        for line in reversed(lines):
            try:
                entry = json.loads(line)
            except ValueError:
                # The first line of the tail is usually cut in half
                continue
            if not isinstance(entry, dict) or entry.get("isSidechain"):
                continue
            if entry.get("type") == "assistant" and (text := message_text(entry).strip()):
                return Message(str(entry.get("uuid", "")), text)
        return Message()


def parse_time(value: object) -> datetime | None:
    try:
        if isinstance(value, (int, float)):
            return datetime.fromtimestamp(value / 1000).astimezone()
        return datetime.fromisoformat(value).astimezone() if isinstance(value, str) else None
    except (ValueError, OSError, OverflowError):
        return None


def find_project(cwd: str) -> str:
    """The main directory of the repository around a path, or the path itself. The path may be gone, as a removed worktree is."""
    path = Path(cwd)
    if not path.is_absolute():
        return cwd
    for folder in (path, *path.parents):
        if folder == Path.home() and folder != path:
            # Some keep their home directory in git. That does not make everything in it one project
            break
        marker = folder / ".git"
        if marker.is_dir():
            return str(folder)
        try:
            target = marker.read_text(encoding="utf-8")
        except (OSError, ValueError):
            continue
        # A worktree points to <repository>/.git/worktrees/<name>. A submodule points elsewhere and is a project of its own
        found = re.match(r"gitdir: (.+)/worktrees/[^/]+\s*$", target)
        if not found:
            return str(folder)
        repository = Path(os.path.normpath(folder / found[1]))
        return str(repository.parent if repository.name == ".git" else repository)
    return cwd


def list_sessions(transcripts: Transcripts, dismissed: dict[str, str]) -> list[Session]:
    sessions = []
    for item in json.loads(run("agents", "--json", "--all")):
        # Sessions open in another terminal have no short id and cannot be attached
        short_id = item.get("id")
        if not short_id or not re.fullmatch(r"[\w-]+", short_id):
            continue
        job = read_job(short_id)
        is_shell = job.get("template") == "exec"
        session = Session(
            id=short_id, session_id=item.get("sessionId", ""), name=item.get("name") or short_id, cwd=item.get("cwd", ""),
            status=STATUS_OF_STATE.get(item.get("state", ""), Status.STOPPED),
            live=item.get("pid") is not None or is_shell and item.get("state") == "working", is_shell=is_shell,
            waiting_for=item.get("waitingFor") or "",
            since=parse_time(job.get("updatedAt")) or parse_time(item.get("startedAt")),
            detail=str(job.get("needs") or job.get("detail") or ""),
            message=transcripts.last_message(item["sessionId"]) if item.get("sessionId") else Message(),
            project=find_project(item.get("cwd", "")), pulls=job_pulls(job), prompt=str(job.get("intent") or ""), agent=job_agent(job),
            result=str(job["output"].get("result") or "") if isinstance(job.get("output"), dict) else "",
        )
        if session.status == Status.DONE and session.message.asks and dismissed.get(short_id) != session.message.id:
            session.status = Status.MAYBE
        sessions.append(session)
    return sessions


def name_of(prompt: str) -> str:
    return prompt.split("\n")[0][:NAME_LENGTH].strip().lstrip("-")


def read_catalog(folder: str) -> Catalog:
    """Asks Claude Code for its skills and agents in a folder. No prompt is sent, so no model runs and nothing is billed."""
    ask = json.dumps({"type": "control_request", "request_id": "1", "request": {"subtype": "initialize"}})
    # Hooks and servers of the user are for real sessions
    quiet = ["--strict-mcp-config", "--no-session-persistence", "--settings", '{"disableAllHooks":true}']
    try:
        done = subprocess.run(["claude", "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose", *quiet],
                              cwd=folder, input=f"{ask}\n", capture_output=True, text=True, timeout=COMMAND_TIMEOUT)
        answers = [json.loads(line) for line in done.stdout.splitlines() if '"control_response"' in line]
        return complete.read_catalog(answers[0]["response"]["response"])
    except (OSError, subprocess.TimeoutExpired, ValueError, LookupError, AttributeError, TypeError) as error:
        raise ClaudeError(str(error)) from error


def start(prompt: str, cwd: str, model: str = "", permission: str = "", agent: str = "") -> str:
    """Returns the short id of the new session, if Claude Code told it."""
    # A leading dash would be read as an option
    options = [*(["--model", model] if model else []), *(["--permission-mode", permission] if permission else []),
               *(["--agent", agent] if agent else [])]
    told = run("--bg", *options, "-n", name_of(prompt), f" {prompt}" if prompt.startswith("-") else prompt, cwd=cwd)
    return started_id(told)


def start_shell(command: str, name: str, cwd: str) -> str:
    return started_id(run("--bg", "-n", name_of(name), "--exec", f" {command}" if command.startswith("-") else command, cwd=cwd))


def started_id(told: str) -> str:
    found = re.search(r"claude attach ([\w-]+)", told)
    return found[1] if found else ""


def resume(session_id: str, cwd: str) -> str:
    """Puts a conversation back into the list. Nothing is sent, so no model runs. Returns its short id."""
    told = run("--bg", "--resume", session_id, cwd=cwd)
    found = re.search(r"claude attach ([\w-]+)", told)
    return found[1] if found else ""


def open_ids() -> set[str]:
    """Full ids of everything in the list, and of sessions open in other terminals."""
    return {item.get("sessionId", "") for item in json.loads(run("agents", "--json", "--all"))}


def read_version() -> str:
    found = re.match(r"[\d.]+", run("--version"))
    return found[0].strip(".") if found else ""


def stop(short_id: str) -> None:
    run("stop", short_id)


def remove(short_id: str) -> None:
    run("rm", short_id)
