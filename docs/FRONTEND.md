# 前端：结构、设计规则和与后端的约定

前端用 [Avalonia](https://github.com/AvaloniaUI/Avalonia) 12.2.2 和 .NET 10 写成，代码在 `frontend/`。它只负责显示和传话，做什么、能不能做，仍由 Python 后端决定。

```text
frontend/
├── src/Userdive.App/       所有看得见的东西：主题、澪汐、页面、状态。没有窗口，桌面和网页共用
├── src/Userdive.Desktop/   桌面程序：主窗口、悬浮澪汐、她旁边的气泡、确认框，启动并看管 Python
├── src/Userdive.Landing/   官网的页面，里面嵌着真正的主窗口和一个演示后台
├── src/Userdive.Site/      把官网放进浏览器（WebAssembly）
└── tests/Userdive.Tests/   不用屏幕的测试，会把每一页真的画出来
src/bridge/                 Python 这一侧的桥
```

## 设计规则

1. **只有三种颜色**：底色 `#F7F8FC`、墨色 `#161B33`、强调色 `#5B4BFF`。更浅的都是它们的半透明。夜晚时底色和墨色对调。颜色只写在 `Theme.axaml`，网页的首屏样式抄同样三个值。
2. **状态不靠颜色区分**，靠澪汐的表情、姿势、小图标和文字。
3. 标题用得意黑，正文用系统中文字体；网页和缺字体的 Linux 用自带的 Noto Sans SC。
4. 会动的东西都要听“安静一点”的设置；网页还要听系统的“减少动态效果”。网页上的澪汐固定不动（`Figure.IsPainted`），逐层动起来在浏览器里太卡。
5. 说清楚没有的功能，不放点了没反应的按钮。

澪汐的样子（`Look`）：`off` 待命、`listening` 在听、`thinking` 在想、`acting` 在做、`paused` 停一半、`ask` 问你、`halted` 停手、`speaking` 在读、`gone` 后台不在。

她的设定、衣装、表情和软件图标见 [CHARACTER.md](CHARACTER.md)。立绘是插画，不受三种颜色的限制，但只能是蓝紫、白和少量浅粉。

## 和后端的约定

桌面程序启动 `python -m bridge --data 数据文件夹 --window-process 自己的进程号`，两边用标准输入输出传一行一个的 JSON。不开端口，别的程序连不进来；窗口没了，标准输入就关了，后端会停下任务、松开按键、关掉模型，然后退出。

控制器仍是 `app.main.Desk`，桥只是换掉它的四种窗口（`Home`、`Ball`、`VoiceBar`、`ConfirmDialog`）。**后端改了这些，要同时改桥：**

| 后端的东西 | 桥里对应 |
|---|---|
| `Desk` 对 `self.home` / `self.ball` / `self.strip` 的调用 | `src/bridge/views.py` |
| `Desk` 的按钮方法和构造参数 | `src/bridge/desk.py` 里的 `_orders` |
| `Settings` 里能在设置页改的项 | `CHANGEABLE` 和 `SettingsModel.cs` |
| `Agent`、`Interpreter`、`Conversation`、`PlanOnly` 的构造 | `src/bridge/elsewhere.py` 的 `PlanSession`（macOS、Linux） |
| `Speaker` 的声音 | `src/app/own_voice.py`：澪汐的声音由 `backend/voice/tts-server.exe` 生成，只听 `127.0.0.1`；没有引擎或模型时用 Windows 的语音 |
| `hands.OWN_PROCESSES` | 前端的进程号会加进去，免得助手操作自己的窗口 |

`tests/test_bridge.py` 会在三个系统上检查这些。

**前端发出：** `{"do": 名字, "args": [...]}`。只认 `RemoteDesk._orders` 里列出的名字，参数个数和类型不对就忽略。

**后端发出：** `{"event": 名字, ...}`：

| event | 内容 |
|---|---|
| `hello` | `protocol`、`platform`、`can_act`、`data`、`settings`、`choices` |
| `write` | `kind`（you / result / hint / bad）、`text` |
| `state`、`face` | 方式、状态文字、麦克风、忙不忙；澪汐的样子 |
| `model`、`models`、`model_line` | 模型状态；文件列表；“试一试”的一行结果 |
| `card` | 显卡：`name`、`memory`（总显存）、`part`（所有程序一共用了百分之几）、`words`（已用和还剩）、`program`（用哪个模型程序）、`advice`（按显存推荐哪个模型、多大，见 `app/advice.py`）。约两秒看一次，变了才发 |
| `loading` | 模型载入了多少，`part` 从 0 到 1，按读过的文件大小量出来 |
| `doing` | 正在做哪一步 `text`、已经几秒 `seconds`；没有在做事时是空的 |
| `speech` | 听写模型：`rows[]`、正在用的 `using`、文件夹、上次更换的结果 `line`。只在 Windows 上有 |
| `guide` | 还缺哪些文件：`steps[]`。每一步的 `files[]` 是要下载的文件：`of`（属于哪个模型）、`name`、`size`、`link`、`note` |
| `memory`、`setting`、`setting_line` | 记忆；改好的设置；保存结果 |
| `ball`、`ball_state`、`strip` | 悬浮澪汐和她旁边的气泡（她不在桌面上时，两个都没有）；`through` 为真时鼠标点击要穿过她和气泡 |
| `confirm`、`confirm_over` | 要问用户的事；问题已经结束 |
| `window`、`open_folder` | 请窗口出现（提醒到点时也是）、把光标放进输入框；打开文件夹 |
| `trouble`、`fatal` | 出了一次错；后端没法继续 |

**确认框的规则没有变**：倒计时和决定都在 Python 一侧，没回答、答晚了、前端没了，都算不同意。键盘焦点一开始在“不要做”上，按回车或 Esc 都不会同意。

## 三个系统的差别

动手操作、急停键、接管检测都靠 Windows 的接口。macOS 和 Linux 上，桥用 `elsewhere.py` 里的替身让代码能导入，会话换成 `PlanSession`：能理解、回答和列计划，没有执行器，也不会调用任何操作。

用户的数据在：Windows `%LOCALAPPDATA%\Userdive`，macOS `~/Library/Application Support/Userdive`，Linux `~/.local/share/userdive`。从源码运行时用项目文件夹本身，和 `scripts/home.py` 共用设置。

## 开发

需要 .NET SDK 10（版本见 `frontend/global.json`），只改网页时再装 `dotnet workload install wasm-tools`。

```powershell
dotnet run --project frontend/tests/Userdive.Tests
```

设了环境变量 `USERDIVE_PICTURES`，测试会把每一页存成图片。

```powershell
dotnet run --project frontend/src/Userdive.Desktop
```

> 上面这条会打开真正的助手，点“打开澪汐”或直接写一句，就能操作电脑。编程助手不要运行它；要看界面请用测试画的图片，或加 `-- --check`，它只打开窗口自检，不启动模型，也没有执行器。
