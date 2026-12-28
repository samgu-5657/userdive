# 执行器动作说明

> 本文档由 `scripts/gen_action_docs.py` 从 `src/executor/actions.py` 的 `ACTIONS` 自动生成，请勿手工修改。

共收录 **45** 个动作。每个动作均支持公共参数 `allow_repeat` 与 `timeout_s`。

## 目录

- **鼠标操作（mouse）**：[`move`](#move)、[`click`](#click)、[`double_click`](#double_click)、[`right_click`](#right_click)、[`drag`](#drag)、[`scroll`](#scroll)、[`mouse_down`](#mouse_down)、[`mouse_up`](#mouse_up)
- **键盘操作（keyboard）**：[`type_text`](#type_text)、[`press`](#press)、[`key_down`](#key_down)、[`key_up`](#key_up)、[`hotkey`](#hotkey)
- **窗口操作（window）**：[`list_windows`](#list_windows)、[`get_active_window`](#get_active_window)、[`get_window_bounds`](#get_window_bounds)、[`focus_window`](#focus_window)、[`minimize_window`](#minimize_window)、[`maximize_window`](#maximize_window)、[`restore_window`](#restore_window)、[`move_window`](#move_window)、[`close_window`](#close_window)
- **应用操作（app）**：[`launch_application`](#launch_application)、[`find_application`](#find_application)、[`is_application_running`](#is_application_running)、[`activate_application`](#activate_application)
- **界面自动化（uia）**：[`uia_find`](#uia_find)、[`uia_tree`](#uia_tree)、[`uia_snapshot`](#uia_snapshot)、[`uia_get_state`](#uia_get_state)、[`uia_get_text`](#uia_get_text)、[`uia_invoke`](#uia_invoke)、[`uia_select`](#uia_select)、[`uia_set_value`](#uia_set_value)、[`uia_focus`](#uia_focus)、[`uia_click`](#uia_click)
- **屏幕截图（screen）**：[`screenshot`](#screenshot)
- **文件操作（file）**：[`file_list`](#file_list)、[`file_find`](#file_find)、[`file_create_folder`](#file_create_folder)、[`file_copy`](#file_copy)、[`file_move`](#file_move)、[`file_rename`](#file_rename)、[`file_open_in_explorer`](#file_open_in_explorer)
- **流程控制（control）**：[`wait`](#wait)

## 鼠标操作（mouse）

### `move`

将鼠标光标移动到指定坐标位置。

- 类别：`mouse` | 是否只读：否（有副作用） | 风险等级：低（low） | 指针检查：`move`

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `x` | `int / float` | 是 | - | - |
| `y` | `int / float` | 是 | - | - |
| `space` | `str` | 否 | `"screen"` | 可选值：`"screen", "model_pixels"` |
| `image_size` | `list` | 否 | `null` | - |
| `region` | `list` | 否 | `null` | - |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "move",
  "parameters": {
    "x": 800,
    "y": 450
  }
}
```

### `click`

在指定坐标处点击鼠标按键，可设置按键类型和点击次数。

- 类别：`mouse` | 是否只读：否（有副作用） | 风险等级：中（medium） | 指针检查：`click`

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `x` | `int / float` | 是 | - | - |
| `y` | `int / float` | 是 | - | - |
| `space` | `str` | 否 | `"screen"` | 可选值：`"screen", "model_pixels"` |
| `image_size` | `list` | 否 | `null` | - |
| `region` | `list` | 否 | `null` | - |
| `button` | `str` | 否 | `"left"` | 可选值：`"left", "right", "middle"` |
| `clicks` | `int` | 否 | `1` | 范围：`[1, 3]` |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "click",
  "parameters": {
    "x": 800,
    "y": 450,
    "button": "left",
    "clicks": 1
  }
}
```

### `double_click`

在指定坐标处双击鼠标按键。

- 类别：`mouse` | 是否只读：否（有副作用） | 风险等级：中（medium） | 指针检查：`click`

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `x` | `int / float` | 是 | - | - |
| `y` | `int / float` | 是 | - | - |
| `space` | `str` | 否 | `"screen"` | 可选值：`"screen", "model_pixels"` |
| `image_size` | `list` | 否 | `null` | - |
| `region` | `list` | 否 | `null` | - |
| `button` | `str` | 否 | `"left"` | 可选值：`"left", "right", "middle"` |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "double_click",
  "parameters": {
    "x": 800,
    "y": 450
  }
}
```

### `right_click`

在指定坐标处单击鼠标右键。

- 类别：`mouse` | 是否只读：否（有副作用） | 风险等级：中（medium） | 指针检查：`click`

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `x` | `int / float` | 是 | - | - |
| `y` | `int / float` | 是 | - | - |
| `space` | `str` | 否 | `"screen"` | 可选值：`"screen", "model_pixels"` |
| `image_size` | `list` | 否 | `null` | - |
| `region` | `list` | 否 | `null` | - |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "right_click",
  "parameters": {
    "x": 800,
    "y": 450
  }
}
```

### `drag`

从起始坐标按住鼠标按键并拖动到目标坐标。

- 类别：`mouse` | 是否只读：否（有副作用） | 风险等级：中（medium） | 指针检查：`click`

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `x` | `int / float` | 是 | - | - |
| `y` | `int / float` | 是 | - | - |
| `space` | `str` | 否 | `"screen"` | 可选值：`"screen", "model_pixels"` |
| `image_size` | `list` | 否 | `null` | - |
| `region` | `list` | 否 | `null` | - |
| `end_x` | `int / float` | 是 | - | - |
| `end_y` | `int / float` | 是 | - | - |
| `button` | `str` | 否 | `"left"` | 可选值：`"left", "right", "middle"` |
| `duration_ms` | `int` | 否 | `300` | 范围：`[0, 10000]` |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "drag",
  "parameters": {
    "x": 200,
    "y": 200,
    "end_x": 600,
    "end_y": 400,
    "duration_ms": 300
  }
}
```

### `scroll`

在指定坐标处滚动鼠标滚轮，支持垂直和水平方向。

- 类别：`mouse` | 是否只读：否（有副作用） | 风险等级：中（medium） | 指针检查：`scroll`

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `x` | `int / float` | 是 | - | - |
| `y` | `int / float` | 是 | - | - |
| `space` | `str` | 否 | `"screen"` | 可选值：`"screen", "model_pixels"` |
| `image_size` | `list` | 否 | `null` | - |
| `region` | `list` | 否 | `null` | - |
| `amount` | `int` | 是 | - | 范围：`[-50, 50]` |
| `horizontal` | `bool` | 否 | `false` | - |
| `interval_ms` | `int` | 否 | `10` | 范围：`[0, 1000]` |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "scroll",
  "parameters": {
    "x": 800,
    "y": 450,
    "amount": -3
  }
}
```

### `mouse_down`

按下指定鼠标按键并保持按住状态。

- 类别：`mouse` | 是否只读：否（有副作用） | 风险等级：中（medium） | 指针检查：`button`

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `button` | `str` | 否 | `"left"` | 可选值：`"left", "right", "middle"` |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "mouse_down",
  "parameters": {
    "button": "left"
  }
}
```

### `mouse_up`

松开指定的鼠标按键。

- 类别：`mouse` | 是否只读：否（有副作用） | 风险等级：低（low） | 指针检查：`button`

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `button` | `str` | 否 | `"left"` | 可选值：`"left", "right", "middle"` |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "mouse_up",
  "parameters": {
    "button": "left"
  }
}
```

## 键盘操作（keyboard）

### `type_text`

输入一段非空文本，可指定输入间隔和输入方式。

- 类别：`keyboard` | 是否只读：否（有副作用） | 风险等级：中（medium）

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `text` | `str` | 是 | - | - |
| `interval_ms` | `int` | 否 | `0` | 范围：`[0, 1000]` |
| `method` | `str` | 否 | `null` | 可选值：`"auto", "unicode", "paste"` |
| `target_hwnd` | `int` | 否 | `null` | - |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "type_text",
  "parameters": {
    "text": "你好，世界",
    "method": "auto"
  }
}
```

### `press`

按下并松开单个按键，可重复指定次数。

- 类别：`keyboard` | 是否只读：否（有副作用） | 风险等级：中（medium）

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `key` | `str` | 是 | - | - |
| `repeat` | `int` | 否 | `1` | 范围：`[1, 50]` |
| `target_hwnd` | `int` | 否 | `null` | - |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "press",
  "parameters": {
    "key": "enter",
    "repeat": 1
  }
}
```

### `key_down`

按下指定按键并保持按住状态。

- 类别：`keyboard` | 是否只读：否（有副作用） | 风险等级：中（medium）

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `key` | `str` | 是 | - | - |
| `target_hwnd` | `int` | 否 | `null` | - |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "key_down",
  "parameters": {
    "key": "shift"
  }
}
```

### `key_up`

松开指定的按键。

- 类别：`keyboard` | 是否只读：否（有副作用） | 风险等级：低（low）

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `key` | `str` | 是 | - | - |
| `target_hwnd` | `int` | 否 | `null` | - |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "key_up",
  "parameters": {
    "key": "shift"
  }
}
```

### `hotkey`

按顺序同时按下 1 到 4 个组合键。

- 类别：`keyboard` | 是否只读：否（有副作用） | 风险等级：中（medium）

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `keys` | `list` | 是 | - | - |
| `target_hwnd` | `int` | 否 | `null` | - |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "hotkey",
  "parameters": {
    "keys": [
      "ctrl",
      "s"
    ]
  }
}
```

## 窗口操作（window）

### `list_windows`

列出当前可见的窗口信息，默认不包含无标题窗口。

- 类别：`window` | 是否只读：是（只读，可在 dry-run 下运行） | 风险等级：低（low）

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `include_untitled` | `bool` | 否 | `false` | - |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "list_windows",
  "parameters": {
    "include_untitled": false
  }
}
```

### `get_active_window`

获取当前处于前台焦点的活动窗口信息。

- 类别：`window` | 是否只读：是（只读，可在 dry-run 下运行） | 风险等级：低（low）

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "get_active_window",
  "parameters": {}
}
```

### `get_window_bounds`

查询指定窗口句柄的位置和尺寸边界。

- 类别：`window` | 是否只读：是（只读，可在 dry-run 下运行） | 风险等级：低（low）

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `hwnd` | `int` | 是 | - | - |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "get_window_bounds",
  "parameters": {
    "hwnd": 123456
  }
}
```

