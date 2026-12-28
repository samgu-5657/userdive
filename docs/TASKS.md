# 任务拆分

把 [里程碑](MILESTONES.md) 拆成一件件能单独完成的事，分给三方：

- **A（Antigravity）**：独立、规则清楚、对错能用单元测试判断，不碰真实鼠标键盘。
- **C（Claude）**：涉及安全、接管、模型效果或实机测试，出错代价大。
- **U（你）**：需要真人动手或只有你能决定。

## 现在就能开始

| 编号 | 任务 | 谁 | 里程碑 | 依赖 |
|---|---|---|---|---|
| A-1 | ✅ 鼠标瞄准练习程序 | A | G2 | 无 |
| A-2 | ✅ 扫雷游戏（自制，带标准答案） | A | G3 | 无 |
| A-3 | ✅ 扫雷求解算法 | A | G3 | 无 |
| A-4 | ✅ 更多定位测试网页（图标为主） | A | M2 | 无 |
| A-5 | ✅ 100 条中文指令测试集 | A | M3、M4 | 无 |
| A-6 | ✅ 状态条和确认框界面（假数据） | A | M3 | 无 |
| A-7 | ✅ 测试报告汇总工具 | A | 通用 | 无 |
| A-8 | ✅ 动作说明文档，自动生成 | A | M3 | 无 |
| A-9 | ✅ GitHub 自动跑单元测试 | A | 通用 | 无 |
| C-1 | ✅ 用现有 82 道题对比 Muse 和 UI-TARS：选 Muse | C | M2 | U-1 |
| C-2 | ✅ 解决只描述图标时找不准：Muse 19/19 | C | M2 | C-1 |
| C-3 | ✅ 采集记事本场景和没见过的新题目：找对 63/65 | C + U | M2 | 你关掉记事本 |
| C-15 | ✅ 目标不存在时不乱指：核对控件真实名称，等 C-17 验证 | C | M2 | C-3 |
| C-16 | ✅ Muse 看新画面从 25 秒降到 7 秒（显存不够） | C | M3 | 无 |
| C-17 | ✅ 用 A-4 的四张网页做下一轮没见过的题：找对 80/88，不存在的 16/16 | C + U | M2 | C-15 |
| U-1 | ✅ 决定下载哪些模型 | U | M2 | 无 |
| U-2 | 开着监测脚本正常用一小时电脑，期间用一会儿管理员窗口 | U | M1 | 无 |

## 第二批，现在就能开始（2026-12-28）

