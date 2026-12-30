# 配置

[返回说明](../README.zh.md)。不配置也能用。需要时新建 `~/.config/wigwag/config.toml`，改完重启生效。

| 配置项 | 作用 | 不写时 |
|---|---|---|
| `language` | 界面语言，`"zh"` 或 `"en"` | 跟随系统 |
| `theme` | 配色，`"light"` 或 `"dark"` | 自动识别终端背景 |
| `animal` | `false` 不显示左上角的[特效](effects.zh.md)和生肖。窗口不到 32 行高时本来就不显示 | 显示，用当年的生肖 |
| `ticket_pattern` | 名字里哪部分相同就归一组，正则表达式，不分大小写。名字像 `login: dev` 的，写 `'^[^:]+(?=:)'` | 识别 `ABC-123` 和 `#123` |
| `restate_skill` | 按 `m` 时运行的 skill 或 slash command，session 所在的项目里要能用到它 | 用自带的提示词 |
| `restate_prompt_file` | 按 `m` 时发送的提示词文件，路径相对于配置文件。和 `restate_skill` 只能选一个 | 用自带的提示词 |

```toml
language = "zh"
ticket_pattern = '[A-Z][A-Z0-9]+-\d+'
restate_skill = "plain-words"
```

手动归组、分组方式、排序、折叠、归档、新建用过的目录、选的特效和生肖、最近删除的 5 个 session 的名字和 `d` 标记由程序自己记在 `~/.local/state/wigwag/state.json`，删掉它就恢复默认。
