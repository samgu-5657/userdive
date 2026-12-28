"""Let the language model pick from the list of controls by meaning: "scissors icon" -> "Cut", "终端菜单" -> "Terminal".

Text only, no picture: names and rough positions. The phrase comes last, so the server reuses the list.
"""
from __future__ import annotations

import re
import time

from model_client import user_message
from screen.coordinate_mapper import Region

from .match import INTERACTIVE

ASK = """These are the controls of a window on a {w}x{h} screen, one per line: number, type, name, position (x,y).
{listing}

Which control does the user mean? They may describe its icon, its purpose, its position, or use another language.
Answer with the number only. Answer 0 if none of them fits."""
MAX_LISTED = 200


def listing(elements: list[dict], region: Region) -> tuple[str, list[dict]]:
    """Named controls, without copies of the same control (same name and place)."""
    seen, out = set(), []
    for e in elements:
        if e["control_type"] not in INTERACTIVE - {"Document"} or not e["name"].strip():
            continue
        x, y = (e["rect"][0] + e["rect"][2]) // 2, (e["rect"][1] + e["rect"][3]) // 2
        key = (e["name"], x // 12, y // 12)
        if key not in seen and len(out) < MAX_LISTED:
            seen.add(key)
            out.append((e, x - region.left, y - region.top))
    lines = [f"{i}. {e['control_type']} \"{' '.join(e['name'].split())[:60]}\" ({x},{y})"
             for i, (e, x, y) in enumerate(out, 1)]
    return "\n".join(lines), [e for e, _, _ in out]


class Chooser:
    def __init__(self, client, *, max_tokens: int = 8, effort: str | None = None):
        self.client, self.max_tokens = client, max_tokens          # a model that thinks first needs more tokens
        self.extra = {"chat_template_kwargs": {"reasoning_effort": effort}} if effort else None

    def choose(self, phrase: str, elements: list[dict], region: Region) -> tuple[dict | None, float]:
        text, listed = listing(elements, region)
        if not listed:
            return None, 0.0
        t0 = time.perf_counter()
        r = self.client.chat([user_message(ASK.format(w=region.width, h=region.height, listing=text)),
                              user_message(f"The user says: {phrase}")],
                             max_tokens=self.max_tokens, extra=self.extra)
        m = re.match(r"\D{0,12}(\d+)", r.content.strip())
        i = int(m.group(1)) if m else 0
        return (listed[i - 1] if 1 <= i <= len(listed) else None), round(time.perf_counter() - t0, 3)
