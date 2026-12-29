# CharacterStudio 集成说明（MIT）

本目录用于对接 [M3-org/CharacterStudio](https://github.com/M3-org/CharacterStudio)（MIT 许可）——浏览器端 Three.js/WebGL 的 VRM 形象编辑器，支持模块化部件拼搭、拖拽自定义网格/贴图、draw call 合批优化与 `.vrm` / `.glb` 导出。

## 本地启动（完全离线，无付费 API）

```powershell
git clone https://github.com/M3-org/CharacterStudio.git .local/CharacterStudio
cd .local/CharacterStudio
npm install
npm run dev
```

## 部件拼搭、自定义导入与导出流程

1. 参考本目录 `manifest.json` 的 `modularTraits` 与 `colorPresets`，在 CharacterStudio 中拖入自产/MIT/CC 的自定义网格（`.glb`/`.vrm`）或贴图（`.png`）。
2. 导出时填写 VRM `meta` 使用条款（模板见 `manifest.json` 的 `defaultMeta`，统一为 **MIT** 许可）。
3. 导出两份变体文件：
   - **全身模型**：包含完整头、发、上身、裙摆、腿部与鞋 → 保存为 `full.vrm` / `full.glb`
   - **上半身模型**：仅保留头、发、颈肩、上身与披肩（剔除下半身网格） → 保存为 `bust.vrm` / `bust.glb`
4. 校验并导入到仓库：

```powershell
.\.venv\Scripts\python.exe tools\character_studio\export_to_userdive.py --input path\to\lingxi_full.vrm --variant full --require-vrm-meta
.\.venv\Scripts\python.exe tools\character_studio\export_to_userdive.py --input path\to\lingxi_bust.vrm --variant bust --require-vrm-meta
```

## 许可检查

只允许导入自产（MIT）或明确标注为 MIT / CC0 / CC-BY 的第三方部件，并在 `assets/avatar/LICENSES.md` 中登记来源与许可。不确定的资产不要使用。
