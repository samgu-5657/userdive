"""OpenHands on real pages, in a new visible Chrome window with an empty profile of its own. Same model, same words as real_ours.py.
Run it in OpenHands' environment, like their_half.py. It uses no mouse: it talks to its Chrome directly."""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from real_tasks import TASKS, judge  # noqa: E402
from their_half import text_of  # noqa: E402 - also sets what must be set before OpenHands is loaded


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", nargs="+", default=[t[0] for t in TASKS])
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    from browser_use.mcp.server import BrowserUseServer
    from openhands.sdk import LLM, Agent, Conversation, Tool
    from openhands.tools.browser_use import BrowserToolSet
    BrowserUseServer._setup_handlers = lambda self: None                     # see their_half.py
    profiles = Path.home() / ".config" / "browseruse" / "profiles"
    before, rows = set(profiles.glob("*")), []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        for t in (t for t in TASKS if t[0] in a.tasks):
            llm = LLM(model="openai/local", base_url="http://127.0.0.1:8080/v1", api_key="local", usage_id="agent", temperature=0.0, num_retries=1, timeout=180,
                      max_input_tokens=125000, max_output_tokens=2000, reasoning_effort=None, litellm_extra_body={"chat_template_kwargs": {"enable_thinking": False}})
            agent = Agent(llm=llm, tools=[Tool(name=BrowserToolSet.name, params={"headless": a.headless})])
            events, steps, seen, t0, problem = [], [], [], time.monotonic(), ""

            def note(e):
                events.append(e)
                act, obs = getattr(e, "action", None), getattr(e, "observation", None)
                now = round(time.monotonic() - t0, 1)
                if act is not None:
                    steps.append((now, type(act).__name__.removesuffix("Action"), {k: v for k, v in act.model_dump(exclude_none=True).items() if k not in ("kind", "new_tab")}))
                    seen.extend([str(getattr(act, "url", "") or "")])
                    print(f"    {now:6.1f} s", steps[-1][1], str(steps[-1][2])[:150], flush=True)
                if obs is not None:
                    text = str(obs)
                    steps.append((now, "-> result", len(text)))
                    seen.extend(re.findall(r'"?(?:url|title)"?\s*:\s*"([^"]{1,300})', text.replace("\\", "")))
            try:
                c = Conversation(agent=agent, workspace=tmp, callbacks=[note], visualizer=None, max_iteration_per_run=30)
                c.send_message(f"用 Chrome 打开 {t[1]}，{t[2]}。用浏览器做，做完用中文直接回答。")
                c.run()
            except Exception as e:  # noqa: BLE001 - a failure is a result too
                problem = f"{type(e).__name__}: {e}"[:300]
            spent, answer = time.monotonic() - t0, next((x for x in (text_of(e) for e in reversed(events)) if x.strip()), "")
            calls = sum(s[1] != "-> result" for s in steps)
            rows.append({"task": t[0], "seconds": round(spent, 1), "calls": calls, **judge(t, answer, seen), "answer": answer[-300:], "problem": problem, "steps": steps})
            print("ok  " if rows[-1]["right"] else "MISS", {k: v for k, v in rows[-1].items() if k != "steps"}, flush=True)
        executor = BrowserToolSet._shared_executor
        if executor is not None:
            executor.close()                                                  # its own Chrome window
    time.sleep(1.5)
    for p in set(profiles.glob("*")) - before:                               # only what this run made
        shutil.rmtree(p, ignore_errors=True)
    if a.out:
        a.out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"OpenHands: {sum(r['right'] for r in rows)}/{len(rows)}, together {sum(r['seconds'] for r in rows):.0f} s, {sum(r['calls'] for r in rows)} calls")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
