# 配置

[返回说明](../README.zh.md)。不配置也能用。需要时新建 `~/.config/munkin/config.toml`，改完重启生效。

| 配置项 | 作用 | 不写时 |
|---|---|---|
| `language` | 界面语言，`"zh"` 或 `"en"` | 跟随系统 |
| `theme` | 配色，`"light"` 或 `"dark"` | 自动识别终端背景 |
| `animal` | `false` 不显示左上角的[特效](effects.zh.md)和生肖。窗口不到 32 行高时本来就不显示 | 显示，用当年的生肖 |
| `ticket_pattern` | 名字里哪部分相同就归一组，正则表达式，不分大小写。名字像 `login: dev` 的，写 `'^[^:]+(?=:)'` | 识别 `ABC-123` 和 `#123` |
| `ticket_command` | 查一张单子现在怎样的命令，[见下面](#单子的状态) | 不显示单子的状态 |
| `notifications` | `false` 不弹[通知](#通知) | 弹 |
| `restate_skill` | 按 `m` 时运行的 skill 或 slash command，session 所在的项目里要能用到它 | 用自带的提示词 |
| `restate_prompt_file` | 按 `m` 时发送的提示词文件，路径相对于配置文件。和 `restate_skill` 只能选一个 | 用自带的提示词 |

```toml
language = "zh"
ticket_pattern = '[A-Z][A-Z0-9]+-\d+'
restate_skill = "plain-words"
```

## 单子的状态

每个团队用的工具不一样，所以由你写一条命令来查。`{ticket}` 会换成 session 名字里的编号：

```toml
ticket_command = "my-ticket {ticket}"
```

命令输出 JSON，每一项都可以不写：

```json
{"status": "测试中", "due": "2027-01-31", "closed": false}
```

比如用 GitHub issue 的，可以写个脚本调用 `gh issue view`。查到的结果 10 分钟内不再重查。命令直接运行，不经过 shell。

配置之后，组标题上会显示状态；3 天内到期、已过期、3 天没动的标红。没配置时，只标出等你超过 3 天的。

## PR

session 提了哪些 PR，来自 Claude Code 的记录；PR 的状态用 [`gh`](https://cli.github.com) 命令查，需要装好并登录。没有它就只显示编号。

| 右边顶部显示 | 意思 |
|---|---|
| 可以合并 | 检查通过，没有人拦着 |
| 检查没通过，或要求修改 | 检查失败，或 reviewer 要求修改 |
| 等检查或等 review | 还没有结果 |

## 通知

session 开始等你、做完或失败时会通知，你正看着的那个除外。Ghostty、kitty、WezTerm、iTerm2 由终端自己弹；其他终端由 macOS 弹，Linux 上用 `notify-send`。

如果官方 agent view 也开着，两边都会弹。

## 程序记住的内容

手动归组、分组方式、排序、折叠、归档、置顶和手动顺序、新建用过的目录、选的特效和生肖、最近移出的 5 个 session 的名字和 `d` 标记由程序自己记在 `~/.local/state/munkin/state.json`，删掉它就恢复默认。
