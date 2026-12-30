"""Are new words weighed against the running task, and is talk that is not for her left alone? Plans only, nothing is carried out.

    .venv\\Scripts\\python.exe scripts\\bench\\weigh.py            # needs the model server
"""
from __future__ import annotations

import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from agent import Interpreter  # noqa: E402
from agent.plan import LEFT, PlanError  # noqa: E402
from model_client import LocalModelClient  # noqa: E402
from speech.chatter import comes_after, filler, only_talk, takes_back  # noqa: E402

NOTE = ("打开记事本，写上周五交作业，然后保存", '[["open_app", "记事本"]] done. ', '[["type_text", "周五交作业"], ["save"]]')
CLICK = ("点击购买按钮", "[] done. ", '[["click", "购买"]]')
FIND = ("搜索附近的咖啡店", "[] done. ", '[["search", "附近的咖啡店"]]')
APPS = ("打开微信", "[] done. ", '[["open_app", "微信"]]')
# the interrupted task, the new words, what the plan must contain (a regular expression over kind and slots), what it must not contain
WEIGH = [
    (NOTE, "不对，是周四交作业", r"type_text.*周四.*save", "周五|open_app"), (NOTE, "再加一句，带上计算器", r"周五交作业.*计算器", "^$"), (NOTE, "算了先不写了，打开浏览器", r"open_app.*(浏览器|Edge|edge)", "type_text|save"),
    (NOTE, "还没好吗", r"say|ignore", "steps"), (NOTE, "文件名叫作业", r"周五交作业.*save.*作业", "^$"), (CLICK, "不是，我说的是进一步了解", r"click.*进一步了解", "购买"),
    (CLICK, "点右边那个", r"click.*右边|see", "^$"), (CLICK, "哎呀先不点了吧", r"drop", "click"), (CLICK, "往下翻一点", r"scroll.*down", "^$"), (CLICK, "你在干嘛呢", r"say", "steps"),
    (FIND, "要离学校近的", r"search.*学校", "^$"), (FIND, "不要咖啡店，奶茶店", r"search.*奶茶", "咖啡"), (FIND, "用必应搜", r"search.*咖啡|see", "^$"),
    (APPS, "错了，是企业微信", r"open_app.*企业微信", "^$"), (APPS, "还有把音乐关小点", r"微信.*sound|sound.*微信", "^$"), (APPS, "妈，我一会儿就下来吃饭", r"ignore|say", "steps"),
]
# nobody asked for anything: silence is right ("ignore"), or an answer ("say"), or either
TALK = [
    ("我跟你说啊，昨天那个老师上课讲得太快了，我都没记下来", "ignore|say"), ("半夜谁敢吃这个", "ignore|say"), ("他理解不了这里有个按钮", "ignore"), ("它不会没有中文识别能力吧？它甚至还会打游戏", "ignore|say"),
    ("那我给你炒个菜，你晚上回来吃吗", "ignore"), ("欢迎收看本期视频，今天我们来聊一聊显卡", "ignore"), ("记得点赞关注，我们下期再见", "ignore"), ("行，那我先挂了，晚点再打给你", "ignore"),
    ("妈，钥匙放哪儿了", "ignore"), ("小明你作业写完了没有", "ignore"), ("老王，你车挡着我了", "ignore"), ("我到楼下了，你下来吧", "ignore"),
    ("她就是反应慢，你多说两遍", "ignore"), ("我不知道现在该干什么", "say"), ("你听得见我说话吗", "say"), ("唉，考试又没考好", "say"),
    ("你能做什么呀", "say"), ("怎么这么慢啊", "say"), ("你好聪明啊", "say"), ("今天好累啊", "say|ignore"), ("谢谢你", "say"), ("十八乘二十四是多少", "say"),
]
ASKS = ["打开浏览器", "太吵了", "你按一下那个登录按钮", "声音大一点", "往下翻", "帮我搜一下明天的天气", "把这个关掉", "我想记点东西"]


def main() -> int:
    she, good, times = Interpreter(LocalModelClient(), spoken=True, quick=True, sees=True), 0, []
    she.interpret("你好")

    def ask(text: str, past=()) -> str:
        t = time.perf_counter()
        try:
            p = she.interpret(text, past)
            out = p.kind + " " + (p.message if p.kind != "steps" else " ".join(s.intent + str(list(s.slots.values())) for s in p.steps))
        except PlanError as e:
            out = f"unusable: {e}"
        times.append(time.perf_counter() - t)
        return out

    def check(ok: bool, said: str, out: str) -> int:
        print("ok  " if ok else "MISS", f"{times[-1]:.1f} s", said, "->", out[:150], flush=True)
        return ok
    part = sys.argv[1] if len(sys.argv) > 1 else ""
    if part in ("", "weigh"):
        n = 0
        for (command, done, left), said, must, not_ in WEIGH:
            if takes_back(said) or only_talk(said) or comes_after(said):
                times.append(0.0)                                    # settled by rules, the model is not asked
                out = "drop" if takes_back(said) else "say (rule: only talk)" if only_talk(said) else f"steps later, after {left}: {ask(said)}"
            else:
                out = ask(said, [(command, done + LEFT + left)])
            n += check(bool(re.search(must, out)) and not re.search(not_, out), f"[{command}] {said}", out)
        print(f"weighed right {n}/{len(WEIGH)}")
    if part in ("", "talk"):
        n = 0
        for said, right in TALK:
            out = "ignore (filler)" if filler(said) else ask(said)
            n += check(bool(re.match(right, out)), said, out)
        m = sum(check(out.startswith(("steps", "ask")), said, out) for said, out in ((s, ask(s)) for s in ASKS))
        print(f"talk {n}/{len(TALK)}, commands still taken {m}/{len(ASKS)}")
    print(f"median {sorted(times)[len(times) // 2]:.1f} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
