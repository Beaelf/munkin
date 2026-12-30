# wigwag

> **wigwag**：挥旗打信号。每个等你的 session 都在朝你挥旗，直到你回应。

在一个终端窗口里管理所有 [Claude Code](https://code.claude.com/docs) 后台 session：左边的列表把同一件事的 session 放在一起，右边就是选中的 session，可以直接打字。

[English](README.md) · [全部按键](docs/keys.zh.md) · [配置](docs/config.zh.md) · [特效](docs/effects.zh.md)

![左边是按项目和 ticket 分组的 session 列表，右边是选中的 session](docs/screenshot.png)

## 什么时候用得上

同时开着好几个后台 session，经常要想「哪个在等我」「这几个是不是同一件事」。官方 agent view 一个 session 占一行；wigwag 把同一件事的放在一起，并带你逐个处理等你的事。

两边是同一批 session，随时可以换着用。

## 安装

需要 Python 3.11+，以及支持 `claude agents` 的 Claude Code。目前在 macOS 和 Claude Code 2.1.358 上使用；Linux 理论上可以，还没有试过。

```
uv tool install git+https://github.com/Beaelf/wigwag
wigwag
```

## 怎么用

先记住三个键：`↑` `↓` 选 session，`→` 进右边打字，`←` 回列表。正在打字时，用 `Ctrl+Z` 回列表。

### 逐个处理等你的事

1. 按 `Tab`，跳到下一个等你的 session，右边显示它在问什么。
2. 问题带数字选项就按数字回答，按错了 4 秒内按 `u` 撤销；其他情况按 `→` 进去打字。
3. 看不懂它说什么，按 `m` 让它用大白话重说。

标 `○` 的 session 显示完成，但最后一条消息像是在问你。猜错了按 `d` 去掉标记。

### 把同一件事放在一起

- **名字里有编号的自动归组**：`ABC-123` 和 GitHub 的 `#123` 都认，不用设置。
- **没有编号的自己放**：选中按 `v`，输入组名或选一个已有的组。

同一个 git 仓库算一个项目，包括它的 worktree。一件事跨几个仓库时，按 `g` 切到「按组」。

### 只看一件事

- 按 `/`，输入 ticket 号或名字里的字，列表只剩匹配的；`Esc` 恢复。
- 按 `f`，右边铺满整个窗口。

### 开始一件新的事

按 `n`，输入要做的事，回车。默认用选中 session 的目录和组。

输入 `/` 可以选 skill，输入 `@` 可以选目录、agent 和文件。

换目录：按 `↓`，再用 `←` `→` 选用过的，或输入 `~/work/` 这样的路径。再往下是模型、权限和 agent。

### 列表太长

- **暂时不用看**：按 `a` 归档。session 不会停，有新消息会自己回来。
- **已经做完**：按两下 `Ctrl+X`，停止并从列表删除。对话记录还在，可以用 `claude --resume` 找回。
- **换个排法**：`g` 换分组，`t` 换排序，`z` 全部收起。

按 `?` 随时查看全部按键。

## 注意

- 按字母键前先切到英文输入法。
- 授权确认不能用数字键同意，要按 `→` 进去看清楚再选。
- 「可能在等你」是根据最后几行有没有问号猜的，会有误判。
- 进展说明和最后一条消息来自 Claude Code 的内部文件，它升级后可能暂时显示不出来；打开、停止和删除不受影响。
- 语音输入和登录要到官方界面做，按 `o` 打开。

## 隐私

不上传任何数据，只在本机运行 `claude` 命令、读取 Claude Code 的文件。

## 开发

```
uv sync
uv run pytest -n auto
uv run ruff check .
```

测试用的是假的 `claude` 命令，不会碰你的 session。怎么改代码、有哪些要注意的，见[参与开发](CONTRIBUTING.zh.md)；各版本改了什么，见 [CHANGELOG](CHANGELOG.md)。

---

非官方项目，与 Anthropic 无关。[MIT](LICENSE) 许可证。