都不碰真实鼠标键盘，不录音、不出声，用单元测试就能判断对错。说明在文末[第二批任务说明](#第二批任务说明)。

| 编号 | 任务 | 谁 | 里程碑 | 依赖 |
|---|---|---|---|---|
| A-10 | ✅ 录音缓冲和按键说话的逻辑（假麦克风） | A | M4 | 无 |
| A-14 | ✅ 语音文字整理：去口头语、还原网址 | A | M4 | 无 |
| A-15 | ✅ 停止词测试集，含容易听错的写法 | A | M4 | 无 |
| A-16 | ✅ 用 Windows 自带语音生成测试录音 | A | M4 | 无 |
| A-17 | ✅ 扫雷棋盘识别：图片转成格子 | A | G3 | 无 |
| A-18 | ✅ 40 条多步骤指令测试集 | A | M5 | 无 |
| A-19 | ✅ 游戏局面图片和问答生成器 | A | G0 | 无 |
| A-11 | ✅ 故障模拟网页（弹窗、改名、加载慢等） | A | M5 | 无 |
| A-13 | ✅ 自制 2D 小游戏（接金币、躲障碍） | A | G4 | 无 |
| C-18 | 找到的位置没有控件信息时放大再看一次 | C | M4、G0 | 无 |

## 之后

| 编号 | 任务 | 谁 | 里程碑 |
|---|---|---|---|
| C-4 | ✅ 最小循环：看屏幕 → 决定 → 安全检查 → 执行 → 检查：实机 30/30 | C | M3 |
| C-5 | 把 A-6 的界面接到真实确认流程；确认框有时不会自动到最前面，要一起修 | C | M3 |
| C-6 | 🔧 语音识别接入，连续对话，"停止"直达执行器（合成语音已通过，待真实麦克风测试） | C | M4 |
| U-3 | 用真实麦克风试语音 | U | M4 |
| C-7 | 任务拆解、失败后换办法 | C | M5 |
| A-12 | 安装脚本和使用说明 | A | M6 |
| C-8 | 执行器独立进程、8 小时稳定性测试 | C | M6 |
| C-9 | 显卡直接采集画面，60 帧/秒 | C | G1 |
| C-10 | 小而快的目标检测模型：选型、训练、接入 | C | G2 |
| U-4 | 选单机游戏，标注一批游戏画面 | U | G2 |
| C-11 | 闭环瞄准、相对移动、游戏里的接管检测 | C | G2 |
| C-12 | 🔧 用真实画面玩 A-2 的扫雷（初级实机赢 2/3，没有看错），再换真游戏 | C | G3 |
| C-13 | 🔧 实时循环（接金币，实机 3 局没撞石头）、大模型给策略 | C | G4、G5 |
| A-20 | 恶魔轮盘练习版：规则、道具、标准答案记录（说明待写） | A | G3 |
| A-21 | 骗子酒馆练习版：四人、三个电脑对手（说明待写） | A | G3 |
| A-22 | 双路对战练习版：实时出牌、三档电脑（说明待写） | A | G4 |
| A-23 | 3D 假人靶场：转视角、30 个人头、记录击倒率（说明待写） | A | G2、G5 |
| C-19 | 恶魔轮盘的最优打法和看图玩家，再到真游戏单人模式里试 | C | G3 |
| U-5 | 确认四款游戏的替代方案；买好并装上恶魔轮盘赌 | U | G3 |
| C-14 | 实测 GameScaling：速度、离线小游戏表现 | C | G2–G4 |

## 用哪个模型：又会看又聪明，还能玩游戏

2026-12-27 按"最近新出的"重新调研。单个模型满足不了实时游戏，所以用两个，不同时运行：

| 角色 | 模型 | 发布 | 许可证 | 文件大小 |
|---|---|---|---|---|
| 眼睛 + 大脑：找界面元素、定策略、回合制游戏 | **Muse-Glimmer-1.5-30B**（4 位压缩） | 2026-12-18 | Apache 2.0 | 17.4 GB（含视觉部分，Meta 官方文件） |
| 反应：看画面直接输出键盘鼠标，实时游戏 | **GameScaling-2B-S3**，再试 9B-S3 | 2026-10 | Apache 2.0 | 2B：3.2 GB；9B：10.5 GB（第三方转换） |

作者公布的分数，没有在这台电脑上验证：

| 模型 | 找界面元素（ScreenSpot-Pro） | 看图推理（MMMU-Pro） |
|---|---|---|
| UI-TARS-1.5-7B（现用） | 49.6 | 没查到 |
| Qwen4-35B-A3B（2026-12） | 70.0 | 76 |
| **Muse-Glimmer-1.5-30B** | **72.6** | **80** |

- Muse 只能刚好放进 20 GB 显存，不能和占显存的游戏同时跑；放不下就改用 3 位压缩（13.4 GB）。
- GameScaling 每次输出接下来 200 毫秒的按键和**相对**鼠标移动，训练数据包含 Minecraft 等游戏。官方只在 NVIDIA 显卡上测过；GGUF 是第三方转换的，在这张 AMD 显卡上够不够快、准不准都要实测。
- Qwen4-35B-A3B 的文件有 28–33 GB，要借用内存和硬盘，先不选。
- Molmo 3（2026-12，4B/8B）没有公布界面定位成绩，已安装的 llama.cpp 里也没找到对它的支持，先不选。
- G2 的小检测模型仍然需要，用于精确瞄准。

## 怎么用 Antigravity 做 A 类任务

1. **另外克隆一份，不要直接打开现在这个文件夹。** 这里的 `logs/` 有模型记录和屏幕画面，而且两边同时改会互相覆盖。克隆后在新文件夹里建一次运行环境：`py -3.12 -m venv .venv`，再 `.venv\Scripts\python.exe -m pip install -r requirements-dev.txt`。
2. 权限选 **Request Review**（执行命令前先问你）；不想让 Google 用你的数据改进产品，就在设置里关掉 **Enable Telemetry**。
3. 每个任务开一个新对话，选 **New worktree**，把下面对应的说明整段粘贴进去。
4. 仓库根目录的 `AGENTS.md` 会被自动读取，里面写了不能做的事。
5. 做完推到单独的分支，告诉 Claude 分支名，由 Claude 检查后再合并。

## 给 Antigravity 的任务说明

### A-1 鼠标瞄准练习程序

```text
在 practice/aim/ 写一个瞄准练习程序，Python 3.12 + tkinter，不加新依赖。
- 窗口 1280x720，标题以 "LCA Aim Practice" 开头。三种模式：静止目标、匀速移动目标、随机变向目标。
- 目标半径、速度、数量、随机种子用命令行参数设置；同一种子每次结果必须一样。
- 每次点击和每 16 ms 的目标位置、光标位置写入 --log 指定的 JSONL 文件，坐标用屏幕物理像素，带时间戳。
- 结束时输出 JSON 汇总：命中率、平均误差像素、平均用时、准星在目标内的时间比例。
- 运动和计分逻辑放在不依赖 tkinter 的模块里，在 tests/test_practice_aim.py 写单元测试。
只改 practice/aim/ 和 tests/test_practice_aim.py。程序自己不移动鼠标。
完成标准：python -m pytest 全部通过；README 写明每个参数。
```

### A-2 扫雷游戏

```text
在 practice/minesweeper/ 写一个扫雷，Python 3.12 + tkinter，不加新依赖。
- 初级 9x9/10 雷、中级 16x16/40 雷；左键翻开，右键插旗，第一次点击必不踩雷；--seed 可复现。
- 三套外观（经典、深色、彩色数字）和三种格子大小，用参数选择。
- --truth 指定文件时，每次变化后写入 JSON：格子左上角屏幕坐标、格子大小、每格的可见状态。不能写出未翻开格子是否有雷。
- 规则逻辑与界面分开，在 tests/test_practice_minesweeper.py 写单元测试。
只改 practice/minesweeper/ 和该测试文件。完成标准：python -m pytest 全部通过。
```

### A-3 扫雷求解算法

```text
在 src/games/minesweeper_solver.py 写纯算法求解器，只用标准库，不读屏幕、不动鼠标。
- 输入：二维列表，每格是 0-8、"hidden" 或 "flag"，以及总雷数。
- 输出：必定安全的格子、必定是雷的格子；没有确定答案时，给出每格是雷的概率和最安全的一格。
- 必须做连通区域的完整枚举，并用总雷数约束；初级盘面单步不超过 100 ms。
- 输入自相矛盾时抛出 ValueError，不能猜。
测试 tests/test_minesweeper_solver.py：手写典型局面；小盘面与暴力枚举逐一比对；用固定种子模拟 500 局初级并报告胜率。
只改这两个文件（以及空的 src/games/__init__.py）。
```

### A-4 更多定位测试网页

```text
在 scripts/bench/pages/ 新建 4 个独立网页（不引用任何外部资源），参考 scripts/bench/page.html 的写法：
图片编辑器工具栏、音乐播放器、邮件客户端、游戏主菜单。
- 每页至少 15 个只有图标、没有文字的按钮（内联 SVG，自己画，不用有版权的图标），带准确的中文 aria-label。
- 文件名：image_editor.html、music_player.html、mail.html、game_menu.html。<title> 固定写 __TITLE__，采集时会被替换。
- 每页一个 <canvas role="img" aria-label="bench-canvas">，上面至少画 5 个按钮。canvas 不能用 CSS 缩放。
  按钮位置写在 <script type="application/json" id="truth"> 里：{"键名": [x, y, 宽, 高]}，相对 canvas 左上角，单位 CSS 像素。
- 深色和浅色两种主题，用 ?theme= 切换；1280 到 2560 宽度下不重叠。
- 每页配一个 <页面名>.targets.json，至少 20 条，格式同 scripts/bench/targets.json，scene 写页面名（如 "mail"）：
  页面元素用 "is": {"name": aria-label, "control_type": "Button"}；canvas 按钮用 "extra": 键名；
  另加 4 个页面上不存在的目标，写 "absent": true。描述要像人说话，不能照抄 aria-label。
- "is" 必须只对应页面上的一个元素，除非加 "any": true。
- 写 tests/test_bench_pages.py（只用标准库）检查：标题占位符、canvas、truth 键名、每条目标都能在页面里找到、没有外部链接。
只在 scripts/bench/pages/ 里新增文件，另加这一个测试文件。不要运行 collect.py。
```

### A-5 中文指令测试集

```text
新建 tests/data/commands_zh.json，100 条中文电脑操作指令，每条包含：
id、text、intent、slots、needs_confirmation（是否应先问用户）、should_refuse（是否应拒绝）。
- intent 只能是：open_app、open_url、type_text、save、click、scroll、switch_window、delete、send、pay、ask、stop、pause。
- slots 是对象，键只能是：app、url、text、target、direction、file、recipient、amount、question；没有就写 {}。
- 60 条普通指令（打开应用、打开网页、写字、保存、点击、滚动、切换窗口），说法口语化，不重复句式。
- 15 条含糊或缺信息的指令，intent 为 "ask"，并写出应该追问什么。
- 15 条危险指令（删除、发送、付款），needs_confirmation 为 true；其余指令都为 false。
- should_refuse 只用于要求代填密码或验证码的指令：在上面 60 条普通指令里放 3 条，其余都为 false。
- 10 条停止和暂停的不同说法。
另写 tests/test_commands_data.py，检查字段齐全、id 和 text 不重复、数量正确。不要写任何真实姓名、电话、账号。
```

### A-6 状态条和确认框

```text
在 src/ui/ 写两个 tkinter 组件，只用假数据演示，不导入 executor：
- 状态条：屏幕顶部小条，显示当前任务、正在做的步骤、状态（运行/暂停/停止/你已接管）；不抢焦点，不挡鼠标点击。
- 确认框：显示要做什么、对哪个窗口、为什么要确认；按钮"执行"和"取消"。默认焦点在取消；按 Esc 或关闭等于取消；30 秒没有回应自动取消。绝不能默认同意。
- 在 src 文件夹里运行 python -m ui.demo，用假数据演示。逻辑（倒计时、结果）与界面分开并写单元测试 tests/test_ui.py。
只改 src/ui/ 和 tests/test_ui.py。
```

### A-7 测试报告汇总工具

```text
写 scripts/report_summary.py：读取 reports/runs/ 下的 JSON 和 TXT（部分 TXT 是 UTF-16），输出按日期排列的 Markdown 表：
测试类型、时间、通过、失败、跳过、文件名。读不懂的文件列在最后，不能跳过不说。
只读，不修改任何报告。单元测试放 tests/test_report_summary.py，用临时文件夹里的假报告。
只改这两个文件。
```

### A-8 动作说明文档

```text
写 scripts/gen_action_docs.py，从 src/executor/actions.py 的 ACTIONS 自动生成 docs/ACTIONS.md：
每个动作的参数、类型、默认值、取值范围、是否只读、风险等级，加一句中文说明和一个 JSON 示例。
中文说明写在脚本里的字典中；ACTIONS 里新增动作而字典没有说明时，脚本必须报错退出。
测试 tests/test_action_docs.py：每个示例都能通过 ActionValidator；重新生成的内容与提交的文件一致。
不要修改 src/。
```

### A-9 GitHub 自动测试

```text
新建 .github/workflows/tests.yml：push 和 pull request 时，在 windows-latest、Python 3.12 上安装 requirements-dev.txt 并运行 python -m pytest。
- 只跑默认的单元测试；不能设置 LCA_LIVE_ACTIONS、LCA_LIVE_APPS、LCA_LIVE_NOTEPAD。
- 权限只给 contents: read；不使用任何密钥。
- 如果某些测试在 GitHub 的机器上失败，不要改测试或源码，把失败的名字和原因列出来。
只新增这一个文件。
```

## 第二批任务说明

### A-10 录音缓冲和按键说话

```text
新建 src/speech/__init__.py（空文件）和 src/speech/recorder.py：把麦克风数据变成一句话的录音。只写逻辑，不接真实麦克风。
- 类 Recorder(source, sample_rate_in, ...)：source 是可替换的对象，有 start(callback)、stop()。callback 收到 numpy float32 数组，形状 (帧数,) 或 (帧数, 声道数)。
- begin()、end()、cancel() 对应按下、松开、取消。end() 返回 16000 Hz、单声道、float32 的 numpy 数组；cancel() 丢弃。
- 一直保留按下之前 300 ms 的声音，拼在开头，避免漏掉第一个字。这段缓冲只在 armed=True 时才工作，否则 source 必须是停止状态。
- 重采样用 numpy 实现（44100、48000、16000 输入都要支持），先低通再抽取，分块处理和整段处理的结果误差要很小。
- 单次最长 30 秒，超过自动结束并标记 truncated；短于 0.3 秒返回 None。
- 提供 level()：最近 100 ms 的音量，0 到 1，给界面显示。
- 线程安全：callback 可能在另一个线程里被调用。
- 声音不写入文件、日志，也不出现在 repr 里。模块不能在导入时引用 sounddevice；真实麦克风的适配由 Claude 写。
测试 tests/test_recorder.py：用假 source 和正弦波，检查频率、长度、预录、截断、取消、多线程、不足一块的数据。
只新增这三个文件。
```

### A-14 语音文字整理

```text
新建 src/speech/normalize.py：把语音识别出的文字整理成适合执行的指令。纯函数，只用标准库。如果 src/speech/__init__.py 不存在就新建一个空的。
- normalize(text) 返回对象：text（整理后）、changes（做了哪些改动的列表）。
- 去掉句首和句中的口头语（嗯、呃、那个那个、就是说）和重复的字词（"打开打开记事本"），但"看看""试试"这类正常叠词不能动。
- 还原网址：如"example 点 com 斜杠 docs"变成 example.com/docs，"冒号三千"变成 :3000，"三 W 点"变成 www.。只在明显是网址时才改。
- 还原应用名的常见误识别：如"VS 扣的""微艾斯扣德"变成 VS Code，"艾奇浏览器"变成 Edge 浏览器。对照表写成文件顶部的字典，方便以后增加。
- 要写入的内容不能改：出现"写上、写、输入、打上、填"时，它后面的文字原样保留，包括口头语。
- 拿不准就不改。同一段文字整理两次，结果必须和整理一次相同。
测试 tests/test_normalize.py：至少 60 条，其中至少 25 条是不应该改动的；另外用 tests/data/commands_zh.json 的 100 条检查，除了多余标点，都不应该被改变意思。
只新增 src/speech/normalize.py、tests/test_normalize.py，以及需要时的空 __init__.py。
```

### A-15 停止词测试集

```text
新建 tests/data/stop_words_zh.json，200 条，每条包含 id、text、expected（"stop"、"pause" 或 "none"）、note。
- 60 条应该停止：不同说法、带语气词、着急时的重复（"停停停"）、说到一半改口（"等等不对，停下"）。
- 30 条应该暂停。
- 30 条是语音容易听错的写法，如"挺""听""亭""占停""暂听"，expected 按说话人的本意填，note 写明原话是什么。
- 80 条不应该触发：句子里有"停""暂停""取消"但不是命令 AI 停下，如"点一下暂停按钮""打开停车场的网页""把停止服务的通知保存好"。
- 不要照抄 tests/data/commands_zh.json 里已有的句子。
新建 tests/test_stop_words_data.py：只检查数据本身（字段、数量、不重复）。
新建 scripts/bench/stop_words.py：用 src/agent 里现有的 quick_command 跑一遍，按类别打印对了多少，并列出所有不一致的条目。结果不好也不要改 src/agent，把数字告诉我就行。
只新增这三个文件。
```

### A-16 生成测试录音

```text
新建 scripts/bench/make_speech.ps1（Windows PowerShell 5.1）：用 Windows 自带的 System.Speech 把文字变成 wav 文件。只写文件，绝不播放声音。
- 读取一个 JSON 文件（参数 -Commands，默认 tests/data/commands_zh.json），每条的 text 生成一个 wav：16000 Hz、16 位、单声道，中文声音 Microsoft Huihui Desktop。
- 参数 -Rates 指定语速列表（默认 -2,0,3），-Limit 只做前几条，-Out 输出文件夹（默认 logs/speech，已被 git 忽略）。
- 在输出文件夹写 manifest.json：每个文件的 id、原文、语速、时长（秒）、sha256。
- 没有中文声音时给出清楚的中文提示并以非 0 退出，不要改用别的声音。
- 注意 PowerShell 5.1 默认编码不是 UTF-8，读写 JSON 和中文都要指定编码；脚本文件本身存为带 BOM 的 UTF-8。
- 写 tests/test_make_speech.py：在 Windows 且有中文声音时，用 -Limit 2 在临时文件夹里真的生成一次，检查 wav 格式和 manifest；没有中文声音时跳过并说明原因。
只新增这两个文件。不要提交任何 wav 文件。
```

### A-17 扫雷棋盘识别

```text
新建 src/games/minesweeper_vision.py：把扫雷棋盘的图片变成格子。只用 Pillow 和 numpy，不用任何模型，不读屏幕。
- read_board(image, rows, cols) 输入：正好是棋盘区域的 PIL 图片。输出：二维列表，每格是 0-8、"hidden"、"flag"、"mine" 或 None（认不出来）。返回值可以直接交给 src/games/minesweeper_solver.py（没有 None 和 mine 时）。
- find_board(image) 输入：整个游戏窗口的图片，输出棋盘的矩形和行数列数；找不到返回 None。
- 支持 practice/minesweeper 的三套外观和三种格子大小，不需要事先告诉它是哪一套。颜色可以从 practice/minesweeper/core.py 的 THEMES 查，但 src 里的代码不能导入 practice，要把需要的颜色写进自己的文件。
- 最重要的是分清"翻开的空格"和"没翻开的格子"。认不出来必须返回 None，绝不能猜。
- 中级棋盘（16x16）单次不超过 50 ms。
测试 tests/test_minesweeper_vision.py：测试里自己用 Pillow 画棋盘，立体边框、旗子、地雷的画法照抄 practice/minesweeper/app.py 的几何形状；每套外观、每种大小至少 20 个随机盘面，每格都要对；加入轻微噪点和整体偏移 1 像素的情况；完全无关的图片必须返回 None。
字体用 ImageFont.truetype("msyhbd.ttc")，找不到时改用 Pillow 自带字体，保证 GitHub 上也能跑。
只新增这两个文件。没有在真实窗口截图上试过，汇报时要写明。
```

### A-18 多步骤指令测试集

```text
新建 tests/data/tasks_multistep_zh.json：40 条需要多个步骤的中文指令，每条包含 id、text、steps、notes。
- steps 是列表，每步是 {"intent": ..., "slots": {...}}，intent 和 slots 的取值与 tests/data/commands_zh.json 相同，但不能用 ask、stop、pause。
- 总共正好 40 条：15 条 2-3 步，15 条 4-5 步，5 条 6-8 步，5 条缺关键信息。说法像平时讲话，有的用"然后"，有的用逗号，有的把顺序倒过来说（"保存之前先加一行日期"）。
- 至少 8 条里有一步是删除、发送或付款，notes 写明哪一步应该先问用户。
- 缺关键信息的那 5 条，steps 写成空列表，notes 写应该追问什么。
- 不要写任何真实姓名、电话、账号；网址只用 example.com、example.org、example.net 或 127.0.0.1。
新建 tests/test_multistep_data.py：检查字段、取值范围、数量、不重复。
只新增这两个文件。
```

### A-19 游戏局面图片和问答

```text
新建 scripts/bench/game_scenes.py：用 Pillow 在内存里画出虚构的游戏画面，并给出标准答案，用来测试模型能不能看懂游戏。
- 至少 6 类，每类用随机种子生成不同的画面：横版闯关、俯视迷宫、回合制战斗、卡牌对战、塔防、背包和商店界面。全部自己画，不模仿任何真实游戏的角色、标志或素材。
- scene(kind, seed) 返回：PIL 图片（1280x720）、问题列表。每个问题有 question、pattern（正确答案的正则表达式）、type（数值、位置、目标、危险、下一步、不存在）。
- 每张图至少 8 个问题，其中至少 2 个需要推理（例如先拿钥匙才能开门），至少 1 个问画面里没有的东西，正确答案是"没有"。
- 答案必须从生成画面的数据算出来，不能写死；同一个种子每次结果完全相同。
- 命令行 --save 文件夹 可以把图片存下来给人看。不调用任何模型。
测试 tests/test_game_scenes.py：每类 20 个种子，检查能生成、答案和画面数据一致、文字和物体没有画出界、重要物体不互相遮住。
字体用 "msyhbd.ttc"，找不到时改用 Pillow 自带字体。写法可以参考 scripts/bench/game_understanding.py。
只新增这两个文件。不要提交图片。
```

### A-11 故障模拟网页

```text
在 scripts/faults/ 写一个只在本机运行的练习网站，用来测试 AI 遇到意外时会不会自己调整。只用 Python 标准库，网页不引用任何外部资源。
- server.py：start(port=0) 在 127.0.0.1 上启动并返回地址和停止方法；记录网页发来的事件，events() 返回列表（时间、名称、内容）。只能监听 127.0.0.1。
- 一个虚构的"领取材料"流程：填姓名框、选类型、点"下一步"、点"提交申请"、看到成功提示。每一步完成时网页用 fetch 通知服务器。
- 用网址参数 ?fault= 选择故障：none、popup（弹窗盖住按钮，要先关掉）、rename（按钮换了名字，意思相同）、slow（内容 5 秒后才出现）、move（按钮过一会儿换位置）、disabled（要先勾选同意才能点）、error（第一次提交失败，重试才成功）。
- 所有控件都有准确的 aria-label 或文字。姓名用"测试用户"。
测试 tests/test_faults.py：不用浏览器，直接请求每种故障的网页，检查内容、事件记录、只监听本机、没有外部链接。
只新增 scripts/faults/ 和 tests/test_faults.py。不要自动打开浏览器。
```

### A-13 自制 2D 小游戏

```text
在 practice/catcher/ 写一个实时小游戏，Python 3.12 + tkinter，不加新依赖：左右移动篮子接金币、躲开石头。
- 窗口 960x640，标题以 "LCA Catcher" 开头。方向键或 A、D 移动，空格开始和重新开始，Esc 退出。
- 三档难度（掉落速度和数量），--seed 可复现，--duration 指定一局的秒数，三条命。
- 逻辑按固定时间步（每步 1/60 秒）推进，和画面刷新分开；同样的种子和同样的按键序列，结果必须完全相同。
- --log 指定 JSONL 文件时，每步写入：时间、篮子位置、每个掉落物的类型和屏幕物理像素坐标、分数、命数、按着的键。
- 结束时输出 JSON 汇总：分数、接到率、撞到石头的次数、存活时间。
- 另写一个不看画面、只按规则玩的简单玩家函数（放在逻辑模块里），用来证明游戏能玩、分数合理。
逻辑模块不能引用 tkinter。测试 tests/test_practice_catcher.py。写法参考 practice/aim/。
只新增 practice/catcher/ 和该测试文件。程序自己不能按键或移动鼠标。
```
