"""Keeps the details of a crash, so that they can be sent along with a report."""
import platform
import traceback
from datetime import datetime
from pathlib import Path

from .config import STATE_FILE

ERROR_FILE = STATE_FILE.with_name("error.log")
# Of the last crash; older ones say little
MAX_LENGTH = 20_000


def write_error(error: BaseException, version: str) -> Path | None:
    """Only the code and the message, no values: those could be parts of a conversation."""
    details = "".join(traceback.format_exception(error))[-MAX_LENGTH:]
    system = f"munkin {version}, Python {platform.python_version()}, {platform.platform()}"
    head = f"{datetime.now().astimezone():%Y-%m-%d %H:%M %z}\n{system}\n\n"
    try:
        ERROR_FILE.parent.mkdir(parents=True, exist_ok=True)
        ERROR_FILE.write_text(head + details.replace(str(Path.home()), "~"), encoding="utf-8")
    except OSError:
        return None
    return ERROR_FILE
