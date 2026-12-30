"""Interface text. Every key must exist in every language; a test checks this."""
import os
import subprocess
import sys

EN = {
    "status.waiting": "needs you", "status.maybe": "may need you", "status.working": "working",
    "status.done": "done", "status.failed": "failed", "status.stopped": "stopped",
    "top.waiting": "{n} need you", "top.working": "{n} working", "top.total": "{n} sessions", "top.filter": "filter: {query}",
    "group.waiting": "{n} need you", "group.count": "{n} sessions",
    "age.now": "now", "age.minutes": "{n}m", "age.hours": "{n}h", "age.days": "{n}d",
    "list.empty": "No background sessions. Press n to start one.", "list.no_match": "Nothing matches. Press Esc to clear the filter.",
    "preview.idle": "Not running. Press → to open it and reply.", "preview.none": "No message to show.",
    "key.open": "open", "key.fold": "fold", "key.next": "next that needs you", "key.answer": "answer", "key.undo": "undo",
    "key.restate": "restate simply", "key.new": "new", "key.filter": "filter", "key.stop": "stop", "key.remove": "delete",
    "key.dismiss": "not a question", "key.official": "Claude's agent view", "key.animal": "choose an animal",
    "key.effect": "choose an effect",
    "nudge.count": "{n} waiting for you", "nudge.call": "hello? anyone there?",
    "effect.title": "Effects and animals", "effect.keys": "↑ ↓ effect", "effect.animal_keys": "← → animal", "effect.enter": "Enter choose",
    "effect.escape": "Esc leave it as it was",
    "effect.auto": "Follow the sessions", "effect.typing": "Typing", "effect.nudge": "Nudging you", "effect.nap": "Napping",
    "effect.audience": "The messenger", "effect.letters": "Second-hand letters", "effect.off": "Only the animal",
    "effect.auto.when": "Changes with what your sessions do. Now it shows this.",
    "effect.typing.when": "By itself: while a session is working.",
    "effect.nudge.when": "By itself: when something needs you.", "effect.nap.when": "By itself: when nothing is running.",
    "effect.audience.when": "By itself: when something has waited for over an hour.",
    "effect.letters.when": "By itself: once, when a session is deleted or a new one appears.",
    "effect.off.when": "Hops when something needs you, runs while a session works.",
    "effect.no_room": "Effects need a window of at least {n} rows and {columns} columns.",
    "animal.rat": "rat", "animal.ox": "ox", "animal.tiger": "tiger", "animal.rabbit": "rabbit", "animal.dragon": "dragon",
    "animal.snake": "snake", "animal.horse": "horse", "animal.goat": "goat", "animal.monkey": "monkey", "animal.rooster": "rooster",
    "animal.dog": "dog", "animal.pig": "pig",
    "animal.no_room": "The animal needs a window of at least {n} rows.", "animal.off": "The animal is off in config.toml.",
    "key.help": "all keys", "key.quit": "quit",
    "key.fold_all": "fold all", "key.group_by": "group by", "key.stop_delete": "stop, twice: delete",
    "key.full": "full screen", "key.full_typing": "full screen, also while typing",
    "key.split": "show the list",
    "key.archive": "archive / take out", "section.archived": "Archived",
    "archive.done": "Archived {n}, still there at the bottom. Press u to undo.", "archive.kept": " {n} working or needing you stayed.",
    "archive.back": "Back in the list: {name}", "archive.none": "Nothing finished here to archive.",
    "key.move_to_group": "put into a group", "group.title": "Put \"{name}\" into", "group.new": "New group \"{name}\"",
    "group.take_out": "Take out of \"{name}\"", "group.rename_title": "Rename or dissolve the group \"{name}\"",
    "group.keep": "Keep it as it is",
    "group.dissolve": "Dissolve the group", "group.dissolve_hint": "its sessions stay in the list",
    "group.rename": "Rename \"{old}\" to \"{new}\"", "group.placeholder": "Type a group name",
    "group.keys": "↑ ↓: choose    Enter: confirm    Esc: cancel", "group.select": "Select a session to put it into a group.",
    "group.automatic": "This group takes its name from the sessions, so it cannot be renamed here.",
    "key.sort_by": "sort", "order.name": "sorted by name", "order.status": "sorted by status", "order.recent": "latest first",
    "grouping.path": "by project", "grouping.status": "by status", "grouping.ticket": "by group",
    "section.waiting": "Needs you", "section.maybe": "May need you", "section.working": "Working", "section.done": "Finished",
    "section.no_group": "No group",
    "key.copy": "select and copy text", "key.mouse": "Drag",
    "key.back": "back to the list, or move the cursor", "key.back_any": "back to the list", "key.move": "select",
    "pending": "Answering {n} to \"{name}\" in {seconds}s", "pending.cancelled": "Cancelled. Nothing was sent.",
    "pending.changed": "Not sent: \"{name}\" is no longer waiting on that question.",
    "copied": "Copied",
    "none_waiting": "Nothing needs you right now.",
    "answer.permission": "This is a permission request. Press → and read it before you allow it.",
    "answer.not_menu": "This one has no numbered choices. Press → to reply.",
    "restate.dialog": "It has a dialog open. Press → and answer or close it first.",
    "restate.busy": "It is working. Try again when it finishes.",
    "send.draft": "Not sent: its input was not ready, or it holds an unsent draft.",
    "input.filter": "Filter: words in the name, or s:needs / s:done",
    "new.title": "New session", "new.group": "Group \"{name}\": ",
    "new.agent": "Agent", "new.reading": "Reading the skills…",
    "new.no_match": "Nothing matches.", "new.runs_here": "run in {path}",
    "new.placeholder": "What should Claude do?   / skills   @ agents, folders, files",
    "new.folder": "Folder",
    "new.model": "Model",
    "new.permission": "Permissions",
    "new.more": "{n} folders. Type more to narrow it down.",
    "new.default": "default", "new.empty": "Type what to do first.", "new.no_folder": "There is no such folder.",
    "new.failed": "Not started: {reason}\nYour text is kept. Press n to try again.",
    "new.keys_prompt": "Enter: start    Option+Enter: new line    ↓: folder, model, permissions    Esc: cancel",
    "new.keys_menu": "↑ ↓: choose    Enter: take it    Esc: close the list",
    "new.keys_folder": "← →: folders used before    Type: find a folder    ↑ ↓: other fields    Enter: start    Esc: cancel",
    "new.keys_folders": "↑ ↓: choose    →: go into it    Enter: use it    Esc: close the list",
    "new.keys_choice": "← →: choose    ↑ ↓: other fields    Enter: start    Esc: cancel",
    "permission.default": "default", "permission.plan": "plan only", "permission.acceptEdits": "accept edits",
    "permission.auto": "auto", "permission.manual": "ask me", "permission.dontAsk": "deny what is not allowed",
    "armed": "Press Ctrl+X again to delete \"{name}\"", "key.keep": "keep it",
    "remove.group": "Delete all {n} sessions in \"{name}\"?",
    "remove.active": "{n} of them are working or need you.", "remove.more": "… and {n} more",
    "remove.title": "Delete \"{name}\"?", "remove.body": "The conversation is kept and can still be resumed.",
    "confirm": "Enter: confirm    Esc: cancel", "close": "Esc: close", "help.title": "Keys",
    "help.move": "Move and open", "help.waiting": "What needs you", "help.arrange": "Arrange", "help.manage": "Sessions",
    "help.other": "Other",
    "error.no_claude": "The `claude` command was not found. Install Claude Code first: https://code.claude.com/docs",
    "error.list": "Cannot read the session list: {error}",
}

