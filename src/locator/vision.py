"""Ask the local vision model where something is. Coordinates come back as screen pixels."""
from __future__ import annotations

import re
import time
from dataclasses import dataclass

from PIL import Image, ImageDraw

from model_client import build_computer_use_messages, encode_image, parse_uitars_output, user_message
from screen.capture import Capture
from screen.coordinate_mapper import CoordinateError, Region

CLICKS = {"click", "left_single", "left_double", "right_single", "hover", "select"}
TASK = "Click this element: {phrase}"
MAY_REFUSE = ("\nIf it is not visible in the screenshot, do not click anything: "
              "answer with finished(content='not found').")
LATER = "The instruction follows after the screenshot."
CHECK = ("The red circle marks one point in this part of a screenshot. Is the marked control this one: {phrase}? "
         "Answer only yes or no.")


@dataclass(frozen=True)
class VisionOptions:
    max_tokens: int = 2116              # image tokens; 2116 = largest image llama.cpp accepts unscaled
    # Look again at an enlarged crop. Measured 2026-12-27: UI-TARS puts x too far left in many crops (y is
    # fine), also when the crop is enlarged to full-screen size. Kept for experiments, off by default.
    zoom: bool = False
    zoom_size: tuple[int, int] = (640, 360)
    verify: bool = False                # ask whether the found point really is the element
    language: str = "Chinese"
    image_first: bool = False           # picture before the question: the server can reuse it for the next question
    may_refuse: bool = True             # tell the model that "not found" is a valid answer


@dataclass(frozen=True)
class Grounding:
    point: tuple[int, int] | None       # screen pixels; None = the model does not see it
    reason: str
    first_point: tuple[int, int] | None = None      # before zooming
    calls: int = 1
    seconds: float = 0.0


def crop(cap: Capture, center: tuple[int, int], size: tuple[int, int]) -> Capture:
    """Part of a capture around a screen point, moved inwards at the edges."""
    r = cap.region
    w, h = min(size[0], r.width), min(size[1], r.height)
    left = min(max(center[0] - w // 2, r.left), r.right - w)
    top = min(max(center[1] - h // 2, r.top), r.bottom - h)
    img = cap.image.crop((left - r.left, top - r.top, left - r.left + w, top - r.top + h))
    return Capture(img, Region(left, top, w, h), cap.taken_at)


class VisionGrounder:
    def __init__(self, client, options: VisionOptions = VisionOptions()):
        self.client, self.options = client, options

    def _ask(self, cap: Capture, phrase: str) -> tuple[tuple[int, int] | None, str]:
        img = encode_image(cap.image, max_tokens=self.options.max_tokens, min_tokens=min(1024, self.options.max_tokens))
        task = TASK.format(phrase=phrase) + (MAY_REFUSE if self.options.may_refuse else "")
        msgs = build_computer_use_messages(LATER if self.options.image_first else task, img,
                                           language=self.options.language)
        if self.options.image_first:
            msgs.append(user_message("## User Instruction\n" + task))
        r = self.client.chat(msgs, max_tokens=200)
        parsed = parse_uitars_output(r.content)
        act = parsed.actions[0] if parsed.actions else None
        if act is None:
            return None, "unreadable answer"
        if act.action_type not in CLICKS or act.start is None:
            return None, "model does not see it" if act.action_type == "finished" else f"answered {act.action_type}"
        w, h = img.sent_size
        if not (0 <= act.start[0] <= w and 0 <= act.start[1] <= h):
            return None, "point outside the image"
        try:
            x, y = cap.to_screen(*act.start, img.sent_size)
        except CoordinateError:
            return None, "point outside the image"
        r_ = cap.region
        return (min(max(round(x), r_.left), r_.right - 1), min(max(round(y), r_.top), r_.bottom - 1)), "ok"

    def confirm(self, cap: Capture, phrase: str, point: tuple[int, int]) -> bool:
        part = crop(cap, point, (420, 240))
        img = part.image.resize((part.region.width * 2, part.region.height * 2), Image.BICUBIC)
        x, y = (point[0] - part.region.left) * 2, (point[1] - part.region.top) * 2
        ImageDraw.Draw(img).ellipse((x - 26, y - 26, x + 26, y + 26), outline=(255, 0, 0), width=4)
        r = self.client.chat([user_message(CHECK.format(phrase=phrase), [encode_image(img, min_tokens=256)])],
                             max_tokens=8)
        return re.match(r"\W*(yes|是)", r.content.strip().lower()) is not None

    def ground(self, cap: Capture, phrase: str) -> Grounding:
        t0, calls = time.perf_counter(), 1
        point, reason = self._ask(cap, phrase)
        first = point
        if point is not None and self.options.zoom:
            calls += 1
            better, _ = self._ask(crop(cap, point, self.options.zoom_size), phrase)
            point = better or point          # a crop can cut the context off: keep the first answer then
        return Grounding(point, reason, first, calls, round(time.perf_counter() - t0, 3))
