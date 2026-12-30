# All keys

[Back to the introduction](../README.md). Press `?` in the app to see them there.

## Move and open

| Key | What it does |
|---|---|
| `↑` `↓` | Select a session or a group |
| `→` / `Enter` | Type into the session. One that is not running is started again. On a header: fold or unfold |
| `←` | Back to the list. With text before the cursor, it moves the cursor |
| `Ctrl+Z` | Back to the list, whatever you are doing |
| `f` | From the list: give the session the whole window |
| `Ctrl+\` | While typing: switch between the whole window and both sides |

## Work through what needs you

| Key | What it does |
|---|---|
| `Tab` | Next session that needs you |
| `1`-`9` | Answer a question with numbered options. Never accepts a permission request |
| `u` | Take back an answer within 4 seconds, or the last archiving |
| `m` | Say the last message again in plain words. The wording is [up to you](config.md) |
| `d` | The last message is not a question; remove the `○` |

## Arrange the list

| Key | What it does |
|---|---|
| `/` | Filter by part of a name, or by status, as in `s:done`. `Esc` clears it |
| `g` / `Ctrl+S` | Group by project → status → group |
| `t` | Sort by name → status → latest. By status and latest, a group stands where its first session would |
| `Space` | Fold or unfold one group |
| `z` | Fold everything: groups first, then projects. The third press unfolds all |
| `v` | Put the selected session into a group: one that exists, or a new name; or take it out. On the header of a group made by hand: rename it, or dissolve it and keep its sessions |
| `a` | Archive, or take out of the archive. On a header: archive what is finished in it |

Grouping, order, folded groups and the archive are remembered for the next run.

## Manage sessions

| Key | What it does |
|---|---|
| `n` | New session. Starts in the folder and the group of the selected session; folder, model, permissions and agent can be changed |
| `Ctrl+X` | Stop. Again within 2 seconds: delete from the list, `Esc` keeps it. On a header: delete the whole group, after a confirmation |
| `s` | Stop only |
| `x` | Delete, after a confirmation |

In the window for a new session:

| Where | Keys |
|---|---|
| Anywhere | `↑` `↓` another field (`Tab` / `Shift+Tab` work too), `Esc` close. Text that was not sent is kept until you press `n` again |
| What to do | `Enter` start. For a new line `Option+Enter`, `Shift+Enter`, `Ctrl+J`, or `\` and then `Enter`, whichever your terminal supports |
| Folder | `←` `→` folders used before. Typing lists the folders that match, and a path such as `~/work/` looks on disk: `↑` `↓` choose, `→` go into it, `Enter` use it |
| Model, permissions, agent | `←` `→` choose, `Enter` start |

While you write what to do, you can also type:

- **`/`** for skills and commands. The one you take is moved to the front.
- **`@`** for folders, agents and files. A folder is where the session will run, an agent is what it will run as, and a file stays in the text.

`↑` `↓` choose, `Enter` or `Tab` take it, `Esc` only closes the list.

## Other

| Key | What it does |
|---|---|
| `o` | Claude's own agent view |
| `e` | Choose the [effect](effects.md) at the top left and see each one play; clicking it does the same |
| `p` | Choose the animal, in the same window |
| `?` | All keys |
| `q` | Quit. The sessions keep running |

## Mouse

| | On the left | On the right |
|---|---|---|
| Click | Look at a session; fold or unfold a group | Go in and place the cursor, or pick an option. If a prompt is open, the first click only goes in |
| Double-click | Open the session | Select and copy a word or link |
| Drag | | Select text; it is copied when you let go |

The grouping and order at the top and the key hints at the bottom can be clicked too.