### `focus_window`

将指定窗口切到前台并获取焦点。

- 类别：`window` | 是否只读：否（有副作用） | 风险等级：低（low）

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `hwnd` | `int` | 是 | - | - |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "focus_window",
  "parameters": {
    "hwnd": 123456
  }
}
```

### `minimize_window`

最小化指定窗口。

- 类别：`window` | 是否只读：否（有副作用） | 风险等级：低（low）

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `hwnd` | `int` | 是 | - | - |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "minimize_window",
  "parameters": {
    "hwnd": 123456
  }
}
```

### `maximize_window`

最大化指定窗口。

- 类别：`window` | 是否只读：否（有副作用） | 风险等级：低（low）

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `hwnd` | `int` | 是 | - | - |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "maximize_window",
  "parameters": {
    "hwnd": 123456
  }
}
```

### `restore_window`

将最小化或最大化的窗口还原。

- 类别：`window` | 是否只读：否（有副作用） | 风险等级：低（low）

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `hwnd` | `int` | 是 | - | - |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "restore_window",
  "parameters": {
    "hwnd": 123456
  }
}
```

### `move_window`

移动指定窗口并调整其宽度和高度。

- 类别：`window` | 是否只读：否（有副作用） | 风险等级：低（low）

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `hwnd` | `int` | 是 | - | - |
| `x` | `int` | 是 | - | - |
| `y` | `int` | 是 | - | - |
| `width` | `int` | 是 | - | 范围：`[50, 20000]` |
| `height` | `int` | 是 | - | 范围：`[50, 20000]` |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "move_window",
  "parameters": {
    "hwnd": 123456,
    "x": 100,
    "y": 100,
    "width": 1280,
    "height": 720
  }
}
```

### `close_window`

关闭指定窗口。

- 类别：`window` | 是否只读：否（有副作用） | 风险等级：高（high，非自有窗口需确认）

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `hwnd` | `int` | 是 | - | - |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "close_window",
  "parameters": {
    "hwnd": 123456
  }
}
```

