"""Executor configuration (config/executor.toml)."""
from __future__ import annotations

import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]   # src/executor/config.py -> project root
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "executor.toml"
DEFAULT_APPS_PATH = PROJECT_ROOT / "config" / "applications.toml"


def _l(*items: str) -> list[str]:
    return list(items)


@dataclass
class ExecutorConfig:
    dry_run: bool = True                    # real input must be enabled explicitly
    action_timeout_s: float = 30.0
    dedupe_window_s: float = 0.3
    takeover_detection: bool = True
    takeover_tolerance_px: int = 3
    injected_input_is_user: bool = False    # count input injected by OTHER software as user input
    read_only_while_paused: bool = True     # queries (windows, apps, UIA, files) keep working while paused
    read_only_while_stopped: bool = False   # after an emergency stop everything is refused until reset()
    emergency_stop_hotkey: str = "ctrl+alt+shift+s"
    pause_hotkey: str = "ctrl+alt+shift+p"
    type_interval_s: float = 0.0
    max_text_length: int = 20000
    # unicode (default): Unicode key events. paste / auto use the clipboard (saved and restored) and are
    # NOT enabled by default: untested, pending a user decision (see Phase 2 report).
    text_input_method: str = "unicode"
    ime_languages: list[int] = field(default_factory=lambda: [0x0804, 0x0404, 0x0C04, 0x1004, 0x1404, 0x0411,
                                                              0x0412])
    paste_restore_delay_s: float = 0.4
    allow_clipboard_overwrite: bool = False    # paste even if the clipboard holds data that cannot be restored
    focus_alt_fallback: bool = True
    uia_transaction_timeout_ms: int = 3000
    applications_config: str = str(DEFAULT_APPS_PATH)
    file_roots: list[str] = field(default_factory=lambda: _l("~/Desktop", "~/Documents", "~/Downloads"))
    # ---------------- safety policy
    protected_processes: list[str] = field(default_factory=lambda: _l(
        "Kiro.exe", "consent.exe", "CredentialUIBroker.exe", "LogonUI.exe", "SecHealthUI.exe"))
    consent_window_titles: list[str] = field(default_factory=lambda: _l(
        r"user account control", r"用户帐户控制", r"用户账户控制", r"^windows security$", r"^windows 安全"))
    consent_window_classes: list[str] = field(default_factory=lambda: _l(
        "Credential Dialog Xaml Host", "$$$Secure UAP Dummy Window"))
    permission_patterns: list[str] = field(default_factory=lambda: _l(
        r"\ballow\b", r"\bapprove\b", r"\bgrant\b", r"\bauthori[sz]e\b", r"\btrust\b", r"run anyway",
        r"\bdeny\b", r"允许", r"拒绝", r"批准", r"授权", r"授予", r"信任", r"仍要运行"))
    destructive_patterns: list[str] = field(default_factory=lambda: _l(
        r"\bdelete\b", r"\bremove\b", r"\buninstall\b", r"\binstall\b", r"\bformat\b", r"\bsend\b",
        r"\bsubmit\b", r"\bpay\b", r"\bpurchase\b", r"\bbuy\b", r"\bcheckout\b", r"\baccept\b",
        r"删除", r"移除", r"卸载", r"安装", r"格式化", r"发送", r"提交", r"支付", r"付款", r"购买", r"结算"))
    permission_context_patterns: list[str] = field(default_factory=lambda: _l(
        r"user account control", r"用户帐户控制", r"用户账户控制", r"approval is required", r"permission request",
        r"requesting permission", r"权限请求", r"需要你的批准", r"windows security"))
    blocked_hotkeys: list[str] = field(default_factory=lambda: _l(
        "win+r", "win+x", "win+l", "ctrl+alt+delete", "ctrl+shift+escape", "win+ctrl+d"))
    confirm_hotkeys: list[str] = field(default_factory=lambda: _l(
        "alt+f4", "ctrl+w", "ctrl+shift+w", "shift+delete", "ctrl+shift+delete"))

    @classmethod
    def load(cls, path: str | Path | None = None, **overrides) -> "ExecutorConfig":
        p = Path(path) if path is not None else DEFAULT_CONFIG_PATH
        values: dict = {}
        if path is not None and not p.exists():
            raise FileNotFoundError(p)
        if p.exists():
            with p.open("rb") as f:
                data = tomllib.load(f)
            for section in ("executor", "safety"):
                values.update(data.get(section, {}))
            unknown = set(values) - {f.name for f in fields(cls)}
            if unknown:
                raise ValueError(f"unknown keys in {p}: {sorted(unknown)}")
            ac = values.get("applications_config")
            if ac and not Path(ac).is_absolute():
                values["applications_config"] = str((p.parent.parent / ac).resolve())
        values.update(overrides)
        return cls(**values)
