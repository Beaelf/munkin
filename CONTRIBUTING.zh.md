# 参与开发

[English](CONTRIBUTING.md)

问题和想法写到 [issues](https://github.com/Beaelf/munkin/issues)。比修 bug 更大的改动，先开 issue 说清楚要做成什么样，再写代码。

## 准备

需要 [uv](https://docs.astral.sh/uv/)。跑测试不需要 Claude Code。

```
uv sync
uv run munkin          # 打开的是你真实的 session
uv run pytest -n auto      # 用假的 claude 命令，不会碰你的 session
uv run ruff check .
```

## 怎么改

1. **先写一个会失败的测试。** 修 bug，就写能重现它的；加功能，每条规则写一个。
2. **测屏幕上看到的。** `tests/test_screen.py` 会在终端里启动真实程序，按键，再读屏幕。只检查变量的测试漏过 bug，比如选中的那一行没有高亮。
3. **文字写两份。** 界面文字在 `i18n.py` 里写中英文，按键和配置在 `docs/` 里写中英文。按键有没有写进文档，测试会检查。
4. **用真实 session 试一遍**，只要改动涉及打开、回答、停止或删除。为此新建一个，试完删掉。
5. **提 PR。** macOS 和 Linux 上的测试都通过才能合并。

## 容易踩的线

- **不替用户做决定。** 不往授权确认里输入任何东西；输入框里有草稿时，不发送任何内容。
- **优先用 Claude Code 的命令。** `claude agents --json` 这类命令是正式支持的。`~/.claude` 下的文件随时可能变，只能用来补充信息，读不到时程序也要能用。
- **数据不离开本机**，除非用户自己配置了。
- **有合理默认值的，不加配置项。** 个人习惯放进配置文件，不写进代码。
- **颜色只从 `theme.py` 取。**

## 代码在哪

| `src/munkin/` 下的文件 | 作用 |
|---|---|
| `app.py` | 主界面和按键，由下面两行的文件组成 |
| `rows.py`、`stage.py`、`session_list.py` | 列表里每行写什么、列表控件本身、什么时候播哪个特效 |
| `arranging.py`、`answering.py`、`managing.py` | 每个按键做什么，分类和 `docs/keys.zh.md` 一样 |
| `away.py`、`cat_and_mouse.py` | 离开时遮住全部的页面 |
| `film.py`、`away.film` | 这个页面播放的短片，文件由 `tools/pack_film.py` 从图片打包 |
| `blocks/` | 同一部短片的像素块版，六种宽度，每种有 2×2 和 2×3 两种小块，由 `tools/pack_blocks.py` 从 `away.film` 生成 |
| `asking.py` | 启动前问清终端能做什么 |
| `windows.py` | 小窗口：确认、选择、特效、清理 |
| `progress.py` | 快到期、停住、可以清理的规则。不涉及界面，容易测 |
| `pulls.py`、`tickets.py`、`lookup.py` | 查 PR 和单子，不让列表等着 |
| `history.py`、`notify.py`、`errors.py` | 以前的对话、通知、出错后的记录 |
| `claude.py` | 所有和 Claude Code 打交道的部分 |
| `terminal.py` | 右边正在运行的 session |
| `groups.py` | 分组、排序和过滤。不涉及界面，容易测 |
| `new_session.py`、`complete.py`、`folders.py` | 新建窗口，以及 `/`、`@` 和路径的候选 |
| `__main__.py`、`process.py` | 启动入口；在 macOS 上用一份改名的解释器重启自己，活动监视器里才显示 munkin，放在 `~/Library/Caches/munkin` |
| `effects.py`、`zodiac.py` | 左上角现画的特效和生肖 |
| `clips.py`、`footage/` | 事先画好的四个特效，以及什么状态播哪一段 |
| `copying.py`、`keys.py` | 鼠标选字，以及把按键传给 session |
| `theme.py`、`i18n.py`、`config.py`、`parts.py` | 配色、文字、配置和公用的小部件 |

`tests/fake_claude.py` 在测试里代替 `claude` 命令。

## 发布

1. `main` 上的测试全部通过。
2. 新建一个真实 session，走一遍：打开、打字、回答提问、看授权确认、停止、删除。Claude Code 升级后行为有没有变，自动测试测不出来。
3. 把 [CHANGELOG.md](CHANGELOG.md) 里「Unreleased」下的内容移到新版本，并改 `pyproject.toml` 里的版本号。
4. 给提交打上 `v<版本号>` 的标签并推送。
