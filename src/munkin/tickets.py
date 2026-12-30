"""How a ticket stands. Every team keeps them somewhere else, so a command of the user's looks them up."""
import json
import shlex
import subprocess
from dataclasses import dataclass
from datetime import date

TIMEOUT = 30
PLACE = "{ticket}"


class TicketError(Exception):
    pass


@dataclass(frozen=True)
class Ticket:
    status: str = ""
    due: date | None = None
    closed: bool = False


def parse(answer: str) -> Ticket:
    """What the command prints: {"status": "In review", "due": "2027-01-31", "closed": false}. All of it may be left out."""
    try:
        raw = json.loads(answer)
        due, closed = raw.get("due"), raw.get("closed") or False
        if not isinstance(closed, bool):
            raise ValueError("closed is true or false")
        return Ticket(" ".join(str(raw.get("status") or "").split()), date.fromisoformat(due[:10]) if due else None, closed)
    except (ValueError, AttributeError, TypeError) as error:
        raise TicketError(f"not the expected JSON: {error}") from error


def fetch(command: str, ticket: str) -> Ticket:
    # Never through a shell: the ticket comes from the name of a session
    parts = shlex.split(command)
    parts = [part.replace(PLACE, ticket) for part in parts] if PLACE in command else [*parts, ticket]
    try:
        done = subprocess.run(parts, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise TicketError(str(error)) from error
    if done.returncode:
        raise TicketError((done.stderr or done.stdout).strip() or f"{parts[0]}: exit {done.returncode}")
    return parse(done.stdout)
