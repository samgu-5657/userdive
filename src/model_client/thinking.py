"""How a model is told how much to think. The program always speaks as Muse Glimmer understands it: reasoning_effort low, medium or
high, and an answer that is begun for the model means "answer at once". Other models want to hear the same in other words.
"""
from __future__ import annotations

import re
from typing import Sequence

QWEN4 = re.compile(r"qwen-?4", re.I)
LEVELS = {"low": "low", "medium": "low", "high": "high", "xhigh": "xhigh"}         # Qwen4 knows off, low, high and xhigh


def fitted(model_id: str, messages: Sequence[dict], extra: dict | None) -> dict | None:
    """extra as this model understands it."""
    if not QWEN4.search(model_id.replace("\\", "/").split("/")[-1]):
        return extra
    wanted = ((extra or {}).get("chat_template_kwargs") or {}).get("reasoning_effort")
    begun = bool(messages) and messages[-1].get("role") == "assistant"
    how = {"enable_thinking": False} if begun or wanted not in LEVELS else {"enable_thinking": True, "reasoning_effort": LEVELS[wanted]}
    return {**(extra or {}), "chat_template_kwargs": how}
