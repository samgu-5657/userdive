# VRM 3D 虚拟形象管线交接文档（`feature/vrm-avatar-3d`）

> 分支：`feature/vrm-avatar-3d`（基于 `origin/main` `a06a198`）  
> 目标 PR：`feature/vrm-avatar-3d` → `main`  
> 当前棒次：Gemini Helium（时间窗：12:26–13:30 本地时间，13:20 起只收尾不开新步骤）  
> 下一棒：Claude Opus 5.6

---

## 1. 环境检查结果（2026-12-29 实测）

| 项目 | 状态 | 详情 |
|---|---|---|
| 操作系统 | ✅ | Windows 11 |
| Vulkan | ✅ | Vulkan Instance `1.4.350`（`C:\Windows\System32\vulkaninfo.exe`）；`GPU0: AMD Radeon RX 7900 XT`（API `1.4.349`, driver `2.0.395`, `AMD proprietary driver 26.Q3 (LLPC)`, `vendorID 0x1002`, `deviceID 0x744c`）；`GPU1: Intel(R) Graphics`（API `1.4.356`, driver `101.8991`） |
| AMD ROCm | ✅ | `C:\Program Files\AMD\ROCm\7.2` 已安装；`hipInfo.exe` 识别到 `AMD Radeon RX 7900 XT`，显存 `19.98 GB`，`gfx1100`（`major: 11, minor: 0`）；存在 `hiprt0300164.dll`（HIP RT 3.0）及 `hipcc.exe` |
| Blender / `bpy` | ❌ 未安装 | `PATH`、`C:\Program Files\Blender Foundation`、`C:\`、`D:\` 与 `.venv`/`Python312` `site-packages` 均未发现 Blender 或 `bpy`；烘焙脚本按“ROCm HIP（优先，支持 HIP RT）→ Vulkan（若 Blender 版本启用 Vulkan 后端）→ CPU 兜底”编写并支持环境探测 |
| .NET SDK | ⚠️ 不在默认 PATH | `C:\Program Files\dotnet\dotnet.exe` 仅含 Runtime 8/9/10，无 SDK；**用户目录 `C:\Users\samgu\.dotnet\dotnet.exe` 已安装 .NET SDK `10.0.405`**（满足 `frontend/global.json` 要求的 `10.0.400`） |
| Python | ✅ | `.venv\Scripts\python.exe`（Python 3.12）；`tests/test_bridge.py` + `tests/test_ui.py` 基线 32 passed in 5.30s |
| Node.js / npm | ✅ | `C:\Program Files\nodejs\node.exe` |
| `gh` CLI | ❌ 未安装 | 推送使用 `git push`，创建 PR 需通过 GitHub API 或用户手动操作 |

---

## 2. 现有前端形象位置盘点（基于 `origin/main` `a06a198`）

所有用到虚拟形象的地方均通过 `frontend/src/Userdive.App/Controls/Figure.cs`（`c:Figure`），共 **15 处**：

| # | 文件与行号 | 场景 | 尺寸 / `Part` | 所需 3D 模型变体 | 说明 |
|---|---|---|---|---|---|
| 1 | `frontend/src/Userdive.App/Views/HomePage.axaml:9` | 主页右侧主形象 (`Big`) | `Stretch`, 宽 240–520 / `full` | **全身 (`full`)** | 跟随鼠标、眨眼、点击互动、语音说话 |
| 2 | `frontend/src/Userdive.App/Views/BallView.axaml:49` | 桌面悬浮球 (`TheBody`) | 66–110 / `bust` (默认) | **上半身 (`bust`)** | 透明置顶、拖拽晃动、点击穿透切换 |
| 3 | `frontend/src/Userdive.App/Views/MainView.axaml:38` | 侧栏导航顶部头像 | 50×50 / `face` | **上半身裁剪 (`bust` → 脸部近景)** | 圆形裁剪、`IsCalm="True"` |
| 4 | `frontend/src/Userdive.App/Views/MainView.axaml:89` | 后台未启动弹窗 (`Fatal`) | 150×150 / `bust` (默认) | **上半身 (`bust`)** | `Look="gone"` |
| 5 | `frontend/src/Userdive.App/Views/ConfirmView.axaml:9` | 危险操作确认框 | 112×112 / `bust` (默认) | **上半身 (`bust`)** | `Look="ask"` |
| 6 | `frontend/src/Userdive.App/Views/StripView.axaml:10` | 屏幕底部语音文字条 | 40×40 / `face` | **上半身裁剪 (`bust` → 脸部近景)** | 圆形裁剪、实时表情 |
| 7 | `frontend/src/Userdive.App/Views/GuidePage.axaml:10` | 指南页引导头像 | 130×130 / `bust` (默认) | **上半身 (`bust`)** | `Look="speaking"` |
| 8 | `frontend/src/Userdive.App/Views/MemoryPage.axaml:44` | 记忆页空状态 | 160×160 / `bust` (默认) | **上半身 (`bust`)** | `Look="thinking"` |
| 9 | `frontend/src/Userdive.App/Views/SettingsPage.axaml:18` | 设置页衣装选择列表 | 92×92 / `bust` (默认) | **上半身 (`bust`)** | `Outfit="{Binding Id}"`, `IsCalm="True"` |
| 10 | `frontend/src/Userdive.Landing/LandingView.axaml:79` | 官网首屏主视觉 (`Star`) | 430×628 / `full` | **全身 (`full`)** | 跟随鼠标、点击切心情 |
| 11 | `frontend/src/Userdive.Landing/LandingView.axaml:106` | 官网表情展示卡片 | 164×164（窄屏 126） / `bust` | **上半身 (`bust`)** | 遍历所有 `Moods` |
| 12 | `frontend/src/Userdive.Landing/LandingView.axaml:124` | 官网换装选择器缩略图 | 104×104 / `bust` | **上半身 (`bust`)** | `Outfit="{Binding Id}"`, `IsCalm="True"` |
| 13 | `frontend/src/Userdive.Landing/LandingView.axaml:131` | 官网换装区右侧大图 | 高 640 / `full` | **全身 (`full`)** | `Look="speaking"` |
| 14 | `frontend/src/Userdive.Landing/LandingView.axaml:233` | 官网页脚 | 120×120 / `bust` | **上半身 (`bust`)** | `Look="gone"` |
| 15 | `frontend/src/Userdive.Landing/LandingView.axaml:248` | 官网顶部悬浮导航栏头像 | 40×40 / `face` | **上半身裁剪 (`bust` → 脸部近景)** | 圆形裁剪、`IsCalm="True"` |

> 变体结论：共需要 **2 套基础 3D 模型变体文件**——全身模型（`full.vrm` / `full.glb`）和上半身模型（`bust.vrm` / `bust.glb`）。`face` 场景使用 `bust` 变体配近景头部相机裁剪，不单独渲染下半身网格。两个变体共享同一份 `AvatarConfig`（装扮/配色/部件），在 `Settings` 或 `Wardrobe` 中修改一处，所有位置同步更新。

---

## 3. 已做的设计决定及理由

1. **分支起点选 `origin/main`（`a06a198`）而非 `origin/frontend/bubble`（`a92963a`）**  
   - 理由：`origin/frontend/bubble` 尚未合入 `main` 且改动了 Python 后端（`src/app/own_voice.py`、`src/bridge/desk.py` 等）。为保证 PR 对 `main` 干净且遵守“Python 后端不动”，本分支基于 `origin/main` 开发。已在 Open Questions 中提醒用户后续与 `frontend/bubble` 合并冲突点。
2. **MonoGame 与 Avalonia 集成方式：Render-to-Texture（离屏 `RenderTarget2D` → 帧缓冲 → Avalonia `SKImage`/`WriteableBitmap`）**  
   - 理由：避免 Win32 子窗口 `NativeControlHost` 的 airspace 问题——主页的对话气泡 `Says`、毛玻璃输入条 `Glass`、圆形 `face` 裁剪、`BallView` 透明无边框置顶与点击穿透、`StripView` 胶囊遮罩都要求形象严格处于 Avalonia 视觉树内。
3. **跨平台与裁剪兼容分层**  
   - `Userdive.App` 保持 `IsTrimmable=true` 且不直接引用 MonoGame（确保 WebAssembly 版 `Userdive.Site` 继续编译运行并自动走 Live2D fallback）。
   - 3D 渲染抽象（`IAvatar3DRenderer`、`AvatarConfig`、`AvatarPipeline`、`GpuProbe`、`AvatarVariant`）放在 `Userdive.App/Controls/Avatar/`。
   - 新增独立项目 `frontend/src/Userdive.Avatar3D`（`net10.0`）封装 MonoGame 渲染层、glTF/VRM/GLB 解析与加载器、材质/光照（toon/cel-shading + rim light + soft shadow 贴近 2D/Live2D 观感）、以及显卡加速探测。
   - `Userdive.Desktop` 在启动时注入 `Userdive.Avatar3D` 渲染器并执行 GPU 探测；不可用时自动切 Live2D，并保留手动开关。
4. **不修改 Python 后端与现有 JSON 桥接协议**  
   - 形象配置（`outfit`、`use_3d`、配色等）仅存于前端 `Taste`（`config/front.json`）与 `Wardrobe`/`AvatarConfig`，完全遵循 `docs/FRONTEND.md` 中“仅前端自身偏好”的既有约定。
5. **授权策略**  
   - 自产资产（程序化生成或 Blender 烘焙的 `.vrm`/`.glb`、贴图、脚本）全部采用 **MIT** 许可；第三方依赖与 CharacterStudio（`M3-org/CharacterStudio`，MIT）均记录于 `assets/avatar/LICENSES.md`。VRM 导出写入完整 `meta` 使用条款字段。

---

## 4. 已完成清单（带提交号）

- [x] 环境检查（Vulkan 1.4.350 / ROCm 7.2 / Blender 缺失 / .NET SDK 10.0.405 / Python 3.12）
- [x] 盘点全部 15 处形象使用位置与全身/上半身变体需求
- [x] 创建 `feature/vrm-avatar-3d` 分支并建立本交接文档（待提交号填入）

## 5. 进行中

- 等待基线 `.NET` 测试结果，准备进入 Step 2（共享 `AvatarConfig`、fallback 状态机、设置页开关）。

## 6. 未完成清单（供 Opus 接手对照）

- [ ] Step 2：共享 `AvatarConfig`、`AvatarPipeline`（`Auto`/`Force3D`/`ForceLive2D`）、`GpuProbe` 与 `SettingsPage` 手动切换开关 + `Taste.cs` 持久化
- [ ] Step 3：新增 `frontend/src/Userdive.Avatar3D`（MonoGame `.NET 10`）离屏渲染层、glTF/GLB/VRM 模型加载器、类 Live2D 卡通着色与柔光照明、全身/上半身变体渲染
- [ ] Step 4：`tools/blender/bake_avatar.py`（ROCm HIP → Vulkan → CPU 自动选路离线烘焙）+ `tools/character_studio/`（M3-org/CharacterStudio 集成配置、部件拼搭与自定义网格/贴图导入导出规范）+ 自产全套全身/上半身 `.vrm`/`.glb` 资产生成与 MIT 许可登记
- [ ] Step 5：前端 `Figure.cs` 接入 3D 渲染层与自动/手动 fallback，全 15 处位置验证并生成对照截图
- [ ] 最终验收（由 Opus 执行）：逐项验收标准检查、真机 GPU 渲染截图/录屏、PR 描述完善与交付

---

## 7. 踩过的坑

1. **本地仓库未 fetch 远端新分支**：本地 `main` 停在 `cc62745`（无 Avalonia），需 `git fetch origin` 后才看到 `origin/main`（`a06a198`）及 `origin/frontend/avalonia`、`origin/frontend/bubble`。
2. **默认 `dotnet` 没有 SDK**：`C:\Program Files\dotnet\dotnet.exe` 只有 runtime，SDK `10.0.405` 安装在 `C:\Users\samgu\.dotnet\dotnet.exe`。所有 dotnet 命令需显式调用后者或把 `$env:USERPROFILE\.dotnet` 放在 `PATH` 最前。
3. **沙盒内 git 写操作受限**：`git checkout` / `commit` / `push` 在沙盒内会报 `.git/index.lock: Permission denied`，需对 git 写操作单独提权执行。
4. **本机未安装 Blender / `bpy` 与 `gh` CLI**：无法在 Helium 棒次内直接实测 Blender GPU 光追烘焙；已提供完整可运行脚本及后端探测逻辑，待安装 Blender 后即可复现。

---

## 8. Open Questions（待用户拍板）

1. **`origin/frontend/bubble` 分支合并策略**：远端存在领先 `origin/main` 13 个提交的 `origin/frontend/bubble`（含六层关节 `Rig.cs`、深度图、气泡 UI、本地语音）。本 PR 基于 `origin/main` 以保持后端不动；请问后续是先合 `frontend/bubble` 再 rebase 本分支，还是直接在本分支合入后统一处理 `Figure.cs`/`Wardrobe.cs` 冲突？
2. **Blender 安装方式**：本机 ROCm 7.2（含 HIP RT 3.0）与 Vulkan 1.4.350 均已就绪，但未安装 Blender。是否允许后续安装 Blender 4.x/5.x 或 `bpy` wheel 以实测 HIP RT 离线光追烘焙？
3. **3D 视觉风格偏好**：当前采用“高面数 + Toon/Cel 分层明暗 + 轮廓边缘光 + 柔光阴影”贴近 2D/Live2D 观感；如希望更偏 PBR 写实或纯平赛璐璐描边，请在验收时指示。
4. **CharacterStudio 本地托管方式**：是作为离线静态子应用随仓库 `tools/character_studio/` 打包（用户用浏览器本地打开编辑并导出 `.vrm`/`.glb`），还是未来内嵌 WebView2 到桌面端设置页？

---

## 9. 给 Opus 的接手建议顺序

1. 先读本文件与 `git log origin/main..HEAD --oneline`，确认已完成提交与测试状态。
2. 优先在真机 Windows 11 上验证 MonoGame 3D 渲染管线在 RX 7900 XT 上的实际画面、帧率、透明背景混合与 `BallView`/`StripView` 点击穿透。
3. 如用户同意安装 Blender/bpy，运行 `tools/blender/bake_avatar.py` 验证 ROCm HIP RT 烘焙并替换/升级程序化占位模型为高精度烘焙 `.vrm`/`.glb`。
4. 逐项跑通验收标准（15 处截图对照、全身/上半身共享配置、CharacterStudio 部件拼搭/导入/导出、fallback 自动与手动切换、全量测试绿灯）。
5. 补齐真机截图/录屏到 PR 描述并整理交付。
