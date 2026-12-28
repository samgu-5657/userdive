"""How much of a game picture does the local model understand? Six kinds of drawn games, questions with known answers.

    .venv\\Scripts\\python.exe scripts\\bench\\game_scenes_exam.py [--seeds 1 2] [--kinds maze ...] [--together]

No window is opened and nothing is clicked: the pictures of game_scenes.py stay in memory.
--together asks everything about a picture at once, as a player would need it; otherwise one question at a time.
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from scripts.bench.game_scenes import KINDS, scene  # noqa: E402

ASK = "看这张游戏画面，回答问题。最后一行只写答案本身，要尽量短；画面里看不出来就写“不知道”。\n问题："


def is_right(pattern: str, answer: str) -> bool:
    """Only the last line counts. Digits next to Chinese letters are set apart, or \\b would not see 420 in 420金币."""
    lines = [ln for ln in answer.strip().splitlines() if ln.strip()]
    last = re.sub(r"(?<=\d)(?=[^\W\d])|(?<=[^\W\d])(?=\d)", " ", lines[-1]) if lines else ""
    return re.search(pattern, last) is not None


ASK_ALL = "看这张游戏画面，回答下面的每个问题。每题一行，写成“编号. 答案”，答案尽量短；画面里看不出来就写“不知道”。\n"


def numbered(text: str, count: int) -> list[str]:
    """The answers of a numbered list; "" where one is missing. A number given twice: the last one counts."""
    found = {int(m[1]): m[2].strip() for m in re.finditer(r"^\W*(\d{1,2})\s*[.．、:：)）]\s*(.*)$", text, re.M)}
    return [found.get(i + 1, "") for i in range(count)]


def table(rows: list[dict], key: str) -> dict:
    names = list(dict.fromkeys(r[key] for r in rows))
    return {str(n): f"{sum(r['ok'] for r in rows if r[key] == n)}/{sum(r[key] == n for r in rows)}" for n in names}


def main() -> int:
    from model_client import LocalModelClient, encode_image, user_message
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, nargs="+", default=[1, 2])
    ap.add_argument("--kinds", nargs="+", choices=KINDS, default=list(KINDS))
    ap.add_argument("--together", action="store_true")
    a = ap.parse_args()
    client = LocalModelClient()
    health = client.health()
    if not health.vision:
        print("the local model server is not running or has no vision support")
        return 1
    rows, name = [], f"g0_scenes_{time.strftime('%Y%m%d_%H%M%S')}.json"

    def ask(text: str, img, tokens: int) -> tuple[str, float]:
        t = time.perf_counter()
        r = client.chat([user_message(text, [img])], max_tokens=tokens, extra={"chat_template_kwargs": {"reasoning_effort": "low"}})
        return r.content.strip(), round(time.perf_counter() - t, 1)
    for seed in a.seeds:
        for kind in a.kinds:
            picture, questions = scene(kind, seed)
            img = encode_image(picture, min_tokens=256)
            if a.together:
                text, s = ask(ASK_ALL + "\n".join(f"{i + 1}. {q['question']}" for i, q in enumerate(questions)), img, 1800)
                answers = [(x, s) for x in numbered(text, len(questions))]
            else:
                answers = (ask(ASK + q["question"], img, 900) for q in questions)
            for n, (q, (text, s)) in enumerate(zip(questions, answers)):
                x = {"kind": kind, "seed": seed, "type": q["type"], "reasoning": bool(q.get("reasoning")), "question": q["question"],
                     "right": q["answer"], "answer": text[-200:], "ok": is_right(q["pattern"], text), "new_picture": n == 0, "seconds": s}
                rows.append(x)
                if not (a.together and x["ok"]):
                    print("ok  " if x["ok"] else "MISS", kind, seed, x["question"], "->", x["answer"][-70:].replace("\n", " / "),
                          "" if x["ok"] else f"[right: {x['right']}]", f"{s} s", flush=True)
            save(rows, health, a.together, name)
    out = save(rows, health, a.together, name)
    print(json.dumps({k: v for k, v in out.items() if k != "rows"}, ensure_ascii=False), "->", name)
    return 0


def save(rows: list[dict], health, together: bool, name: str) -> dict:
    out = {"model": Path(health.model_id or "?").name, "run_id": name[10:-5], "together": together,
           "right": sum(r["ok"] for r in rows), "questions": len(rows), "by_kind": table(rows, "kind"), "by_type": table(rows, "type"),
           "by_reasoning": table(rows, "reasoning"),
           "seconds_new_picture": statistics.median(r["seconds"] for r in rows if r["new_picture"]),
           "seconds_same_picture": None if together else statistics.median(r["seconds"] for r in rows if not r["new_picture"]), "rows": rows}
    (ROOT / "reports" / "runs" / name).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


if __name__ == "__main__":
    raise SystemExit(main())
