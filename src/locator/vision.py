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
POINT = """Find this element in the screenshot: {phrase}
Answer with the center of the element as [x,y], where x and y go from 0 to 1000 (0,0 = top left corner, 1000,1000 = \
bottom right corner of the image). Output only the coordinates.{refuse}"""
POINT_REFUSE = " If the element is not visible in the screenshot, output [-1,-1]."
# The same, but the answer is begun for the model, so it does not think aloud first. It has to say whether the thing is there
# at all before it may point: begun with "[" it always pointed somewhere, also at things that were not on the screen.
SEEN = """Find this element in the screenshot: {phrase}
Answer with JSON only. If the element is visible: {{"visible":true,"point":[x,y]}} with its center, where x and y go from 0 to 1000 \
(0,0 = top left corner, 1000,1000 = bottom right corner of the image). If it is not visible in the screenshot: {{"visible":false}}"""
SEEN_START = '{"visible":'
# Input format of Open-Skydive-Reflex-4B v5.0 (Apache-2.0, reflex/grammar.py): the goal stands in the system message,
# the picture follows alone, 1920x1088 with black bars; answers are CLICK(x,y) in 0..999 or a refusal.
REFLEX = """You are a safety-aware desktop GUI locator looking at a full desktop screenshot.
Given the user's goal, output EXACTLY ONE response:
- CLICK(x,y)
- DOUBLE_CLICK(x,y)
- RIGHT_CLICK(x,y)
- NOT_VISIBLE
- AMBIGUOUS
- BLOCKED("reason")
Use NOT_VISIBLE if the target is absent, AMBIGUOUS if multiple identical targets match without disambiguation, \
or BLOCKED("popup"|"dialog"|"uac"|"captcha"|"error") if an unexpected overlay blocks the screen. \
Coordinates x,y are integers 0..999. Output ONLY the response.
Goal: {phrase}"""
REFLEX_SIZE = (1920, 1088)
LATER = "The instruction follows after the screenshot."
CHECK = ("The red circle marks one point in this part of a screenshot. Is the marked control this one: {phrase}? "
         "Answer only yes or no.")
NAME_CHECK = """A user asked for this on-screen element: "{phrase}"
The control found there has the accessible name "{name}" (type: {type}).
Could the user mean this control? The user may describe its icon, position, colour or purpose in other words.
Answer no only if the name shows that it is something else. Answer only yes or no."""