## 应用操作（app）

### `launch_application`

启动配置中允许的应用程序，可附带命令行参数。

- 类别：`app` | 是否只读：否（有副作用） | 风险等级：中（medium）

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `app_id` | `str` | 是 | - | - |
| `args` | `list` | 否 | `null` | - |
| `wait` | `bool` | 否 | `true` | - |
| `launch_timeout_s` | `int / float` | 否 | `null` | 范围：`[1, 120]` |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "launch_application",
  "parameters": {
    "app_id": "notepad"
  }
}
```

### `find_application`

查找指定应用 ID 对应的程序路径和来源。

- 类别：`app` | 是否只读：是（只读，可在 dry-run 下运行） | 风险等级：低（low）

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `app_id` | `str` | 是 | - | - |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "find_application",
  "parameters": {
    "app_id": "notepad"
  }
}
```

### `is_application_running`

检查指定应用当前是否正在运行。

- 类别：`app` | 是否只读：是（只读，可在 dry-run 下运行） | 风险等级：低（low）

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `app_id` | `str` | 是 | - | - |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "is_application_running",
  "parameters": {
    "app_id": "notepad"
  }
}
```

### `activate_application`

激活并切换到正在运行的指定应用窗口。

- 类别：`app` | 是否只读：否（有副作用） | 风险等级：低（low）

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `app_id` | `str` | 是 | - | - |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "activate_application",
  "parameters": {
    "app_id": "notepad"
  }
}
```

