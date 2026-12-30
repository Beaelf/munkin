# Settings

[Back to the introduction](../README.md). Everything works without them. To change something, create `~/.config/munkin/config.toml` and restart.

| Setting | What it does | If left out |
|---|---|---|
| `language` | `"en"` or `"zh"` | Follows the system |
| `theme` | `"light"` or `"dark"` | Asks the terminal for its background |
| `animal` | `false` hides the [effects](effects.md) and the animal at the top left. Windows lower than 32 rows never show them | Shown, with the animal of this year |
| `ticket_pattern` | What sessions of one group share in their names: a regular expression, upper or lower case. For names like `login: dev`, use `'^[^:]+(?=:)'` | Finds `ABC-123` and `#123` |
| `ticket_command` | Command that says how a ticket stands, [see below](#how-a-ticket-stands) | Tickets are not shown |
| `notifications` | `false` turns off [notifications](#notifications) | On |
| `restate_skill` | Skill or slash command that `m` runs. It must be available in the session's project | The built-in text |
| `restate_prompt_file` | File with the text that `m` sends, relative to the settings file. Use this or `restate_skill`, not both | The built-in text |

```toml
language = "en"
ticket_pattern = '[A-Z][A-Z0-9]+-\d+'
restate_skill = "plain-words"
```

## How a ticket stands

Teams keep their tickets in different places, so munkin asks a command of yours. `{ticket}` is replaced by the number from the session's name:

```toml
ticket_command = "my-ticket {ticket}"
```

It prints JSON, where every part may be left out:

```json
{"status": "In review", "due": "2027-01-31", "closed": false}
```

For GitHub issues, for example, a script around `gh issue view` can do this. Answers are kept for 10 minutes. The command runs directly, not in a shell.

With it, a header shows the status, and marks in red what is due within 3 days, overdue, or has not moved for 3 days. Without it, only what waits for you for more than 3 days is marked.

## Pull requests

Claude Code notes which pull requests a session opened. How they stand comes from the [`gh`](https://cli.github.com) command, if you have it and are logged in; without it you only see the number.

| Above the right side | Meaning |
|---|---|
| ready to merge | Checks passed and nobody objects |
| checks failed or changes requested | A check failed, or a reviewer asked for changes |
| waiting for checks or review | No result yet |

## Notifications

You are told when a session starts to need you, is done, or failed, but not about the one you are looking at. Ghostty, kitty, WezTerm and iTerm2 show it themselves; elsewhere it comes from macOS, or from `notify-send` on Linux.

If you also keep Claude's own agent view open, both tell you.

## What the app remembers

The groups you made, the grouping, order, folded groups, the archive, what you pinned or moved, the effect and animal you chose, the names of the last five sessions you took out, the folders of new sessions and what you marked with `d` are kept in `~/.local/state/munkin/state.json`. Delete it to start over.
