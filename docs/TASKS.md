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

## 之后

| 编号 | 任务 | 谁 | 里程碑 |
|---|---|---|---|
| C-4 | 🔧 最小循环：看屏幕 → 决定 → 安全检查 → 执行 → 检查（代码写好，待实机验证） | C | M3 |
| C-5 | 把 A-6 的界面接到真实确认流程；确认框有时不会自动到最前面，要一起修 | C | M3 |
| A-10 | 录音和按键说话组件（用录好的音频测试） | A | M4 |
| C-6 | 语音识别接入，"停止"直达执行器 | C | M4 |
| U-3 | 选语音模型，提供麦克风录音 | U | M4 |
| C-7 | 任务拆解、失败后换办法 | C | M5 |
| A-11 | 故障模拟网页（弹窗遮挡、按钮改名、加载慢） | A | M5 |
| A-12 | 安装脚本和使用说明 | A | M6 |
| C-8 | 执行器独立进程、8 小时稳定性测试 | C | M6 |
| C-9 | 显卡直接采集画面，60 帧/秒 | C | G1 |
| C-10 | 小而快的目标检测模型：选型、训练、接入 | C | G2 |
| U-4 | 选单机游戏，标注一批游戏画面 | U | G2 |
| C-11 | 闭环瞄准、相对移动、游戏里的接管检测 | C | G2 |
| C-12 | 用真实画面玩 A-2 的扫雷，再换真游戏 | C | G3 |
| A-13 | 自制 2D 小游戏（接金币、躲障碍） | A | G4 |
| C-13 | 实时循环、大模型给策略 | C | G4、G5 |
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
