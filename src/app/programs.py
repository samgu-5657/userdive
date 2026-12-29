"""The programs in this computer's Start menu, for "open …". Read from Windows; nothing is started here.

They are opened the way the Start menu opens them (explorer.exe shell:AppsFolder\\…), never with a command line.
"""
from __future__ import annotations

import re
import sys

# Not opened by voice: whatever runs commands or changes the system, and games whose anti-cheat might take the assistant's
# mouse and keyboard for a cheat.
NEVER = re.compile(
    r"cmd\.exe|command prompt|命令提示符|powershell|windows ?terminal|^终端$|\bbash\b|\bgit (cmd|gui)|registry|regedit|注册表|msconfig|"
    r"system configuration|系统配置|administrative tools|管理工具|computer management|计算机管理|event viewer|事件查看|services|^服务$|group policy|"
    r"组策略|task scheduler|任务计划|diskpart|disk cleanup|磁盘清理|dfrgui|defrag|碎片|recovery|恢复|memory diagnostics|内存诊断|iscsi|odbc|"
    r"uninstall|卸载|installer|安装程序|setup|python|node\.js|\bidle\b|developer|debuggable|native tools|cross tools|\bwsl\b|ubuntu|remote desktop|"
    r"远程桌面|windows security|windows 安全|defender|防火墙|firewall|安全策略|security policy|^运行$|^run$|组件服务|component services|windows 工具|windows tools|打印管理|"
    r"任务管理器|task manager|快速助手|quick assist|^claude$|kiro|pubg|apex legends|艾尔登法环|elden ring|counter-strike|valorant|riot|faceit|vanguard|anti.?cheat|和平精英|原神|genshin|崩坏|绝区零", re.I)
ALIASES = {"wechat": "微信", "b站": "哔哩哔哩", "bilibili": "哔哩哔哩", "网易云": "网易云音乐", "ppt": "powerpoint", "幻灯片": "powerpoint", "表格": "excel",
           "文件管理器": "文件资源管理器", "资源管理器": "文件资源管理器", "我的电脑": "文件资源管理器", "此电脑": "文件资源管理器", "calculator": "计算器", "paint": "画图",
           "settings": "设置", "系统设置": "设置", "dc": "discord", "camera": "相机", "photos": "照片"}


def plain(text: str) -> str:
    return re.sub(r"[\W_]|软件|应用|程序|客户端|浏览器|^打开|^启动", "", text.lower())


def installed(items: list[tuple[str, str]] | None = None) -> dict[str, dict]:
    """id -> {name, args}: what may be opened. items: (name, address in the Start menu's folder), read from Windows if left out."""
    out = {}
    for i, (name, path) in enumerate(items if items is not None else start_menu()):
        if name and path and not re.match(r"https?:|.*\.(url|html?|pdf|txt|chm)$", path, re.I) and not NEVER.search(name) \
                and not NEVER.search(path.rsplit("\\", 1)[-1]) and not re.search(r'[\r\n\x00"]', path):
            out[f"start_{i}"] = {"name": name, "args": ["shell:AppsFolder\\" + path]}
    return out


def start_menu() -> list[tuple[str, str]]:
    if sys.platform != "win32":
        return []
    import comtypes
    import comtypes.client
    comtypes.CoInitialize()
    try:
        items = comtypes.client.CreateObject("Shell.Application", dynamic=True).NameSpace("shell:AppsFolder").Items()
        return [(str(items.Item(i).Name), str(items.Item(i).Path)) for i in range(items.Count)]
    except Exception:  # noqa: BLE001 - then only the built-in four can be opened
        return []


def match(said: str, programs: dict[str, dict]) -> list[str]:
    """Ids of the programs meant: one if it is clear, several if not, none if there is no such program."""
    want = plain(ALIASES.get(plain(said), said))
    if not want:
        return []
    names = {i: plain(p["name"]) for i, p in programs.items() if not i.startswith("set_")}
    for fits in (lambda n: n == want, lambda n: n.startswith(want), lambda n: want in n, lambda n: len(n) > 1 and n in want):
        hits = [i for i, n in names.items() if n and fits(n)]
        if hits:
            shortest = min(len(names[i]) for i in hits)
            best = [i for i in hits if len(names[i]) == shortest]
            return best[:1] if len({names[i] for i in best}) == 1 else best
    return []
