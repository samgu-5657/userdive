"""Demo runner for the status bar and confirmation dialog using fake data only.

Run from the ``src`` directory:
    python -m ui.demo
"""
from __future__ import annotations

import tkinter as tk

from .confirm_dialog import ConfirmDialog
from .logic import AgentStatus, ConfirmRequest, ConfirmResult, StatusSnapshot
from .status_bar import StatusBar

FAKE_SNAPSHOTS = [
    StatusSnapshot(task="演示：整理测试文件夹", step="正在扫描示例文件（假数据）", status=AgentStatus.RUNNING),
    StatusSnapshot(task="演示：整理测试文件夹", step="等待你确认下一步", status=AgentStatus.PAUSED),
    StatusSnapshot(task="演示：整理测试文件夹", step="检测到手动移动鼠标，已交还控制权", status=AgentStatus.USER_TAKEOVER),
    StatusSnapshot(task="演示：整理测试文件夹", step="演示已结束", status=AgentStatus.STOPPED),
]


def main() -> int:
    root = tk.Tk()
    root.withdraw()

    bar = StatusBar(master=root, initial=FAKE_SNAPSHOTS[0])
    index = 0
    outcome_holder: list[ConfirmResult] = []

    def rotate_status() -> None:
        nonlocal index
        index += 1
        if index < len(FAKE_SNAPSHOTS):
            bar.update_status(FAKE_SNAPSHOTS[index])
            root.after(2200, rotate_status)

    def open_confirm() -> None:
        request = ConfirmRequest(
            action="删除临时示例文件 demo_old.txt（假数据，不会真实执行）",
            target_window="演示窗口 - 文件管理器",
            reason="删除操作不可撤销，必须先得到你的确认。",
            timeout_seconds=30.0,
        )

        def handle_result(result: ConfirmResult) -> None:
            outcome_holder.append(result)
            print(f"确认结果：{result.outcome.value}（是否允许执行：{result.approved}，耗时：{result.elapsed_seconds:.1f} 秒）")
            bar.close()
            root.quit()

        ConfirmDialog(request, master=root, on_result=handle_result)

    root.after(2200, rotate_status)
    root.after(1500, open_confirm)
    try:
        root.mainloop()
    finally:
        bar.close()
        try:
            root.destroy()
        except tk.TclError:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