ZH = {
    "status.waiting": "等你", "status.maybe": "可能在等你", "status.working": "进行中",
    "status.done": "完成", "status.failed": "失败", "status.stopped": "已停止",
    "top.waiting": "{n} 件等你", "top.working": "{n} 个进行中", "top.total": "共 {n} 个 session", "top.filter": "过滤：{query}",
    "group.waiting": "{n} 件等你", "group.count": "{n} 个",
    "age.now": "刚刚", "age.minutes": "{n} 分钟", "age.hours": "{n} 小时", "age.days": "{n} 天",
    "list.empty": "没有后台 session，按 n 新建一个。", "list.no_match": "没有匹配的，按 Esc 清除过滤。",
    "preview.idle": "没有在运行。按 → 打开并回复。", "preview.none": "没有可以显示的消息。",
    "key.open": "打开", "key.fold": "收起 / 展开", "key.next": "下一件等你的", "key.answer": "回答", "key.undo": "撤销",
    "key.restate": "大白话重说", "key.new": "新建", "key.filter": "过滤", "key.stop": "停止", "key.remove": "删除",
    "key.dismiss": "不是在问我", "key.official": "官方 agent view", "key.animal": "选生肖", "key.effect": "选特效",
    "nudge.count": "有 {n} 件事等你", "nudge.call": "回我一下嘛～",
    "effect.title": "选特效和生肖", "effect.keys": "↑ ↓ 换特效", "effect.animal_keys": "← → 换生肖",
    "effect.enter": "回车 确定", "effect.escape": "Esc 不改",
    "effect.auto": "自动，跟着 session 换", "effect.typing": "敲键盘", "effect.nudge": "催你", "effect.nap": "打瞌睡",
    "effect.audience": "陛下，臣在等", "effect.letters": "二手字母", "effect.off": "只看生肖",
    "effect.auto.when": "跟着 session 的状态自动换，现在播的是这个。",
    "effect.typing.when": "自动时：有 session 在跑就播。",
    "effect.nudge.when": "自动时：有事等你就播。", "effect.nap.when": "自动时：没有 session 在跑就播。",
    "effect.audience.when": "自动时：一件事等你超过 1 小时就播。",
    "effect.letters.when": "自动时：删除或新建 session 时播一次。",
    "effect.off.when": "有事等你时跳，有 session 在跑时跑。",
    "effect.no_room": "窗口至少要 {n} 行高、{columns} 列宽才显示特效。",
    "animal.rat": "鼠", "animal.ox": "牛", "animal.tiger": "虎", "animal.rabbit": "兔", "animal.dragon": "龙",
    "animal.snake": "蛇", "animal.horse": "马", "animal.goat": "羊", "animal.monkey": "猴", "animal.rooster": "鸡",
    "animal.dog": "狗", "animal.pig": "猪",
    "animal.no_room": "窗口至少要 {n} 行高才显示生肖。", "animal.off": "config.toml 里关掉了生肖。",
    "key.help": "全部按键", "key.quit": "退出",
    "key.fold_all": "全部收起", "key.group_by": "切换分组", "key.stop_delete": "停止，连按两次删除",
    "key.full": "全屏", "key.full_typing": "全屏，打字时也能用",
    "key.split": "显示列表",
    "key.archive": "归档 / 放回", "section.archived": "已归档",
    "archive.done": "已归档 {n} 个，放在列表最下面，按 u 撤销。", "archive.kept": "另有 {n} 个还在进行或等你，没有动。",
    "archive.back": "已放回列表：{name}", "archive.none": "这里没有已结束的 session 可以归档。",
    "key.move_to_group": "放进一个组", "group.title": "把「{name}」放进", "group.new": "新建「{name}」",
    "group.take_out": "移出「{name}」", "group.rename_title": "给「{name}」改名，或取消分组", "group.keep": "保持不变",
    "group.dissolve": "取消分组", "group.dissolve_hint": "session 都保留",
    "group.rename": "把「{old}」改名为「{new}」", "group.placeholder": "输入组名",
    "group.keys": "↑ ↓ 选择    回车 确定    Esc 取消", "group.select": "先选中一个 session，再放进组里。",
    "group.automatic": "这个组的名字来自 session 名字里的编号，不能在这里改。",
    "key.sort_by": "切换排序", "order.name": "按名字排序", "order.status": "按状态排序", "order.recent": "最近更新在前",
    "grouping.path": "按项目", "grouping.status": "按状态", "grouping.ticket": "按组",
    "section.waiting": "等你", "section.maybe": "可能在等你", "section.working": "进行中", "section.done": "已结束",
    "section.no_group": "没有分组",
    "key.copy": "选中并复制文字", "key.mouse": "鼠标拖动",
    "key.back": "回到列表，打字时移动光标", "key.back_any": "回到列表", "key.move": "选择",
    "pending": "{seconds} 秒后回答「{name}」：{n}", "pending.cancelled": "已撤销，没有发出。",
    "pending.changed": "没有发出：「{name}」已经不在等这个问题了。",
    "copied": "已复制",
    "none_waiting": "现在没有等你的事。",
    "answer.permission": "这是授权确认。按 → 看清楚再同意。",
    "answer.not_menu": "这一条没有带数字的选项，按 → 回复。",
    "restate.dialog": "它开着一个对话框，先按 → 回答或关掉。",
    "restate.busy": "它正在干活，等它做完再试。",
    "send.draft": "没有发出：输入框还没准备好，或者里面有没发出的草稿。",
    "input.filter": "过滤：名字里的词，或 s:等你、s:完成",
    "new.title": "新建 session", "new.group": "放进「{name}」：",
    "new.agent": "Agent", "new.reading": "正在读取 skill…",
    "new.no_match": "没有匹配的。", "new.runs_here": "在 {path} 运行",
    "new.placeholder": "要 Claude 做什么？   / 选 skill   @ 选 agent、目录、文件",
    "new.folder": "目录",
    "new.model": "模型",
    "new.permission": "权限",
    "new.more": "共 {n} 个，继续输入可缩小范围", "new.default": "默认", "new.empty": "先写要做什么。", "new.no_folder": "没有这个目录。",
    "new.failed": "没有启动：{reason}\n输入的内容还在，按 n 再试。",
    "new.keys_prompt": "回车 开始    Option+回车 换行    ↓ 改目录、模型、权限    Esc 取消",
    "new.keys_menu": "↑ ↓ 选择    回车 选定    Esc 关闭列表",
    "new.keys_folder": "← → 换用过的目录    打字 查找目录    ↑ ↓ 换一项    回车 开始    Esc 取消",
    "new.keys_folders": "↑ ↓ 选择    → 进入子目录    回车 选定    Esc 关闭列表",
    "new.keys_choice": "← → 选择    ↑ ↓ 换一项    回车 开始    Esc 取消",
    "permission.default": "默认", "permission.plan": "只做计划", "permission.acceptEdits": "自动接受改文件",
    "permission.auto": "自动判断", "permission.manual": "每次问我", "permission.dontAsk": "没允许的一律拒绝",
    "armed": "再按一次 Ctrl+X 删除「{name}」", "key.keep": "不删",
    "remove.group": "删除「{name}」里的全部 {n} 个 session？",
    "remove.active": "其中 {n} 个还在进行或等你。", "remove.more": "……还有 {n} 个",
    "remove.title": "删除「{name}」？", "remove.body": "对话记录会保留，之后还能恢复。",
    "confirm": "回车 确认    Esc 取消", "close": "Esc 关闭", "help.title": "全部按键",
    "help.move": "移动和打开", "help.waiting": "处理等你的事", "help.arrange": "整理列表", "help.manage": "管理 session",
    "help.other": "其他",
    "error.no_claude": "找不到 `claude` 命令。请先安装 Claude Code：https://code.claude.com/docs",
    "error.list": "读不到 session 列表：{error}",
}

