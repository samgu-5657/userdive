"""Text in a picture, with its exact place: read by Windows' own recogniser, offline, in about 0.2 s for a full screen.

A helper process does it (read_text.ps1), because Python cannot reach that part of Windows without another package. It gets the
pictures through a pipe, nothing is written to the disk. On other systems, or if it fails, there is simply no text."""
from __future__ import annotations

import base64
import difflib
import io
import json
import re
import subprocess
import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

WIDEST = 2200                                # a larger picture is made smaller first
CJK = r"[\u3000-\u9fff\uff00-\uffef]"


@dataclass(frozen=True)
class Text:
    text: str
    x: int                                   # its middle, 0 to 1000 across and down the picture
    y: int
    w: int = field(default=0, compare=False)           # its size, on the same scale
    h: int = field(default=0, compare=False)


class TextReader:
    def __init__(self, command: list[str] | None = None):
        self.command = command or ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(Path(__file__).with_name("read_text.ps1"))]
        self._can = command is not None or sys.platform == "win32"
        self._lock, self._process = threading.Lock(), None

    def _start(self) -> None:
        self._process = subprocess.Popen(self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if self._process.stdout.readline().strip() != "ready":
            raise OSError("no text recognition here")

    def __call__(self, picture: Image.Image) -> list[Text]:
        if not self._can:
            return []
        img = picture.convert("RGB")
        if img.width > WIDEST:
            img = img.resize((WIDEST, max(1, img.height * WIDEST // img.width)))
        data = io.BytesIO()
        img.save(data, "BMP")
        with self._lock:
            try:
                if self._process is None:
                    self._start()
                self._process.stdin.write(base64.b64encode(data.getvalue()).decode() + "\n")
                self._process.stdin.flush()
                words = json.loads(self._process.stdout.readline())
            except (OSError, ValueError):
                self._can = False            # not again in this session; the player goes on without it
                self._end()
                return []
        return together(words, img.width, img.height)

    def _end(self) -> None:
        p, self._process = self._process, None
        if p is not None:
            try:
                p.stdin.close()              # that ends it
                p.wait(2)
            except (OSError, ValueError, subprocess.TimeoutExpired):
                p.kill()

    def close(self) -> None:
        with self._lock:
            self._end()


def together(words: list, width: int, height: int) -> list[Text]:
    """Words of one line that stand close together become one text: a button or a sentence, not the whole line."""
    out, run = [], []

    def end() -> None:
        if run:
            text = "".join((" " if i and not (re.search(CJK + "$", run[i - 1][1]) or re.match(CJK, w[1])) else "") + w[1] for i, w in enumerate(run))
            x1, x2 = run[0][2], run[-1][2] + run[-1][4]
            y1, y2 = min(w[3] for w in run), max(w[3] + w[5] for w in run)
            if re.search(r"\w", text):
                out.append(Text(text[:80], (x1 + x2) * 500 // width, (y1 + y2) * 500 // height,
                                (x2 - x1) * 1000 // width, (y2 - y1) * 1000 // height))
            run.clear()
    for w in words:
        if run and (w[0] != run[-1][0] or w[2] - (run[-1][2] + run[-1][4]) > 1.2 * max(w[5], run[-1][5])):
            end()
        run.append(w)
    end()
    return out


def alike(a: str, b: str) -> bool:
    """The same text, perhaps with a letter misread."""
    a, b = re.sub(r"\s+", "", a.lower()), re.sub(r"\s+", "", b.lower())
    if re.sub(r"\D", "", a) != re.sub(r"\D", "", b):
        return False                         # another number is another text
    return a == b or (min(len(a), len(b)) >= 2 and difflib.SequenceMatcher(None, a, b).ratio() >= (0.5 if max(len(a), len(b)) == 2 else 0.7))


def news(before: list[Text], after: list[Text]) -> tuple[list[Text], list[Text]]:
    """(texts that are new, texts that are gone), whatever their place."""
    missing = lambda some, other: [t for t in some if not any(alike(t.text, o.text) for o in other)]  # noqa: E731
    return missing(after, before), missing(before, after)
