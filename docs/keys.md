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
| `/` | Filter, see below. `Esc` clears it |
| `g` / `Ctrl+S` | Group by project → status → group |
| `t` | Sort by name → status → latest → by hand, once something was moved. Groups always come first, then single sessions, both in the chosen order; a group counts as its first session. By status, what is marked red leads its part |
| `Space` | Fold or unfold one group |
| `z` | Fold everything: groups first, then projects. The third press unfolds all |
| `v` | Put the selected session into a group: one that exists, or a new name; or take it out. On the header of a group made by hand: rename it, or dissolve it and keep its sessions |
| `a` | Archive, or take out of the archive. On a header: archive what is finished in it |
| `Ctrl+T` | Keep at the top; again to release. It is only about the place and does not keep the process running |
| `Shift+↑ ↓` | Move the selected session or group; groups stay above single sessions. The order is then "by hand", and what is new comes on top of its part |

Grouping, order, folded groups, the archive and what is pinned are remembered for the next run.

## Manage sessions

| Key | What it does |
|---|---|
| `n` | New session. Starts in the folder and the group of the selected session; folder, model, permissions and agent can be changed |
| `Ctrl+R` | Rename, in Claude's own view too. On the header of a group made by hand: rename the group |
| `w` | Open its pull request in the browser, or choose if there are several. A click on it above the right side does the same |
| `h` | Earlier sessions: every conversation of any project that is not in the list. The one you choose comes back, and does nothing until you write |
| `c` | Clear away: lists sessions whose ticket is closed, whose pull requests are merged, or that finished long ago. The ticked ones leave the list |
| `Ctrl+X` | Stop. Again within 2 seconds: take it out of the list, `Esc` keeps it. On a header: the whole group, after a confirmation |
| `s` | Stop only |
| `x` | Take it out of the list, after a confirmation |

Taking a session out of the list never deletes the conversation; `h` finds it again. How long it is kept is up to `cleanupPeriodDays` of Claude Code. A worktree that Claude made for the session is deleted with it. If something in there is not committed or pushed, Claude Code refuses and says why.

In the window for a new session:

| Where | Keys |
|---|---|
| Anywhere | `↑` `↓` another field (`Tab` / `Shift+Tab` work too), `Esc` close. Text that was not sent is kept until you press `n` again |
| What to do | `Enter` start. For a new line `Option+Enter`, `Shift+Enter`, `Ctrl+J`, or `\` and then `Enter`, whichever your terminal supports |
| Folder | `←` `→` folders used before. Typing lists the folders that match, and a path such as `~/work/` looks on disk: `↑` `↓` choose, `→` go into it, `Enter` use it |
| Model, permissions, agent | `←` `→` choose, `Enter` start |

While you write what to do, you can also type:

- **`/`** for skills and commands. The one you take is moved to the front.
- **`!`** at the beginning to run a shell command instead of Claude, such as `! make test`. It gets its own row: `→` shows its output, also after it has finished, and does not run it again. Its output is gone once you take it out of the list.
- **`@`** for folders, agents and files. A folder is where the session will run, an agent is what it will run as, and a file stays in the text.

`↑` `↓` choose, `Enter` or `Tab` take it, `Esc` only closes the list.

## Other

| Key | What it does |
|---|---|
| `o` | Claude's own agent view |
| `e` | Choose the [effect](effects.md) at the top left and see each one play; clicking it does the same |
| `p` | Choose the animal, in the same window |
| `l` | Leave your desk: a short film, played over and over, hides the whole window, and no notification shows. Any key or click brings the list back. It does not lock the computer. The film needs a terminal that shows pictures (Kitty graphics protocol, as in Ghostty and kitty); others, and tmux and screen, show a cat and a mouse drawn with characters |
| `?` | All keys |
| `q` | Quit. The sessions keep running |

## Mouse

| | On the left | On the right |
|---|---|---|
| Click | Look at a session; fold or unfold a group | Go in and place the cursor, or pick an option. If a prompt is open, the first click only goes in |
| Double-click | Open the session | Select and copy a word or link |
| Drag | | Select text; it is copied when you let go |

The grouping and order at the top and the key hints at the bottom can be clicked too.

## What a filter can be

Press `/` and type. Several, separated by spaces, must all match:

| Type | Finds |
|---|---|
| `payment` | Sessions and groups with this in their name |
| `n:payment` | The same, and those that were told so at the start |
| `s:done` | By status |
| `#304`, or the link | The session that opened this pull request |
| `a:reviewer` | Sessions that run as this agent |
| `o:rollback` | Those that report this as their result; `o:` alone finds all with a result |
