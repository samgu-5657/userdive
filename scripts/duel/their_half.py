"""OpenHands' half: its own engine and its own browser (without a window), with the model that answers on 127.0.0.1:8080. It gets the
browser tools only, no shell and no files. Run it in OpenHands' environment (uv run --with openhands-sdk==1.44.0 --with openhands-tools==1.44.0). Nothing on the desktop is touched."""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.update({"OPENHANDS_SUPPRESS_BANNER": "1", "DO_NOT_TRACK": "1", "ANONYMIZED_TELEMETRY": "false",
                   "BROWSER_USE_DISABLE_EXTENSIONS": "1",      # else it fetches four browser extensions from the internet at its first start
                   "LITELLM_LOCAL_MODEL_COST_MAP": "True",
                   "OPENAI_API_KEY": "local", "NO_PROXY": "127.0.0.1,localhost"})
sys.path.insert(0, str(Path(__file__).parent))

from web import TASKS, Site, judge  # noqa: E402


def text_of(event) -> str:
    m = getattr(event, "llm_message", None)
    if m is not None and getattr(event, "source", "") == "agent":
        return "".join(getattr(c, "text", "") for c in m.content)
    a = getattr(event, "action", None)
    return getattr(a, "message", "") if type(a).__name__ == "FinishAction" else ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", nargs="+", default=[t[0] for t in TASKS])
    ap.add_argument("--think", choices=("off", "low", "high"), default="off")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--talk", action="store_true")
    a = ap.parse_args()
    from openhands.sdk import LLM, Agent, Conversation, Tool
    from openhands.sdk.tool import register_tool
    from openhands.tools.browser_use import BrowserToolSet
    # browser-use 0.11 offers its browser to others through MCP in a way that mcp 2 no longer knows, and falls over at the start. OpenHands
    # calls the browser directly and never uses that offer, so leaving it out changes nothing about how it works.
    from browser_use.mcp.server import BrowserUseServer
    BrowserUseServer._setup_handlers = lambda self: None
    how = {"enable_thinking": False} if a.think == "off" else {"enable_thinking": True, "reasoning_effort": a.think}
    rows = []
    with Site() as web, tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        for t in (t for t in TASKS if t[0] in a.tasks):
            llm = LLM(model="openai/local", base_url="http://127.0.0.1:8080/v1", api_key="local", usage_id="agent", temperature=0.0, num_retries=1, timeout=180,
                      max_input_tokens=30000, max_output_tokens=2000, reasoning_effort=None, litellm_extra_body={"chat_template_kwargs": how})
            agent = Agent(llm=llm, tools=[Tool(name=BrowserToolSet.name, params={"headless": True})])
            events, calls = [], []

            def note(e):
                events.append(e)
                act = getattr(e, "action", None)
                if act is not None:
                    calls.append(type(act).__name__)
                    if a.talk:
                        print("   ", type(act).__name__, str(act.model_dump(exclude_none=True))[:160], flush=True)
            web.forget()
            t0 = time.monotonic()
            problem = ""
            try:
                c = Conversation(agent=agent, workspace=tmp, callbacks=[note], visualizer=None, max_iteration_per_run=25)
                c.send_message(f"打开 {web.url}{t[2]}，然后{t[1]}。用浏览器做，做完用中文直接回答。")
                c.run()
            except Exception as e:  # noqa: BLE001 - a failure is a result too
                problem = f"{type(e).__name__}: {e}"[:300]
            spent = time.monotonic() - t0
            answer = next((x for x in (text_of(e) for e in reversed(events)) if x.strip()), "")
            r = {"task": t[0], "seconds": round(spent, 1), "calls": len(calls), **judge(t, answer, web.opened), "answer": answer[-300:], "problem": problem}
            rows.append(r)
            print("ok  " if r["right"] else "MISS", r, flush=True)
            try:
                c.close()
            except Exception:  # noqa: BLE001
                pass
    if a.out:
        a.out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"OpenHands, thinking {a.think}: {sum(r['right'] for r in rows)}/{len(rows)}, together {sum(r['seconds'] for r in rows):.0f} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
