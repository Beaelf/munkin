import json
import os
import shutil
from pathlib import Path

import pytest

from wigwag import app, claude, config, theme

PROD, SITE = "/work/shop", "/work/site"
ASK = "Two ways to do it.\n\nShould I open a separate ticket?"


class Fake:
    def __init__(self, home: Path) -> None:
        self.home, self.items = home, []

    def add(self, short_id: str, name: str, state: str, cwd: str = PROD, text: str = "All good.", **extra) -> None:
        item = {"id": short_id, "sessionId": f"full-{short_id}", "name": name, "state": state, "cwd": cwd, "startedAt": 0}
        self.items.append(item | extra)
        folder = self.home / "projects" / "p"
        folder.mkdir(parents=True, exist_ok=True)
        entry = {"type": "assistant", "uuid": f"m-{short_id}", "message": {"content": [{"type": "text", "text": text}]}}
        (folder / f"full-{short_id}.jsonl").write_text(json.dumps(entry) + "\n")
        self.save()

    def change(self, short_id: str, **values) -> None:
        next(i for i in self.items if i["id"] == short_id).update(values)
        self.save()

    def save(self) -> None:
        # Replaced in one step, so the app never reads half a file
        temporary = self.home / "sessions.tmp"
        temporary.write_text(json.dumps(self.items))
        temporary.replace(self.home / "sessions.json")

    def typed(self, short_id: str) -> str:
        path = self.home / f"typed-{short_id}"
        return path.read_bytes().decode() if path.exists() else ""

    def clipboard(self) -> str:
        path = self.home / "clipboard"
        return path.read_text() if path.exists() else ""

    def calls(self, command: str) -> list[list[str]]:
        return [c for c in map(json.loads, (self.home / "calls.log").read_text().splitlines()) if c[0] == command]


@pytest.fixture
def fake(tmp_path, monkeypatch):
    commands = tmp_path / "bin"
    commands.mkdir()
    shutil.copy(Path(__file__).parent / "fake_claude.py", commands / "claude")
    (commands / "claude").chmod(0o755)
    monkeypatch.setenv("PATH", f"{commands}{os.pathsep}{os.environ['PATH']}")
    # Also keeps the tests away from the real clipboard
    (commands / "pbcopy").write_text(f"#!/bin/sh\nexec cat > '{tmp_path}/clipboard'\n")
    (commands / "pbcopy").chmod(0o755)
    monkeypatch.delenv("SSH_CONNECTION", raising=False)
    monkeypatch.setenv("FAKE_CLAUDE", str(tmp_path))
    monkeypatch.setattr(claude, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(config.State.__init__, "__defaults__", (tmp_path / "state.json",))
    monkeypatch.setattr(app, "REFRESH_SECONDS", 0.3)
    monkeypatch.setattr(app, "UNDO_SECONDS", 0.8)
    found = Fake(tmp_path)
    found.add("aaa1", "ABC-101 develop", "working", pid=1, status="busy")
    found.add("aaa2", "abc-101 test", "blocked", pid=2, status="waiting", waitingFor="input needed", text=ASK)
    found.add("aaa3", "ABC-101 deploy", "blocked", pid=3, status="waiting", waitingFor="permission prompt")
    found.add("bbb1", "ABC-102 develop", "done")
    found.add("ccc1", "write docs", "done", SITE, text=ASK)
    return found


@pytest.fixture
def desk(fake):
    return app.Wigwag(config.Config(language="en"), theme.LIGHT)
