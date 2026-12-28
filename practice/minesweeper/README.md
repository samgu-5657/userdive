# LCA Minesweeper（扫雷练习游戏）

基于 Python 3.12 + tkinter 的离线扫雷游戏，无额外依赖。规则逻辑与界面分离，支持可复现随机种子与安全的可见盘面导出。

## 启动方式

```powershell
.venv\Scripts\python.exe -m practice.minesweeper
```

示例（中级、深色主题、大格子、固定种子、导出标准答案）：

```powershell
.venv\Scripts\python.exe -m practice.minesweeper --difficulty intermediate --theme dark --size large --seed 42 --truth logs\minesweeper_truth.json
```

## 命令行参数

| 参数 | 可选值 | 默认值 | 说明 |
|---|---|---|---|
| `--difficulty` | `beginner` / `intermediate` | `beginner` | 难度：`beginner`（9×9，10 雷）、`intermediate`（16×16，40 雷） |
| `--theme` | `classic` / `dark` / `color` | `classic` | 外观：`classic`（经典）、`dark`（深色）、`color`（彩色数字） |
| `--size` | `small` / `medium` / `large` | `medium` | 格子边长：`small`（24 px）、`medium`（32 px）、`large`（44 px） |
| `--seed` | int | 无（随机） | 随机种子；指定后雷区布局可复现 |
| `--truth` | path | 无 | 每次状态变化或窗口移动后原子写入 JSON |

## `--truth` JSON 格式

```json
{
  "rows": 9,
  "cols": 9,
  "mines": 10,
  "status": "playing",
  "flags": 1,
  "cell_size": 32,
  "grid_origin": {"x": 520, "y": 280},
  "board": [[0, 1, "hidden", "flag"], ...]
}
```

- `grid_origin`：棋盘左上角在屏幕上的物理像素坐标（Windows 启动时启用 Per-Monitor DPI Awareness v2）。
- `cell_size`：每格边长（像素）。
- `board`：玩家可见状态，`0`–`8` 表示已翻开安全格周围雷数，`"hidden"` 表示未翻开，`"flag"` 表示插旗。**不会**输出未翻开或已插旗格子是否有雷；仅在踩雷输掉游戏后，已显示的雷格为 `"mine"`。

## 操作

- 鼠标左键：翻开格子（第一次点击必不踩雷）。
- 鼠标右键：插旗 / 取消插旗。
- 点击"重新开始"按钮重开一局（若传入 `--seed`，则使用相同种子）。
