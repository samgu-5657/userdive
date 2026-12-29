"""A short trial of a model that is new here: does it understand commands, and does it find things on a picture?
Uses made-up sentences and a drawn picture; nothing is carried out."""
from __future__ import annotations

import time
from dataclasses import dataclass
from statistics import median
from typing import Callable

from PIL import Image, ImageDraw

from agent import Interpreter, PlanError
from locator import VisionGrounder, VisionOptions
from model_client.exceptions import ModelClientError
from screen.capture import Capture
from screen.coordinate_mapper import Region

COMMANDS = (("打开浏览器", ("open_app",)), ("打开 example.com", ("open_url",)), ("页面往下滑一点", ("scroll",)),
            ("点一下右上角的刷新按钮", ("click",)), ("打开记事本，写上明天三点开会，然后保存", ("open_app", "type_text", "save")),
            ("把网页上的价格抄到记事本里", ("copy_text", "open_app", "type_text")), ("打开那个东西", "ask"))
SHAPES = {"红色的圆形按钮": (150, 130, 230, 210), "蓝色的方形按钮": (980, 150, 1060, 230), "绿色的三角形按钮": (560, 500, 650, 580)}
NOT_THERE = "紫色的星星按钮"


@dataclass(frozen=True)
class Check:
    understood: int
    commands: int
    found: int
    looked: int                              # 0: the model cannot see
    plan_s: float
    look_s: float
    error: str = ""

    def summary(self) -> str:
        if self.error:
            return self.error
        words = f"听懂指令 {self.understood}/{self.commands}，每句约 {self.plan_s:.1f} 秒；"
        words += f"看图找按钮 {self.found}/{self.looked}，每次约 {self.look_s:.1f} 秒。" if self.looked else "这个模型看不了图。"
        if self.understood < self.commands - 1:
            return words + "听指令不够准，不建议用来操作电脑。"
        if self.found < self.looked - 1 or not self.looked:
            return words + "能听指令，但看图不可靠：有名字的按钮能点，图标和画出来的按钮容易点错。"
        return words + "这几道题过关。题目很少，重要的事先用“只看计划”试试。"


def picture() -> Capture:
    img = Image.new("RGB", (1280, 720), "#eef1f5")
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, 1280, 60), fill="#d5dbe4")
    red, blue, green = SHAPES.values()
    d.ellipse(red, fill="#d92d20")
    d.rectangle(blue, fill="#1d5fd6")
    d.polygon(((green[0], green[3]), ((green[0] + green[2]) // 2, green[1]), (green[2], green[3])), fill="#17864a")
    return Capture(img, Region(0, 0, 1280, 720), time.monotonic())


def try_out(client, looking: VisionOptions, sees: bool, progress: Callable[[str], None] = lambda text: None) -> Check:
    good, times, found, look_times = 0, [], 0, []
    n = len(COMMANDS) + (len(SHAPES) + 1 if sees else 0)
    try:
        interpreter = Interpreter(client, quick=True)
        for i, (text, want) in enumerate(COMMANDS, 1):
            progress(f"正在试 {i}/{n}：{text}")
            t0 = time.perf_counter()
            try:
                plan = interpreter.interpret(text)
                got = tuple(s.intent for s in plan.steps) if plan.kind == "steps" else plan.kind
            except PlanError:
                got = None
            times.append(time.perf_counter() - t0)
            good += got == want
        if sees:
            grounder, cap = VisionGrounder(client, looking), picture()
            for i, name in enumerate((*SHAPES, NOT_THERE), len(COMMANDS) + 1):
                progress(f"正在试 {i}/{n}：找{name}")
                t0 = time.perf_counter()
                p, box = grounder.ground(cap, name).point, SHAPES.get(name)
                look_times.append(time.perf_counter() - t0)
                found += p is None if box is None else p is not None and box[0] <= p[0] <= box[2] and box[1] <= p[1] <= box[3]
    except ModelClientError as e:
        return Check(good, len(COMMANDS), found, 0, 0, 0, f"没有试完：模型没有回应（{type(e).__name__}）")
    return Check(good, len(COMMANDS), found, len(look_times), median(times), median(look_times) if look_times else 0.0)
