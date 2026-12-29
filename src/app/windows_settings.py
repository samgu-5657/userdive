"""Pages of the Windows settings: which one is meant, and which ones are left to the user."""
from __future__ import annotations

import re

# What the user may say -> page. The first that fits counts, so the more special ones come first.
PAGES = (
    ("nightlight", "夜间模式|护眼|夜灯|night ?light", "夜间模式"),
    ("easeofaccess-mousepointer", "指针|光标", "鼠标指针"),
    ("easeofaccess-display", "文本大小|文字大小|字体大小|字太小|字大", "文本大小"),
    ("display", "显示|亮度|分辨率|缩放|刷新率|hdr|屏幕|display|bright", "显示"),
    ("notifications", "通知|勿扰|免打扰|notification", "通知"),
    ("powersleep", "电源|睡眠|休眠|息屏|熄屏|关屏|power|sleep", "电源"),
    ("storagesense", "存储|磁盘|硬盘|空间|storage", "存储"),
    ("clipboard", "剪贴板|剪切板|clipboard", "剪贴板"),
    ("multitasking", "多任务|分屏|贴靠|虚拟桌面", "多任务"),
    ("bluetooth", "蓝牙|bluetooth", "蓝牙和设备"),
    ("printers", "打印机|扫描仪|printer", "打印机"),
    ("devices-touchpad", "触摸板|触控板", "触摸板"),
    ("mousetouchpad", "鼠标|mouse", "鼠标"),
    ("regionlanguage", "语言|输入法|地区|区域|language", "语言和区域"),
    ("typing", "键盘|打字|输入|typing|keyboard", "输入"),
    ("network-airplanemode", "飞行模式|airplane", "飞行模式"),
    ("network-mobilehotspot", "热点|hotspot", "移动热点"),
    ("network-vpn", "vpn", "VPN"),
    ("network-proxy", "代理|proxy", "代理"),
    ("network-wifi", "wi-?fi|无线网", "Wi-Fi"),
    ("network-status", "网络|上网|以太网|network", "网络"),
    ("personalization-background", "壁纸|桌面背景|背景|wallpaper", "背景"),
    ("personalization-colors", "深色|浅色|暗色|亮色|黑色模式|白色模式|主题色|颜色|透明|dark|colou?r", "颜色"),
    ("lockscreen", "锁屏|屏保|屏幕保护", "锁屏"),
    ("themes", "主题|theme", "主题"),
    ("personalization-start", "开始菜单|start menu", "开始菜单"),
    ("taskbar", "任务栏|taskbar", "任务栏"),
    ("startupapps", "开机启动|自启动|启动项|自动启动|startup", "启动应用"),
    ("defaultapps", "默认|default", "默认应用"),
    ("appsfeatures", "已安装|应用|软件|程序|apps", "安装的应用"),
    ("dateandtime", "时间|日期|时区|时钟|time|date", "日期和时间"),
    ("gaming-gamemode", "游戏模式|game mode", "游戏模式"),
    ("windowsupdate", "更新|update", "Windows 更新"),
    ("sound", "声音|音量|扬声器|耳机|输出设备|麦克风|sound|speaker", "声音"),
    ("about", "关于|配置|系统信息|电脑名|版本|about", "系统信息"),
)
# Security, sign-in, permissions and resetting the computer: nothing to be changed by an assistant.
OWN_HANDS = re.compile(r"安全|防火墙|病毒|defender|密码|登录选项|pin|指纹|人脸|账户|账号|隐私|权限|恢复|重置|出厂|开发者|远程|激活|加密|bitlocker|uac|"
                       r"security|firewall|password|account|privacy|permission|reset|recovery|developer|remote", re.I)
ALLOWED = re.compile(r"ms-settings:[a-z-]+")


def pages() -> dict[str, dict]:
    """id -> {name, args}, in the form of app.programs."""
    return {f"set_{page}": {"name": f"设置：{name}", "args": [f"ms-settings:{page}"]} for page, _, name in PAGES}


def page_for(topic: str) -> str | None:
    return next((f"set_{page}" for page, says, _ in PAGES if re.search(says, topic, re.I)), None)
