# LCA Aim Practice（鼠标瞄准练习程序）

独立的鼠标瞄准练习程序，基于 Python 3.12 + tkinter，无额外依赖，离线运行。
程序**不会**移动或点击鼠标，仅记录用户点击和光标位置。

## 启动方式

在仓库根目录运行：

```powershell
.venv\Scripts\python.exe -m practice.aim
```

示例（随机变向、15 个目标、指定种子与日志文件）：

```powershell
.venv\Scripts\python.exe -m practice.aim --mode random --radius 24 --speed 260 --count 15 --seed 123 --log logs\aim.jsonl
```

## 命令行参数

| 参数 | 类型 | 默认值 | 说明 |
|---|---|---|---|
| `--mode` | `static` / `linear` / `random` | `static` | 目标运动模式：`static`（静止目标）、`linear`（匀速移动，碰边反弹）、`random`（定时随机变向，碰边反弹） |
| `--radius` | float | `28.0` | 目标圆半径（像素），必须大于 `0` |
| `--speed` | float | `180.0` | 目标移动速度（像素/秒），`static` 模式下无效，必须 `>= 0` |
| `--count` | int | `10` | 本轮需要击中的目标数量，必须 `>= 1` |
| `--seed` | int | `42` | 随机种子；相同种子和参数下，目标初始位置、方向及变向序列完全一致 |
| `--log` | path | 无 | JSONL 日志输出路径，记录 `session_start`、每次 `click`、每 16 ms 的 `sample` 和结束时的 `summary` |
| `--summary` | path | 无 | 可选：将结束时的 JSON 汇总额外写入该文件（同时仍会打印到标准输出） |
| `--width` | int | `1280` | 窗口宽度（像素） |
| `--height` | int | `720` | 窗口高度（像素） |

## 坐标与日志格式

程序启动时在 Windows 上启用 Per-Monitor DPI Awareness v2，所有位置坐标均为**屏幕物理像素**，并带 Unix 时间戳（秒）。

- `click` 事件：
  `{"type": "click", "timestamp": ..., "target_index": 0, "hit": true, "error_px": 4.2, "reaction_s": 0.612, "target_x": ..., "target_y": ..., "cursor_x": ..., "cursor_y": ...}`
- `sample` 事件（每 16 ms）：
  `{"type": "sample", "timestamp": ..., "target_index": 0, "target_x": ..., "target_y": ..., "cursor_x": ..., "cursor_y": ..., "inside": false}`
- `summary` 事件与标准输出 JSON：
  包含 `hit_rate`（命中率）、`mean_error_px`（平均误差像素）、`mean_time_s`（击中平均用时，秒）、`on_target_ratio`（准星在目标内的时间/采样比例）、`hits`、`misses`、`total_clicks`、`samples`、`samples_on_target`、`total_time_s` 等字段。

## 操作

- 鼠标左键点击红色靶心。
- 按 `Esc` 或关闭窗口可随时提前结束并输出汇总。
