# 3D 虚拟形象资产来源与许可证登记

所有自产 3D 模型、贴图、脚本与烘焙产物均以 **MIT License** 发布。引入的第三方组件与资产如下：

| 资产 / 工具 | 用途 | 来源 | 许可证 |
|---|---|---|---|
| `assets/avatar/full.vrm`, `full.glb` | 澪汐全身 3D 模型变体（主页/官网大图） | 自产（`tools/avatar_gen/generate_vrm.py` 生成） | **MIT** |
| `assets/avatar/bust.vrm`, `bust.glb` | 澪汐上半身 3D 模型变体（悬浮球/确认框/头像/缩略图） | 自产（`tools/avatar_gen/generate_vrm.py` 生成） | **MIT** |
| `assets/avatar/avatar_config.json` | 全身/上半身/Live2D 共享默认形象配置 | 自产 | **MIT** |
| `tools/blender/bake_avatar.py` | Blender Cycles（ROCm HIP RT / Vulkan / CPU）离线烘焙脚本 | 自产 | **MIT** |
| `tools/character_studio/*` | CharacterStudio 集成清单与导入校验工具 | 自产 | **MIT** |
| `M3-org/CharacterStudio` | 外部浏览器端 VRM 模块化编辑器（不随本仓库内嵌源码） | https://github.com/M3-org/CharacterStudio | **MIT** |
| `MonoGame.Framework.DesktopGL` `3.8.6.1` | .NET 10 跨平台 3D 渲染运行库 | https://www.nuget.org/packages/MonoGame.Framework.DesktopGL | **MS-PL / MIT**（见官方 NuGet 包） |
| 现有 2D/Live2D 立绘 (`Assets/Portrait/*`) | 无显卡加速时的自动回退资产 | 本仓库既有资产，详情见 `docs/CHARACTER.md` | 见 `docs/CHARACTER.md`（AI 生成原创形象） |

> 注：VRM 文件内置 `extensions.VRMC_vrm.meta`（VRM 1.0），明确写入 `licenseUrl: https://opensource.org/licenses/MIT`、`authors: ["Userdive Contributors"]` 与再分发/修改权限。
