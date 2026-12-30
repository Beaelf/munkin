#!/usr/bin/env python3
"""Stands in for the `claude` command. State lives in $FAKE_CLAUDE; every call and every byte typed is logged there."""
import json
import os
import sys
import termios
import time
import tty
from pathlib import Path

home = Path(os.environ["FAKE_CLAUDE"])
args = sys.argv[1:]
with (home / "calls.log").open("a") as log:
    log.write(json.dumps(args) + "\n")

def listed():
    return json.loads((home / "sessions.json").read_text())


def keep(items):
    """In one go, so that nobody reads half of it."""
    temporary = home / f"sessions.{os.getpid()}"
    temporary.write_text(json.dumps(items))
    temporary.replace(home / "sessions.json")


if args[0] == "--version":
    print((home / "version").read_text() if (home / "version").exists() else "2.1.358 (Claude Code)")
elif args[:2] == ["--bg", "--resume"]:
    if (home / "nostart").exists():
        sys.exit("No conversation found with that id.")
    item = {"id": args[2].removeprefix("full-"), "sessionId": args[2], "name": "back again", "state": "blocked", "cwd": os.getcwd()}
    keep([*listed(), item])
    # It is in the list before the command ends
    time.sleep(0.8)
    print(f"backgrounded\n  claude attach {item['id']}   open it")
elif args[0] == "agents":
    print((home / "sessions.json").read_text())
elif args[0] == "-p" and not (home / "nocatalog").exists():
    commands = [{"name": "cn", "description": "Answer in Chinese"}, {"name": "tools:check", "description": "Check\nit all"},
                {"name": "rename", "description": "Rename", "builtin": True}, {"name": "init", "builtin": True}]
    agents = [{"name": "claude", "description": "Any task"}, {"name": "tester", "description": "Writes tests"}]
    answer = {"subtype": "success", "response": {"commands": commands, "agents": agents}}
    print(json.dumps({"type": "system"}) + "\n" + json.dumps({"type": "control_response", "response": answer}))
elif args[0] == "--bg" and (home / "nostart").exists():
    sys.exit("not signed in")
elif args[0] == "--bg":
    items = json.loads((home / "sessions.json").read_text())
    item = {"id": "new1", "sessionId": "full-new1", "name": args[args.index("-n") + 1],
            "state": "working", "pid": 9, "status": "busy", "cwd": os.getcwd()}
    if "--exec" in args:
        # As the real one: no process id, and what it is stands in the job
        del item["pid"], item["status"]
        (home / "jobs" / "new1").mkdir(parents=True)
        (home / "jobs" / "new1" / "state.json").write_text(json.dumps({"template": "exec", "intent": args[args.index("--exec") + 1]}))
    keep([*items, item])
    print("backgrounded · new1\n  claude attach new1   open it\n  claude stop new1")
elif args[0] == "stop" and (home / "stops").exists():
    items = json.loads((home / "sessions.json").read_text())
    kept = [{k: v for k, v in i.items() if k not in ("pid", "status", "waitingFor")} | {"state": "stopped"} if i["id"] == args[1] else i
            for i in items]
    keep(kept)
elif args[0] == "rm" and (home / "refuse").exists():
    sys.exit("Worktree has commits that are not pushed anywhere.")
elif args[0] == "attach":
    saved = termios.tcgetattr(0)
    tty.setraw(0)
    draft = (home / "draft").read_text() if (home / "draft").exists() else ""
    # Private sequences the real command sends, then coloured and wide text
    mouse = "" if (home / "nomouse").exists() else "\x1b[?1000h"
    os.write(1, f"\x1b[>4;2m{mouse}\x1b[2J\x1b[H\x1b[38;2;200;0;0mred\x1b[0m 你好 {args[1]}".encode())
    if (home / "dialog").exists():
        # An earlier message, then a dialog: the arrow is there but it is not an input
        os.write(1, "\x1b[3;1H❯ earlier\x1b[9;1H─────\x1b[10;1H  Notifications\x1b[12;1H  ❯ one".encode())
    else:
        os.write(1, f"\x1b[3;1H❯ earlier\x1b[9;1H─────\x1b[10;1H❯ {draft}".encode())
    while data := os.read(0, 1024):
        with (home / f"typed-{args[1]}").open("ab") as log:
            log.write(data)
        if data == b"\x03":
            break
        if data.isalnum():
            os.write(1, data)
    termios.tcsetattr(0, termios.TCSANOW, saved)
