# Settings

[Back to the introduction](../README.md). Everything works without them. To change something, create `~/.config/wigwag/config.toml` and restart.

| Setting | What it does | If left out |
|---|---|---|
| `language` | `"en"` or `"zh"` | Follows the system |
| `theme` | `"light"` or `"dark"` | Asks the terminal for its background |
| `animal` | `false` hides the [effects](effects.md) and the animal at the top left. Windows lower than 32 rows never show them | Shown, with the animal of this year |
| `ticket_pattern` | What sessions of one group share in their names: a regular expression, upper or lower case. For names like `login: dev`, use `'^[^:]+(?=:)'` | Finds `ABC-123` and `#123` |
| `restate_skill` | Skill or slash command that `m` runs. It must be available in the session's project | The built-in text |
| `restate_prompt_file` | File with the text that `m` sends, relative to the settings file. Use this or `restate_skill`, not both | The built-in text |

```toml
language = "en"
ticket_pattern = '[A-Z][A-Z0-9]+-\d+'
restate_skill = "plain-words"
```

The groups you made, the grouping, order, folded groups, the archive, the effect and animal you chose, the names of the last five deleted sessions, the folders of new sessions and what you marked with `d` are kept in `~/.local/state/wigwag/state.json`. Delete it to start over.