## 界面自动化（uia）

### `uia_find`

在指定窗口内按名称、自动化 ID、控件类型或类名查找界面控件。

- 类别：`uia` | 是否只读：是（只读，可在 dry-run 下运行） | 风险等级：低（low）

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `hwnd` | `int` | 是 | - | - |
| `name` | `str` | 否 | `null` | - |
| `automation_id` | `str` | 否 | `null` | - |
| `control_type` | `str` | 否 | `null` | - |
| `class_name` | `str` | 否 | `null` | - |
| `max_results` | `int` | 否 | `100` | 范围：`[1, 2000]` |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "uia_find",
  "parameters": {
    "hwnd": 123456,
    "name": "保存",
    "control_type": "Button"
  }
}
```

### `uia_tree`

读取指定窗口的 UI Automation 控件树。

- 类别：`uia` | 是否只读：是（只读，可在 dry-run 下运行） | 风险等级：低（low）

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `hwnd` | `int` | 是 | - | - |
| `max_depth` | `int` | 否 | `5` | 范围：`[0, 30]` |
| `max_nodes` | `int` | 否 | `300` | 范围：`[1, 5000]` |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "uia_tree",
  "parameters": {
    "hwnd": 123456,
    "max_depth": 4
  }
}
```

### `uia_snapshot`

采集指定窗口的 UI Automation 元素快照。

- 类别：`uia` | 是否只读：是（只读，可在 dry-run 下运行） | 风险等级：低（low）

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `hwnd` | `int` | 是 | - | - |
| `max_elements` | `int` | 否 | `3000` | 范围：`[1, 20000]` |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "uia_snapshot",
  "parameters": {
    "hwnd": 123456,
    "max_elements": 1000
  }
}
```

### `uia_get_state`

读取指定界面控件的当前状态信息。

- 类别：`uia` | 是否只读：是（只读，可在 dry-run 下运行） | 风险等级：低（low）

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `hwnd` | `int` | 是 | - | - |
| `name` | `str` | 否 | `null` | - |
| `automation_id` | `str` | 否 | `null` | - |
| `control_type` | `str` | 否 | `null` | - |
| `class_name` | `str` | 否 | `null` | - |
| `index` | `int` | 否 | `0` | 范围：`[0, 1000]` |
| `search_timeout_s` | `int / float` | 否 | `0.0` | 范围：`[0, 30]` |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "uia_get_state",
  "parameters": {
    "hwnd": 123456,
    "name": "确定",
    "control_type": "Button"
  }
}
```

### `uia_get_text`

读取指定界面控件的文本内容。

