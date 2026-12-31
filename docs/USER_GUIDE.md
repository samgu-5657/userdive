# 使用说明（普通用户版）

这是一个完全在你自己电脑上运行的 Windows 桌面助手（Local Computer Agent）。它不连任何云端服务，模型、看图和语音识别都在本机完成。

> 项目仍在开发中。目前能完成打开应用、写记事本、打开网页、点按钮等任务，也能做从网页抄内容、填表、存进记事本这类五到八步的任务，支持语音连续下指令。多步骤任务只在自制的练习网页上测过，真实网站**未测**。

---

## 一、需要什么电脑

| 项目 | 要求 |
|---|---|
| 系统 | **Windows 11（64 位）** |
| 显卡 | 测过的是 **20 GB 显存的 AMD 显卡**；NVIDIA 和其他显卡会自动选对应的模型程序，但还没有实测 |
| 磁盘空间 | 约 **25 GB** 可用空间 |
| Python | **Python 3.12**（需自己从官网安装） |
| 麦克风 | 只在用“语音模式”时需要 |

- 本项目**只在一台 AMD RX 7900 XT（20 GB 显存）、单显示器 2560×1440、100% 缩放的 Windows 11 电脑上测过**。
- 其他型号 AMD 显卡、低于 20 GB 显存、多显示器、非 100% 缩放：**未测**。
- NVIDIA 显卡：会自动选 CUDA 版，**没有在 NVIDIA 显卡上测过**。

---

## 二、一步一步安装

