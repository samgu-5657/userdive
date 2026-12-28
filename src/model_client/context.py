"""Conversation / task context with bounded image history (interface for the future agent loop)."""
from __future__ import annotations

import copy
import time
from dataclasses import dataclass, field

from .images import ImageInput
from .messages import assistant_message, system_message, user_message
from .schemas import ChatResult

OMITTED_IMAGE_TEXT = "[earlier screenshot omitted]"


@dataclass
class TaskContext:
    task_id: str
    instruction: str
    created_at: float = field(default_factory=time.time)
    metadata: dict = field(default_factory=dict)


class ConversationContext:
    """Multi-turn message history.

    * Only the newest ``max_images`` images are kept; older image parts are replaced by a short
      text placeholder *in storage*, so memory and prompt size stay bounded.
    * At most ``max_messages`` messages (plus the system prompt) are sent; the window never starts
      with an assistant message.
    * ``raw_outputs`` keeps every assistant output for debugging (never pruned, never sent twice).
    """

    def __init__(self, system_prompt: str | None = None, *, max_images: int = 2, max_messages: int = 40,
                 task: TaskContext | None = None):
        if max_images < 0 or max_messages < 1:
            raise ValueError("max_images must be >= 0 and max_messages >= 1")
        self.system_prompt = system_prompt
        self.max_images = max_images
        self.max_messages = max_messages
        self.task = task
        self._messages: list[dict] = []
        self.raw_outputs: list[str] = []

    def add_user(self, text: str | None = None, images: list[ImageInput] | tuple = (), *,
                 image_first: bool = True) -> "ConversationContext":
        self._messages.append(user_message(text, images, image_first=image_first))
        self._compact()
        return self

    def add_assistant(self, text: str) -> "ConversationContext":
        self._messages.append(assistant_message(text))
        self.raw_outputs.append(text)
        self._compact()
        return self

    def add_result(self, result: ChatResult) -> "ConversationContext":
        return self.add_assistant(result.content)

    def reset(self, *, keep_task: bool = True) -> None:
        self._messages.clear()
        self.raw_outputs.clear()
        if not keep_task:
            self.task = None

    def image_count(self) -> int:
        return sum(1 for m in self._messages if isinstance(m["content"], list)
                   for p in m["content"] if p.get("type") == "image_url")

    def messages(self) -> list[dict]:
        msgs = [copy.copy(m) for m in self._messages[-self.max_messages:]]
        while msgs and msgs[0]["role"] == "assistant":
            msgs.pop(0)
        if self.system_prompt:
            msgs.insert(0, system_message(self.system_prompt))
        return msgs

    def _compact(self) -> None:
        keep = self.max_images
        for m in reversed(self._messages):
            if not isinstance(m["content"], list):
                continue
            parts = []
            for p in reversed(m["content"]):
                if p.get("type") == "image_url":
                    if keep > 0:
                        keep -= 1
                        parts.append(p)
                    else:
                        parts.append({"type": "text", "text": OMITTED_IMAGE_TEXT})
                else:
                    parts.append(p)
            m["content"] = list(reversed(parts))
        overflow = len(self._messages) - 2 * self.max_messages
        if overflow > 0:
            del self._messages[:overflow]
