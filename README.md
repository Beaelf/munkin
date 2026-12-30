# munkin

> **munkin**: from *mumkin*, "possible" in Arabic, and what people say for "may I?". It gets the work done and comes to you with one question.

Manage all your [Claude Code](https://code.claude.com/docs) background sessions in one terminal window. The list on the left keeps sessions of the same work together. On the right is the selected session itself, ready to type into.

[中文](README.zh.md) · [All keys](docs/keys.md) · [Settings](docs/config.md) · [Effects](docs/effects.md)

![The list of sessions on the left, grouped by project and ticket, and the selected session on the right with an answer being typed](docs/screenshot.png)

## When it helps

You run several background sessions and keep asking yourself which one is waiting for you, and which ones belong together. Claude Code's own agent view gives each session a row. munkin puts the sessions of the same work together and takes you through the ones that need you.

Both show the same sessions, so you can switch between them at any time.

## Install

You need Python 3.11+ and a Claude Code that has `claude agents`. Made for and used on macOS, with Claude Code 2.1.358; listing, starting, opening and stopping also work with versions back to 2.1.200. On Linux only the automatic tests run; nobody has used it there yet, so expect rough edges.

```
uv tool install git+https://github.com/Beaelf/munkin
munkin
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

### See how far everything is

- **Pull requests:** select a session that opened one, and the line above it shows the number and how it stands: ready to merge, checks failed, or waiting for review. `w` opens it.
- **Tickets:** [set a command that looks them up](docs/config.md#how-a-ticket-stands), and headers show their status, with what is due soon or lies still in red.
- **No need to watch:** you get a notification when a session needs you, is done, or failed.

### Start something new

Press `n`, type what to do, and press `Enter`. The new session uses the folder and the group of the selected one.

Type `/` for skills, and `@` for folders, agents and files.

For another folder, press `↓`, then `←` `→` for the ones used before, or type a path such as `~/work/`. Further down are the model, the permissions and the agent.

### The list gets long

- **Not now:** `a` archives a session. It keeps running, and comes back when it has something new.
- **Finished:** `c` lists what may be cleared away, and takes out what you tick. For a single one, press `Ctrl+X` twice.
- **Back again:** the conversations are all kept. `h` puts one back into the list.
- **Another arrangement:** `g` changes the grouping, `t` the order, `z` folds everything, `Ctrl+T` keeps one at the top.

Press `?` for all keys at any time.

## Good to know

- Permission requests cannot be accepted with a number key. Press `→` and read them first.
- `○` is a guess based on question marks near the end of the last message.
- The status line and the last message come from internal files of Claude Code. After an update they may be missing for a while. Opening, stopping and deleting are not affected.
- Voice input and login are only in Claude's own view. Press `o`.

## Privacy

There is no server and nothing is collected. munkin runs the `claude` command and reads Claude Code's files on your machine. Two things reach out, both with your own account: `gh` asks GitHub about the pull requests of your sessions, and the ticket command does whatever you set it to.

After a crash, the details are in `~/.local/state/munkin/error.log` on your machine. Sending them is up to you.

## Development

```
uv sync
uv run pytest -n auto
uv run ruff check .
```

The tests use a fake `claude` command and never touch your sessions. How to make a change, and what to watch out for, is in [CONTRIBUTING.md](CONTRIBUTING.md); what changed between versions is in [CHANGELOG.md](CHANGELOG.md).

---

Unofficial project, not affiliated with Anthropic. [MIT](LICENSE) license.
