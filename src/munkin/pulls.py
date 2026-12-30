"""Pull requests a session opened: which ones comes from Claude Code, how they stand from the `gh` command."""
import json
import subprocess
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from .claude import PULL_LINK, parse_time

FIELDS = "title,state,isDraft,reviewDecision,statusCheckRollup,mergedAt"
TIMEOUT = 20
FAILED = {"FAILURE", "ERROR", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED", "STARTUP_FAILURE"}
PASSED = {"SUCCESS", "NEUTRAL", "SKIPPED"}


class PullState(StrEnum):
    # What needs me first
    FAILED = "failed"
    READY = "ready"
    PENDING = "pending"
    UNKNOWN = "unknown"
    DRAFT = "draft"
    CLOSED = "closed"
    MERGED = "merged"


OVER = (PullState.CLOSED, PullState.MERGED)
MARKS = {PullState.FAILED: " ✗", PullState.READY: " ✓", PullState.PENDING: " …", PullState.UNKNOWN: ""}


@dataclass(frozen=True)
class Pull:
    title: str = ""
    state: PullState = PullState.UNKNOWN
    merged: datetime | None = None


def number(url: str) -> str:
    """#12, or !12 as GitLab writes it."""
    found = PULL_LINK.fullmatch(url)
    return f"{'#' if found[1] == 'pull' else '!'}{found[2]}" if found else ""


def parse(raw: dict) -> Pull:
    if raw.get("state") in ("MERGED", "CLOSED"):
        state = PullState(raw["state"].lower())
    elif raw.get("isDraft"):
        state = PullState.DRAFT
    else:
        # A finished check has a conclusion, one of another service only a state
        checks = {c.get("conclusion") or c.get("state") or "PENDING" for c in raw.get("statusCheckRollup") or []}
        if checks & FAILED or raw.get("reviewDecision") == "CHANGES_REQUESTED":
            state = PullState.FAILED
        elif checks - PASSED or raw.get("reviewDecision") == "REVIEW_REQUIRED":
            state = PullState.PENDING
        else:
            state = PullState.READY
    return Pull(str(raw.get("title") or ""), state, parse_time(raw.get("mergedAt")))


def fetch(url: str) -> Pull | None:
    """None without `gh`, without access, or for GitLab. The number is then all there is to show."""
    if not PULL_LINK.fullmatch(url) or "/pull/" not in url:
        return None
    try:
        done = subprocess.run(["gh", "pr", "view", url, "--json", FIELDS], capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, timeout=TIMEOUT)
        return parse(json.loads(done.stdout)) if done.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired, ValueError, AttributeError, TypeError):
        return None