LANGUAGES = {"en": EN, "zh": ZH}

RESTATE_PROMPT = {
    "en": """I did not follow your last message. Say it again in plain words, and do nothing else:

1. Start with what you need me to decide.
2. Use one real example to show how things are now.
3. List each option and what happens if I pick it.
4. Say which one you recommend, and why.

Leave out code names, field names and labels you made up. If one is unavoidable, say what it is.""",
    "zh": """我没看懂你上一条消息。请用中文大白话重说一遍，不要做别的事：

1. 第一句说清楚要我定什么。
2. 用一个真实例子说明现在是什么情况。
3. 列出每个选项，选了之后会怎样。
4. 说你建议选哪个，为什么。

不要用代码名、字段名和自己编的代号；非提不可时，写清它是什么。""",
}


def system_language() -> str:
    locale = os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or ""
    # Terminals on macOS often use a C locale whatever the system language is
    if sys.platform == "darwin" and not locale.startswith(("zh", "en")):
        try:
            found = subprocess.run(["defaults", "read", "-g", "AppleLanguages"], capture_output=True, text=True, timeout=5)
            locale = found.stdout.strip("() \n\"")
        except (OSError, subprocess.TimeoutExpired):
            pass
    return "zh" if locale.startswith("zh") else "en"


class Texts:
    def __init__(self, language: str = "") -> None:
        self.language = language if language in LANGUAGES else system_language()

    def __call__(self, key: str, **values: object) -> str:
        return LANGUAGES[self.language][key].format(**values)
