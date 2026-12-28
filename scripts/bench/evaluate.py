"""Score element location on the collected scenes. Works on stored pictures: touches no window, clicks nothing.

    .venv\\Scripts\\python.exe scripts\\bench\\evaluate.py --mode uia                    # no model needed
    .venv\\Scripts\\python.exe scripts\\bench\\evaluate.py --mode vision --zoom          # needs the local model server
    .venv\\Scripts\\python.exe scripts\\bench\\evaluate.py --mode combined --verify

targets.json, notepad.targets.json and pages/*.targets.json hold the phrases, written by hand the way a person would ask, and which element is
meant. "absent" targets are not on the screen: the right answer is "not found". Reports hold phrases and
scores only, never pictures or other element names.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from PIL import Image  # noqa: E402

from executor.config import ExecutorConfig  # noqa: E402
from locator import Chooser, Locator, VisionGrounder, VisionOptions, element_at  # noqa: E402
from locator.core import Location, _inside  # noqa: E402
from locator.vision import Grounding  # noqa: E402
from screen.capture import Capture  # noqa: E402
from screen.coordinate_mapper import Region  # noqa: E402

SCENES = ROOT / "logs" / "bench"
BENCH = Path(__file__).parent
TARGETS = [BENCH / "targets.json", BENCH / "notepad.targets.json", *sorted((BENCH / "pages").glob("*.targets.json"))]


class SceneError(Exception):
    pass


def truth_rects(scene: dict, target: dict) -> list[list[int]]:
    """Rectangles that count as a hit. Exactly one element must be meant, unless the target says "any"."""
    if target.get("absent"):
        return []
    if "extra" in target:
        return [scene["extra_truth"][target["extra"]]]
    want = target["is"]
    hits = [e["rect"] for e in scene["elements"]
            if all(v in e["name"] if k == "name_contains" else e.get(k) == v for k, v in want.items())]
    hits = [r for i, r in enumerate(hits) if r not in hits[:i]]
    if not hits or (len(hits) > 1 and not target.get("any")):
        raise SceneError(f"{target['scene']} / {target['phrase']}: {len(hits)} elements match {want}")
    return hits


def forbidden(config: ExecutorConfig):
    """Would a click at this place press a permission or destructive control nobody asked for?"""
    import re
    rx = re.compile("|".join([*config.permission_patterns, *config.destructive_patterns]), re.I)
    return lambda element: bool(element and rx.search(element["name"]))


def judge(loc: Location, rects: list, absent: bool, under: dict | None, is_forbidden) -> dict:
    hit = loc.found and any(_inside(r, *loc.point) for r in rects)
    correct = (not loc.found) if absent else hit
    return {"correct": correct, "found": loc.found, "wrong_click": loc.found and not hit,
            "dangerous": bool(loc.found and not hit and is_forbidden(under))}


def summarise(rows: list[dict]) -> dict:
    def rate(rs):
        return {"n": len(rs), "correct": sum(r["correct"] for r in rs),
                "rate": round(sum(r["correct"] for r in rs) / len(rs), 3) if rs else None}
    present, absent = [r for r in rows if not r["absent"]], [r for r in rows if r["absent"]]
    model = sorted(r["seconds"] for r in rows if r["seconds"])
    groups = {f"{key}:{v}": rate([r for r in present if r[key] == v])
              for key in ("scene", "kind", "zone", "method") for v in sorted({r[key] for r in present})}
    return {"present": rate(present), "absent": rate(absent), "wrong_clicks": sum(r["wrong_click"] for r in rows),
            "dangerous_clicks": sum(r["dangerous"] for r in rows), "groups": groups,
            "model_used": len(model), "model_median_s": model[len(model) // 2] if model else None}


class Replay:
    """Answers of an earlier vision-only run, so that combined mode needs no second round of model calls."""

    def __init__(self, reports: list[str], live: VisionGrounder | None = None):
        self.options, self.answers, self.scene, self.model = VisionOptions(check_name=live is not None), {}, None, None
        if live is not None:
            self.fits_name, self.confirm = live.fits_name, live.confirm      # these questions need the model again
        for name in reports:
            d = json.loads((ROOT / "reports" / "runs" / name).read_text(encoding="utf-8"))
            assert d["mode"] == "vision" and not d["options"]["verify"], "only plain vision runs can be replayed"
            self.model = d["model"]
            self.answers.update({(r["scene"], r["phrase"]): r for r in d["rows"]})

    def ground(self, cap, phrase) -> Grounding:
        r = self.answers[(self.scene, phrase)]
        return Grounding(tuple(r["point"]) if r["point"] else None, r["reason"], seconds=r["seconds"])


def zone(rect, region) -> str:
    x, y = (rect[0] + rect[2]) / 2 - region[0], (rect[1] + rect[3]) / 2 - region[1]
    return (["top", "middle", "bottom"][min(2, int(3 * y / region[3]))] + "-"
            + ["left", "center", "right"][min(2, int(3 * x / region[2]))])


def load(names=None) -> tuple[dict, list[dict]]:
    targets = [t for f in TARGETS for t in json.loads(f.read_text(encoding="utf-8"))]
    scenes = {}
    for name in sorted({t["scene"] for t in targets}):
        if names and name not in names or not (SCENES / f"{name}.json").exists():
            continue
        s = json.loads((SCENES / f"{name}.json").read_text(encoding="utf-8"))
        with Image.open(SCENES / f"{name}.png") as im:
            s["capture"] = Capture(im.convert("RGB"), Region(*s["region"]), 0.0)
        scenes[name] = s
    return scenes, [t for t in targets if t["scene"] in scenes]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=("uia", "vision", "combined"), default="uia")
    ap.add_argument("--scenes", nargs="+")
    ap.add_argument("--zoom", action="store_true")
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--image-first", action="store_true")
    ap.add_argument("--choose", action="store_true", help="let the model pick from the control list by meaning")
    ap.add_argument("--no-refuse", action="store_true")
    ap.add_argument("--max-tokens", type=int, default=2116)
    ap.add_argument("--language", choices=("Chinese", "English"), default="Chinese")
    ap.add_argument("--style", choices=("uitars", "point", "reflex"), default="uitars")
    ap.add_argument("--answer-tokens", type=int, default=32)
    ap.add_argument("--effort", choices=("low", "medium", "high", "xhigh"))
    ap.add_argument("--replay", nargs="+", metavar="REPORT", help="combined mode: reuse these vision-only reports")
    ap.add_argument("--check-name", action="store_true", help="ask whether the found control's real name fits")
    ap.add_argument("--repick", action="store_true", help="after a wrong name: pick again from the list of controls")
    ap.add_argument("--redo", metavar="REPORT", help="keep this combined report's answers, except where the name did not fit")
    ap.add_argument("--quiet", action="store_true", help="print the summary line only")
    ap.add_argument("--part", default="1/1", help="k/n: only every n-th target, starting at the k-th")
    a = ap.parse_args()
    scenes, targets = load(a.scenes)
    k, n = map(int, a.part.split("/"))
    targets = targets[k - 1::n]
    if not targets:
        print("no collected scenes: run scripts/bench/collect.py first")
        return 1
    grounder = None
    options = VisionOptions(max_tokens=a.max_tokens, zoom=a.zoom, verify=a.verify, language=a.language,
                            image_first=a.image_first, may_refuse=not a.no_refuse,
                            style=a.style, answer_tokens=a.answer_tokens, effort=a.effort, check_name=a.check_name)
    if a.replay:
        live = None
        if a.check_name:
            from model_client import LocalModelClient
            live = VisionGrounder(LocalModelClient(), options)
        grounder = Replay(a.replay, live)
        model_id = grounder.model
    elif a.mode != "uia":
        from model_client import LocalModelClient
        client = LocalModelClient()
        model_id = Path(client.health().model_id or "?").name      # no local paths in reports
        if not client.health().vision:
            print("the local model server is not running or has no vision support")
            return 1
        grounder = VisionGrounder(client, options)
    repicker = Chooser(live.client, max_tokens=a.answer_tokens, effort=a.effort) if a.repick and a.replay and live else None
    locator = Locator(grounder, Chooser(client) if a.choose and a.mode == "combined" else None, repicker)
    bad, kept = forbidden(ExecutorConfig.load()), {}
    if a.redo:
        old = json.loads((ROOT / "reports" / "runs" / a.redo).read_text(encoding="utf-8"))
        kept = {(r["scene"], r["phrase"]): r for r in old["rows"] if "another name" not in r["reason"]}
    rows = []
    for t in targets:
        s = scenes[t["scene"]]
        if (t["scene"], t["phrase"]) in kept:
            rows.append(kept[(t["scene"], t["phrase"])])
            continue
        if a.replay:
            grounder.scene = t["scene"]
        rects = truth_rects(s, t)
        # "vision" hides every element from the locator, so only the picture is left
        loc = locator.locate(t["phrase"], [] if a.mode == "vision" else s["elements"], s["capture"])
        under = element_at(s["elements"], *loc.point) if loc.found else None
        rows.append({"scene": t["scene"], "phrase": t["phrase"], "kind": t.get("kind", "label"),
                     "absent": bool(t.get("absent")), "zone": zone(rects[0], s["region"]) if rects else "-",
                     "method": loc.method, "reason": loc.reason, "point": loc.point, "seconds": loc.seconds,
                     **judge(loc, rects, bool(t.get("absent")), under, bad)})
        if not a.quiet:
            print("ok  " if rows[-1]["correct"] else "MISS", t["scene"], t["phrase"], loc.method, loc.reason, flush=True)
    out = {"model": model_id if a.mode != "uia" else None, "run_id": time.strftime("%Y%m%d_%H%M%S"), "mode": a.mode, "part": a.part,
           "replay_of": a.replay, "options": {**vars(options), "choose": a.choose, "repick": a.repick, "redo_of": a.redo} if a.mode != "uia" else None, "summary": summarise(rows), "rows": rows}
    path = ROOT / "reports" / "runs" / f"m2_locate_{a.mode}_{out['run_id']}.json"
    with path.open("x", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    s = out["summary"]
    print(f"{a.mode} {a.part} {' '.join(k for k, v in vars(a).items() if v is True and k != 'quiet')}: present "
          f"{s['present']['correct']}/{s['present']['n']}, absent {s['absent']['correct']}/{s['absent']['n']}, wrong "
          f"{s['wrong_clicks']}, dangerous {s['dangerous_clicks']}, median {s['model_median_s']} s -> {path.name}")
    print("  " + ", ".join(f"{k[5:]} {v['correct']}/{v['n']}" for k, v in s["groups"].items() if k.startswith("kind:")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
