# 用 CharacterStudio 拼搭澪汐

[M3-org/CharacterStudio](https://github.com/M3-org/CharacterStudio)（MIT）是在浏览器里运行的形象编辑器，全在本机，不需要账号。下面每一步都实际走通过（提交 `293182b`，2026-12-29）。

```powershell
git clone https://github.com/M3-org/CharacterStudio.git .local/CharacterStudio
git -C .local/CharacterStudio apply ../../tools/character_studio/export_fixes.patch
cd .local/CharacterStudio
npm install --ignore-scripts
cd ../..
python tools/character_studio/prepare.py --studio .local/CharacterStudio
npm --prefix .local/CharacterStudio run dev
```

`export_fixes.patch` 修了它的三个错，不打补丁就导不出来：几块网格共用材质时崩溃（`siblings` 拼错）、导出 GLB 少传一个参数、VRM 1 的部件导出成 VRM 0 时只转了骨骼没转网格。

## 拼搭
“Create Character” → “澪汐 Lingxi”。左边选身体、衣装、发型（长 / 短）、发饰（贝壳 / 蝴蝶结 / 不戴）。

## 加自己的东西
- **带骨骼的 `.vrm` 部件**：选好左边的类别，把文件拖进窗口，或点 Upload。
- **普通网格 `.glb`**（帽子、眼镜、发夹）：先挂到她的骨头上，再拖进去：

  ```powershell
  python tools/character_studio/attach_mesh.py --mesh star.glb --bone head --at 0.10 0.215 0.115 --size 0.075 --out star.vrm
  ```
- **贴图 `.png` / `.jpg`**：选好类别，拖进窗口，就换掉那一类的贴图。

## 导出并用起来
点“下一步”，材质选 “Merge to MToon”，再点 VRM 0 或 GLB。它写的使用条款总是“禁止再分发”，所以要用下面的命令拿回来；`--ours` 表示里面全是你自己的或 MIT / CC0 的东西，**不是就别写**。上半身从同一个文件切出来。

```powershell
python tools/character_studio/export_to_userdive.py --input lingxi.vrm --variant full --ours
python tools/character_studio/export_to_userdive.py --input lingxi.vrm --variant bust --ours
```

合并以后，换衣装的颜色只能整体染色，烘焙的深浅也不再单独保留；日常用的成品仍由 `tools/avatar/` 生成。
