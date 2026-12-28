# LCA Catcher（接金币躲石头练习游戏）

基于 Python 3.12 + tkinter 的实时 2D 小游戏，离线运行，无额外依赖。
程序**不会**自动按键或移动鼠标。

## 启动方式

```powershell
.venv\Scripts\python.exe -m practice.catcher --difficulty normal --seed 42 --duration 30 --log logs\catcher.jsonl
```

## 命令行参数

| 参数 | 类型 | 默认值 | 说明 |
|---|---|---|---|
| `--difficulty` | `easy` / `normal` / `hard` | `normal` | 难度（控制掉落速度、频率、石头比例与最大同时掉落数） |
| `--seed` | int | `42` | 随机种子；相同种子和按键序列下结果完全一致 |
| `--duration` | float | `30.0` | 一局持续秒数 |
| `--log` | path | 无 | 每固定步（1/60 秒）写入 JSONL，含屏幕物理像素坐标、分数、命数和按键 |
| `--summary` | path | 无 | 可选：结束时将 JSON 汇总额外保存到文件 |

## 操作

- `方向键左右` 或 `A` / `D`：移动篮子
- `空格`：开始 / 重新开始
- `Esc`：退出
