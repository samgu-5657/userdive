# 澪汐（Lingxi）

住在你电脑里的桌面助手。你说，她听着呢。

用说话或打字指挥你的 Windows 电脑。模型、看图、听写和朗读**全部在你自己的电脑上运行**，不连任何云端服务。

![主页](docs/images/new-home.png)

![澪汐的表情](docs/images/new-moods.png)

立绘是在本机用 AI 生成的原创形象，设定见 [CHARACTER.md](docs/CHARACTER.md)。

你可以这样说：

- “打开记事本，写上明天下午三点开会，然后保存”
- “点一下右上角的刷新按钮”
- “把网页上的会议时间抄到记事本里”
- “网页上写的订单号是多少，告诉我”

> 开发中，第一版（1.0）正在验收。它在自制的练习网页上测得比较充分，真实网站测得很少，请先别让它碰重要的东西。

**[官网：先在网页里玩一下](https://samgu-5657.github.io/userdive/)**　·　**[下载](https://github.com/samgu-5657/userdive/releases)**　·　[更新日志](CHANGELOG.md)

| 系统 | 安装包 | 能做什么 |
|---|---|---|
| Windows 11 | MSI | 全部功能 |
| macOS 14 及以上（苹果芯片，暂时没有 Intel 版） | DMG | 管理模型、聊天、看计划 |
| Linux x86_64 | AppImage | 管理模型、聊天、看计划 |

安装包自带 .NET 和 Python。Windows 版还带着听写模型、停止词模型和澪汐的声音，所以约 1.4 GB；大模型和它的视觉文件要自己[在 Hugging Face 上下载](docs/USER_GUIDE.md#大模型在-hugging-face-上下载)。打开后的“指南”会一步步告诉你缺什么、放在哪里。安装包还没有签名：Windows 弹出“Windows 已保护你的电脑”时，点“更多信息”，再点“仍要运行”；[为什么会弹](https://samgu-5657.github.io/userdive/)。

## 目录

- [怎么打开和使用](#怎么打开和使用)
- [换模型](#换模型)
- [它能做什么](#它能做什么)
- [需要什么电脑](#需要什么电脑)
- [安全机制](#安全机制)
- [隐私说明](#隐私说明)
- [当前进度](#当前进度)
- [给开发者](#给开发者)
- [已知问题](#已知问题)
- [致谢](#致谢)
- [许可证](#许可证)

## 怎么打开和使用

装了安装包的话，直接打开“澪汐”（0.1.0 里叫“桌面助手”），跟着“指南”做。下面说的是从源码运行的旧界面。

第一次用，先双击 `install.cmd`：它装好运行环境，列出还缺哪些模型文件，并问你要不要在桌面放快捷方式。一步一步的说明见[使用说明](docs/USER_GUIDE.md)。在全新的电脑上从零安装还没有测过。

之后双击桌面上的“桌面助手”，主页上有三种用法：

| 用法 | 怎么用 |
|---|---|
| **用说的** | 打开悬浮小球。点一下开始说话，说完一句它就去做，然后接着听；再点一下关掉麦克风 |
| **用打字的** | 在主页下面输入要做的事，按回车 |
| **只看计划** | 说或打字都行，它只告诉你打算怎么做，不操作电脑 |

![悬浮小球](docs/images/ball.png)

**悬浮小球**一直在最前面，可以拖到任何地方。大圆是麦克风，旁边两个小按钮是“暂停 / 继续”和“回主页”。灰色是麦克风关，绿色是在听，蓝色是在做，橙色是停在一半，红色是刚被你喊停。

- **让它停下**：说“停止”、动一下鼠标，或按 **Ctrl+Alt+Shift+S**。它做事时请别碰鼠标键盘。
- **接着做**：暂停或被你的鼠标打断后，点“继续”或说“继续”，它从停下的那一步接着做。说“停止”就不再接着做了。
- **读出结果**：主页左下角可以打开。用 Windows 自带的中文语音。它读的时候不听麦克风，免得听到自己；点一下小球就不读了。没打开时，也可以说“再读一遍”。
- **设置**：小球大小、朗读速度、说话的快捷键、笔记保存位置，都在主页的“设置”里。
- 不想用窗口的话，`start.cmd` 是文字菜单，功能差不多，里面还可以看 AI 玩扫雷和接金币。

## 换模型

主页的“模型”页显示现在用的是哪个模型，也在那里换：

1. 下载 `.gguf` 模型文件。要能看图的话，还要同一个模型的视觉文件，文件名里一般有 `mmproj`。
2. 点“打开模型文件夹”，把文件放进去（默认是 `桌面\rocm\models`；`桌面\rocm` 和桌面上的也找得到）。
3. 点“刷新”，再点那个模型后面的“使用”。

视觉文件和放在显卡上的层数会自动配好，也可以自己填。换完点一次“试一试这个模型”：它出 7 句指令和 4 道看图题，告诉你这个模型够不够用。

按显卡的显存选（“模型”页会写你的显存有多大、推荐哪个；下载地址在“指南”、[使用说明](docs/USER_GUIDE.md#大模型在-hugging-face-上下载)和[官网](https://samgu-5657.github.io/userdive/#models)里，官网还写了怎么自己挑）：

| 显存 | 推荐 | 大小（另加视觉文件） | 测过没有 |
|---|---|---|---|
| 20 GB 或更大 | Qwen4-35B Q3_K | 38.4 GB，其中 21.8 GB 留在硬盘上，不占显存 | 在 20 GB 的显卡上测过 |
| 16 GB | Qwen4-35B IQ2_S | 35.1 GB，其中 21.8 GB 留在硬盘上 | 没测过 |
| 12 GB，10 GB 也行 | Qwen3.5-9B Q4_K_M | 5.6 GB | 没测过 |
| 8 GB | Qwen3.5-4B Q4_K_M | 3.0 GB | 没测过 |
| 更小 | Open-Skydive-Reflex-4B | 3.0 GB | 只在 20 GB 的显卡上测过：快，但听指令不够准（7 句对 5 句） |

### 显卡用哪个模型程序

澪汐会认出你的显卡，并逐个问已经放好的 `llama-server` 能不能用它，然后自动选合适的那个；“指南”页会告诉你该下载哪个。几个版本可以同时放着，每个放在 `桌面\rocm` 下面自己的文件夹里，名字随意。

| 显卡 | 下载哪个（[同一页](https://github.com/ggml-org/llama.cpp/releases/tag/b13662)） | 测过没有 |
|---|---|---|
| NVIDIA RTX 20 / GTX 16 系及更新 | `llama-b13662-bin-win-cuda-13.5-x64.zip` 和 `cudart-llama-bin-win-cuda-13.5-x64.zip`，解压到同一个文件夹 | **没有在 NVIDIA 显卡上测过** |
| AMD | `llama-b13662-bin-win-rocm-10.0-x64.zip` | RX 7900 XT 上一直在用 |
| 更老的 NVIDIA、Intel，或 ROCm 不支持的 AMD | `llama-b13662-bin-win-vulkan-x64.zip` | 只在 RX 7900 XT 上测过：看新图比 ROCm 慢，其他差不多 |

程序不会自己下载模型。新模型能不能用，还要看你的 `llama-server` 版本认不认识它。

## 它能做什么

- 打开开始菜单里的软件、文件夹和网页；切换、关闭、放大缩小窗口；调音量，控制音乐。
- **没专门教过的事，它会看着屏幕一步步试**：“看看我周四有什么课”“把快到期的书续借一下”“改成深色模式”。
- 它做的时候可以直接插话纠正：“在上面”“不是这个”。名字听错时，它会按读音和数字去对屏幕上的字。
- 记住经验：你常说的词、常去的网站、做成过的步骤。在主页的“记忆”页能看、能删、能关掉。
- 在自己新建的记事本文件里写字并保存（默认在“文档\LCA”），不碰你原有的标签和文件。
- 上网搜索；回答简单的问题；记得前面几句话，可以直接纠正它：“不是，我说的是……”。
- 改 Windows 设置（蓝牙、深色模式、亮度等），设提醒，截图。安全、账户和权限类设置让你自己改。
- **自己玩单机游戏**：“你来玩这个游戏”。没教过的也会试着看懂规则；2048、推箱子、走迷宫、关灯、几子连线这几类会精确计算。目前只适合等人走一步的游戏，还没有在真实游戏里试过。
- 点按钮、滚动页面；把网页上的文字抄到记事本、填进空的输入框，或直接告诉你。
- 只读地检查一个 VS Code 项目，找语法和格式错误并总结。
- 弹窗挡住、按钮移动、网页加载慢时，会自己换办法；按钮改了名字会先问你。

**不会做**：删除文件、发消息、付款、输入密码。命令行、注册表等系统工具，和带反作弊的游戏，它不会打开。要按“发送”“提交”“同意”“下载”这类按钮时，会先弹框问你。

## 需要什么电脑

只在这一台电脑上开发和测试过：

| 项目 | 配置 |
|---|---|
| 系统 | Windows 11，单显示器 2560×1440，100% 缩放 |
| 显卡 | AMD RX 7900 XT 20 GB（ROCm 版 `llama-server`，build 13662） |
| 模型 | [Qwen4-35B Q3_K 和它的视觉文件](https://huggingface.co/ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF)；听写和停止词用 [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) 的两个小模型，在处理器上运行 |
| Python | 3.12 |

默认模型会占满约 20 GB 显存，用的时候请先关掉游戏。

## 安全机制

"实机"指模拟输入实机测试，"物理"指物理输入人工测试。

| 机制 | 说明 | 验证情况 |
|---|---|---|
| dry-run 默认开启 | 未调用 `enable_live()` 前，所有有副作用的动作只返回"将要执行"的描述 | 实机通过 |
| 坐标校验 | 必须有限、在虚拟桌面内、落在某个显示器上，进程必须是 per-monitor DPI aware | 仅单元测试 |
| 权限按钮永不自动操作 | 名称匹配 Allow / Deny / 允许 / 拒绝 / 授权 等的控件，以及权限弹窗里的所有控件，鼠标点击和 UIA Invoke 都会被拦截，即使有确认回调也一样 | 实机通过（测试窗口的 Allow 按钮） |
| 安全提示窗口 | UAC、Windows 安全中心等窗口在前台时拒绝一切输入 | 实机只用标题为 "Windows Security" 的假窗口测过；真实 UAC 未测 |
| 受保护进程 | 不向 Kiro、consent.exe 等进程发送输入 | Kiro：实机通过（点击用 dry-run 验证）；其他进程仅单元测试 |
| 危险操作需确认 | 删除、发送、支付、安装类按钮，Alt+F4 等快捷键，关闭非自己打开的窗口，移动 / 重命名文件 | "关闭非自己打开的窗口"实机通过；其余仅单元测试 |
| 紧急停止 | Ctrl+Alt+Shift+S 全局快捷键或 API；停止后释放所有按键，拒绝后续动作 | 实机通过，物理按键通过 |
| 用户接管检测 | 低级钩子（`WH_MOUSE_LL` / `WH_KEYBOARD_LL`）：非注入的鼠标移动（≥3 px）、按键、滚轮和键盘输入立即暂停；Agent 自己的 `SendInput` 带标记，忽略；钩子不健康时拒绝写入。另保留光标位置比对 | 实机通过；物理基础场景通过，[部分场景未测](#接管检测尚未验证的场景) |
| 写入授权 | 底层写函数（`SendInput`、窗口、启动程序、文件、剪贴板、UIA 模式）只在 `execute()` 授权范围内可用。这是防误用，不是针对同进程恶意代码的安全边界 | 仅单元测试 |
| 暂停 / 停止规则 | 暂停或接管时一律拒绝写入动作、释放所有按住的键和鼠标键；只读查询（窗口、应用、UIA、文件列表）照常可用。紧急停止后默认全部拒绝，直到 `reset()` | 实机通过；物理接管后的拒写、可读和释放通过 |
| 重复动作拦截 | 同一动作 ID 不执行两次；0.3 s 内相同动作被拒绝 | 仅单元测试 |
| 应用启动受控 | 只能按配置中的应用 ID 启动，参数只能是网址或已存在的本地路径，不执行任意命令 | 仅单元测试 |
| 文件操作受限 | 只能在配置的目录内操作，没有删除功能 | 仅单元测试 |

安全机制目前还有需要处理的问题，见[已知问题](#已知问题)和 [docs/ROADMAP.md](docs/ROADMAP.md)。

### 接管检测尚未验证的场景

以下场景没有验证过，不能视为通过：

- 管理员窗口作为前台窗口时的行为。
- Windows Hook 长时间运行的稳定性，以及是否可能被系统移除。

## 隐私说明

- 声音只留在内存里，用完就丢，不写硬盘。朗读用澪汐自己的声音（要先下载模型）或 Windows 自带的语音，都在本机。
- 你说的话、打的字会随模型请求记在本机的 `logs/` 里，不会上传。不想留就删掉这个文件夹。
- 记住的经验在 `config/memory.json`，只在本机，不入库。不记你写的内容和密码；做法里会有按过的按钮名字。
- `logs/` 保存每一次模型请求和回复（图片只记录尺寸，不保存内容），已在 `.gitignore` 中排除。
- `reports/*.png` 是真实桌面截图，可能包含其他应用和浏览器标签的内容，已排除。
- `reports/`（含 `reports/runs/`）的文件中有窗口标题、控件名称、输入事件时间等桌面信息。上传到公开仓库前请先检查。

## 当前进度

| 里程碑 | 内容 | 状态 |
|---|---|---|
| M0 | 可靠地操作窗口、鼠标、键盘 | 完成 |
| M1 | 底座：截图、接管检测 | 代码完成，剩一小时观察和管理员窗口 |
| M2 | 在屏幕上找对按钮 | 完成：223 个目标找对 96.4% |
| M3 | 听懂文字指令 | 完成：三个固定任务实机 30/30 |
| M4 | 听懂语音 | 真人连续喊停 20/20，最慢 0.9 秒；剩 30 分钟误触发和断网测试 |
| M5 | 多步骤任务，出错自己调整 | 完成：5 种 5–8 步任务实机 25/25 做到，五种故障全部过关（自制网页） |
| M6 | 长时间稳定 | 进行中：试跑 9 个任务正常，8 小时测试还没跑 |
| 2.0 | 看懂并自己玩游戏 | 开始：自制扫雷实机 3 局赢 2 局，接金币 3 局没撞过石头 |

详细数据见 [docs/MILESTONES.md](docs/MILESTONES.md)，14 项验收见 [docs/ROADMAP.md](docs/ROADMAP.md)。

## 给开发者

```text
src/
├── bridge/         让新界面（frontend/）接上主页背后的逻辑
├── app/            主页背后的逻辑：设置、模型文件、启停模型、会话、朗读
├── ui/             主页、悬浮小球、状态条、确认框
├── agent/          听懂指令、列计划、一步步执行并核对、出错换办法
├── speech/         麦克风、听写、停止词、连续对话
├── locator/        在屏幕上找按钮：先用控件信息，找不到再看图
├── executor/       唯一能操作电脑的部分，在独立进程里运行；含急停和接管检测
├── model_client/   连接本机的 llama-server，拒绝非本地地址
├── guard/  uia/  screen/   写入授权、Windows 控件信息、截图和坐标
└── games/          扫雷、接金币
frontend/           新界面和官网（Avalonia，C#），见 docs/FRONTEND.md
packaging/          三个系统的安装包，见 docs/RELEASING.md
practice/           自制的练习游戏
scripts/            入口、实机测试和跑分（scripts/bench）
tests/              单元测试，全部用假对象，不操作电脑
config/             配置；local.json 是你在主页里改的设置，不入库
```

装开发依赖并跑单元测试（PowerShell，项目根目录）：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest
```

会真的操作鼠标键盘的脚本都列在 [AGENTS.md](AGENTS.md) 里。编程助手请先读那个文件。

### 配置

所有配置都在 `config/` 下，代码里不写死地址或路径。

| 文件 | 主要内容 |
|---|---|
| `model_client.toml` | `base_url`（默认 `http://127.0.0.1:8080/v1`）、`api_key`、`model`、各类超时、`max_retries`、`raw_log_dir`、图片 token 上下限 |
| `executor.toml` | `dry_run`（默认 `true`）、动作超时、紧急停止和暂停快捷键、受保护进程、权限按钮和危险按钮的匹配规则、禁止的快捷键、允许的文件目录 |
| `applications.toml` | 可启动的应用：Notepad、Edge、Chrome、VS Code 的 ID、路径、进程名 |

模型客户端也接受环境变量：`LCA_MODEL_BASE_URL`、`LCA_MODEL_API_KEY`、`LCA_MODEL_ID`。

模型地址只接受本机回环地址（`127.0.0.1`、`localhost`）。局域网私有地址需要显式设置 `allow_lan = true`；其他主机名一律拒绝，防止误连到云端。

### 使用示例

#### 模型客户端

```python
from model_client import LocalModelClient, encode_image, user_message

with LocalModelClient() as cl:
    h = cl.health()
    print(h.online, h.model_id, h.vision, h.n_ctx)

    r = cl.chat([user_message("1+1等于几？")], max_tokens=16)
    print(r.content, r.latency_s, r.tokens_per_second)

    # 流式输出：逐块返回文字，可在其他线程调用 stream.cancel() 取消
    stream = cl.stream_chat([user_message("用一句话介绍北京。")])
    for delta in stream:
        print(delta, end="", flush=True)
    print("\n首 token:", stream.result().first_token_s)

    # 图片请求：默认缩放到 1708×952（2074 个图片 token），记录原始尺寸和实际发送尺寸
    img = encode_image("reports/calibration_screenshot.png")
    print(img.original_size, img.sent_size)
    r = cl.chat([user_message("这张截图里有哪些菜单？", [img])])
```

#### UI-TARS 原生动作 → 屏幕坐标

```python
from model_client import LocalModelClient, build_computer_use_messages, encode_image, parse_uitars_output
from screen.coordinate_mapper import Region, pixels_to_screen

img = encode_image("screenshot.png")
with LocalModelClient() as cl:
    r = cl.chat(build_computer_use_messages('Click the "Help" menu.', img), max_tokens=200)
act = parse_uitars_output(r.content).actions[0]          # 例如 click(start_box='(252,12)')
x, y = pixels_to_screen(*act.start, img.sent_size, Region(0, 0, 2560, 1440))
print(act.action_type, (x, y))                            # 只解析，不执行
```

#### 执行器

```python
from executor import ExecutorController

ctl = ExecutorController()                 # 默认 dry-run：不会真的操作电脑
r = ctl.click(800, 450)
print(r.to_dict())
# 目标位置是普通窗口时：{'success': True, 'action': 'click', 'dry_run': True, ...}
# 安全检查在 dry-run 下照样生效。例如该位置是受保护的 Kiro 窗口时：
# {'success': False, 'action': 'click', 'dry_run': True, 'error_code': 'blocked',
#  'error': "input to Kiro.exe (...) is protected by policy", ...}

ctl.enable_live()                          # 显式开启真实操作
ctl.start_hotkeys()                        # 注册 Ctrl+Alt+Shift+S 紧急停止、Ctrl+Alt+Shift+P 暂停
r = ctl.launch_application("notepad")      # 按应用 ID 启动，不执行任意命令
r = ctl.execute({"action": "hotkey", "parameters": {"keys": ["ctrl", "s"]}})
ctl.close()
```

所有动作都返回结构化结果：`success`、`action`、`duration_ms`、`error`、`error_code`、`dry_run`、`data`。

完整的验收演示：

```powershell
.\.venv\Scripts\python.exe scripts\phase2_demo.py          # dry-run，只打印将要执行的动作
.\.venv\Scripts\python.exe scripts\phase2_demo.py --live --auto-stop   # 真实执行并演示紧急停止
```

### 测试

测试分四类，彼此独立。后两类都在真实桌面上运行，区别是"用户输入"从哪里来：

| 类型 | 命令 | 需要 | 会操作电脑 |
|---|---|---|---|
| 单元测试（假后端） | `.\.venv\Scripts\python.exe -m pytest` | 无 | 否 |
| 真实模型测试 | `.\.venv\Scripts\python.exe -m pytest -m live tests\live` | 8080 模型服务 | 否（只读取已有截图） |
| 模拟输入实机测试（"用户输入"由程序注入） | `powershell -ExecutionPolicy Bypass -File scripts\run_live_actions.ps1` | 无人使用电脑 | **是** |
| 物理输入人工测试（真人移动鼠标、按键） | `.\.venv\Scripts\python.exe scripts\manual_takeover_check.py` | 有人按提示操作，约两三分钟 | **是** |

模拟输入实机测试的注意事项：

- 输入只发到测试自己创建的独立测试窗口，并且有窗口白名单。
- 运行期间不要碰鼠标和键盘（包括点击 IDE 里的命令确认框），否则接管检测会暂停执行器，测试失败。
- 任何一项失败就停止，不再发送输入。
- Notepad 端到端测试默认跳过，需要单独运行（先关闭记事本窗口）：

  ```powershell
  $env:LCA_LIVE_ACTIONS = "1"; $env:LCA_LIVE_NOTEPAD = "1"
  .\.venv\Scripts\python.exe -m pytest -m live_actions tests\live_actions\test_live_actions.py -k notepad
  Remove-Item Env:LCA_LIVE_ACTIONS, Env:LCA_LIVE_NOTEPAD
  ```

  记事本会把以前的标签恢复到同一窗口，测试只在确认当前标签是自己的临时文件时才输入，结束时只关闭自己的标签，窗口留给用户。
- 应用启动测试也需要单独运行，会依次弹出并关闭 5 个窗口，不发送鼠标键盘输入：

  ```powershell
  $env:LCA_LIVE_ACTIONS = "1"; $env:LCA_LIVE_APPS = "1"
  .\.venv\Scripts\python.exe -m pytest -m live_actions tests\live_actions\test_live_launch.py
  Remove-Item Env:LCA_LIVE_ACTIONS, Env:LCA_LIVE_APPS
  ```

物理输入人工测试的操作提示显示在测试窗口下方的提示条上。随时按 Ctrl+Alt+Shift+S 可以终止整轮。

两类实机测试的报告按运行时间分别保存在 `reports/runs/`，从不覆盖。`reports/phase2_live_actions.json` 是旧版本留下的文件，不再更新。

#### 最近结果（Phase 2.5，2026-12-25）

| 类型 | 结果 | 报告（`reports/runs/`） |
|---|---|---|
| 单元测试 | 166/166 通过（2026-12-27 增加到 184 个，全部通过，未单独存报告） | `pytest_mock_phase25_20261225_201110.txt` |
| 模拟输入实机测试 | 48 通过、1 跳过（Notepad）、0 失败 | `phase25_round1_summary_20261225_205006_986.txt` |
| Notepad 端到端（2026-12-27 单独运行 2 次） | 每次 1/1 通过 | `phase2_live_actions_20261227_222748.json`、`phase2_live_actions_20261227_224012.json` |
| 演示脚本 `--live --auto-stop`（2026-12-27） | 全部步骤通过 | `phase2_demo_live_20261227_223926.txt` |
| 应用启动：Edge、Chrome、VS Code（2026-12-27） | 5/5 通过 | `phase2_live_launch_20261227_224333.json` |
| M1 实机验证（2026-12-27）：安全与回归、模拟接管、截图坐标、应用启动 | 57 通过、1 跳过（Notepad）、0 失败 | `phase25_live_takeover_sim_20261227_225808.json`、`m1_live_capture_20261227_225828.json`、`phase2_live_launch_20261227_225831.json` |
| 物理输入人工测试：基础场景 | 7/7 通过 | `phase25_manual_takeover_20261225_221709.json` |
| 物理输入人工测试：边界场景（2026-12-27） | 7/7 通过 | `phase25_manual_takeover_20261227_225959.json` |

历史结果（Phase 2，执行器重构之前）：实机安全机制 12/12、回归 15 通过 1 跳过；首次实机测试 15/16（Notepad 失败）。真实模型测试 11/11 通过（Phase 1，之后未重跑）。

### 坐标系统

UI-TARS-1.5 基于 Qwen2.5-VL，**输出的是发送给模型的那张缩放后图片上的绝对像素坐标**（不是 0–1000 相对坐标，也不是原始截图像素）。这一点按官方文档确认，并经过实测验证（`reports/coordinate_calibration.json`）：

- 13 个样本中，按模型图片像素换算有 5 次落在真实控件内，另外两种解释为 0 次。
- 模型认对元素的 5 次误差为 1.0–18.1 px，没有发现系统性偏移。
- 换算公式：`屏幕x = 区域左边 + 原始x × 区域宽 / 发送图宽`，y 同理。

截图会预先缩放到 28 的倍数（默认 1708×952），使 llama.cpp 不再二次缩放，模型看到的图片尺寸是确定的。

## 已知问题

- **主页、悬浮小球、暂停后接着做和朗读是 2026-12-28 新加的**：启动、换模型和只看计划用真模型试过；用户在真实使用中试过说话和小球；暂停后接着做和出声朗读还没有确认过。
- **看着屏幕一步步做**（2026-12-29）只在模拟网页上测过：12 个任务都做到。真实网页更乱，会走错；它说“看起来做到了”时请看一眼。
- **Windows 11 记事本中不能依赖模拟按键输入文字。** 中文输入法（键盘布局 0x0804）会改写 Unicode 模拟输入，之后的 Ctrl+S 也被吞掉。普通 Win32 输入框中同样的文字完全正确。用 UI Automation 写入可以绕开，Ctrl+S 也正常。
- **Notepad 测试与用户的标签共用窗口**：记事本会恢复上次会话的标签（可能有未保存内容）。测试中途失败时会停止输入并保留窗口，可能留下一个 `lca_phase2_` 开头的标签，需要手动关闭。
- `scripts/phase2_demo.py --live` 与 Notepad 测试共用标签保护（`executor/own_tab.py`），运行前需要先关闭记事本。
- **剪贴板粘贴输入已实现但未实测**，默认关闭。它存在恢复剪贴板失败、与用户复制操作冲突的风险。
- 浏览器已在运行时带网址启动，执行器靠现有窗口的标题变化或切到前台来判断成功。如果页面标题与原来完全相同，窗口又不在前台，仍会超时，并提示先检查再重试。
- 接管检测仍有两项未验证，见[尚未验证的场景](#接管检测尚未验证的场景)。
- 执行器启动时如果用户正在移动鼠标，第一个动作可能在接管判定出来之前已经移动了一次光标（模拟输入实机测试中观察到一次）。
- 其他程序用 `SetCursorPos` 移动光标不会经过钩子（实测），只能靠光标位置比对发现；比对发生在鼠标 / 键盘动作开始时和键盘动作执行期间，拖动、滚动过程中不做。
- 由其他软件注入的输入（鼠标键盘驱动的宏、远程控制、屏幕键盘）默认不算用户输入；可设 `injected_input_is_user = true`。
- 管理员权限窗口在前台、或在 UAC 安全桌面时，按 Windows 的机制钩子预计收不到输入（未实测）。
- 主程序被强制结束或整个卡住时，语音和打字程序的执行器在独立进程里，会松开按键（实测：结束时立刻，冻住时 15 秒）。只有一个线程卡住、心跳还在时不会触发。两个小游戏的脚本还没有用独立进程，被强制结束时按住的键不会自动释放。
- 紧急停止和暂停快捷键需要调用 `start_hotkeys()` 才会注册。
- 激活窗口的 Alt 键备用路径：实机测试中通过禁用其他方法强制触发过一次并切换成功；日常使用场景中没有出现过。
- 普通（非流式）请求超时后，llama.cpp 服务端仍会继续生成；需要可中断时应使用流式请求。
- 只在单显示器、100% 缩放下测试过。

## 致谢

- [UI-TARS](https://github.com/bytedance/UI-TARS)（Apache-2.0）：模型、坐标处理说明和动作格式。
- [OSWorld](https://github.com/xlang-ai/OSWorld)：UI-TARS-1.5 电脑操作 Prompt 的官方用法（`mm_agents/uitars15_v1.py`）。
- [llama.cpp](https://github.com/ggml-org/llama.cpp)：本地推理服务。

## 许可证

本项目采用 [Apache License 2.0](LICENSE)。模型文件和第三方依赖不包含在本仓库中，各自适用其自己的许可证。
