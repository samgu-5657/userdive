"""Does she press the right one of several similar things on a page? Made-up pages; nothing is opened or pressed.

    .venv\\Scripts\\python.exe scripts\\bench\\pick.py            # needs the model server
"""
from __future__ import annotations

import sys
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from agent.mind import Context, Mind  # noqa: E402
from model_client import LocalModelClient  # noqa: E402

B, L, F, T, I = "Button", "Hyperlink", "Edit", "Text", "ListItem"
ABOUT = (B, "关于这条结果的详细信息")
# kind, name, and optionally column (0 to 3) in the row that the item before began
PAGES = {
    "results": ("最好的降噪耳机 - Google 搜索", [
        (F, "搜索"), (I, "全部"), (I, "图片"), (L, "图片", 0), (I, "视频"), (L, "视频", 0), (T, "赞助商搜索结果"), (B, "为什么会显示该广告？"),
        (L, "降噪耳机大促 - 限时五折 https://www.sale.example"), (L, "全部耳机"), (B, "隐藏赞助商搜索结果"), (T, "网页搜索结果"),
        (L, "2026 降噪耳机横评 耳机评测网 https://www.review.example › anc"), ABOUT, (T, "我们测了 23 款降噪耳机"),
        (L, "哪款降噪耳机值得买？ - 问答社区 https://www.qa.example › question"), ABOUT, (T, "128 个回答"),
        (L, "降噪耳机 - 百科 https://wiki.example › 降噪耳机"), ABOUT, (L, "Noise cancelling headphones guide https://www.sound.example"), ABOUT, (L, "下一页")]),
    "phones": ("手机 - 示例商店", [
        (L, "商店"), (L, "支持"), (B, "购物袋"), (T, "Nova 18 Pro"), (T, "钛金属，强得很。"), (L, "进一步了解"), (L, "购买", 1), (T, "Nova 18"), (T, "色彩鲜明。"),
        (L, "进一步了解"), (L, "购买", 1), (T, "Nova Air"), (T, "薄到不可思议。"), (L, "进一步了解"), (L, "购买", 1), (T, "以旧换新"), (L, "查看折抵金额")]),
    "courses": ("我的课程", [
        (L, "首页"), (T, "PHYSICS 1251"), (T, "Mechanics"), (L, "打开"), (T, "MATH 2153"), (T, "Calculus III"), (L, "打开"), (T, "CSE 2221"), (T, "Software I"), (L, "打开"), (L, "日历")]),
    "files": ("下载记录", [
        (T, "report.pdf"), (B, "打开", 2), (B, "删除", 3), (T, "photo.zip"), (B, "打开", 2), (B, "删除", 3), (T, "setup.exe"), (B, "打开", 2), (B, "删除", 3), (B, "全部清除")]),
    "labels": ("降噪耳机 - 小搜", [
        (B, "搜索一下"), (F, "搜索"), (T, "广告"), (L, "降噪耳机清仓，最后一天"), (T, "全场一折，手慢无"), (L, "2026 降噪耳机横评：23 款实测"), (T, "文末有推荐"), (L, "降噪耳机是什么原理？"),
        (T, "广告"), (L, "耳机批发"), (L, "哪款耳机适合跑步")]),
    "english": ("Example Quantum", [
        (L, "Products"), (L, "Solutions"), (B, "Accept all"), (B, "Manage cookies"), (T, "Quantum safe"), (L, "Take your first quantum safe step"), (T, "Consulting"),
        (L, "Learn more"), (T, "Research"), (L, "Learn more"), (T, "Careers"), (L, "Learn more")]),
}
EARLIER = {"results": [("搜索最好的降噪耳机", "worked: 已搜索")], "phones": [("打开示例商店", "worked: 已打开")]}
# page, what the user said, what the planner made of it, the name (or its beginning) that is right, and what it must belong to; "?" = a question is right
CASES = [
    ("results", "打开第一个搜索结果", "第一个搜索结果", "2026 降噪", ""), ("results", "Click on the second result", "second result", "哪款", ""), ("results", "点第三个", "第三个", "降噪耳机 - 百科", ""),
    ("results", "点开那个评测", "评测", "2026 降噪", ""), ("results", "打开英文的那个", "英文的那个", "Noise", ""), ("results", "点那个问答的", "问答", "哪款", ""),
    ("phones", "点击 Nova Air 的购买", "Nova Air 的购买", "购买", "Nova Air"), ("phones", "看看 Pro 的详细介绍", "Pro 的详细介绍", "进一步了解", "Nova 18 Pro"),
    ("phones", "点那个最薄的，进一步了解", "最薄的进一步了解", "进一步了解", "Nova Air"), ("phones", "点购买", "购买", "?", ""), ("phones", "旧手机能抵多少钱", "旧手机能抵多少钱", "查看折抵", ""),
    ("courses", "打开物理课", "物理课", "打开", "PHYSICS"), ("courses", "打开 Felix 1251", "Felix 1251", "打开", "PHYSICS"), ("courses", "点开微积分", "微积分", "打开", "MATH"),
    ("files", "删掉那个压缩包", "压缩包的删除", "删除", "photo.zip"), ("files", "打开那个 PDF", "PDF", "打开", "report.pdf"),
    ("english", "Click on take your first quantum save step", "take your first quantum save step", "Take your", ""), ("english", "点 research 下面的 learn more", "research 下面的 learn more", "Learn more", "Research"),
    ("labels", "点开那篇横评", "横评", "2026 降噪", ""), ("english", "全部接受", "全部接受", "Accept all", ""),
]


def elements(page: str) -> list[dict]:
    out, y = [{"control_type": "Document", "name": PAGES[page][0], "rect": [0, 100, 1200, 1000], "enabled": True, "visible": True}], 70
    for kind, name, *column in PAGES[page][1]:
        y += 0 if column else 34
        x = 40 + 280 * column[0] if column else 40
        out.append({"control_type": kind, "name": name, "rect": [x, y, x + 260, y + 24], "enabled": True, "visible": y < 1000})
    return out


def main() -> int:
    mind, good, times = Mind(LocalModelClient()), 0, []
    mind.warm_up()
    for page, said, target, right, whose in CASES:
        hands = SimpleNamespace(window=1, _title=lambda w, p=page: PAGES[p][0], everything=lambda p=page: elements(p), written=lambda w: [])
        t = time.perf_counter()
        c, ask = mind.pick(hands, Context(words=said, story=EARLIER.get(page, [])), target)
        times.append(time.perf_counter() - t)
        ok = bool(ask) if right == "?" else c is not None and c.name.startswith(right) and whose in c.near
        good += ok
        print("ok  " if ok else "MISS", f"{times[-1]:.1f} s", said, "->", f"{c.name} ({c.near})" if c else f"? {ask}", flush=True)
    print(f"{good}/{len(CASES)}, median {sorted(times)[len(times) // 2]:.1f} s, longest {max(times):.1f} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