**最简单的办法：用安装包。** 到[下载页](https://github.com/samgu-5657/userdive/releases)下载 `Lingxi-…-windows-x64.msi` 并双击。不需要管理员权限，也不用装 Python 或 .NET。没有签名，Windows 提醒时点“更多信息”→“仍要运行”。装完会自动打开，左边的“指南”列出还缺哪些模型文件、去哪里下载、放在哪里，放好一件就打勾。听写、停止词和澪汐的声音已经在安装包里，不用下载。设置和记忆在 `%LOCALAPPDATA%\Userdive`，在 Windows 的“已安装的应用”里可以卸载。

下面是从源码运行的办法。

> 在一台完全干净的 Windows 11 电脑上从头跑完这套安装流程：**未测**。

### 第 1 步：安装 Python 3.12

打开官网 [https://www.python.org/downloads/](https://www.python.org/downloads/) 下载并安装 **Python 3.12**。

安装时请勾选 **Add python.exe to PATH** 和 **Python Launcher（`py`）**。安装脚本不会替你安装 Python。

### 第 2 步：运行 `install.cmd`

双击项目文件夹里的 **`install.cmd`**。它会按顺序做下面 6 件事：

1. 检查是不是 Windows 11 64 位。
2. 检查 Python 3.12（`py -3.12 --version`）。
3. 创建虚拟环境 `.venv`（如果已经有了就直接复用，不会删掉重建）。
4. 安装 `requirements.txt` 里的运行依赖。
5. 运行 `scripts/check_setup.py`，列出还缺哪些模型文件、下载地址和该放的位置。
6. 问你要不要在桌面放一个“桌面助手”快捷方式（**默认不放**，直接回车就会跳过）。

整个过程不需要管理员权限，不会修改系统设置、注册表、PATH 或 PowerShell 执行策略，也不会自动下载模型。重复运行是安全的。

### 第 3 步：手动下载模型和推理程序

#### 大模型：在 Hugging Face 上下载

不用注册，点文件名就开始下载。按显卡的显存选一行；“模型”页也会写你的显存有多大、推荐哪个。[官网](https://samgu-5657.github.io/userdive/#models)上有同一张表，还写了怎么自己在 Hugging Face 上挑。

| 显存 | 推荐 | 模型文件 | 视觉文件，看图要用 | 测过没有 |
|---|---|---|---|---|
| 20 GB 或更大 | Qwen4-35B Q3_K，共 38.4 GB | [`Qwen4-35B-A3B-GSQ-RCO-Q3_K-00001-of-00002.gguf`](https://huggingface.co/ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF/resolve/main/Qwen4-35B-A3B-GSQ-RCO-Q3_K-00001-of-00002.gguf?download=true)（16.6 GB）；[`Qwen4-35B-A3B-ngram-Q8_0.gguf`](https://huggingface.co/ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF/resolve/main/ngram/Qwen4-35B-A3B-ngram-Q8_0.gguf?download=true)（21.8 GB） | [`mmproj-Qwen4-35B-A3B-BF16.gguf`](https://huggingface.co/ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF/resolve/main/mmproj-Qwen4-35B-A3B-BF16.gguf?download=true)（0.9 GB） | 在 20 GB 的显卡上测过 |
| 16 GB | Qwen4-35B IQ2_S，共 35.1 GB | [`Qwen4-35B-A3B-GSQ-RCO-IQ2_S-00001-of-00002.gguf`](https://huggingface.co/ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF/resolve/main/Qwen4-35B-A3B-GSQ-RCO-IQ2_S-00001-of-00002.gguf?download=true)（13.4 GB）；[`Qwen4-35B-A3B-ngram-Q8_0.gguf`](https://huggingface.co/ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF/resolve/main/ngram/Qwen4-35B-A3B-ngram-Q8_0.gguf?download=true)（21.8 GB） | [`mmproj-Qwen4-35B-A3B-BF16.gguf`](https://huggingface.co/ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF/resolve/main/mmproj-Qwen4-35B-A3B-BF16.gguf?download=true)（0.9 GB） | 压缩得更小的版本，没测过 |
| 12 GB，10 GB 也行 | Qwen3.5-9B Q4_K_M，共 5.6 GB | [`Qwen3.5-9B-Q4_K_M.gguf`](https://huggingface.co/lmstudio-community/Qwen3.5-9B-GGUF/resolve/main/Qwen3.5-9B-Q4_K_M.gguf?download=true)（5.6 GB） | [`mmproj-Qwen3.5-9B-BF16.gguf`](https://huggingface.co/lmstudio-community/Qwen3.5-9B-GGUF/resolve/main/mmproj-Qwen3.5-9B-BF16.gguf?download=true)（0.9 GB） | 看图和调用工具的公开成绩不错，在澪汐里没测过 |
| 8 GB | Qwen3.5-4B Q4_K_M，共 3.0 GB | [`Qwen3.5-4B-Q4_K_M.gguf`](https://huggingface.co/ggml-org/Qwen3.5-4B-GGUF/resolve/main/Qwen3.5-4B-Q4_K_M.gguf?download=true)（3.0 GB） | [`mmproj-Qwen3.5-4B-BF16.gguf`](https://huggingface.co/ggml-org/Qwen3.5-4B-GGUF/resolve/main/mmproj-Qwen3.5-4B-BF16.gguf?download=true)（0.7 GB） | 上面那个的小号，在澪汐里没测过 |
| 更小 | Open-Skydive-Reflex-4B，共 3.0 GB | [`Open-Skydive-Reflex-4B-v5.0-Q4_K_M.gguf`](https://huggingface.co/zachreichert2000/Open-Skydive-Reflex-4B-v5.0-GGUF/resolve/main/Open-Skydive-Reflex-4B-v5.0-Q4_K_M.gguf?download=true)（3.0 GB） | [`mmproj-Open-Skydive-Reflex-4B-v5.0-bf16.gguf`](https://huggingface.co/zachreichert2000/Open-Skydive-Reflex-4B-v5.0-GGUF/resolve/main/mmproj-Open-Skydive-Reflex-4B-v5.0-bf16.gguf?download=true)（0.8 GB） | 快，但听指令不够准；只在 20 GB 的显卡上测过 |

- 下载好的都放进 `桌面\rocm\models`（没有这个文件夹就新建一个），不用改设置。
- **Qwen4 的两个模型文件都要，第二个要改名：** `Qwen4-35B-A3B-ngram-Q8_0.gguf` 是各个版本共用的，下载后按你选的那一行改成 `Qwen4-35B-A3B-GSQ-RCO-Q3_K-00002-of-00002.gguf` 或 `Qwen4-35B-A3B-GSQ-RCO-IQ2_S-00002-of-00002.gguf`，和第一个放在一起，不然找不到。
- 显存不到 8 GB，或者没有独立显卡，最小的那个也放不下，会比较慢。
- 也可以先看网页再下载：[Qwen4-35B Q3_K](https://huggingface.co/ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF)、[Qwen4-35B IQ2_S](https://huggingface.co/ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF)、[Qwen3.5-9B Q4_K_M](https://huggingface.co/lmstudio-community/Qwen3.5-9B-GGUF)、[Qwen3.5-4B Q4_K_M](https://huggingface.co/ggml-org/Qwen3.5-4B-GGUF)、[Open-Skydive-Reflex-4B](https://huggingface.co/zachreichert2000/Open-Skydive-Reflex-4B-v5.0-GGUF)。

#### 声音和听写：安装包里已经有了

只有从源码运行才要自己下载，放进 `桌面\rocm\speech`：

| 文件 | 大小 | 地址 |
|---|---|---|
| 澪汐的声音，两个文件，放进 `speech\lingxi-voice` | 1.3 GB | Hugging Face：[`qwen-talker-0.6b-base-Q8_0.gguf`](https://huggingface.co/Serveurperso/Qwen3-TTS-GGUF/resolve/main/qwen-talker-0.6b-base-Q8_0.gguf?download=true)、[`qwen-tokenizer-12hz-Q8_0.gguf`](https://huggingface.co/Serveurperso/Qwen3-TTS-GGUF/resolve/main/qwen-tokenizer-12hz-Q8_0.gguf?download=true) |
| 听写模型 X-ASR，整个文件夹 | 169 MB | [官方压缩包](https://github.com/k2-fsa/sherpa-onnx/releases/tag/asr-models)；[Hugging Face 上别人传的一份](https://huggingface.co/lorneluo/sherpa-onnx-x-asr-480ms-streaming-zipformer-transducer-zh-en-punct-int8-2026-06-05)，2026-12-31 核对过，模型文件和官方的一样 |
| 停止词模型，整个文件夹 | 33 MB（压缩包） | [官方压缩包](https://github.com/k2-fsa/sherpa-onnx/releases/tag/kws-models)。Hugging Face 上没有找到一样的 |

#### 模型程序

| 文件 | 大小 | 放哪里 | 下载地址 |
|---|---|---|---|
| `llama-server.exe`（按显卡选：NVIDIA 用 CUDA，AMD 用 ROCm，其他用 Vulkan，见 [README](../README.md#显卡用哪个模型程序)） | 视版本而定 | `桌面\rocm\` 或它下面单独的文件夹 | [llama.cpp Releases](https://github.com/ggml-org/llama.cpp/releases) |

- 如果**只缺听写模型和停止词模型**，**打字可以用，语音不能用**。
- 放好以后，可以再双击一次 `install.cmd`，或者在项目文件夹里运行下面命令检查：

```powershell
.venv\Scripts\python.exe scripts\check_setup.py
```

全部显示“[通过]”就准备好了。它还只认以前默认的那个大模型，用上面推荐的模型时会说缺少主模型和视觉文件，不影响使用。如果模型放在别的位置，可以加上 `--rocm`、`--model`、`--speech` 参数来检查。

---

## 三、打开主页

双击桌面上的 **“桌面助手”**（安装时选了放快捷方式才有）。没有快捷方式的话，在项目文件夹里运行：

```powershell
.venv\Scripts\pythonw.exe scripts\home.py
```

主页打开后会自动启动模型，约需十几秒到一分钟。右上角的圆点变绿，写着“已就绪”就好了。模型约占 20 GB 显存，请先关掉游戏。关掉主页窗口，模型也会一起关掉。

左边有三页：

| 页 | 做什么 |
|---|---|
| **主页** | 选怎么用、打字、看它做了什么 |
| **模型** | 看现在用的是什么模型，换模型 |
| **设置** | 小球大小、朗读速度、说话的快捷键、笔记保存位置等 |

也可以双击项目文件夹里的 `start.cmd`，那是一个文字菜单：1 用说的，2 用打字的，3 只看计划，4 看 AI 玩扫雷，5 看 AI 玩接金币，0 退出。

---

## 四、第一次使用

### 1. 先看它打算怎么做

1. 点 **“只看计划”**。
2. 在下面输入：`打开记事本，写上明天下午三点开会，然后保存`，按回车。
3. 它会列出打算做的步骤，但不会动你的电脑。

### 2. 用打字让它真的去做

1. 点 **“用打字的”**，输入同一句话，按回车。
2. **松开鼠标和键盘**，看它做完。中途碰到鼠标键盘，它会马上停下。
3. 写好的笔记在“文档\LCA”文件夹里（可以在设置里改）。

### 3. 用说的

1. 点 **“用说的”**。屏幕上出现一个小圆球，主页留在原处。
2. **点一下小球**，变绿就可以说话。
3. 说完一句停顿一下，它就去做；做完直接说下一句，不用再点。
4. 不说了，再点一下小球，变灰就是麦克风关了。

小球的用法：

| 动作 | 作用 |
|---|---|
| 点大圆 | 开关麦克风。它正在读结果时，是让它别读了 |
| 点上面的小按钮 | 暂停；停在一半时是“继续” |
| 点下面的小按钮 | 回主页 |
| 按住拖动 | 换个地方，下次还在那里 |

鼠标一动，它就会停下来，所以你伸手去点“暂停”时它其实已经停了。要接着做，再点一次“继续”，然后放开鼠标。

不想用小球，也可以按 **Ctrl+Alt+Shift+V** 开关麦克风，这个快捷键能在设置里换。

### 4. 让它读出结果

打开主页左下角的 **“读出结果”**，它做完会用 Windows 自带的中文语音读给你听。它读的时候不听麦克风。没打开时，可以点“再读一遍”，或者说“再读一遍”。

想知道网页上写了什么，可以直接问：“网页上写的会议时间是几点？”

### 5. 换模型

1. 下载 `.gguf` 模型文件，和同一个模型的视觉文件（文件名里一般有 `mmproj`）。没有视觉文件也能用，但看不了图。
2. 在“模型”页点 **“打开模型文件夹”**，把文件放进去。默认是 `桌面\rocm\models`。
3. 点 **“刷新”**，再点那个模型后面的 **“使用”**。它会关掉旧模型，换成新的。
4. 点一次 **“试一试这个模型”**，约半分钟，看它够不够用。

- **显卡层数**：越多越快，但不能超过显存。平时用自动的就行；提示显存不够时，把数字改小一点，点“应用”。清空再点“应用”就改回自动。
- 启动失败时，“模型”页会写明原因，详细信息在 `logs\model_server.log`。
- 没做成的事、启动失败和程序出错都记在 `logs\errors.log`，有时间、有原因。“设置”最下面点“打开错误记录”就能找到它。

> 小球、暂停后接着做和朗读是 2026-12-28 新加的，**还没有在真实使用中充分测过**。

---

## 五、它会做什么、不会做什么

### 目前会做的事
- 打开记事本、Edge、Chrome、VS Code 和网页。
- 切换和关闭窗口（关闭非自己打开的窗口会先弹窗请你确认）。
- 在自己新建的记事本文件里写字并保存（保存在“文档\LCA”文件夹里）。
- 点按钮、滚动页面。
- 打开开始菜单里的软件和常用文件夹：“打开微信”“打开下载文件夹”。
- 控制声音和窗口：“声音大一点”“音量调到 30”“下一首”“窗口最大化”“回到桌面”。
- 按键：“按回车”“返回上一页”“刷新”“字大一点”。在聊天等输入框里写了字以后按回车，会先问你，因为可能会发送。
- 它看着屏幕做事时，你可以直接插话：“在上面”“不是这个”“往下”，它下一步就照你说的来。
- 没专门教过的事，它会看着屏幕一步步试，例如“找到我的课程表”“看看哪个最便宜”。要登录时会停下来，请你自己输入密码，**不要把密码说给它听**。
- 上网搜索，例如“在 Chrome 里搜索天气”。用哪个搜索网站可以在设置里选。
- 回答简单的问题，例如“你能做什么”“现在几点了”。它也记得前面几句话，可以直接纠正：“不是，我说的是……”。
- 把网页上的一段文字抄到记事本，或填进空的输入框。
- 用 VS Code 打开一个项目，只读地检查语法和格式错误并总结，不改文件、不运行代码。

### 不会做的事
- **还不会删除文件、发送消息/邮件、付款。**
- **不会自动点权限弹窗**：如“允许 / Allow / 拒绝 / Deny / 授权 / 仍要运行”等按钮，以及权限弹窗里的所有控件，一律拦截，即使有确认回调也不行。
- **不会操作安全提示窗口和受保护程序**：UAC、Windows 安全中心等在前台时拒绝一切输入；不向受保护进程（如 Kiro、`consent.exe` 等）发送输入。
- **默认不执行危险操作**：删除、发送、支付、安装类按钮，以及 Alt+F4、Ctrl+W 等快捷键需要你先确认。
- **不会连云端或自己下载模型**：模型地址只允许本机回环地址，本地服务不可用时直接报错。

---

## 六、状态条颜色说明

用“澪汐”界面时，这些话写在她头旁边的气泡里，可以拖动，说完会自己收起来；颜色统一，看气泡里的词就行。

用旧界面（`start.cmd`）的语音模式时，屏幕底部有一条不抢焦点、不挡鼠标点击、也不会出现在截图里的状态条：

| 颜色 | 含义 |
|---|---|
| **灰色**（麦克风关） | 麦克风已关闭，按 **Ctrl+Alt+Shift+V** 开始说话 |
| **绿色**（在听） | 麦克风已打开，正在听你说话或等待下一句 |
| **蓝色**（听到了 / 在做） | 已经听清你的话，或正在执行任务 |
| **橙色**（等你 / 请确认） | 在等你补充/说“继续”，或弹出确认框请你用鼠标确认 |
| **红色**（已停下） | 听到了“停止”等停止词，任务已经停下 |

---

## 七、怎样让它停下

三种办法都可以：

1. **说出来**（语音模式下）：说“停止”、“暂停”、“停下”、“停停”、“停一下”、“别动”、“住手”。
2. **直接动鼠标或按键盘**：它做事时，只要物理移动鼠标（3 像素以上）、点鼠标、滚轮或按键，就会立即暂停并释放它按住的键。
   - 停下以后，说**“继续”**会接着做，也可以直接说新的指令。按过急停或暂停快捷键后，要先说“继续”。
   - 打字模式下按过停止或暂停键后，想继续需要输入**“继续”**。
3. **按快捷键**：
   - **Ctrl+Alt+Shift+S**：紧急停止（立即停下并释放所有按住的键）。
   - **Ctrl+Alt+Shift+P**：暂停 / 恢复。

---

## 八、隐私说明

- **全部在本机运行**，不会把文字、图片或声音上传到任何云端服务。
- **录音不保存**：麦克风声音只在内存里处理，用完就丢掉，不会写入硬盘或日志。
- **文字和模型请求会记录在 `logs/` 文件夹里**：每次调用本地模型的请求和回复（包括识别出的文字）会保存到 `logs/model_calls/` 下的 `.jsonl` 文件。图片只记录尺寸，**不保存图片内容**。
- **记住的经验**：`config/memory.json`，是你常说的词、常去的网站和做成过的步骤（按过哪些按钮）。在主页的“记忆”页可以逐条删除、全部忘记或关掉。不记你写的内容和密码。
- **听写日记**：`logs/voice_diary.jsonl` 记着听到了什么、声音有多大，用来查“为什么没听见”。不记结果内容，只记失败的原因；不保存声音。
- **怎么删除记录**：直接打开项目文件夹，删除 `logs/` 文件夹里的文件（或整个 `logs/` 文件夹）即可，程序下次运行会自动重新建。
- **其他可能含桌面信息的文件**：如果你自己运行过测试或基准脚本，项目里的 `reports/`（含 `reports/runs/`）可能包含窗口标题、控件名称、事件时间或截图（`.png`）。把文件发给别人或上传前请先检查并清理。

---

## 九、已知问题和未测的地方

以下限制与项目当前已知情况一致：

- **只测过单显示器、100% 缩放、RX 7900 XT（20 GB）**：其他硬件或显示设置**未测**。
- **管理员窗口和 UAC 安全桌面**：按 Windows 机制，这类窗口在前台时接管检测钩子预计收不到输入（**未测**）。
- **钩子长时间运行稳定性**：是否会长时间运行后失效或被系统移除（**未测**）。
- **执行器刚启动时**：如果你正好在移动鼠标，第一个动作可能在接管判定出来前已经移动了一次光标。
- **主程序被强制结束或整个卡住时**：语音和打字模式下，负责按键的独立进程会松开按键（被结束时立刻，卡住时约 15 秒）。两个小游戏（菜单 4、5）还没有这层保护。
- **剪贴板粘贴输入**：已实现但默认关闭（**未测**）。
- **Windows 11 记事本中文输入法**：模拟按键会被中文输入法改写，所以程序改用 UI Automation 写入文字，不会受影响。
- **干净 Windows 11 电脑从零安装**：**未测**。

---

## 十、常见问题

### 1. 显存不够怎么办？
推荐给 20 GB 显卡的模型约占 18 GB 显存。先关掉浏览器多余标签页、游戏、画图/视频剪辑软件等占显存的程序。如果还是不够，可以在启动模型时把 `scripts/start_muse_server.ps1` 的 `-Layers` 调小一点（默认 `50`，可以试试 `48` 或 `46`），不过速度可能会慢一些。

### 2. 模型启动失败怎么办？
按顺序检查：
1. 运行 `.venv\Scripts\python.exe scripts\check_setup.py`，确认 `llama-server.exe`、主模型、视觉文件都显示“[通过]”且大小完全一致。
2. 看看是不是显存被别的程序占满了。
3. 看看 `8080` 端口是不是被别的程序占用了。
4. 直接在 PowerShell 里运行 `scripts\start_muse_server.ps1`，看窗口里具体报什么错。

### 3. 按了快捷键（Ctrl+Alt+Shift+V / S / P）没反应怎么办？
- 先看控制台里有没有提示“不可用，可能被别的程序占用”——可能是其他软件抢了这个组合键，先关掉冲突软件再试。
- 确保你已经在主页上选了一种使用方式；普通“只显示计划”模式不会注册执行操作。
- 注意在管理员窗口或 UAC 安全提示窗口里，快捷键和钩子可能无法生效（**未测**）。

### 4. 语音听不清或识别不准怎么办？
- 确认麦克风是系统默认录音设备，音量别太低，尽量减少背景噪音。
- 说话离麦克风近一点，语速放稳，说完一句话稍微停顿约 1 秒。
- 也可以先把 `scripts/voice.py` 不加 `--live` 跑一下（只显示识别结果和计划，不操作电脑），确认它能听清你说什么。
- 如果只是识别错了几个字（比如网址），可以改用打字。

### 5. 一直说“你接管了”怎么办？
- 它做事时，只要检测到鼠标移动（≥3 像素）、点击、滚轮或按键，就会立刻暂停并提示接管。
- 先检查：是不是手碰到了鼠标/触摸板、鼠标自己轻微飘动，或者桌面震动导致传感器晃动。
- 放开鼠标键盘后，直接说新的指令就行；想接着做刚才的事，说**“继续”**或点小球上的继续按钮。
- 打字模式下，如果按过停止/暂停键，输入**“继续”**即可。

### 6. 找不到按钮或点错地方怎么办？
- 确认目标窗口没有被别的窗口挡住，也没有最小化。
- 尽量描述得更具体一点，比如“右上角的刷新按钮”而不是“点那个”。
- 可以先把界面放到最大或调成单显示器、100% 缩放再试（非 100% 缩放和多显示器**未测**）。
- 如果它一直点不对，动一下鼠标或说“停止”打断它，改用手动操作或换打字说清楚位置。

### 7. 怎样换说话键？
在主页的“设置”里改“说话的快捷键”，点“保存”，再重新选一次使用方式。要有 Ctrl、Alt 或 Shift，再加一个字母、数字或 F1–F12。急停和暂停键不能换。也可以不用快捷键，直接点小球。

### 8. 只缺语音模型还能用吗？
可以。只要运行环境和大模型都齐全，**打字可以用，语音不能用**。以后想用语音时，再把两个语音模型解压到 `桌面\rocm\speech\` 就行。

### 9. 怎么卸载？
本项目不改系统设置、不改注册表、不改 PATH，卸载只需手动删掉这些东西：
1. 整个项目文件夹（里面包含 `.venv` 和 `logs/`）。
2. 你下载的模型和 `llama-server`（默认在 `桌面\rocm`）。
3. 如果你当时创建了桌面快捷方式，删掉桌面的“桌面助手”。
4. 你自己让助手写过的笔记在“文档\LCA”里，不需要的话也可以自己删掉。
