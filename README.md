# Local Computer Agent

完全本地运行的 Windows 电脑操控 Agent。它调用你自己部署的 AMD ROCm llama.cpp 模型服务，通过屏幕识别、UI Automation、鼠标和键盘操作 Windows 11。

- **不使用任何云端服务。** 模型、视觉、（之后的）语音识别都在本机运行。本地服务不可用时直接报错，不会切换到别的提供方。
- **模型不直接操作电脑。** 模型只给出决策，Agent 校验后由执行器调用 Windows API 执行。
- **默认不动手。** 执行器默认是 dry-run（只报告"会做什么"），真实操作必须显式开启。

> 项目处于开发中，目前能听懂简单的文字指令并完成打开应用、写记事本、打开网页、点按钮这类短任务，也能用语音连续下指令；多步骤复杂任务正在做。详细进度见 [docs/ROADMAP.md](docs/ROADMAP.md)，后续计划见 [docs/MILESTONES.md](docs/MILESTONES.md)。

## 目录

- [当前状态](#当前状态)
- [运行环境](#运行环境)
- [项目结构](#项目结构)
- [快速开始](#快速开始)
- [配置](#配置)
- [使用示例](#使用示例)
- [测试](#测试)
- [安全机制](#安全机制)
- [坐标系统](#坐标系统)
- [已知问题](#已知问题)
- [隐私说明](#隐私说明)
- [致谢](#致谢)
- [许可证](#许可证)

## 当前状态

| 阶段 | 内容 | 状态 |
|---|---|---|
| Phase 0.5 | UI-TARS 坐标校准 | 基本完成：确认坐标格式，4 个区域实测命中；中央、右中区域和裁剪图未实测 |
| Phase 1 | 本地模型客户端 `model_client` | 完成：59 个单元测试 + 11 个真实服务测试通过 |
| Phase 2 | Windows 动作执行器 `executor` / `uia` | 验收通过（2026-12-27）；部分功能仍有未实测的场景，见 [ROADMAP](docs/ROADMAP.md#phase-2-功能清单) |
| Phase 2.5 | 用户接管检测与执行器安全 | 物理接管测试 14/14 通过，仍有[两项未验证](#接管检测尚未验证的场景) |
| Phase 3 | 本地实时语音识别 | 进行中：真人试用通过，验收还没做完 |
| Phase 4 | 视觉模型接入（截图识别、定位） | 完成（2026-12-28）：控件信息加视觉，223 个目标找对 96.4% |
| Phase 5 | 自主 Agent 循环 | 最小版本完成（2026-12-28）：三个固定任务实机 30/30；复杂任务未做 |
| Phase 6 | 性能优化 | 未开始 |

## 怎么打开和使用

第一次用先双击 `install.cmd`，它会装好运行环境，并列出还缺哪些模型。一步一步的说明见[使用说明](docs/USER_GUIDE.md)。在全新的电脑上从零安装还没有测过。

双击项目文件夹里的 `start.cmd`，选一项：

| 选项 | 作用 |
|---|---|
| 1 | 用说的。按 **Ctrl+Alt+Shift+V** 开始听，说完一句它就去做，然后接着听；再按一次关掉麦克风 |
| 2 | 用打字的 |
| 3 | 打字试试看，只显示计划，不操作电脑 |
| 4、5 | 看 AI 玩扫雷、接金币 |

- 用说的时候，屏幕底部有一条状态条：灰色是麦克风关，绿色是在听，蓝色是在做，橙色是在等你，红色是已停下。
- 选 1 到 3 会自动启动本地模型（要约 20 GB 显存，先关掉吃显存的程序），退出菜单时自动关掉。
- 它做事时别碰鼠标键盘，一碰就停。说“停止”或按 **Ctrl+Alt+Shift+S** 也会停。
- 能做的事：打开记事本、Edge、Chrome、VS Code 和网页；切换和关闭窗口；在自己新建的记事本文件里写字并保存；点按钮、滚动；
  把网页上的一段文字抄到记事本，或填进空的输入框。还不会删除文件、发送和付款。
- 写好的笔记在“文档\LCA”文件夹里。

可以这样说：“打开记事本，写上明天下午三点开会，然后保存”“打开 example 点 com”“点一下右上角的刷新按钮”“把网页上的会议时间抄到记事本里，保存成会议时间”。

## 运行环境

开发和测试所用的机器：

| 项目 | 配置 |
|---|---|
| 系统 | Windows 11，单显示器 2560×1440，100% 缩放 |
| GPU | AMD RX 7900 XT 20GB（ROCm，不依赖 NVIDIA CUDA） |
| 推理后端 | llama.cpp ROCm 版 `llama-server`（build 13662） |
| 模型 | `UI-TARS-1.5-7B.Q8_0.gguf` + 视觉组件 `UI-TARS-1.5-7B.mmproj-f16.gguf` |
| Python | 3.12 |

模型文件来自 Hugging Face 仓库 [mradermacher/UI-TARS-1.5-7B-GGUF](https://huggingface.co/mradermacher/UI-TARS-1.5-7B-GGUF)，不包含在本仓库中。`mmproj-f16` 的 SHA-256 为 `45fff9aa4ee4dcab82ad668e681b5ce0e061eb52a7dca26ddb8922435c567a8f`。

## 项目结构

```
.
├── README.md
├── LICENSE                   Apache License 2.0
├── pyproject.toml            项目元数据、依赖、pytest 配置
├── requirements.txt          运行依赖
├── requirements-dev.txt      开发依赖（pytest）
├── config/
│   ├── model_client.toml     模型服务地址、超时、重试、日志目录
│   ├── executor.toml         执行器参数和安全策略
│   └── applications.toml     允许启动的应用（应用 ID → 受控路径）
├── src/
│   ├── model_client/         本地模型客户端（Phase 1）
│   ├── executor/             Windows 动作执行器（Phase 2）
│   ├── uia/                  Windows UI Automation 封装
│   └── screen/               坐标转换 coordinate_mapper.py、截图 capture.py（只在内存中）
├── tests/
│   ├── test_*.py             单元测试（假后端），默认运行，不需要模型服务，不会操作电脑
│   ├── live/                 真实模型服务测试（需要 8080 服务）
│   └── live_actions/         模拟输入实机测试（会操作电脑，需要显式开启）
├── scripts/
│   ├── start_model_server.ps1  启动 llama-server 的便捷脚本
│   ├── phase1_benchmark.py     模型延迟与显存测试
│   ├── phase2_demo.py          执行器验收演示（默认 dry-run）
│   ├── run_live_actions.ps1    依次运行三套模拟输入实机测试
│   ├── manual_takeover_check.py  物理输入人工接管测试（需要人操作）
│   ├── hook_soak.py            长时间观察输入钩子是否失效（只计数，不发送输入）
│   ├── calibration/            坐标校准脚本
│   └── probes/                 开发期的一次性诊断脚本，仅供参考
├── docs/
│   ├── ROADMAP.md            开发进度、待办和验收标准
│   └── MILESTONES.md         从现在到 1.0 的里程碑
├── reports/                  测试与校准结果（JSON）；截图不入库
└── logs/                     模型调用日志；不入库
```

### 模块说明

| 模块 | 作用 |
|---|---|
| `model_client` | 连接本地 OpenAI 兼容接口：健康检查、模型列表、文字请求、图片请求、SSE 流式输出、取消请求、JSON 输出、多轮上下文、UI-TARS 原生动作解析（只解析，不执行） |
| `executor` | 统一动作入口 `ExecutorController`：参数校验 → 安全检查 → 执行 → 结构化结果。包含鼠标、键盘、窗口、应用启动、UIA 控件操作、受限文件操作 |
| `uia` | 基于 comtypes 的 UI Automation：查找控件、读控件树和状态，Invoke / SetValue / Select / Toggle 等控件模式 |
| `screen` | 模型图片坐标、0–1000 相对坐标、截图裁剪坐标与 Windows 物理像素之间的转换；屏幕截图（只读动作 `screenshot`，图片只在内存中，不写入文件或日志） |

## 快速开始

以下命令都在 PowerShell 中、项目根目录下执行。

### 1. 安装依赖

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

### 2. 启动模型服务

项目本身不会启动、更换或下载模型，模型服务由你自己管理。可以用自带脚本启动：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start_model_server.ps1 -RocmDir "C:\你的\rocm\目录"
```

它等价于在 ROCm 目录中执行：

```powershell
.\llama-server -m "UI-TARS-1.5-7B.Q8_0.gguf" --mmproj "UI-TARS-1.5-7B.mmproj-f16.gguf" -ngl 99999 -fa on --port 8080 -c 32768 -np 1 --fit off
```

**不要加 `-ctk q4_0 -ctv q4_0`。** 实测 q4_0 KV 缓存会让 UI-TARS 输出乱码、视觉定位失效，必须用默认的 F16。

### 3. 检查服务

```powershell
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe -c "from model_client import LocalModelClient; h = LocalModelClient().health(); print(h.online, h.model_id, h.vision)"
```

输出 `True UI-TARS-1.5-7B.Q8_0.gguf True` 表示服务在线且支持图片输入。

导入项目模块需要让 Python 找到 `src/`：设置 `PYTHONPATH=src`（上面的方式），或者执行 `pip install -e .`（后者尚未在本机验证）。`scripts/` 下的脚本会自己处理路径。

## 配置

所有配置都在 `config/` 下，代码里不写死地址或路径。

| 文件 | 主要内容 |
|---|---|
| `model_client.toml` | `base_url`（默认 `http://127.0.0.1:8080/v1`）、`api_key`、`model`、各类超时、`max_retries`、`raw_log_dir`、图片 token 上下限 |
| `executor.toml` | `dry_run`（默认 `true`）、动作超时、紧急停止和暂停快捷键、受保护进程、权限按钮和危险按钮的匹配规则、禁止的快捷键、允许的文件目录 |
| `applications.toml` | 可启动的应用：Notepad、Edge、Chrome、VS Code 的 ID、路径、进程名 |

模型客户端也接受环境变量：`LCA_MODEL_BASE_URL`、`LCA_MODEL_API_KEY`、`LCA_MODEL_ID`。

模型地址只接受本机回环地址（`127.0.0.1`、`localhost`）。局域网私有地址需要显式设置 `allow_lan = true`；其他主机名一律拒绝，防止误连到云端。

## 使用示例

### 模型客户端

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

### UI-TARS 原生动作 → 屏幕坐标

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

### 执行器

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

## 测试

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

### 最近结果（Phase 2.5，2026-12-25）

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

## 坐标系统

UI-TARS-1.5 基于 Qwen2.5-VL，**输出的是发送给模型的那张缩放后图片上的绝对像素坐标**（不是 0–1000 相对坐标，也不是原始截图像素）。这一点按官方文档确认，并经过实测验证（`reports/coordinate_calibration.json`）：

- 13 个样本中，按模型图片像素换算有 5 次落在真实控件内，另外两种解释为 0 次。
- 模型认对元素的 5 次误差为 1.0–18.1 px，没有发现系统性偏移。
- 换算公式：`屏幕x = 区域左边 + 原始x × 区域宽 / 发送图宽`，y 同理。

截图会预先缩放到 28 的倍数（默认 1708×952），使 llama.cpp 不再二次缩放，模型看到的图片尺寸是确定的。

## 已知问题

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

## 隐私说明

- `logs/` 保存每一次模型请求和回复（图片只记录尺寸，不保存内容），已在 `.gitignore` 中排除。
- `reports/*.png` 是真实桌面截图，可能包含其他应用和浏览器标签的内容，已排除。
- `reports/`（含 `reports/runs/`）的文件中有窗口标题、控件名称、输入事件时间等桌面信息。上传到公开仓库前请先检查。

## 致谢

- [UI-TARS](https://github.com/bytedance/UI-TARS)（Apache-2.0）：模型、坐标处理说明和动作格式。
- [OSWorld](https://github.com/xlang-ai/OSWorld)：UI-TARS-1.5 电脑操作 Prompt 的官方用法（`mm_agents/uitars15_v1.py`）。
- [llama.cpp](https://github.com/ggml-org/llama.cpp)：本地推理服务。

## 许可证

本项目采用 [Apache License 2.0](LICENSE)。模型文件和第三方依赖不包含在本仓库中，各自适用其自己的许可证。
