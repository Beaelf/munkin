# wigwag

> **wigwag** *(verb)*: to signal by waving a flag. Every session that needs you waves until you answer.

Manage all your [Claude Code](https://code.claude.com/docs) background sessions in one terminal window. The list on the left keeps sessions of the same work together. On the right is the selected session itself, ready to type into.

[中文](README.zh.md) · [All keys](docs/keys.md) · [Settings](docs/config.md) · [Effects](docs/effects.md)

![The list of sessions on the left, grouped by project and ticket, and the selected session on the right](docs/screenshot.png)

## When it helps

You run several background sessions and keep asking yourself which one is waiting for you, and which ones belong together. Claude Code's own agent view gives each session a row. wigwag puts the sessions of the same work together and takes you through the ones that need you.

Both show the same sessions, so you can switch between them at any time.

## Install

You need Python 3.11+ and a Claude Code that has `claude agents`. Used on macOS with Claude Code 2.1.358; Linux should work but has not been tried yet.

```
uv tool install git+https://github.com/Beaelf/wigwag
wigwag
```

## How to use it

Three keys to start with: `↑` `↓` select a session, `→` goes in to type, `←` comes back. While you are typing, `Ctrl+Z` comes back.

### Work through what needs you

1. Press `Tab` to jump to the next session that needs you. The right side shows what it asks.
2. If the question has numbered options, press the number. `u` takes it back within 4 seconds. Otherwise press `→` and type.
3. If you do not follow what it says, press `m` and it says it again in plain words.

A session marked `○` is reported as done, but its last message looks like a question. Press `d` if it is not one.

### Keep what belongs together in one place

- **Names with a number group themselves:** `ABC-123` and GitHub's `#123` both work, with nothing to set up.
- **Others go where you put them:** select one, press `v`, and type a group name or choose a group.

A git repository is one project, with its worktrees. If something spans several repositories, press `g` until it says "by group".

### Look at one thing only

- Press `/` and type a ticket or part of a name to narrow the list. `Esc` brings it back.
- Press `f` to give the session the whole window.

### Start something new

Press `n`, type what to do, and press `Enter`. The new session uses the folder and the group of the selected one.

Type `/` for skills, and `@` for folders, agents and files.

For another folder, press `↓`, then `←` `→` for the ones used before, or type a path such as `~/work/`. Further down are the model, the permissions and the agent.

### The list gets long

- **Not now:** `a` archives a session. It keeps running, and comes back when it has something new.
- **Finished:** `Ctrl+X` twice stops it and deletes it from the list. The conversation is kept; `claude --resume` finds it.
- **Another arrangement:** `g` changes the grouping, `t` the order, `z` folds everything.

Press `?` for all keys at any time.

## Good to know

- Permission requests cannot be accepted with a number key. Press `→` and read them first.
- `○` is a guess based on question marks near the end of the last message.
- The status line and the last message come from internal files of Claude Code. After an update they may be missing for a while. Opening, stopping and deleting are not affected.
- Voice input and login are only in Claude's own view. Press `o`.

## Privacy

Nothing is uploaded. wigwag runs the `claude` command and reads Claude Code's files on your machine.

## Development

```
uv sync
uv run pytest -n auto
uv run ruff check .
```

The tests use a fake `claude` command and never touch your sessions. How to make a change, and what to watch out for, is in [CONTRIBUTING.md](CONTRIBUTING.md); what changed between versions is in [CHANGELOG.md](CHANGELOG.md).

---

Unofficial project, not affiliated with Anthropic. [MIT](LICENSE) license.
