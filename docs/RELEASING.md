# 发布一个版本

1. 在 `CHANGELOG.md` 里，把“未发布”下面的内容移到新的一节 `## [X.Y.Z] - 年-月-日`。
2. 把版本号改成一样的：`frontend/Directory.Build.props` 和 `pyproject.toml`。
3. 合并到 `main`，等检查全部通过。
4. 打标签并推送：

```powershell
git tag vX.Y.Z
```

```powershell
git push origin vX.Y.Z
```

之后全是自动的：

| 什么时候 | 哪个流程 | 做什么 |
|---|---|---|
| 每个 PR、每次合并到 `main` | `package.yml` | 前端测试，三个系统的桥接测试，打四个安装包，每个都装上、启动、自检 |
| 每次合并到 `main`（改了前端或更新日志） | `pages.yml` | 重新生成并部署官网 |
| 推送 `v*` 标签 | `release.yml` | 核对版本号和更新日志 → 打包 → 建 GitHub Release，正文取自 `CHANGELOG.md` |
| 发布完成 | `pages.yml` | 官网换上新的下载地址 |

标签、两处版本号或更新日志对不上，发布会在第一步停下并说明原因。

## 安装包里有什么

| 文件 | 说明 |
|---|---|
| `Lingxi-X.Y.Z-windows-x64.msi` | 装到 `%LOCALAPPDATA%\Programs\Userdive`，不需要管理员权限。手动安装完会自动打开 |
| `Lingxi-X.Y.Z-linux-x86_64.AppImage` | 加上执行权限就能运行 |
| `Lingxi-X.Y.Z-macos-arm64.dmg` | 拖进“应用程序”。Intel 版（`-macos-x64.dmg`）还在打包，但暂时不发布，也不会挡住发布 |
| `SHA256SUMS.txt` | 校验值 |

每个包都带 .NET 运行时、全部动态库、完整的 Python 3.12 和后端依赖。Windows 版还带三个小模型：听写、停止词、澪汐的声音，来源和校验值在 `packaging/speech-models.json`。大模型和视觉文件不带：GitHub 单个文件不能超过 2 GB。Python 的版本和校验值在 `packaging/python-runtime.json`，依赖的确切版本在 `packaging/requirements.lock`。只打包仓库里登记过的文件，所以本机的设置、记忆和日志不会被带进去。

都没有签名，macOS 上只有系统要求的临时签名（ad-hoc），第一次打开时会被系统提醒。

## 在自己电脑上打包

```powershell
dotnet tool install --global wix --version 5.0.2
```

```powershell
py -3.12 packaging/pack.py win-x64
```

结果在 `frontend/artifacts/`。每个系统的包要在那个系统上打。
