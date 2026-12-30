# 澪汐的 3D 形象怎么来的

三步，每步一个脚本。成品在 `assets/avatar/`，改了任何一步再跑一遍即可。需要 Python 3.12、numpy、scipy、Pillow；第二步还要 Blender 5.2（带 `scripts/addons_core/cycles/lib`，少了它显卡烘焙会得到全黑的图）。

```powershell
# 1. 生成：身体、骨骼、表情来自 CC0 底模，衣服、头发、眼睛和颜色由脚本画出来。--quick 用小贴图，试的时候快
python tools/avatar/build_lingxi.py --base HairSample_Female.vrm --out work --quick
# 2. 烘焙：光线追踪算出每一点有多少天光照得到（布褶、头发下面、脖子）。依次试 HIP RT、HIP、处理器，先试烘一小块，黑的就换下一种
blender -b --factory-startup -P tools/blender/bake_avatar.py -- --input work/full.glb --variant full --output-dir baked --texture-size 2048
blender -b --factory-startup -P tools/blender/bake_avatar.py -- --input work/bust.glb --variant bust --output-dir baked --texture-size 2048
# 3. 把烘出来的深浅放回去，写成正式文件
python tools/avatar/build_lingxi.py --base HairSample_Female.vrm --bake baked --out assets/avatar
```

- 底模 `HairSample_Female.vrm`：pixiv 的 VRoid 样例，文件自己写明 CC0，脚本会检查这一点，不是 CC0 就停下。它不在仓库里。
- 衣服遮住的身体不会写进成品，所以任何软件打开都是穿好衣服的样子。
- `full` 是全身；`bust` 没有裙子、腿和鞋，用在只露上半身的地方。
- 可以换的部件写在网格的 `extras.userdive` 里：`hair` 有 `long`、`short`，`accessory` 有 `shell`、`ribbon`，不选就不戴。

着色器改过以后要重新编译（开发时才需要）：

```powershell
dotnet tool install dotnet-mgfxc --version 3.8.6.1 --tool-path .local/mgfxc
.local/mgfxc/mgfxc.exe frontend/src/Userdive.Avatar3D/Shaders/Avatar.fx frontend/src/Userdive.Avatar3D/Shaders/Avatar.mgfx /Profile:OpenGL
```
