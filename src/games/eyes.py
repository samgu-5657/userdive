"""Eyes on a game: they stay open while the model thinks, know what is only the scene's own motion, and read the texts.

A 3D scene sways and flickers all the time, so "the picture changed" says nothing there; what counts is which texts came or
went and whether it changed more than it does by itself."""
from __future__ import annotations

import base64
import re
import threading
import time
from collections import deque
from typing import Callable

import numpy as np
from PIL import Image, ImageChops, ImageFilter

from screen.text import Text, alike, news

MOVED = 0.0015                               # share of the picture that must change for "something happened"
CUT = 0.35                                   # so much of the small picture at once is another scene
SMALL_W, SMALL_H, REACH = 320, 180, 8        # the small picture; a camera may have moved by so many of its points
GLANCE_S, READ_S = 0.25, 0.6                 # how often it looks, and reads, while the model thinks


def difference(a: Image.Image, b: Image.Image) -> tuple[float, tuple[int, int, int, int] | None]:
    """(share of the picture that changed, where, in 0 to 1000)"""
    if a.size != b.size:
        return 1.0, (0, 0, 1000, 1000)
    d = ImageChops.difference(a.convert("RGB"), b.convert("RGB")).convert("L").point(lambda v: 255 if v > 24 else 0)
    box = d.getbbox()
    if box is None:
        return 0.0, None
    share = d.histogram()[255] / (a.width * a.height)
    return share, (box[0] * 1000 // a.width, box[1] * 1000 // a.height, box[2] * 1000 // a.width, box[3] * 1000 // a.height)


def _changed(a: Image.Image, b: Image.Image) -> np.ndarray:
    """Which points of the small, soft picture b differ from a, once a is moved to where the two fit best: film grain and a
    swaying camera do not count."""
    x, y = (np.asarray(i.convert("RGB").resize((SMALL_W, SMALL_H), Image.Resampling.BOX).filter(ImageFilter.GaussianBlur(1.2)), dtype=np.int16) for i in (a, b))
    gx, gy, r = x.sum(2)[::2, ::2], y.sum(2)[::2, ::2], REACH // 2

    def off(dx: int, dy: int, p, q):
        h, w = p.shape[:2]
        return p[max(0, dy):h + min(0, dy), max(0, dx):w + min(0, dx)], q[max(0, -dy):h + min(0, -dy), max(0, -dx):w + min(0, -dx)]
    cost = lambda dx, dy, p, q: np.abs(np.subtract(*off(dx, dy, p, q))).mean()  # noqa: E731
    _, dx, dy = min((cost(i, j, gx, gy) + 0.001 * (i * i + j * j), i, j) for i in range(-r, r + 1) for j in range(-r, r + 1))
    gx, gy = x.sum(2), y.sum(2)
    _, dx, dy = min((cost(i, j, gx, gy), i, j) for i in range(2 * dx - 1, 2 * dx + 2) for j in range(2 * dy - 1, 2 * dy + 2))
    out = np.zeros((SMALL_H, SMALL_W), dtype=bool)
    fits = np.abs(np.subtract(*off(dx, dy, x, y))).max(2) > 20
    fits[1:, 1:] &= fits[:-1, 1:] & fits[1:, :-1]                # thin lines are edges that do not fit to a fraction of a point
    out[max(0, -dy):SMALL_H + min(0, -dy), max(0, -dx):SMALL_W + min(0, -dx)] = fits
    return out


def roughly(a: Image.Image, b: Image.Image) -> tuple[float, tuple[int, int, int, int] | None]:
    """difference(), without film grain and the swaying of a camera."""
    changed = _changed(a, b)
    if not changed.any():
        return 0.0, None
    rows, cols = np.flatnonzero(changed.any(1)), np.flatnonzero(changed.any(0))
    return float(changed.mean()), (int(cols[0]) * 1000 // SMALL_W, int(rows[0]) * 1000 // SMALL_H, (int(cols[-1]) + 1) * 1000 // SMALL_W, (int(rows[-1]) + 1) * 1000 // SMALL_H)


def new_things(a: Image.Image, b: Image.Image, least: int = 6) -> list[tuple[int, int]]:
    """The middles of the separate places where b shows something else than a, the largest first, 0 to 1000."""
    changed, found = _changed(a, b), []
    cells = {(int(y) // 8, int(x) // 8) for y, x in zip(*np.nonzero(changed))}
    while cells:
        group, edge = set(), [cells.pop()]
        while edge:
            cy, cx = edge.pop()
            group.add((cy, cx))
            for n in [(cy + i, cx + j) for i in (-1, 0, 1) for j in (-1, 0, 1)]:
                if n in cells:
                    cells.remove(n)
                    edge.append(n)
        points = [(y, x) for cy, cx in group for y, x in np.argwhere(changed[cy * 8:cy * 8 + 8, cx * 8:cx * 8 + 8]) + (cy * 8, cx * 8)]
        if len(points) >= least:
            ys, xs = [p[0] for p in points], [p[1] for p in points]
            found.append((len(points), (int(min(xs)) + int(max(xs))) * 500 // SMALL_W, (int(min(ys)) + int(max(ys))) * 500 // SMALL_H))
    return [(x, y) for _, x, y in sorted(found, reverse=True)]


def view(picture: Image.Image) -> str:
    """The picture as a tiny one, in a few letters, to know a scene again."""
    return base64.b64encode(picture.convert("RGB").resize((32, 18), Image.Resampling.BOX).tobytes()).decode()


def unlike(a: str, b: str) -> float:
    """How different two views are. Measured in a dark 3D game: the same place with other things on the table up to 0.13, another place from 0.55."""
    x, y = (np.frombuffer(base64.b64decode(v), dtype=np.uint8).astype(np.float32) for v in (a, b))
    return float(np.abs(x - y).mean() / (8 + (x.mean() + y.mean()) / 2)) if x.shape == y.shape else 9.0


class Eyes:
    def __init__(self, look: Callable[[], Image.Image], read: Callable[[Image.Image], list[Text]] = lambda picture: [],
                 sleep: Callable[[float], None] = time.sleep):
        self._look, self._read, self.sleep = look, read, sleep
        self.restless = False                # the scene never stands still
        self.natural = 0.0                   # how much it changes by itself within one thought
        self.passing: list[str] = []         # texts that showed up for a while since the last move, in their order
        self.moments: list[Image.Image] = []                     # other scenes that were shown since the last move
        self.seen_before: list[Text] = []    # the same when the present thought began
        self.seen: list[Text] = []           # every text read since the last move
        self._base: Image.Image | None = None                    # the picture that is being thought about
        self._readings: deque[list[Text]] = deque(maxlen=3)      # small letters in a grainy picture are not read every time
        self._read_at = 0.0
        self._glimpses: deque[tuple[Image.Image, float]] = deque(maxlen=8)            # while it thought, and how unlike the base they were
        self.present: Image.Image | None = None                  # the last settled picture
        self._known: deque[tuple[Image.Image, list[Text]]] = deque(maxlen=6)

    def look(self) -> Image.Image:
        return self._look()

    def texts(self, picture: Image.Image) -> list[Text]:
        for p, texts in self._known:
            if p is picture:
                return texts
        texts = self._read(picture)
        self._known.append((picture, texts))
        return texts

    def name(self, picture: Image.Image, x: int, y: int) -> bool:
        """Reads a single letter or sign at this place, which the recogniser takes for no text: a row of three is one to it."""
        cx, cy, unit = x * picture.width // 1000, y * picture.height // 1000, picture.width // 128
        for w, h in ((5 * unit, 3 * unit), (3 * unit, int(2.5 * unit))):
            part = picture.convert("RGB").crop((cx - w, cy - h, cx + w, cy + h)).filter(ImageFilter.GaussianBlur(unit / 12))
            part = part.resize((max(1, 100 * w // h), 100), Image.Resampling.BICUBIC)
            row = Image.new("RGB", (part.width * 3, 100))
            for i in range(3):
                row.paste(part, (part.width * i, 0))
            read = re.fullmatch(r"(\S{1,12}?)\1\1", re.sub(r"\s+", "", "".join(t.text for t in self._read(row))))
            if read:
                texts = self.texts(picture)
                if not any(abs(t.x - x) < 40 and abs(t.y - y) < 50 for t in texts):
                    texts.append(Text(read[1], x, y))
                return True
        return False

    def notice(self, picture: Image.Image, untouched: bool = False) -> None:
        """Remembers what is only there for a moment: a message, a scene, what the other side does.
        untouched: no move has been made since the base picture, so every difference is the scene's own."""
        now = time.monotonic()
        if now - self._read_at < READ_S:
            return
        self._read_at = now
        self._readings.append(self._read(picture))
        self.seen += news(self.seen, self._readings[-1])[0]
        if self._base is None:
            return
        if untouched:
            self._glimpses.append((picture, roughly(self._base, picture)[0]))
        for t in news(self.texts(self._base), self._sure())[0]:
            if re.search(r"[^\W\d_]{2}", t.text) and not any(alike(t.text, p) for p in self.passing) and len(self.passing) < 12:
                self.passing.append(t.text)
        if all(roughly(picture, p)[0] > self._much() for p in (self._base, *self.moments)) and np.asarray(picture.convert("L").resize((16, 9))).mean() > 12:
            self.moments = [*self.moments[-1:], picture]         # not a black one

    def _much(self) -> float:
        return max(0.008, 2 * self.natural)

    def _sure(self) -> list[Text]:
        """Texts that were read at least twice lately."""
        *old, new = self._readings
        return [t for t in new if any(not news(o, [t])[0] for o in old)]

    def settled(self, at_most_s: float = 3.0) -> Image.Image:
        """The picture once nothing moves any more, or once only the scene's own motion is left."""
        frames, end, steps = [self.look()], time.monotonic() + at_most_s, []
        while time.monotonic() < end:
            self.sleep(0.12)
            now = self.look()
            if difference(frames[-1], now)[0] < MOVED:
                self.restless, self.present = False, now
                return now
            self.notice(now)
            steps.append(roughly(frames[-1], now)[0])
            frames, few = [*frames[-4:], now], steps[-5:]
            if len(few) == 5 and max(few) < 0.1 and max(few) - min(few) < 0.05:
                break
        self.restless = True
        picture, texts = frames[-1], []
        self.present = picture
        for f in (picture, *frames[:-1][::-2][:2]):              # three looks together read what one misses
            texts += news(texts, self._read(f))[0]
        self._known.append((picture, texts))
        return picture

    def _small_change(self, before: Image.Image, after: Image.Image, at: tuple[int, int]) -> bool:
        def part(p: Image.Image) -> Image.Image:
            x, y, r = at[0] * p.width // 1000, at[1] * p.height // 1000, p.width // 30
            return p.convert("RGB").crop((x - r, y - r, x + r, y + r)).filter(ImageFilter.GaussianBlur(p.width / 1000))
        own = max((difference(part(before), part(p))[0] for p, _ in self._glimpses), default=0.0)                   # what this place does by itself
        return difference(part(before), part(after))[0] > max(0.15 if self.restless else 0.04, 2 * own)

    @staticmethod
    def close_up(before: Image.Image, now: Image.Image) -> Image.Image | None:
        """The part of the picture where something is new, enlarged; None if that is most of it."""
        share, box = roughly(before, now)
        if box is None or (box[2] - box[0]) * (box[3] - box[1]) > 400_000:
            return None
        x1, y1, x2, y2 = (box[0] - 30) * now.width // 1000, (box[1] - 40) * now.height // 1000, (box[2] + 30) * now.width // 1000, (box[3] + 40) * now.height // 1000
        return now.crop((max(0, x1), max(0, y1), min(now.width, x2), min(now.height, y2)))

    def moved(self) -> None:
        """A move is made now: what is seen from here on is its result."""
        self.passing.clear()
        self.moments.clear()
        self.seen = []

    def begin(self, picture: Image.Image) -> None:
        self._base = picture
        self.seen += news(self.seen, self.texts(picture))[0]
        self.seen_before = list(self.seen)
        self._readings.clear()
        self._glimpses.clear()

    def happened(self, before: Image.Image, after: Image.Image, at: tuple[int, int] | None = None) -> str:
        """What a move did, in words for the model. Begins with "nothing" if it did nothing. at: where the click went; a latch or a
        switch is small, so there it looks closely."""
        new, gone = news(self.texts(before), self.texts(after))
        share, box = (roughly if self.restless else difference)(before, after)
        lights = max((g for _, g in self._glimpses), default=0.0)               # what flashing lights and passers-by did while nobody touched anything
        restless = self.restless or lights > 0.008
        if restless and not self.restless:
            share, box = roughly(before, after)
        still = share <= max(0.008, 2 * self.natural, 1.3 * lights) if restless else share < MOVED
        words = "; ".join(f"{title}: " + ", ".join(f'"{t.text}"' for t in some[:8]) for title, some in (("new texts", new), ("texts gone", gone)) if some)
        if words:
            return words
        if (still or box is None) and at is not None and self._small_change(before, after, at):
            return "something small changed right where you clicked: it did work. If there are more things like it, they are next"
        if still or box is None:
            return "nothing changed" + (" but the scene's own motion" if restless else "")
        if share > 0.4:
            return "the whole picture changed"
        return f"the picture changed between x {box[0]}-{box[2]}, y {box[1]}-{box[3]}"

    def outdated(self, thought: Image.Image, again: bool = False) -> Image.Image | None:
        """The present picture if the game went on while the model was thinking, else None.
        again: it has already thought anew once; a clock or a small thing that keeps moving is no reason to do so for ever."""
        now = self.look()
        if not self.restless and not again:
            return None if difference(thought, now)[0] < MOVED else self.settled()
        share = roughly(thought, now)[0]
        if share > CUT:
            return self.settled()
        lettered = lambda texts: [t for t in texts if len(re.findall(r"[^\W\d_]", t.text)) >= 2]  # noqa: E731    numbers alone may be a clock
        base = self.texts(thought)
        away = lambda t: not any(abs(t.x - o.x) < 60 and abs(t.y - o.y) < 25 for o in base)  # noqa: E731    at the same place it is the same text, misread
        new = [t for t in news(self.seen_before, lettered(self._sure()) if self._readings else [])[0] if away(t)]
        gone = news([t for r in self._readings for t in r], lettered(base))[0] if len(self._readings) == 3 else []
        gone = gone if 2 * len(gone) > len(lettered(base)) else []                 # one of many may just not have been read
        if new or gone:
            return self.settled()
        self.natural = max(0.7 * self.natural, share)
        return None

    def open_while(self, work: Callable[[], object], broken: Callable[[], bool], end_it: Callable[[], None]):
        """work(), with the eyes on the game all the time. If the game window is gone or broken() says so, end_it() ends the work."""
        done, lost = threading.Event(), []

        def watch() -> None:
            while not done.wait(GLANCE_S):
                try:
                    if broken():
                        end_it()
                        return
                    self.notice(self.look(), untouched=True)
                except Exception as e:       # the window is gone, or the user has taken over
                    lost.append(e)
                    end_it()
                    return
        t = threading.Thread(target=watch, name="game-eyes", daemon=True)
        t.start()
        try:
            result = work()
        except Exception:
            if lost:
                raise lost[0] from None
            raise
        finally:
            done.set()
            t.join(5)
        if lost:
            raise lost[0]
        return result