- 类别：`uia` | 是否只读：是（只读，可在 dry-run 下运行） | 风险等级：低（low）

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `hwnd` | `int` | 是 | - | - |
| `name` | `str` | 否 | `null` | - |
| `automation_id` | `str` | 否 | `null` | - |
| `control_type` | `str` | 否 | `null` | - |
| `class_name` | `str` | 否 | `null` | - |
| `index` | `int` | 否 | `0` | 范围：`[0, 1000]` |
| `search_timeout_s` | `int / float` | 否 | `0.0` | 范围：`[0, 30]` |
| `max_length` | `int` | 否 | `100000` | 范围：`[1, 10000000]` |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "uia_get_text",
  "parameters": {
    "hwnd": 123456,
    "control_type": "Document"
  }
}
```

### `uia_invoke`

调用指定界面控件的默认触发操作（如点击按钮）。

- 类别：`uia` | 是否只读：否（有副作用） | 风险等级：中（medium）

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `hwnd` | `int` | 是 | - | - |
| `name` | `str` | 否 | `null` | - |
| `automation_id` | `str` | 否 | `null` | - |
| `control_type` | `str` | 否 | `null` | - |
| `class_name` | `str` | 否 | `null` | - |
| `index` | `int` | 否 | `0` | 范围：`[0, 1000]` |
| `search_timeout_s` | `int / float` | 否 | `0.0` | 范围：`[0, 30]` |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "uia_invoke",
  "parameters": {
    "hwnd": 123456,
    "name": "确定",
    "control_type": "Button"
  }
}
```

### `uia_select`

选中指定的界面控件（如列表项或标签页）。

- 类别：`uia` | 是否只读：否（有副作用） | 风险等级：中（medium）

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `hwnd` | `int` | 是 | - | - |
| `name` | `str` | 否 | `null` | - |
| `automation_id` | `str` | 否 | `null` | - |
| `control_type` | `str` | 否 | `null` | - |
| `class_name` | `str` | 否 | `null` | - |
| `index` | `int` | 否 | `0` | 范围：`[0, 1000]` |
| `search_timeout_s` | `int / float` | 否 | `0.0` | 范围：`[0, 30]` |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "uia_select",
  "parameters": {
    "hwnd": 123456,
    "name": "设置",
    "control_type": "TabItem"
  }
}
```

### `uia_set_value`

设置指定界面控件的值（如向输入框写入文本）。

- 类别：`uia` | 是否只读：否（有副作用） | 风险等级：中（medium）

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `hwnd` | `int` | 是 | - | - |
| `name` | `str` | 否 | `null` | - |
| `automation_id` | `str` | 否 | `null` | - |
| `control_type` | `str` | 否 | `null` | - |
| `class_name` | `str` | 否 | `null` | - |
| `index` | `int` | 否 | `0` | 范围：`[0, 1000]` |
| `search_timeout_s` | `int / float` | 否 | `0.0` | 范围：`[0, 30]` |
| `value` | `str` | 是 | - | - |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "uia_set_value",
  "parameters": {
    "hwnd": 123456,
    "control_type": "Edit",
    "value": "示例文本"
  }
}
```

### `uia_focus`

将键盘焦点设置到指定的界面控件。

- 类别：`uia` | 是否只读：否（有副作用） | 风险等级：低（low）

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `hwnd` | `int` | 是 | - | - |
| `name` | `str` | 否 | `null` | - |
| `automation_id` | `str` | 否 | `null` | - |
| `control_type` | `str` | 否 | `null` | - |
| `class_name` | `str` | 否 | `null` | - |
| `index` | `int` | 否 | `0` | 范围：`[0, 1000]` |
| `search_timeout_s` | `int / float` | 否 | `0.0` | 范围：`[0, 30]` |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "uia_focus",
  "parameters": {
    "hwnd": 123456,
    "control_type": "Edit"
  }
}
```

### `uia_click`

定位指定界面控件并执行鼠标点击。

- 类别：`uia` | 是否只读：否（有副作用） | 风险等级：中（medium）

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `hwnd` | `int` | 是 | - | - |
| `name` | `str` | 否 | `null` | - |
| `automation_id` | `str` | 否 | `null` | - |
| `control_type` | `str` | 否 | `null` | - |
| `class_name` | `str` | 否 | `null` | - |
| `index` | `int` | 否 | `0` | 范围：`[0, 1000]` |
| `search_timeout_s` | `int / float` | 否 | `0.0` | 范围：`[0, 30]` |
| `button` | `str` | 否 | `"left"` | 可选值：`"left", "right", "middle"` |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "uia_click",
  "parameters": {
    "hwnd": 123456,
    "name": "打开",
    "control_type": "Button",
    "button": "left"
  }
}
```

