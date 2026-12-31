"""How long do the usual questions take with different start options of the server? A first look at a sentence and looks at made-up
pages take turns, as in real use, so that it shows whether the server has to read its long instructions again each time.

    .venv\\Scripts\\python.exe scripts\\bench\\qwen_speed.py "" "-ub 1024" "-np 2 -c 16384" ...

Every argument is one try: options put behind the usual ones of the program. Starts and ends its own server; refuses if one is running.
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from statistics import median
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(Path(__file__).parent)]

import pick  # noqa: E402
from agent import Interpreter  # noqa: E402
from agent.mind import Context, Mind  # noqa: E402
from app import models, server  # noqa: E402
from app.settings import Settings  # noqa: E402
from model_client import LocalModelClient, encode_image, user_message  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

SAYS = ["打开浏览器", "帮我搜一下明天的天气", "往下翻一点", "你能做什么呀", "打开记事本写上明天交作业然后保存", "声音大一点", "点那个登录按钮", "今天好累啊", "把窗口最大化", "打开设置里的蓝牙"]


def answers() -> bool:
    try:
        return b"ok" in urllib.request.urlopen("http://127.0.0.1:8080/health", timeout=1).read()
    except OSError:
        return False


def one(options: str, base: list[str]) -> None:
    extra = options.split()
    line = list(base)
    for name in ("-c", "-np", "-ub", "-b", "-ngl"):                     # given again: the later one counts
        if name in extra and name in line:
            i = line.index(name)
            del line[i:i + 2]
    with open(Path(tempfile.gettempdir()) / "qwen_speed.log", "wb") as log:
        p = subprocess.Popen([*line, *extra], stdout=log, stderr=subprocess.STDOUT, cwd=Path(base[0]).parent)
    try:
        t = time.monotonic()
        while not answers():
            if p.poll() is not None or time.monotonic() - t > 90:
                print(f"{options or 'as it is'}: did not start", Path(log.name).read_text(errors="replace")[-300:].replace("\n", " "))
                return
            time.sleep(0.3)
        c = LocalModelClient()
        plan, mind = Interpreter(c, spoken=True, quick=True, sees=True), Mind(c)
        plan.interpret("你好")
        mind.warm_up()
        first, looks, sees = [], [], []
        cases = [x for x in pick.CASES if x[3] != "?"]
        for i, text in enumerate(SAYS):
            t = time.perf_counter()
            plan.interpret(text)
            first.append(time.perf_counter() - t)
            for page, said, target, *_ in cases[2 * i % len(cases):][:2]:
                hands = SimpleNamespace(window=1, _title=lambda w, p=page: pick.PAGES[p][0], everything=lambda p=page: pick.elements(p), written=lambda w: [])
                t = time.perf_counter()
                mind.pick(hands, Context(words=said), target)
                looks.append(time.perf_counter() - t)
            if i % 3 == 0:
                im = Image.new("RGB", (1920, 1080), "white")
                ImageDraw.Draw(im).rectangle((300 + 90 * i, 400, 500 + 90 * i, 480), fill="red")
                t = time.perf_counter()
                c.chat([user_message("Where is the red box? Answer {\"x\":..,\"y\":..} from 0 to 1000.", [encode_image(im)])], max_tokens=40)
                sees.append(time.perf_counter() - t)
        used = models.memory_in_use() / models.GB
        print(f"{options or 'as it is'}: sentence {median(first):.2f} s (worst {max(first):.2f}), look at a page {median(looks):.2f} s (worst {max(looks):.2f}), "
              f"picture {median(sees):.2f} s, all {sum(first) + sum(looks) + sum(sees):.1f} s, graphics memory {used:.1f} GB", flush=True)
    finally:
        p.terminate()
        p.wait(20)


def main() -> int:
    if answers():
        print("a model server is running already; nothing was done")
        return 1
    s = Settings()
    files = models.find_models(s.model_folders())
    m = max((f for f in files if f.usable), key=lambda f: f.size)
    eyes = models.vision_for(m, files)
    base = server.command(Path(s.server_folder) / "llama-server.exe", m, eyes, models.layers_that_fit(m, eyes, models.card_memory(), models.memory_in_use()))
    for options in sys.argv[1:] or [""]:
        one(options, base)
        time.sleep(1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
