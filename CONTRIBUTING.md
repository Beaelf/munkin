# Contributing

[中文](CONTRIBUTING.zh.md)

Bugs and ideas go into [issues](https://github.com/Beaelf/munkin/issues). For anything larger than a fix, open an issue before writing code, so that we agree on what it should do.

## Set up

You need [uv](https://docs.astral.sh/uv/). Claude Code is not needed for the tests.

```
uv sync
uv run munkin          # your real sessions
uv run pytest -n auto      # a fake `claude`, never your sessions
uv run ruff check .
```

## Making a change

1. **Start with a test that fails.** For a bug, one that shows it. For a feature, one per rule it follows.
2. **Test what is on the screen.** `tests/test_screen.py` starts the real program in a terminal, presses keys and reads the screen. A test that only looks at variables has missed bugs here before, such as a selected row that was not highlighted.
3. **Write every text twice**, in `i18n.py` in English and Chinese, and every key and setting in `docs/` in both languages. A test compares the keys.
4. **Try it with a real session** if it opens, answers, stops or deletes one. Make a new session for that, and remove it afterwards.
5. **Open a pull request.** Tests run on macOS and Linux and have to pass before it is merged.

## Rules that are easy to break

- **Never answer for the user.** Nothing is typed into a permission request, and nothing is sent while there is a draft in the input.
- **Ask Claude Code first.** `claude agents --json` and the other commands are the supported way. Files under `~/.claude` may change with any version, so reading them may only add detail, and the app has to work without them.
- **Nothing leaves the machine** unless the user has set it up.
- **No setting for what has a good default.** Personal habits go into the configuration file, not into the code.
- **Colours come from `theme.py` only.**

## Where things are

| File in `src/munkin/` | What it does |
|---|---|
| `app.py` | The main screen and its keys. It is put together from the next two rows |
| `rows.py`, `stage.py`, `session_list.py` | What stands in the list, and the widget that shows it; when which effect plays |
| `arranging.py`, `answering.py`, `managing.py` | What the keys do, in the groups of `docs/keys.md` |
| `away.py`, `cat_and_mouse.py` | The page that hides everything |
| `film.py`, `away.film` | The film on that page. `tools/pack_film.py` makes the file from pictures |
| `blocks/` | The same film in blocks, in six widths, each with 2 x 2 and with 2 x 3 blocks in a character. `tools/pack_blocks.py` makes them from `away.film` |
| `asking.py` | What the terminal can do, asked before the app starts |
| `windows.py` | Small windows: questions, choices, effects, clearing away |
| `progress.py` | What is due, lies still, or can be cleared away. No interface, easy to test |
| `pulls.py`, `tickets.py`, `lookup.py` | Asking `gh` and the ticket command without making the list wait |
| `history.py`, `notify.py`, `errors.py` | Earlier conversations, notifications, and the file after a crash |
| `claude.py` | Everything that talks to Claude Code |
| `terminal.py` | The live session on the right |
| `groups.py` | Groups, order and filter. No interface, easy to test |
| `new_session.py`, `complete.py`, `folders.py` | The window for a new session, and what `/`, `@` and paths offer |
| `__main__.py`, `process.py` | The start, and on macOS the restart under the name munkin: a renamed copy of the interpreter in `~/Library/Caches/munkin` |
| `effects.py`, `zodiac.py` | The effects at the top left that are drawn on the spot, and the animals |
| `clips.py`, `footage/` | The four effects drawn beforehand, and which part plays when |
| `copying.py`, `keys.py` | Selecting with the mouse, and passing keys on |
| `theme.py`, `i18n.py`, `config.py`, `parts.py` | Colours, texts, settings, and shared small pieces |

`tests/fake_claude.py` stands in for the `claude` command.

## Releasing

1. All tests pass on `main`.
2. With a real, new session: open it, type, answer a question, look at a permission request, stop it, delete it. Tests cannot tell whether a new Claude Code still behaves the same.
3. Move the entries under "Unreleased" in [CHANGELOG.md](CHANGELOG.md) to the new version, and set it in `pyproject.toml`.
4. Tag the commit `v<version>` and push the tag.