## 屏幕截图（screen）

### `screenshot`

截取整个屏幕、指定窗口区域或指定矩形区域的画面。

- 类别：`screen` | 是否只读：是（只读，可在 dry-run 下运行） | 风险等级：低（low）

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `hwnd` | `int` | 否 | `null` | - |
| `region` | `list` | 否 | `null` | - |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "screenshot",
  "parameters": {
    "region": [
      0,
      0,
      1280,
      720
    ]
  }
}
```

## 文件操作（file）

### `file_list`

列出允许目录下匹配通配符的文件和子目录。

- 类别：`file` | 是否只读：是（只读，可在 dry-run 下运行） | 风险等级：低（low）

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `path` | `str` | 是 | - | - |
| `pattern` | `str` | 否 | `"*"` | - |
| `limit` | `int` | 否 | `500` | 范围：`[1, 10000]` |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "file_list",
  "parameters": {
    "path": "docs",
    "pattern": "*.md"
  }
}
```

### `file_find`

在指定根目录内按通配符查找文件。

- 类别：`file` | 是否只读：是（只读，可在 dry-run 下运行） | 风险等级：低（low）

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `root` | `str` | 是 | - | - |
| `pattern` | `str` | 是 | - | - |
| `limit` | `int` | 否 | `200` | 范围：`[1, 5000]` |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "file_find",
  "parameters": {
    "root": "docs",
    "pattern": "*.md"
  }
}
```

### `file_create_folder`

在允许目录下创建新文件夹。

- 类别：`file` | 是否只读：否（有副作用） | 风险等级：中（medium）

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `path` | `str` | 是 | - | - |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "file_create_folder",
  "parameters": {
    "path": "notes/demo"
  }
}
```

### `file_copy`

将文件从源路径复制到目标路径（仅限允许目录）。

- 类别：`file` | 是否只读：否（有副作用） | 风险等级：中（medium）

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `src` | `str` | 是 | - | - |
| `dst` | `str` | 是 | - | - |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "file_copy",
  "parameters": {
    "src": "a.txt",
    "dst": "b.txt"
  }
}
```

### `file_move`

将文件从源路径移动到目标路径（仅限允许目录）。

- 类别：`file` | 是否只读：否（有副作用） | 风险等级：高（high，非自有窗口需确认）

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `src` | `str` | 是 | - | - |
| `dst` | `str` | 是 | - | - |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "file_move",
  "parameters": {
    "src": "a.txt",
    "dst": "archive/a.txt"
  }
}
```

### `file_rename`

重命名指定文件或文件夹（仅限允许目录）。

- 类别：`file` | 是否只读：否（有副作用） | 风险等级：高（high，非自有窗口需确认）

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `path` | `str` | 是 | - | - |
| `new_name` | `str` | 是 | - | - |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "file_rename",
  "parameters": {
    "path": "a.txt",
    "new_name": "b.txt"
  }
}
```

### `file_open_in_explorer`

在资源管理器中打开或定位指定路径。

- 类别：`file` | 是否只读：否（有副作用） | 风险等级：中（medium）

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `path` | `str` | 是 | - | - |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "file_open_in_explorer",
  "parameters": {
    "path": "docs"
  }
}
```

## 流程控制（control）

### `wait`

等待指定的毫秒数，不产生桌面副作用。

- 类别：`control` | 是否只读：是（只读，可在 dry-run 下运行） | 风险等级：低（low）

| 参数 | 类型 | 必填 | 默认值 | 取值范围 |
| --- | --- | :---: | --- | --- |
| `ms` | `int` | 是 | - | 范围：`[0, 60000]` |
| `allow_repeat` | `bool` | 否 | `false` | - |
| `timeout_s` | `int / float` | 否 | `null` | 范围：`[0.05, 600]` |

示例：

```json
{
  "action": "wait",
  "parameters": {
    "ms": 500
  }
}
```
