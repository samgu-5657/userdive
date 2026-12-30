"""What the user can change in the home window. Kept in config/local.json on this computer, never in the repository."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from agent.hands import ENGINES

ROOT = Path(__file__).resolve().parents[2]
FILE = ROOT / "config" / "local.json"
DESKTOP = Path.home() / "Desktop"
RESERVED = {"ctrl+alt+shift+s", "ctrl+alt+shift+p"}      # emergency stop and pause: fixed
VOICES = ("澪汐", "慧慧")
BALLS = {"小": 52, "中": 66, "大": 84}


@dataclass
class Settings:
    model: str = ""                          # path of the .gguf in use; empty: the first one found that fits
    vision: dict[str, str] = field(default_factory=dict)        # model file name -> vision file chosen by hand
    layers: dict[str, int] = field(default_factory=dict)        # model file name -> layers on the graphics card
    server_folder: str = str(DESKTOP / "rocm")
    speech_folder: str = str(DESKTOP / "rocm" / "speech")
    speech_model: str = ""                   # folder name of the recogniser in use; empty: the usual one
    notes_folder: str = str(Path.home() / "Documents" / "LCA")
    talk_key: str = "ctrl+alt+shift+v"
    start_model: bool = True                 # start the model together with the home window
    strip: bool = True                       # the line of text at the bottom of the screen
    ball: str = "中"
    speak: bool = False                      # read results aloud
    speak_rate: str = "正常"
    voice: str = "澪汐"                      # who reads: her own voice (if its model is there), or the one of Windows
    remember: bool = True                    # learn words, sites and ways from what worked
    engine: str = "谷歌"                     # where "search" looks
    ball_at: list[int] = field(default_factory=list)

    @property
    def models_folder(self) -> Path:
        """Where new models belong."""
        return Path(self.server_folder) / "models"

    def model_folders(self) -> list[Path]:
        return [self.models_folder, Path(self.server_folder), DESKTOP]

    def problems(self) -> dict[str, str]:
        """Setting -> what is wrong with it."""
        out = {}
        key = clean_key(self.talk_key)
        if key is None:
            out["talk_key"] = "要有 Ctrl、Alt 或 Shift，再加一个字母、数字或 F1–F12，例如 ctrl+alt+shift+v"
        elif key in RESERVED:
            out["talk_key"] = "这个组合是急停或暂停键，不能用"
        if not Path(self.notes_folder).is_absolute():
            out["notes_folder"] = "请填完整的文件夹路径"
        return out


def clean_key(text: str) -> str | None:
    """"Shift + Ctrl+v" -> "ctrl+shift+v"; None if it is no usable combination."""
    parts = [p.strip().lower() for p in text.replace("＋", "+").split("+")]
    order = ("ctrl", "alt", "shift")
    mods, keys = [p for p in order if p in parts], [p for p in parts if p not in order]
    single = len(keys) == 1 and ((len(keys[0]) == 1 and keys[0].isascii() and keys[0].isalnum())
                                 or keys[0] in {f"f{i}" for i in range(1, 13)})
    return "+".join([*mods, *keys]) if mods and single and len(parts) == len(mods) + 1 else None


def load(path: Path = FILE) -> Settings:
    """Settings that are missing, unknown or of the wrong kind fall back to the usual ones."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Settings()
    usual, out = Settings(), {}
    for f in fields(Settings):
        value = data.get(f.name) if isinstance(data, dict) else None
        if type(value) is type(getattr(usual, f.name)):
            out[f.name] = value
    s = Settings(**out)
    if s.ball not in BALLS:
        s.ball = usual.ball
    if s.voice not in VOICES:
        s.voice = usual.voice
    if s.engine not in ENGINES:
        s.engine = usual.engine
    for name in s.problems():
        setattr(s, name, getattr(usual, name))
    s.ball_at = s.ball_at if len(s.ball_at) == 2 and all(isinstance(v, int) for v in s.ball_at) else []
    s.layers = {k: v for k, v in s.layers.items() if isinstance(v, int) and 0 <= v <= 999}
    s.vision = {k: v for k, v in s.vision.items() if isinstance(v, str)}
    return s


def save(settings: Settings, path: Path = FILE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    new = path.with_suffix(".tmp")
    new.write_text(json.dumps(asdict(settings), ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(new, path)                    # never half a file
