# VRM 3D 虚拟形象管线交接文档（`feature/vrm-avatar-3d`）

> 分支：`feature/vrm-avatar-3d`（基于 `origin/main` `a06a198`）  
> 目标 PR：`feature/vrm-avatar-3d` → `main`  
> 状态：**Helium 棒次结束，待 Opus 接手**（收尾时间：2026-12-29 13:12 -05:00）  
> 下一棒：Claude Opus 5.6

---

## 1. 环境检查结果（2026-12-29 实测）

| 项目 | 状态 | 详情 |
|---|---|---|
| 操作系统 | ✅ | Windows 11 |
| Vulkan | ✅ | Vulkan Instance `1.4.350`（`C:\Windows\System32\vulkaninfo.exe`）；`GPU0: AMD Radeon RX 7900 XT`（API `1.4.349`, driver `2.0.395`, `AMD proprietary driver 26.Q3 (LLPC)`, `vendorID 0x1002`, `deviceID 0x744c`）；`GPU1: Intel(R) Graphics`（API `1.4.356`, driver `101.8991`） |
| AMD ROCm | ✅ | `C:\Program Files\AMD\ROCm\7.2` 已安装；`hipInfo.exe` 识别到 `AMD Radeon RX 7900 XT`，显存 `19.98 GB`，`gfx1100`（`major: 11, minor: 0`）；存在 `hiprt0300164.dll`（HIP RT 3.0）及 `hipcc.exe` |
| MonoGame 真机 GPU | ✅ | `MonoGame.Framework.DesktopGL 3.8.6.1`（.NET 10）在离屏探针中直接识别并渲染 `AMD Radeon RX 7900 XT`（`full_tide`、`bust_tide`、`face_tide`、`full_blossom_look`、`bust_star_blink` 均 `ok=True`） |
| Blender / `bpy` | ❌ 未安装 | `PATH`、`C:\Program Files\Blender Foundation`、`C:\`、`D:\` 与 `.venv`/`Python312` `site-packages` 均未发现 Blender 或 `bpy`；`tools/blender/bake_avatar.py` 按“ROCm HIP（含 HIP RT）→ Vulkan → CPU”自动探测并已验证无 `bpy` 时退出码 2 与友好提示 |
| .NET SDK | ⚠️ 不在默认 PATH | `C:\Program Files\dotnet\dotnet.exe` 仅含 Runtime 8/9/10，无 SDK；**用户目录 `C:\Users\samgu\.dotnet\dotnet.exe` 已安装 .NET SDK `10.0.405`**（满足 `frontend/global.json` 要求的 `10.0.400`） |
| Python | ✅ | `.venv\Scripts\python.exe`（Python 3.12） |
| Node.js / npm | ✅ | `C:\Program Files\nodejs\node.exe` |
| `gh` CLI | ❌ 未安装 | 已 `git push` 远端分支；PR 创建页面：https://github.com/samgu-5657/userdive/pull/new/feature/vrm-avatar-3d |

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

> 变体结论：**2 套基础 3D 模型文件**：全身 `full.vrm`/`full.glb`（9 部件、9,280 顶点、16,496 三角面）与上半身 `bust.vrm`/`bust.glb`（6 部件、8,199 顶点、14,688 三角面，剔除裙摆/腿/靴）。`face` 使用 `bust` 变体加近景相机裁剪。两者共用同一份 `AvatarConfig` 与 `Wardrobe.Worn`。

---

## 3. 已做的设计决定及理由

1. **分支起点选 `origin/main`（`a06a198`）而非 `origin/frontend/bubble`（`a92963a`）**：`frontend/bubble` 领先 13 个提交但改动了 Python 后端；从 `origin/main` 分出保证 PR 干净且 Python 后端零改动。
2. **MonoGame + Avalonia 集成方式：Render-to-Texture（离屏 `RenderTarget2D` → 预乘 RGBA8888 → `Avatar3DDrawOp` / `SKImage`）**：避免 Win32 子窗口 `NativeControlHost` 的 airspace 问题，确保对话气泡、毛玻璃底栏、圆形头像裁剪、透明悬浮球与点击穿透全部正常。
3. **分层保持 WebAssembly 与裁剪兼容**：`Userdive.App` 保持 `IsTrimmable=true` 且不引用 MonoGame；新增 `frontend/src/Userdive.Avatar3D`（`MonoGame.Framework.DesktopGL 3.8.6.1`, `net10.0`）仅由 `Userdive.Desktop` 注入。`Userdive.Site`（Emscripten WebAssembly）已验证 0 警告 0 错误构建通过。
4. **零后端/协议改动**：形象配置、`avatar_mode`（自动 / 3D / Live2D）仅存前端 `config/front.json`（`Taste.cs`），`IBackend.cs` 与 `src/bridge/` 未作任何修改。
5. **授权**：自产资产/脚本/清单全部 MIT；`assets/avatar/LICENSES.md` 登记完整来源与许可；VRM 1.0 `VRMC_vrm.meta` 写入 MIT 使用条款。

---

## 4. 已完成清单（带提交号）

- [x] `c942f56` — 环境检查、15 处形象位置盘点、初始化交接文档
- [x] `ec984aa` — 共享 `AvatarConfig`、`AvatarPipeline`（自动/3D/Live2D + `USERDIVE_FORCE_LIVE2D=1`）、`Avatar3DDrawOp`（含预乘透明与底部渐变遮罩）、`SettingsPage` 渲染管线开关、`Taste.cs` 持久化、新增 `Userdive.Avatar3D`（MonoGame 3.8.6.1、`VrmModelLoader`、`AvatarCamera`、`GpuProbe`、`MonoGameAvatarRenderer`）及 `AvatarPipelineTests`
- [x] `4126f78` — 自产 `assets/avatar/{full,bust}.{vrm,glb}` + `avatar_config.json` + `manifest.json` + `LICENSES.md`；`tools/avatar_gen/generate_vrm.py`；`tools/blender/bake_avatar.py`（ROCm HIP RT → Vulkan → CPU）；`tools/character_studio/`（`M3-org/CharacterStudio` MIT 清单/校验脚本/说明）；`Avatar3DTests` 与 `tests/test_avatar_pipeline.py`
- [x] **本次收尾提交** — 真机 RX 7900 XT MonoGame 渲染抓出并修复 `make_lathe` 绕向反转（`back_profile` 逆序导致背面剔除显示深色内描边）与 `back_hair` 穿模到胸前的问题，柔和化三点光照并添加肩部过渡，重生成 `full`/`bust` `.vrm`/`.glb`，完成最终测试验证与交接文档收尾。

---

## 5. 本次验证结果（已测 vs 未测）

### 已验证通过
- **`.NET` 全量构建**（0 警告 0 错误，含 `TreatWarningsAsErrors=true`）：`Userdive.App`、`Userdive.Avatar3D`、`Userdive.Desktop`、`Userdive.Landing`、`Userdive.Site`（Emscripten WebAssembly）、`Userdive.Tests`
- **`.NET` 单元测试**：`Userdive.Tests.exe` 共 **83** 项全部通过（含 `AvatarPipelineTests` 与 `Avatar3DTests`）
- **Python 单元测试**：`tests/test_avatar_pipeline.py` + `tests/test_bridge.py` + `tests/test_ui.py` = **35 passed**
- **Avalonia 无头截图**（已目视检查 `Settings.png`、`Avatar3D-Fake.png`、`Avatar3D-Fallback.png`、`Home.png`）：设置页「形象渲染管线」分段按钮美观且符合三色规范；`Avatar3D-Fake` 的 `full`/`bust` 渐变/`face` 圆形裁剪均正常；`Avatar3D-Fallback` 正常回退 Live2D
- **真机 RX 7900 XT MonoGame 离屏渲染探针**（未操作用户桌面，未启 Python 后端）：5 个场景（`full_tide`、`bust_tide`、`face_tide`、`full_blossom_look`、`bust_star_blink`）全部 `ok=True`，修复绕向与后发位置后已目视检查无反面穿帮，眨眼、转头、说话张嘴、换装配色均生效
- **Python 后端与桥接协议零改动**：`git diff origin/main -- src/` 为空

### 尚未验证（留给 Opus）
1. **未在真机启动 `Userdive.Desktop` 主程序**（因仓库安全规则避免触碰桌面），故 15 处实际桌面窗口内的 3D 渲染对照截图、`BallView` 透明无边框置顶与点击穿透、`StripView` 透明胶囊混合尚未真机验收。
2. **未在真机运行 Blender / `bpy` ROCm HIP RT 烘焙**（本机未安装 Blender/`bpy`）。
3. **未拉取/实跑 `M3-org/CharacterStudio` 浏览器端 UI**（已完成 `manifest.json`、校验安装脚本 `export_to_userdive.py` 与说明文档，实际拼搭/拖拽导入/导出需端到端实测）。
4. **程序化 VRM 仅为管线基线模型**：几何与贴图精度目前是几何体拼装水平（验证管线结构、变体拆分、法线描边、共享配置与动画驱动），**距离 2D/Live2D 立绘的最终美术质感仍有较大差距**，需后续用高精度 CharacterStudio `.vrm` 与 Blender 烘焙贴图替换，并考虑升级自定义 HLSL/GLSL MToon 分层卡通着色器与骨骼蒙皮动画。

---

## 6. 未完成清单（供 Opus 接手对照）

- [ ] 安装或引入 Blender / `bpy`，在 RX 7900 XT 上实测 `tools/blender/bake_avatar.py`（ROCm HIP RT），产出带 AO/Normal 烘焙贴图的高精度模型
- [ ] 在本地运行 `M3-org/CharacterStudio`，端到端验证模块化部件拼搭、自定义网格/贴图导入、合批优化与 `.vrm`/`.glb` 导出（并用 `export_to_userdive.py` 导入仓库）
- [ ] 用高精度美术 `.vrm`（含骨骼、BlendShape 表情与贴图）替换程序化基线 `assets/avatar/{full,bust}.vrm`，并给 `MonoGameAvatarRenderer` 增加贴图采样、骨骼蒙皮/BlendShape 与真正 MToon 分层卡通 Shader（高光、发丝天使环、渐变阴影、边缘光）
- [ ] 在真机 Windows 11 上跑通全部 15 处 3D 渲染截图对照、共享配置联动、`BallView`/`StripView` 透明混合与点击穿透，以及自动/手动 fallback 录屏
- [ ] 核对 `git diff origin/main -- src/` 确认后端无改动，完成全量回归测试并完善 PR 描述（含截图/录屏）交付

---

## 7. 踩过的坑

1. **本地仓库未 fetch 远端新分支**：本地 `main` 停在 `cc62745`（无 Avalonia），必须 `git fetch origin` 才能看到 `origin/main`（`a06a198`）及 `origin/frontend/avalonia`、`origin/frontend/bubble`。
2. **默认 `dotnet` 没有 SDK**：需显式使用 `C:\Users\samgu\.dotnet\dotnet.exe`（SDK `10.0.405`）。
3. **沙盒构建与 WebAssembly 任务宿主**：`dotnet build` 在沙盒内建议加 `-p:UseSharedCompilation=false -m:1 -nodeReuse:false`；`Userdive.Site` 的 `MarshalingPInvokeScanner` 需沙盒外构建；`git` 写操作需沙盒外执行。
4. **`Avatar3DDrawOp` 渐变遮罩**：`SaveLayer` 时首次 `DrawImage` 不能带渐变 `Shader`，需用第二笔 `DstIn` `DrawRect` 施加底部渐隐。
5. **`generate_vrm.py` 绕向与后发位置**：真机 MonoGame 渲染抓出 `back_profile` 从上往下扫导致三角形绕向反转（内描边透过正面显成深蓝色）及 `back_hair` `center_z` 过大挡住颈部/胸前领结；已改为强制升序 + `center_z = -0.105`。

---

## 8. Open Questions（待用户拍板）

1. **`origin/frontend/bubble` 分支合并策略**：远端领先 `origin/main` 13 个提交的 `frontend/bubble` 含六层关节 `Rig.cs`、深度图、气泡 UI、本地语音。后续是先合 `frontend/bubble` 再 rebase 本分支，还是直接在本分支合入后统一解冲突？
2. **Blender 安装方式**：本机 ROCm 7.2（含 HIP RT 3.0）与 Vulkan 1.4.350 已就绪，但未安装 Blender。是否允许后续安装 Blender 4.x/5.x 或 `bpy` wheel 以实测 HIP RT 离线光追烘焙？
3. **美术资产来源**：程序化 VRM 仅作管线验证基线；最终高精度澪汐 3D 形象是计划在 CharacterStudio/VRoid/Blender 中精修自制（MIT），还是引入某个指定的 MIT/CC 许可基础素体再定制服装发型？
4. **CharacterStudio 集成形态**：保持外部浏览器本地离线运行（`tools/character_studio/`），还是未来在桌面端内嵌 WebView2？

---

## 9. 给 Opus 的接手建议顺序

1. 读本文件与 `git log origin/main..HEAD --oneline`，查看现有 3D 架构与测试（不重做已验证的基建）。
2. 先检查 `assets/avatar/` 下基线 `.vrm` 在真机 `MonoGameAvatarRenderer` 中的表现，按需接入贴图采样 + 骨骼/BlendShape + MToon Shader。
3. 与用户确认 Open Questions（尤其是高精度美术资产来源与是否安装 Blender）。
4. 端到端跑通 CharacterStudio 拼搭/自定义导入/导出 + Blender HIP RT 烘焙（如已安装 Blender）。
5. 补齐全部 15 处真机截图对照、`BallView`/`StripView` 透明与穿透测试、自动/手动 fallback 录屏，完善 PR 描述交付。

---

## 10. Opus 接手确认（2026-12-29 14:00）

读过：本文件、`git log origin/main..HEAD`（4 个提交）、全部新增代码与测试。**PR 还不存在**，所以没有 PR 描述和评论可读；open questions 只有第 8 节这 4 条。

### 10.1 我理解的已完成 / 未完成

已完成，不重做：
- 三层结构：`Userdive.App`（不认识 MonoGame）← 接口 `IAvatar3DRenderer` ← `Userdive.Avatar3D`，只由桌面端注入。
- 离屏渲染再交给 Avalonia 画（而不是嵌子窗口）。
- 共享配置 `AvatarConfig`、三档模式（自动 / 3D / Live2D）、设置页开关、保存到 `front.json`。
- GLB/VRM 容器解析；VRM 1.0 使用条款字段；15 处形象位置的盘点。
- 重跑过：`AvatarPipelineTests` + `Avatar3DTests` 7 项、Python 35 项，都通过；`git diff origin/main -- src/` 为 0 行。

未完成：第 6 节全部 5 条，加上 10.3 里的问题。

### 10.2 推进顺序
1. 先修让 3D 出不来或会卡界面的问题（10.3 的 A–E），每条配测试。
2. 渲染器：贴图、骨骼蒙皮、表情形变、分层卡通着色、描边、抗锯齿。
3. 模型：用 Blender 脚本生成带骨骼、表情、贴图和烘焙光影的全身 / 上半身。
4. CharacterStudio 实跑：拼搭、自定义网格与贴图、导出，再导回本仓库。
5. 官网 6 处（见 F）。
6. 15 处逐个截图对照、fallback 验证、全量回归，写 PR。

### 10.3 文档与代码实际状态对不上的地方
| | 文档说法 | 实际 |
|---|---|---|
| A | 桌面端已接入 3D | `Program.cs` 用 `places.Data` 当模型根目录，模型却随程序装在 `AppContext.BaseDirectory/assets/avatar`。安装版和 `--check` 都找不到模型，**悄悄退回 2D，而设置页仍显示“当前：3D”**。只有在仓库里直接运行时碰巧能找到。 |
| B | 自动 fallback 已完成 | `GpuProbe` 问的是 Vulkan，渲染用的却是 OpenGL；没有 `vulkaninfo` 时一律当作“有显卡”。软件渲染（llvmpipe、GDI Generic、SwiftShader）识别不出来。 |
| C | 未提及 | `Figure.Render` 在界面线程上同步等渲染结果，最长 2 秒；多个形象同时在屏时会互相排队。 |
| D | 跟随鼠标、动画已生效 | 缓存键把时间取到 0.1 秒，动画最多每秒约 10 张。 |
| E | “法线描边 / cel 光照” | 着色是 `BasicEffect` 的普通 Phong；没有贴图、蒙皮、形变；`PreferMultiSampling` 只作用于后台缓冲，离屏目标没有抗锯齿。 |
| F | 15 处都由 3D 管线覆盖 | 其中 6 处（10–15）在官网，跑在浏览器里；`GpuProbe` 对浏览器固定返回“不可用”，MonoGame DesktopGL 也不能在浏览器里跑，所以这 6 处目前必然是 2D。 |
| G | Blender 未安装 | 没有“安装”，但本机有一份用户同意下载过的便携版 5.2.6（在另一个会话的临时目录里），可以直接用。 |
| H | 授权表 | MonoGame 写作“MS-PL / MIT”，要按包里的许可证核实。 |

### 10.4 与用户之前的决定有关的约束
- 用户定稿过一个高精度 3D 头模，并说过“不用上传，留在本地就行”。本分支是公开的，所以**不把那个头模放进来**，也不放能重新生成它的脚本；是否采用列入 open questions。
