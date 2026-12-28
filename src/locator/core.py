"""Combine UI Automation and vision into one answer, or an honest "not found"."""
from __future__ import annotations

import time
from dataclasses import dataclass

from screen.capture import Capture

from .match import INTERACTIVE, Match, rank

SURE = 0.9               # label agrees (almost) completely
CLEAR_LEAD = 0.1         # and no other element comes close
PLAUSIBLE = 0.45         # worth letting the vision model choose between
SNAP_PX = 24             # the model is often a few pixels off: take the control right next to its point


@dataclass(frozen=True)
class Location:
    found: bool
    method: str                              # uia | uia+vision | meaning+vision | vision | none
    reason: str
    point: tuple[int, int] | None = None     # screen pixels
    rect: tuple[int, int, int, int] | None = None
    name: str | None = None                  # UI Automation name of the element, if known
    score: float | None = None               # text match
    seconds: float = 0.0                     # time spent in the vision model


def _inside(rect, x, y) -> bool:
    return rect[0] <= x < rect[2] and rect[1] <= y < rect[3]


def _area(rect) -> int:
    return (rect[2] - rect[0]) * (rect[3] - rect[1])


def element_at(elements: list[dict], x: int, y: int) -> dict | None:
    """Smallest interactive element at a point (a Document fills the window: that is no useful answer).

    UI Automation also lists controls covered by a popup. Among overlapping controls of similar size, take the
    one whose centre is closest to the point: models aim at centres.
    """
    hits = [e for e in elements if e["control_type"] in INTERACTIVE - {"Document"} and _inside(e["rect"], x, y)]
    if not hits:
        return None
    smallest = min(_area(e["rect"]) for e in hits)

    def off_centre(e):
        cx, cy = _center(e["rect"])
        return (cx - x) ** 2 + (cy - y) ** 2
    return min((e for e in hits if _area(e["rect"]) <= 1.5 * smallest), key=off_centre)


def nearest(elements: list[dict], x: int, y: int, limit: float = SNAP_PX) -> dict | None:
    """The interactive element at a point, or else the closest one within limit pixels of it."""
    inside = element_at(elements, x, y)
    if inside is not None:
        return inside

    def gap(rect):
        return max(rect[0] - x, 0, x - rect[2] + 1) ** 2 + max(rect[1] - y, 0, y - rect[3] + 1) ** 2
    small = [e for e in elements if e["control_type"] in INTERACTIVE - {"Document"}]
    best = min(small, key=lambda e: gap(e["rect"]), default=None)
    return best if best is not None and gap(best["rect"]) <= limit ** 2 else None


def _center(rect) -> tuple[int, int]:
    return (rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2


def _same_place(a: dict, b: dict) -> bool:
    """A control and its own wrapper / label often both carry the name: one contains the other's centre."""
    return _inside(a["rect"], *_center(b["rect"])) and _inside(b["rect"], *_center(a["rect"]))


class Locator:
    def __init__(self, grounder=None, chooser=None, repicker=None):
        self.grounder = grounder             # None = UI Automation only
        self.chooser = chooser               # picks a control by meaning; its answer never counts alone
        self.repicker = repicker             # the same, asked only after the picture led to the wrong control

    @staticmethod
    def _from(match: Match, method: str, reason: str, seconds: float = 0.0) -> Location:
        e = match.element
        return Location(True, method, reason, _center(e["rect"]), tuple(e["rect"]), e["name"], match.score, seconds)

    def _pick_again(self, phrase, elements, wrong: dict, cap) -> tuple[dict | None, float]:
        """The control whose name fits best, if the picture at its place agrees too."""
        if self.repicker is None:
            return None, 0.0
        t0 = time.perf_counter()
        rest = [e for e in elements if not (e["name"] == wrong["name"] and e["rect"] == wrong["rect"])]
        picked, _ = self.repicker.choose(phrase, rest, cap.region)
        if picked is not None and not self.grounder.confirm(cap, phrase, _center(picked["rect"])):
            picked = None
        return picked, time.perf_counter() - t0

    def locate(self, phrase: str, elements: list[dict], cap: Capture | None = None) -> Location:
        if cap is not None:                  # only what the screenshot shows
            r = cap.region
            elements = [e for e in elements if r.contains(*_center(e["rect"]))]
        matches = rank(phrase, elements)
        best = matches[0] if matches else None
        rivals = [m for m in matches[1:] if best.score - m.score < CLEAR_LEAD
                  and not _same_place(best.element, m.element)] if best else []
        if best and best.score >= SURE and not rivals:
            return self._from(best, "uia", "unique label")
        if self.grounder is None or cap is None:
            why = "several elements match" if best and best.score >= SURE else "no element with that label"
            return Location(False, "none", why)
        picked, spent = self.chooser.choose(phrase, elements, cap.region) if self.chooser else (None, 0.0)
        g = self.grounder.ground(cap, phrase)
        seconds = round(g.seconds + spent, 3)
        if picked is not None:
            # Two independent answers: accept if they meet, otherwise the picture has to confirm the choice.
            agree = g.point is not None and nearest([picked], *g.point) is not None
            if not agree:
                t0 = time.perf_counter()
                agree = self.grounder.confirm(cap, phrase, _center(picked["rect"]))
                seconds = round(seconds + time.perf_counter() - t0, 3)
            if agree:
                return Location(True, "meaning+vision", "meaning and picture agree", _center(picked["rect"]),
                                tuple(picked["rect"]), picked["name"], None, seconds)
        if g.point is None:
            return Location(False, "none", g.reason, seconds=seconds)
        # Vision decides between elements whose label fits; their exact rectangle beats the model's point.
        e = nearest(elements, *g.point)
        if self.grounder.options.check_name and e is not None and e["name"].strip():
            t0 = time.perf_counter()
            fits = self.grounder.fits_name(phrase, e)
            seconds = round(seconds + time.perf_counter() - t0, 3)
            if not fits:
                again, spent = self._pick_again(phrase, elements, e, cap)
                seconds = round(seconds + spent, 3)
                if again is not None:
                    return Location(True, "meaning+vision", "picked by name after a wrong first look", _center(again["rect"]),
                                    tuple(again["rect"]), again["name"], None, seconds)
                return Location(False, "none", "the control there has another name", seconds=seconds)
        for m in matches:
            if m.score >= PLAUSIBLE and m.element["control_type"] != "Document" and (
                    m.element is e or _inside(m.element["rect"], *g.point)):
                return self._from(m, "uia+vision", "label and picture agree", seconds)
        point = _center(e["rect"]) if e is not None else g.point
        if self.grounder.options.verify:                 # nothing but the picture says so: look twice
            t0 = time.perf_counter()
            sure = self.grounder.confirm(cap, phrase, point)
            seconds = round(seconds + time.perf_counter() - t0, 3)
            if not sure:
                return Location(False, "none", "second look says no", seconds=seconds)
        if e is not None:
            return Location(True, "vision", "seen in the picture", point, tuple(e["rect"]), e["name"], None, seconds)
        return Location(True, "vision", "seen in the picture, no UI Automation element", point, seconds=seconds)
