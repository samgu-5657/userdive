"""Unit tests for UI logic, Win32 overlay style helpers, and import boundaries."""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

from ui.logic import (
    DEFAULT_CONFIRM_TIMEOUT_SECONDS,
    OVERLAY_EXSTYLE_FLAGS,
    STATUS_LABELS,
    WS_EX_LAYERED,
    WS_EX_NOACTIVATE,
    WS_EX_TOOLWINDOW,
    WS_EX_TOPMOST,
    WS_EX_TRANSPARENT,
    AgentStatus,
    ConfirmOutcome,
    ConfirmRequest,
    ConfirmSession,
    StatusSnapshot,
    compute_overlay_exstyle,
    compute_top_bar_geometry,
)
from ui.win_overlay import GA_ROOT, GWL_EXSTYLE, apply_click_through_no_activate

UI_DIR = Path(__file__).resolve().parents[1] / "src" / "ui"


class _FakeClock:
    def __init__(self, start: float = 100.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class _FakeUser32:
    def __init__(self, initial_style: int = 0x100) -> None:
        self.styles: dict[int, int] = {999: initial_style}
        self.calls: list[tuple] = []

    def GetAncestor(self, hwnd: int, flag: int) -> int:
        self.calls.append(("GetAncestor", hwnd, flag))
        assert flag == GA_ROOT
        return 999

    def GetWindowLongPtrW(self, hwnd: int, index: int) -> int:
        self.calls.append(("GetWindowLongPtrW", hwnd, index))
        assert index == GWL_EXSTYLE
        return self.styles[hwnd]

    def SetWindowLongPtrW(self, hwnd: int, index: int, value: int) -> int:
        self.calls.append(("SetWindowLongPtrW", hwnd, index, value))
        assert index == GWL_EXSTYLE
        self.styles[hwnd] = value
        return value


def _sample_request(timeout_seconds: float = DEFAULT_CONFIRM_TIMEOUT_SECONDS) -> ConfirmRequest:
    return ConfirmRequest(
        action="删除示例文件 temp.txt",
        target_window="记事本",
        reason="删除操作需要确认",
        timeout_seconds=timeout_seconds,
    )


def test_status_labels_and_snapshot_format() -> None:
    assert STATUS_LABELS[AgentStatus.RUNNING] == "运行"
    assert STATUS_LABELS[AgentStatus.PAUSED] == "暂停"
    assert STATUS_LABELS[AgentStatus.STOPPED] == "停止"
    assert STATUS_LABELS[AgentStatus.USER_TAKEOVER] == "你已接管"

    snap = StatusSnapshot(task="整理笔记", step="保存文件", status=AgentStatus.RUNNING)
    text = snap.format_text()
    assert "整理笔记" in text
    assert "保存文件" in text
    assert "运行" in text


def test_top_bar_geometry_centered_and_clamped() -> None:
    w, h, x, y = compute_top_bar_geometry(1920, bar_width=780, bar_height=44, top_margin=10)
    assert (w, h, x, y) == (780, 44, 570, 10)

    w_small, _, x_small, _ = compute_top_bar_geometry(600, bar_width=780, bar_height=44, top_margin=10)
    assert w_small == 576
    assert x_small == 12


def test_overlay_exstyle_flags_and_fake_user32() -> None:
    style = compute_overlay_exstyle(0x100)
    for flag in (WS_EX_TOPMOST, WS_EX_TRANSPARENT, WS_EX_TOOLWINDOW, WS_EX_LAYERED, WS_EX_NOACTIVATE):
        assert style & flag == flag
    assert style & 0x100 == 0x100

    fake = _FakeUser32(initial_style=0x10)
    assert apply_click_through_no_activate(123, user32=fake) is True
    assert fake.styles[999] == (0x10 | OVERLAY_EXSTYLE_FLAGS)
    assert apply_click_through_no_activate(0, user32=fake) is False


def test_confirm_request_validation() -> None:
    assert _sample_request().timeout_seconds == 30.0
    with pytest.raises(ValueError):
        ConfirmRequest(action=" ", target_window="w", reason="r")
    with pytest.raises(ValueError):
        ConfirmRequest(action="a", target_window="", reason="r")
    with pytest.raises(ValueError):
        ConfirmRequest(action="a", target_window="w", reason="  ")
    with pytest.raises(ValueError):
        ConfirmRequest(action="a", target_window="w", reason="r", timeout_seconds=0)


def test_confirm_session_countdown_and_timeout_auto_cancel() -> None:
    clock = _FakeClock()
    session = ConfirmSession(_sample_request(30.0), clock=clock)
    assert session.decided is False
    assert session.remaining_whole_seconds() == 30
    assert "30" in session.cancel_button_text()

    clock.advance(12.2)
    assert session.tick() is None
    assert session.remaining_whole_seconds() == 18
    assert "18" in session.countdown_text()

    clock.advance(17.8)
    result = session.tick()
    assert result is not None
    assert result.outcome is ConfirmOutcome.TIMEOUT
    assert result.approved is False
    assert session.remaining_seconds() == 0.0

    # Approval after timeout must still return TIMEOUT, never approve.
    late = session.approve()
    assert late.outcome is ConfirmOutcome.TIMEOUT
    assert late.approved is False


def test_confirm_session_approve_before_timeout_and_idempotency() -> None:
    clock = _FakeClock()
    session = ConfirmSession(_sample_request(30.0), clock=clock)
    clock.advance(5.0)
    res = session.approve()
    assert res.outcome is ConfirmOutcome.APPROVED
    assert res.approved is True
    assert res.elapsed_seconds == pytest.approx(5.0)
    # Subsequent cancel does not overwrite the decision.
    assert session.cancel(ConfirmOutcome.CANCELLED) == res


@pytest.mark.parametrize(
    "outcome",
    [ConfirmOutcome.CANCELLED, ConfirmOutcome.ESCAPED, ConfirmOutcome.CLOSED, ConfirmOutcome.TIMEOUT],
)
def test_confirm_session_cancel_outcomes_and_no_late_approval(outcome: ConfirmOutcome) -> None:
    clock = _FakeClock()
    session = ConfirmSession(_sample_request(30.0), clock=clock)
    res = session.cancel(outcome)
    assert res.outcome is outcome
    assert res.approved is False
    assert session.approve().outcome is outcome
    assert session.approve().approved is False


def test_confirm_session_finalize_default_never_approves() -> None:
    clock = _FakeClock()
    session = ConfirmSession(_sample_request(30.0), clock=clock)
    res = session.finalize_default()
    assert res.outcome is ConfirmOutcome.CLOSED
    assert res.approved is False


def test_confirm_session_rejects_approved_passed_to_cancel() -> None:
    session = ConfirmSession(_sample_request(), clock=_FakeClock())
    with pytest.raises(ValueError):
        session.cancel(ConfirmOutcome.APPROVED)


def test_ui_module_does_not_import_executor_or_guard() -> None:
    py_files = sorted(UI_DIR.glob("*.py"))
    assert py_files
    for path in py_files:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    assert top not in {"executor", "guard"}, f"{path.name} imports {alias.name}"
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".")[0]
                assert top not in {"executor", "guard"}, f"{path.name} imports from {node.module}"