@dataclass(frozen=True)
class VisionOptions:
    max_tokens: int = 2116              # image tokens; 2116 = largest image llama.cpp accepts unscaled
    # Look again at an enlarged crop. Measured 2026-12-27: UI-TARS puts x too far left in many crops (y is
    # fine), also when the crop is enlarged to full-screen size. Kept for experiments, off by default.
    zoom: bool = False
    zoom_size: tuple[int, int] = (640, 360)
    verify: bool = False                # ask whether the found point really is the element
    # Ask in text whether the control's real name fits the request: no second look at the picture. Measured
    # 2026-12-28 with Muse on stored answers: stops 7 of 8 wrong controls, loses none of 77 right ones, about 4 s.
    check_name: bool = False
    language: str = "Chinese"
    answer_tokens: int = 32             # style "point" only; more if the model thinks first
    effort: str | None = None           # reasoning effort for models that always think (Muse: "low")
    image_first: bool = False           # picture before the question: the server can reuse it for the next question
    # uitars: its native action prompt | point: "[x,y]" in 0..1000, any model | reflex: Open-Skydive-Reflex-4B
    style: str = "uitars"
    begun: bool = False                 # style "point": the answer is begun for the model, so it does not think aloud first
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
        if self.options.style == "reflex":
            return self._ask_reflex(cap, phrase)
        img = encode_image(cap.image, max_tokens=self.options.max_tokens, min_tokens=min(1024, self.options.max_tokens))
        if self.options.style == "point":
            return self._ask_point(cap, phrase, img)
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

    def _effort(self) -> dict | None:
        return {"chat_template_kwargs": {"reasoning_effort": self.options.effort}} if self.options.effort else None

    def _ask_reflex(self, cap: Capture, phrase: str) -> tuple[tuple[int, int] | None, str]:
        (w, h), (cw, ch) = cap.image.size, REFLEX_SIZE
        scale = min(cw / w, ch / h)
        nw, nh = round(w * scale), round(h * scale)
        left, top = (cw - nw) // 2, (ch - nh) // 2
        canvas = Image.new("RGB", REFLEX_SIZE)
        canvas.paste(cap.image.resize((nw, nh), Image.BILINEAR), (left, top))
        r = self.client.chat([{"role": "system", "content": REFLEX.format(phrase=phrase)},
                              user_message("", [encode_image(canvas, resize=False)])], max_tokens=24)
        m = re.search(r"CLICK\(\s*(\d+)\s*,\s*(\d+)\s*\)", r.content)
        if not m:
            return None, ("model does not see it" if "NOT_VISIBLE" in r.content else
                          "several look alike" if "AMBIGUOUS" in r.content else
                          "something covers it" if "BLOCKED" in r.content else "unreadable answer")
        x, y = ((int(v) + 0.5) / 1000 for v in m.groups())
        x, y = (x * cw - left) / nw, (y * ch - top) / nh
        if not (0 <= x < 1 and 0 <= y < 1):
            return None, "point outside the image"
        g = cap.region
        return (g.left + int(x * g.width), g.top + int(y * g.height)), "ok"

    def _ask_point(self, cap: Capture, phrase: str, img) -> tuple[tuple[int, int] | None, str]:
        text = POINT.format(phrase=phrase, refuse=POINT_REFUSE if self.options.may_refuse else "")
        begun = [{"role": "assistant", "content": SEEN_START}] if self.options.begun else []
        text = SEEN.format(phrase=phrase) if begun else text
        r = self.client.chat([user_message(text, [img]), *begun], max_tokens=self.options.answer_tokens, extra=self._effort())
        answer = r.content
        if begun and re.match(r"\s*(?:\{\s*\"visible\"\s*:)?\s*false", answer):
            return None, "model does not see it"
        number = r"(-?\d+(?:\.\d+)?)"
        found = (re.findall(rf"\[\s*{number}\s*,\s*{number}\s*\]", answer)
                 or re.findall(rf'"x"\s*:\s*{number}\s*,\s*"y"\s*:\s*{number}', answer))
        if not found:
            return None, "unreadable answer"
        x, y = (float(v) for v in found[-1])
        if x < 0 or y < 0:
            return None, "model does not see it"
        if x > 1000 or y > 1000:
            return None, "point outside the image"
        r_ = cap.region
        return (min(r_.left + int(x / 1000 * r_.width), r_.right - 1),
                min(r_.top + int(y / 1000 * r_.height), r_.bottom - 1)), "ok"

    def confirm(self, cap: Capture, phrase: str, point: tuple[int, int]) -> bool:
        part = crop(cap, point, (420, 240))
        img = part.image.resize((part.region.width * 2, part.region.height * 2), Image.BICUBIC)
        x, y = (point[0] - part.region.left) * 2, (point[1] - part.region.top) * 2
        ImageDraw.Draw(img).ellipse((x - 26, y - 26, x + 26, y + 26), outline=(255, 0, 0), width=4)
        r = self.client.chat([user_message(CHECK.format(phrase=phrase), [encode_image(img, min_tokens=256)])],
                             max_tokens=self.options.answer_tokens if self.options.effort else 8, extra=self._effort())
        return re.match(r"\W*(yes|是)", r.content.strip().lower()) is not None

    def fits_name(self, phrase: str, element: dict) -> bool:
        """Element names come from the screen: one line, shortened, and only a yes/no comes back."""
        name = " ".join(element["name"].split())[:60]
        text = NAME_CHECK.format(phrase=phrase, name=name, type=element["control_type"])
        r = self.client.chat([user_message(text)], max_tokens=self.options.answer_tokens if self.options.effort else 8,
                             extra=self._effort())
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
