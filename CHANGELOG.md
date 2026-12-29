# 更新日志

写法遵守 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵守[语义化版本](https://semver.org/lang/zh-CN/)。
新的改动先写在“未发布”下面；发布流程会把对应版本的这一节原样放进 GitHub Release，落地页也从这里读。

## [未发布]

### 变更

- 软件改名为“澪汐”，角色小潜也由她接替。安装位置没变，装新版会直接替换旧版。
- 官网换了新的标语：“你说，我听着呢。”

## [0.1.0] - 2026-12-29

### 新增

- 全新的界面，用 Avalonia 写成：聊天式主页、模型、记忆、设置和新手指南。白天、夜晚两套配色，都只用三种颜色。
- 小潜：一个会变表情的小精灵，代替原来的悬浮小球。听、想、做、停、问，看脸就知道。
- 指南会检查还缺哪些文件，给出下载地址和该放的位置，放好一件就打勾。
- 三个系统的安装包：Windows 的 MSI、macOS 的 DMG、Linux 的 AppImage。里面有完整的 Python 后台，不用另装 .NET 或 Python。
- 官网：同一套界面在浏览器里运行，可以直接试玩。

### 说明

- 动手操作电脑只支持 Windows。macOS 和 Linux 版可以管理模型、聊天和看计划。
- 安装包没有签名，第一次打开时系统会提醒。
- 模型不在安装包里，要自己下载。

[未发布]: https://github.com/samgu-5657/userdive/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/samgu-5657/userdive/releases/tag/v0.1.0
