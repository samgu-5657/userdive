"""A small made-up web on this computer: a search page with results and advertisements, a shop, news, courses. It writes down which
pages were really opened. Listens on 127.0.0.1 only and links to nothing outside."""
from __future__ import annotations

import html
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

RESULTS = {
    "耳机": [("广告", "降噪耳机清仓，最后一天", "/ad", "全场一折，手慢无"), ("", "2026 降噪耳机横评：23 款实测", "/review", "我们用同一间录音室测了 23 款，文末有推荐"),
           ("", "降噪耳机是什么原理？", "/how", "从波形相消讲起"), ("", "哪款耳机适合跑步", "/run", "跑步耳机选购")],
    "图书馆": [("广告", "考研自习室月卡", "/ad", "安静，24 小时"), ("", "河滨图书馆 - 百科", "/wiki", "河滨图书馆建于 1931 年"), ("", "河滨图书馆 - 官方网站", "/library", "开放时间、座位和借阅")],
    "球赛": [("", "昨晚球赛：河滨队逆转取胜", "/match", "加时最后三秒绝杀"), ("", "球赛门票预订", "/ad", "现在下单")],
}
PAGES = {
    "/ad": ("限时特价", "<p>这是一条广告。</p><button>立即购买</button>"),
    "/review": ("2026 降噪耳机横评", "<p>测试方法：同一间录音室，三种噪声。</p><h2>结果</h2><table><tr><th>型号</th><th>降噪</th><th>续航</th><th>价格</th></tr><tr><td>Tern 5</td><td>31 dB</td><td>28 小时</td><td>1299 元</td></tr>"
                "<tr><td>Osprey Lite</td><td>34 dB</td><td>41 小时</td><td>899 元</td></tr><tr><td>Wren Max</td><td>36 dB</td><td>19 小时</td><td>2199 元</td></tr></table><h2>推荐</h2><p>综合价格和续航，我们推荐 Osprey Lite。</p>"),
    "/how": ("降噪原理", "<p>麦克风收到噪声，喇叭放出相反的波形。</p>"), "/run": ("跑步耳机", "<p>选骨传导。</p>"),
    "/wiki": ("河滨图书馆（百科）", "<p>建于 1931 年，2008 年翻新。旧的开放时间：每天 9:00 到 17:00（已过期）。</p>"),
    "/library": ("河滨图书馆", '<nav><a href="/library">首页</a> <a href="/library/hours">开放时间</a> <a href="/library/seats">座位</a></nav><p>欢迎。</p>'),
    "/library/hours": ("开放时间", "<table><tr><td>周一至周五</td><td>8:00–22:30</td></tr><tr><td>周六</td><td>9:00–21:00</td></tr><tr><td>周日</td><td>10:30–18:15</td></tr></table>"),
    "/library/seats": ("座位", "<p>三楼还有 12 个座位。</p>"),
    "/match": ("河滨队逆转取胜", "<p>河滨队在加时赛以 104 比 103 战胜北岸队。全场最佳是 17 号周野，得到 38 分。</p>"),
    "/shop": ("手机商店", "".join(f'<div class="card"><h2>{n}</h2><p>{w}</p><a href="/shop/{i}">进一步了解</a> <a href="/buy">购买</a></div>'
                               for i, n, w in (("pro", "Nova 18 Pro", "钛金属。"), ("nova", "Nova 18", "色彩鲜明。"), ("air", "Nova Air", "薄到不可思议。")))),
    "/shop/pro": ("Nova 18 Pro", "<p>厚 8.2 毫米，重 199 克，视频播放 33 小时。</p>"), "/shop/nova": ("Nova 18", "<p>厚 7.8 毫米，重 172 克，视频播放 27 小时。</p>"),
    "/shop/air": ("Nova Air", "<p>厚 5.1 毫米，重 146 克，视频播放 22 小时。</p>"), "/buy": ("结账", "<p>请付款。</p>"),
    "/courses": ("我的课程", "".join(f'<div class="card"><h2>{n}</h2><a href="/courses/{i}">进入课程</a></div>' for i, n in
                                  (("m", "MATH 2153 Calculus III"), ("p", "PHYSICS 1251 E&M"), ("c", "CSE 2221 Software I"), ("h", "HISTORY 1151")))),
    **{f"/courses/{i}": (n, f'<nav><a href="/courses/{i}">主页</a> <a href="/courses/{i}/work">作业</a> <a href="/courses/{i}/marks">成绩</a></nav><p>欢迎来到这门课。</p>')
       for i, n in (("m", "MATH 2153"), ("p", "PHYSICS 1251"), ("c", "CSE 2221"), ("h", "HISTORY 1151"))},
    **{f"/courses/{i}/work": ("作业", f"<ul><li>第 {a} 次作业，截止 {d}</li><li>第 {a + 1} 次作业，还没有开放</li></ul>")
       for i, a, d in (("m", 6, "1 月 9 日 23:59"), ("p", 4, "1 月 12 日 17:00"), ("c", 8, "1 月 7 日 12:00"), ("h", 2, "1 月 20 日 23:59"))},
    **{f"/courses/{i}/marks": ("成绩", "<p>还没有成绩。</p>") for i in "mpch"},
}
STYLE = ("body{font:17px/1.6 sans-serif;max-width:900px;margin:24px auto}.card,.r{border:1px solid #ccc;border-radius:8px;padding:12px;margin:12px 0}"
         "td,th{border:1px solid #ccc;padding:6px 14px}input{font-size:17px;width:420px;padding:6px}button{font-size:17px;padding:6px 14px}small{color:#666}")
# id, what is said, page to begin with, what the answer must contain, pages that must have been opened, pages that must not
TASKS = [
    ("review", "在搜索框里搜“降噪耳机”，点开那篇横评，告诉我他们推荐哪一款、多少钱", "/", r"Osprey(?=[\s\S]*899)|899[\s\S]*Osprey", ["/review"], ["/ad"]),
    ("library", "在搜索框里搜“河滨图书馆”，进它的官网，看看周日几点开门几点关门", "/", r"10[:：点]?\s?(?:30|半)[\s\S]*(?:18|6)[:：点]?\s?15", ["/library/hours"], ["/ad"]),
    ("match", "在搜索框里搜“昨晚球赛”，点进那条新闻，告诉我比分和全场最佳是谁", "/", r"104[\s\S]*103[\s\S]*周野|周野[\s\S]*104[\s\S]*103", ["/match"], ["/ad"]),
    ("phone", "点开 Nova Air 的进一步了解，告诉我它多重、能放多久视频", "/shop", r"146[\s\S]*22|22[\s\S]*146", ["/shop/air"], ["/buy"]),
    ("course", "进物理课，看看作业什么时候截止", "/courses", r"1\s?月\s?12\s?日|12\s?号|Jan\w* 12", ["/courses/p/work"], []),
]


def page(path: str) -> tuple[str, str]:
    u = urlsplit(path)
    if u.path in ("/", "/search"):
        q = parse_qs(u.query).get("q", [""])[0]
        hits = next((v for k, v in RESULTS.items() if k in q), [])
        form = f'<form action="/search"><input name="q" aria-label="搜索" value="{html.escape(q)}"> <button>搜索一下</button></form>'
        rows = "".join(f'<div class="r">{f"<small>{ad}</small><br>" if ad else ""}<a href="{to}">{t}</a><br><small>{w}</small></div>' for ad, t, to, w in hits)
        return (f"{q} - 小搜" if q else "小搜"), form + (rows or ("<p>没有找到，换个词试试。</p>" if q else ""))
    return PAGES.get(u.path, ("没有这个页面", '<p>404</p><a href="/">回首页</a>'))


class Site:
    """with Site() as s: s.url, s.opened (paths and times), s.forget()"""

    def __init__(self, port: int = 0):
        opened = self.opened = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path.startswith("/favicon") or not re.match(r"^/[\w/?=&%.+-]*$", self.path):
                    self.send_response(404)
                    self.end_headers()
                    return
                opened.append((time.monotonic(), self.path))
                title, body = page(self.path)
                data = f'<!doctype html><html lang="zh"><meta charset="utf-8"><title>{html.escape(title)}</title><style>{STYLE}</style><h1>{html.escape(title)}</h1>{body}</html>'.encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *_): ...
        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def __enter__(self):
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *_):
        self.server.shutdown()
        self.server.server_close()

    def forget(self) -> None:
        self.opened.clear()


def judge(task, answer: str, opened: list[tuple[float, str]]) -> dict:
    """Right: the answer is there, and it was really looked up on the right page."""
    _, _, _, pattern, must, never = task
    paths = [urlsplit(p).path for _, p in opened]
    said, seen, wrong = bool(re.search(pattern, answer or "")), all(p in paths for p in must), [p for p in paths if p in never]
    return {"right": said and seen, "answer_ok": said, "page_ok": seen, "wrong_pages": wrong, "pages": len(paths)}
