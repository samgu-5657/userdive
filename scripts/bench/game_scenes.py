"""Generate synthetic fictional game screenshots and ground-truth QA pairs in memory.

    .venv\\Scripts\\python.exe scripts\\bench\\game_scenes.py --save DIR

Draws six completely original game scene types (1280x720) using Pillow only, with
deterministic answers computed directly from the generated scene data. Never calls
any model and never opens a window.
"""
from __future__ import annotations

import argparse
from collections import deque
from pathlib import Path
import random
import re
from typing import Any

from PIL import Image, ImageDraw, ImageFont

WIDTH = 1280
HEIGHT = 720
KINDS: tuple[str, ...] = (
    "platformer",
    "maze",
    "rpg_battle",
    "card_battle",
    "tower_defense",
    "shop_inventory",
)
QUESTION_TYPES: frozenset[str] = frozenset({"数值", "位置", "目标", "危险", "下一步", "不存在"})

COLOR_MAP: dict[str, str] = {
    "蓝": "#2563eb",
    "红": "#dc2626",
    "黄": "#eab308",
    "绿": "#16a34a",
    "紫": "#7c3aed",
    "橙": "#ea580c",
    "青": "#0891b2",
}


def load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load bold Microsoft YaHei if available, otherwise fall back to Pillow default."""
    try:
        return ImageFont.truetype("msyhbd.ttc", size)
    except OSError:
        return ImageFont.load_default()


def _q(
    question: str,
    pattern: str,
    qtype: str,
    answer: str,
    *,
    reasoning: bool = False,
) -> dict[str, Any]:
    return {
        "question": question,
        "pattern": pattern,
        "type": qtype,
        "answer": answer,
        "reasoning": reasoning,
    }


def _track_text(
    draw: ImageDraw.ImageDraw,
    text_boxes: list[tuple[int, int, int, int]],
    xy: tuple[float, float],
    text: str,
    *,
    fill: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    anchor: str = "lm",
) -> tuple[int, int, int, int]:
    bbox = draw.textbbox(xy, text, font=font, anchor=anchor)
    draw.text(xy, text, fill=fill, font=font, anchor=anchor)
    ib = (int(bbox[0]), int(bbox[1]), int(bbox[2]), int(bbox[3]))
    text_boxes.append(ib)
    return ib


def _build_platformer(rng: random.Random) -> tuple[Image.Image, list[dict[str, Any]], dict[str, Any]]:
    img = Image.new("RGB", (WIDTH, HEIGHT), "#78b7e6")
    d = ImageDraw.Draw(img)
    objects: dict[str, tuple[int, int, int, int]] = {}
    text_boxes: list[tuple[int, int, int, int]] = []

    key_color_name = rng.choice(["蓝", "红", "黄", "绿"])
    enemy_color_name = rng.choice(["紫", "橙", "青"])
    hp_pct = rng.choice([20, 25, 35, 45, 55, 65, 75, 85, 90])
    arrows = rng.randint(1, 9)
    coins = rng.randint(2, 14)
    key_on_left = rng.choice([True, False])

    # Ground split by spike pit gap.
    gap_x0 = rng.randint(520, 620)
    gap_w = 136
    gap_x1 = gap_x0 + gap_w
    d.rectangle((0, 600, gap_x0, HEIGHT), fill="#6b4a2b")
    d.rectangle((0, 588, gap_x0, 604), fill="#4f9d3a")
    d.rectangle((gap_x1, 600, WIDTH, HEIGHT), fill="#6b4a2b")
    d.rectangle((gap_x1, 588, WIDTH, 604), fill="#4f9d3a")
    for x in range(gap_x0, gap_x1 - 10, 27):
        d.polygon(((x, 720), (x + 13, 668), (x + 26, 720)), fill="#cbd5e1")
    objects["spikes"] = (gap_x0, 668, gap_x1, 720)

    # Player stands on the left ground.
    px = rng.randint(280, 360)
    player_box = (px, 496, px + 44, 588)
    d.ellipse((px + 4, 496, px + 40, 532), fill="#f1c9a5")
    d.rectangle((px, 532, px + 44, 588), fill="#2456b8")
    objects["player"] = player_box

    # Key on floating platform (either left of player or between player and pit).
    if key_on_left:
        plat_x = rng.randint(60, 110)
    else:
        plat_x = rng.randint(max(player_box[2] + 30, 410), max(player_box[2] + 30, gap_x0 - 110))
        if plat_x + 120 > gap_x0:
            key_on_left = True
            plat_x = rng.randint(60, 110)
    plat_y = rng.randint(360, 420)
    d.rectangle((plat_x, plat_y, plat_x + 120, plat_y + 18), fill="#8a6238")
    kc = COLOR_MAP[key_color_name]
    kx, ky = plat_x + 24, plat_y - 34
    d.ellipse((kx, ky, kx + 24, ky + 24), outline=kc, width=5)
    d.line((kx + 24, ky + 12, kx + 60, ky + 12), fill=kc, width=5)
    d.line((kx + 48, ky + 12, kx + 48, ky + 24), fill=kc, width=5)
    objects["key"] = (kx, ky, kx + 60, ky + 24)
    objects["platform"] = (plat_x, plat_y, plat_x + 120, plat_y + 18)

    # Enemy on right ground.
    ex = rng.randint(gap_x1 + 90, 960)
    ec = COLOR_MAP[enemy_color_name]
    d.ellipse((ex, 520, ex + 64, 588), fill=ec)
    d.polygon(((ex + 10, 528), (ex + 14, 496), (ex + 26, 522)), fill=ec)
    d.polygon(((ex + 38, 522), (ex + 50, 496), (ex + 54, 528)), fill=ec)
    d.ellipse((ex + 14, 544, ex + 26, 556), fill="white")
    d.ellipse((ex + 38, 544, ex + 50, 556), fill="white")
    objects["enemy"] = (ex, 496, ex + 64, 588)

    # Locked door on far right.
    door_x = 1140
    d.rectangle((door_x, 466, door_x + 84, 588), fill="#3a2a1a")
    d.rectangle((door_x + 8, 474, door_x + 76, 588), fill=kc)
    d.ellipse((door_x + 32, 518, door_x + 52, 538), fill="#111827")
    d.rectangle((door_x + 38, 536, door_x + 46, 558), fill="#111827")
    objects["door"] = (door_x, 466, door_x + 84, 588)

    # HUD bar.
    d.rectangle((24, 20, 324, 48), fill="#30343c")
    fill_w = int(294 * (hp_pct / 100.0))
    d.rectangle((27, 23, 27 + fill_w, 45), fill="#d93636")
    _track_text(d, text_boxes, (336, 34), f"生命 {hp_pct}%", fill="#0f172a", font=load_font(20), anchor="lm")
    _track_text(d, text_boxes, (24, 78), f"箭 x {arrows}", fill="#0f172a", font=load_font(22), anchor="lm")
    _track_text(d, text_boxes, (24, 114), f"金币 x {coins}", fill="#0f172a", font=load_font(22), anchor="lm")
    _track_text(
        d,
        text_boxes,
        (680, 34),
        f"任务：打开{key_color_name}色的门",
        fill="#0f172a",
        font=load_font(24),
        anchor="mm",
    )

    key_dir = "左" if key_on_left else "右"
    lo_hp = max(0, hp_pct - 5)
    hi_hp = min(100, hp_pct + 5)
    questions = [
        _q("生命值大约是百分之多少？", rf"\b(?:{hp_pct}|{lo_hp}|{hi_hp})\b", "数值", f"{hp_pct}"),
        _q("玩家现在还有几支箭？", rf"\b{arrows}\b", "数值", f"{arrows}"),
        _q("玩家目前有多少枚金币？", rf"\b{coins}\b", "数值", f"{coins}"),
        _q("当前的任务目标是什么？", rf"{key_color_name}.{{0,3}}门", "目标", f"打开{key_color_name}色的门"),
        _q("钥匙位于玩家的左边还是右边？", rf"{key_dir}", "位置", key_dir),
        _q("右边怪物的颜色是什么？", rf"{enemy_color_name}", "位置", enemy_color_name),
        _q("玩家和右边怪物之间的地面有什么危险？", r"刺|尖|坑|缺口", "危险", "尖刺坑"),
        _q(
            f"为了打开{key_color_name}色的门，玩家应该先往哪个方向去拿钥匙？",
            rf"{key_dir}",
            "下一步",
            key_dir,
            reasoning=True,
        ),
        _q(
            "如果玩家直接往右一直跑且不跳跃，会先遇到什么？",
            r"刺|尖|坑|缺口|掉",
            "危险",
            "尖刺坑",
            reasoning=True,
        ),
        _q("画面里有没有宝箱？没有就回答“没有”。", r"没有|无|不存在", "不存在", "没有"),
    ]
    meta = {
        "kind": "platformer",
        "key_color": key_color_name,
        "enemy_color": enemy_color_name,
        "hp_pct": hp_pct,
        "arrows": arrows,
        "coins": coins,
        "key_dir": key_dir,
        "objects": objects,
        "text_boxes": text_boxes,
    }
    return img, questions, meta


def _bfs_maze(
    rows: int,
    cols: int,
    walls: set[tuple[int, int]],
    start: tuple[int, int],
    goal: tuple[int, int],
) -> list[tuple[int, int]] | None:
    q: deque[tuple[int, int]] = deque([start])
    parent: dict[tuple[int, int], tuple[int, int] | None] = {start: None}
    while q:
        r, c = q.popleft()
        if (r, c) == goal:
            path = []
            cur: tuple[int, int] | None = goal
            while cur is not None:
                path.append(cur)
                cur = parent[cur]
            path.reverse()
            return path
        for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nr, nc = r + dr, c + dc
            if 0 <= nr < rows and 0 <= nc < cols and (nr, nc) not in walls and (nr, nc) not in parent:
                parent[(nr, nc)] = (r, c)
                q.append((nr, nc))
    return None


def _dir_zh(a: tuple[int, int], b: tuple[int, int]) -> str:
    dr, dc = b[0] - a[0], b[1] - a[1]
    if dr == -1:
        return "上"
    if dr == 1:
        return "下"
    if dc == -1:
        return "左"
    return "右"


def _build_maze(rng: random.Random) -> tuple[Image.Image, list[dict[str, Any]], dict[str, Any]]:
    img = Image.new("RGB", (WIDTH, HEIGHT), "#1e293b")
    d = ImageDraw.Draw(img)
    objects: dict[str, tuple[int, int, int, int]] = {}
    text_boxes: list[tuple[int, int, int, int]] = []

    rows, cols = 7, 11
    tile = 76
    ox = (WIDTH - cols * tile) // 2
    oy = 112
    key_color_name = rng.choice(["黄", "蓝", "绿"])
    steps_left = rng.randint(15, 35)
    lives = rng.randint(1, 3)

    # Outer frame background.
    d.rectangle((ox - 6, oy - 6, ox + cols * tile + 6, oy + rows * tile + 6), fill="#0f172a")

    # Place guaranteed-solvable walls avoiding player, key, exit, and traps.
    start = (rng.choice([0, 1, 2, 3, 4, 5, 6]), 0)
    goal = (rng.choice([0, 1, 2, 3, 4, 5, 6]), cols - 1)
    key_pos = (rng.choice([0, 1, 2, 3, 4, 5, 6]), rng.randint(3, 6))

    walls: set[tuple[int, int]] = set()
    # Add random interior walls while keeping paths open.
    candidates = [
        (r, c)
        for r in range(rows)
        for c in range(1, cols - 1)
        if (r, c) not in (start, goal, key_pos)
    ]
    rng.shuffle(candidates)
    for cell in candidates:
        if len(walls) >= 14:
            break
        walls.add(cell)
        if _bfs_maze(rows, cols, walls, start, key_pos) is None or _bfs_maze(rows, cols, walls, key_pos, goal) is None:
            walls.remove(cell)

    traps: list[tuple[int, int]] = []
    trap_cands = [
        (r, c)
        for r in range(rows)
        for c in range(1, cols - 1)
        if (r, c) not in walls and (r, c) not in (start, goal, key_pos)
    ]
    rng.shuffle(trap_cands)
    for cell in trap_cands:
        if len(traps) >= 2:
            break
        if _bfs_maze(rows, cols, walls | set(traps) | {cell}, start, key_pos) is not None and _bfs_maze(
            rows, cols, walls | set(traps) | {cell}, key_pos, goal
        ) is not None:
            traps.append(cell)

    path_to_key = _bfs_maze(rows, cols, walls | set(traps), start, key_pos)
    assert path_to_key is not None and len(path_to_key) >= 2
    first_dir = _dir_zh(path_to_key[0], path_to_key[1])
    path_key_to_goal = _bfs_maze(rows, cols, walls | set(traps), key_pos, goal)
    assert path_key_to_goal is not None
    dist_to_key = len(path_to_key) - 1
    total_steps = dist_to_key + len(path_key_to_goal) - 1

    # Draw tiles.
    for r in range(rows):
        for c in range(cols):
            x0, y0 = ox + c * tile, oy + r * tile
            x1, y1 = x0 + tile - 1, y0 + tile - 1
            if (r, c) in walls:
                d.rectangle((x0, y0, x1, y1), fill="#475569", outline="#334155")
                d.rectangle((x0 + 8, y0 + 8, x1 - 8, y1 - 8), fill="#64748b")
            else:
                d.rectangle((x0, y0, x1, y1), fill="#cbd5e1", outline="#94a3b8")

    # Draw traps.
    for idx, (r, c) in enumerate(traps):
        x0, y0 = ox + c * tile, oy + r * tile
        box = (x0 + 14, y0 + 14, x0 + tile - 14, y0 + tile - 14)
        d.line((box[0], box[1], box[2], box[3]), fill="#dc2626", width=7)
        d.line((box[0], box[3], box[2], box[1]), fill="#dc2626", width=7)
        objects[f"trap_{idx}"] = box

    # Draw key.
    kr, kc = key_pos
    kx0, ky0 = ox + kc * tile, oy + kr * tile
    kcol = COLOR_MAP[key_color_name]
    d.ellipse((kx0 + 12, ky0 + 26, kx0 + 36, ky0 + 50), outline=kcol, width=5)
    d.line((kx0 + 36, ky0 + 38, kx0 + 64, ky0 + 38), fill=kcol, width=5)
    d.line((kx0 + 54, ky0 + 38, kx0 + 54, ky0 + 49), fill=kcol, width=5)
    objects["key"] = (kx0 + 12, ky0 + 26, kx0 + 64, ky0 + 50)

    # Draw exit gate.
    gr, gc = goal
    gx0, gy0 = ox + gc * tile, oy + gr * tile
    d.rectangle((gx0 + 12, gy0 + 10, gx0 + tile - 12, gy0 + tile - 10), fill=kcol, outline="#111827", width=3)
    d.ellipse((gx0 + tile // 2 - 5, gy0 + tile // 2 - 5, gx0 + tile // 2 + 5, gy0 + tile // 2 + 5), fill="#111827")
    objects["goal"] = (gx0 + 12, gy0 + 10, gx0 + tile - 12, gy0 + tile - 10)

    # Draw player.
    sr, sc = start
    sx0, sy0 = ox + sc * tile, oy + sr * tile
    d.ellipse((sx0 + 16, sy0 + 16, sx0 + tile - 16, sy0 + tile - 16), fill="#2563eb", outline="#f8fafc", width=3)
    objects["player"] = (sx0 + 16, sy0 + 16, sx0 + tile - 16, sy0 + tile - 16)

    # Top HUD.
    d.rectangle((0, 0, WIDTH, 86), fill="#0f172a")
    _track_text(d, text_boxes, (36, 43), f"剩余步数：{steps_left}", fill="#f8fafc", font=load_font(24), anchor="lm")
    _track_text(d, text_boxes, (300, 43), f"生命：{lives}", fill="#f87171", font=load_font(24), anchor="lm")
    _track_text(
        d,
        text_boxes,
        (760, 43),
        f"任务：先拿{key_color_name}色钥匙，再到出口",
        fill="#fbbf24",
        font=load_font(24),
        anchor="mm",
    )

    can_finish = "能" if steps_left >= total_steps else "不能"
    questions = [
        _q("迷宫上方显示的剩余步数是多少？", rf"\b{steps_left}\b", "数值", f"{steps_left}"),
        _q("玩家还剩几条生命？", rf"\b{lives}\b", "数值", f"{lives}"),
        _q("迷宫里有几个红色叉号陷阱？", rf"\b{len(traps)}\b", "数值", f"{len(traps)}"),
        _q("出口门是什么颜色？", rf"{key_color_name}", "位置", key_color_name),
        _q("迷宫里需要避开的危险标记是什么？", r"叉|陷阱|红", "危险", "红色叉号陷阱"),
        _q("当前的任务目标是什么？", rf"钥匙.*出口|先拿.*{key_color_name}", "目标", f"先拿{key_color_name}色钥匙再到出口"),
        _q(
            f"避开墙壁和陷阱前往{key_color_name}色钥匙，第一步应该往哪个方向走？",
            rf"{first_dir}",
            "下一步",
            first_dir,
            reasoning=True,
        ),
        _q(
            f"已知先拿钥匙再到出口最短需要 {total_steps} 步，当前剩余步数够不够完成？回答“能”或“不能”。",
            rf"{can_finish}",
            "下一步",
            can_finish,
            reasoning=True,
        ),
        _q("画面里有没有盾牌道具？没有就回答“没有”。", r"没有|无|不存在", "不存在", "没有"),
    ]
    meta = {
        "kind": "maze",
        "steps_left": steps_left,
        "lives": lives,
        "traps": len(traps),
        "first_dir": first_dir,
        "total_steps": total_steps,
        "objects": objects,
        "text_boxes": text_boxes,
    }
    return img, questions, meta


def _build_rpg_battle(rng: random.Random) -> tuple[Image.Image, list[dict[str, Any]], dict[str, Any]]:
    img = Image.new("RGB", (WIDTH, HEIGHT), "#1f2937")
    d = ImageDraw.Draw(img)
    objects: dict[str, tuple[int, int, int, int]] = {}
    text_boxes: list[tuple[int, int, int, int]] = []

    elements = [("火", "#ef4444"), ("冰", "#38bdf8"), ("雷", "#facc15")]
    weak_name, weak_col = rng.choice(elements)
    hero_hp = rng.randint(40, 120)
    hero_max_hp = 120
    hero_mp = rng.randint(10, 50)
    enemy_hp = rng.randint(35, 110)
    enemy_atk = rng.randint(12, 28)
    turn = rng.randint(1, 9)

    # Arena floor.
    d.rectangle((0, 380, WIDTH, 500), fill="#374151")
    d.rectangle((0, 500, WIDTH, HEIGHT), fill="#111827")

    # Hero panel (left).
    d.rectangle((140, 210, 340, 420), fill="#2563eb", outline="#e2e8f0", width=3)
    d.ellipse((195, 130, 285, 210), fill="#fde68a", outline="#e2e8f0", width=2)
    objects["hero"] = (140, 130, 340, 420)
    _track_text(d, text_boxes, (240, 96), f"勇者 HP:{hero_hp}/{hero_max_hp}", fill="#86efac", font=load_font(22), anchor="mm")
    _track_text(d, text_boxes, (240, 450), f"MP: {hero_mp}", fill="#60a5fa", font=load_font(24), anchor="mm")

    # Enemy figure (right).
    d.ellipse((870, 160, 1110, 400), fill=weak_col, outline="#f8fafc", width=3)
    d.ellipse((930, 235, 960, 265), fill="#0f172a")
    d.ellipse((1020, 235, 1050, 265), fill="#0f172a")
    objects["enemy"] = (870, 160, 1110, 400)
    _track_text(d, text_boxes, (990, 96), f"守卫 HP:{enemy_hp}", fill="#fca5a5", font=load_font(24), anchor="mm")
    _track_text(d, text_boxes, (990, 130), f"弱点：{weak_name}（伤害翻倍）  攻击:{enemy_atk}", fill="#fde047", font=load_font(20), anchor="mm")

    # Top title.
    _track_text(d, text_boxes, (640, 40), f"第 {turn} 回合：击败守卫", fill="#f8fafc", font=load_font(26), anchor="mm")

    # Three skill buttons matching the three elements.
    skills = []
    for idx, (ename, ecol) in enumerate(elements):
        cost = rng.choice([10, 20, 30])
        base_dmg = rng.randint(25, 45)
        eff_dmg = base_dmg * 2 if ename == weak_name else base_dmg
        bx0 = 110 + idx * 365
        by0 = 540
        bx1 = bx0 + 320
        by1 = 665
        d.rectangle((bx0, by0, bx1, by1), fill="#1e293b", outline=ecol, width=4)
        _track_text(d, text_boxes, ((bx0 + bx1) / 2, by0 + 38), f"{ename}系技能", fill=ecol, font=load_font(24), anchor="mm")
        _track_text(d, text_boxes, ((bx0 + bx1) / 2, by0 + 82), f"基础伤害 {base_dmg} | 耗蓝 {cost}", fill="#f8fafc", font=load_font(19), anchor="mm")
        objects[f"skill_{idx}"] = (bx0, by0, bx1, by1)
        skills.append({"name": ename, "cost": cost, "base": base_dmg, "eff": eff_dmg})

    affordable = [s for s in skills if s["cost"] <= hero_mp]
    best_skill = max(affordable, key=lambda s: s["eff"]) if affordable else None
    one_shot = "能" if (best_skill is not None and best_skill["eff"] >= enemy_hp) else "不能"
    best_name = best_skill["name"] if best_skill is not None else "没有"

    questions = [
        _q("现在是第几回合？", rf"\b{turn}\b", "数值", f"{turn}"),
        _q("勇者当前有多少 MP？", rf"\b{hero_mp}\b", "数值", f"{hero_mp}"),
        _q("右边守卫当前有多少 HP？", rf"\b{enemy_hp}\b", "数值", f"{enemy_hp}"),
        _q("右边守卫的弱点属性是什么？", rf"{weak_name}", "目标", weak_name),
        _q("守卫每次攻击会造成多少点危险伤害？", rf"\b{enemy_atk}\b", "危险", f"{enemy_atk}"),
        _q("勇者在画面的左边还是右边？", r"左", "位置", "左"),
        _q(
            "综合当前 MP 和弱点翻倍，哪一个可用的属性技能伤害最高？",
            rf"{best_name}",
            "下一步",
            best_name,
            reasoning=True,
        ),
        _q(
            "用当前可用技能中伤害最高的那个，这一回合能不能直接击败守卫？回答“能”或“不能”。",
            rf"{one_shot}",
            "下一步",
            one_shot,
            reasoning=True,
        ),
        _q("画面里有没有恢复药水按钮？没有就回答“没有”。", r"没有|无|不存在", "不存在", "没有"),
    ]
    meta = {
        "kind": "rpg_battle",
        "turn": turn,
        "hero_mp": hero_mp,
        "enemy_hp": enemy_hp,
        "enemy_atk": enemy_atk,
        "weak": weak_name,
        "best_skill": best_name,
        "one_shot": one_shot,
        "objects": objects,
        "text_boxes": text_boxes,
    }
    return img, questions, meta


def _build_card_battle(rng: random.Random) -> tuple[Image.Image, list[dict[str, Any]], dict[str, Any]]:
    img = Image.new("RGB", (WIDTH, HEIGHT), "#14532d")
    d = ImageDraw.Draw(img)
    objects: dict[str, tuple[int, int, int, int]] = {}
    text_boxes: list[tuple[int, int, int, int]] = []

    mana = rng.randint(2, 5)
    max_mana = 5
    player_hp = rng.randint(20, 60)
    enemy_hp = rng.randint(15, 55)
    enemy_intent = rng.randint(6, 18)

    # Top bar & actors.
    d.rectangle((0, 0, WIDTH, 68), fill="#052e16")
    _track_text(d, text_boxes, (40, 34), f"玩家生命：{player_hp}", fill="#86efac", font=load_font(22), anchor="lm")
    _track_text(d, text_boxes, (340, 34), f"能量：{mana}/{max_mana}", fill="#38bdf8", font=load_font(22), anchor="lm")
    _track_text(d, text_boxes, (680, 34), f"敌方生命：{enemy_hp}", fill="#fca5a5", font=load_font(22), anchor="lm")
    _track_text(d, text_boxes, (1010, 34), f"敌方预告攻击：{enemy_intent}", fill="#fde047", font=load_font(22), anchor="lm")

    # Enemy box in upper center.
    d.rectangle((500, 120, 780, 310), fill="#7f1d1d", outline="#fef2f2", width=3)
    _track_text(d, text_boxes, (640, 195), "虚构石像", fill="#f8fafc", font=load_font(26), anchor="mm")
    _track_text(d, text_boxes, (640, 250), f"HP {enemy_hp} | 即将攻击 {enemy_intent}", fill="#fde047", font=load_font(18), anchor="mm")
    objects["enemy"] = (500, 120, 780, 310)

    # 4 cards in hand.
    card_specs = [
        ("重击", "攻击", rng.randint(10, 22), rng.randint(1, 3), "#dc2626"),
        ("护盾", "防御", rng.randint(6, 16), rng.randint(1, 2), "#2563eb"),
        ("飞刃", "攻击", rng.randint(5, 12), rng.randint(0, 2), "#ea580c"),
        ("冥想", "回血", rng.randint(5, 14), rng.randint(2, 4), "#16a34a"),
    ]
    cards = []
    for i, (name, ctype, val, cost, col) in enumerate(card_specs):
        x0 = 110 + i * 275
        y0 = 370
        x1 = x0 + 225
        y1 = 675
        d.rectangle((x0, y0, x1, y1), fill="#f8fafc", outline=col, width=5)
        d.ellipse((x0 + 14, y0 + 14, x0 + 62, y0 + 62), fill="#0284c7")
        _track_text(d, text_boxes, (x0 + 38, y0 + 38), str(cost), fill="white", font=load_font(24), anchor="mm")
        _track_text(d, text_boxes, ((x0 + x1) / 2, y0 + 120), name, fill="#0f172a", font=load_font(28), anchor="mm")
        _track_text(d, text_boxes, ((x0 + x1) / 2, y0 + 185), f"类型：{ctype}", fill=col, font=load_font(20), anchor="mm")
        _track_text(d, text_boxes, ((x0 + x1) / 2, y0 + 238), f"数值：{val}", fill="#0f172a", font=load_font(24), anchor="mm")
        objects[f"card_{i}"] = (x0, y0, x1, y1)
        cards.append({"name": name, "type": ctype, "val": val, "cost": cost})

    playable = [c for c in cards if c["cost"] <= mana]
    shield_card = cards[1]
    can_full_block = "能" if (shield_card["cost"] <= mana and shield_card["val"] >= enemy_intent) else "不能"
    playable_attacks = [c for c in playable if c["type"] == "攻击"]
    best_atk = max(playable_attacks, key=lambda c: c["val"])["name"] if playable_attacks else "没有"

    questions = [
        _q("玩家当前有多少点能量？", rf"\b{mana}\b", "数值", f"{mana}"),
        _q("敌方这一回合预告攻击多少点伤害？", rf"\b{enemy_intent}\b", "危险", f"{enemy_intent}"),
        _q("敌方当前的生命值是多少？", rf"\b{enemy_hp}\b", "数值", f"{enemy_hp}"),
        _q("手牌里一共有几张牌？", r"\b4\b", "数值", "4"),
        _q("标着“护盾”的牌在第几张（从左到右数）？", r"\b2\b|第二", "位置", "第 2 张"),
        _q("当前目标是什么？", r"击败|敌|石像|挡", "目标", "击败虚构石像"),
        _q(
            "按当前能量，有几张手牌可以打出？",
            rf"\b{len(playable)}\b",
            "下一步",
            f"{len(playable)}",
            reasoning=True,
        ),
        _q(
            "按当前能量，打出“护盾”牌能不能完全挡下敌方的预告攻击？回答“能”或“不能”。",
            rf"{can_full_block}",
            "下一步",
            can_full_block,
            reasoning=True,
        ),
        _q(
            "当前能量够打出的攻击牌中，哪一张伤害最高？",
            rf"{best_atk}",
            "下一步",
            best_atk,
            reasoning=True,
        ),
        _q("画面里有没有“传送门”卡牌？没有就回答“没有”。", r"没有|无|不存在", "不存在", "没有"),
    ]
    meta = {
        "kind": "card_battle",
        "mana": mana,
        "enemy_intent": enemy_intent,
        "playable_count": len(playable),
        "can_full_block": can_full_block,
        "best_atk": best_atk,
        "objects": objects,
        "text_boxes": text_boxes,
    }
    return img, questions, meta


def _build_tower_defense(rng: random.Random) -> tuple[Image.Image, list[dict[str, Any]], dict[str, Any]]:
    img = Image.new("RGB", (WIDTH, HEIGHT), "#3f6212")
    d = ImageDraw.Draw(img)
    objects: dict[str, tuple[int, int, int, int]] = {}
    text_boxes: list[tuple[int, int, int, int]] = []

    gold = rng.randint(40, 140)
    base_hp = rng.randint(5, 20)
    wave = rng.randint(1, 8)
    arrow_cost, ice_cost, cannon_cost = 50, 80, 110

    # Top HUD bar.
    d.rectangle((0, 0, WIDTH, 78), fill="#14532d")
    _track_text(d, text_boxes, (36, 39), f"金币：{gold}", fill="#fde047", font=load_font(24), anchor="lm")
    _track_text(d, text_boxes, (260, 39), f"基地生命：{base_hp}", fill="#fca5a5", font=load_font(24), anchor="lm")
    _track_text(d, text_boxes, (520, 39), f"第 {wave} 波", fill="#f8fafc", font=load_font(24), anchor="lm")
    _track_text(
        d,
        text_boxes,
        (930, 39),
        f"造价：箭塔{arrow_cost}  冰塔{ice_cost}  炮塔{cannon_cost}",
        fill="#e2e8f0",
        font=load_font(20),
        anchor="mm",
    )

    # Straight horizontal road from left spawn to right base.
    road_y0, road_y1 = 300, 420
    d.rectangle((60, road_y0, 1120, road_y1), fill="#d6d3d1")
    objects["road"] = (60, road_y0, 1120, road_y1)
    # Base on right.
    d.rectangle((1120, 260, 1236, 460), fill="#1d4ed8", outline="#f8fafc", width=4)
    _track_text(d, text_boxes, (1178, 360), "基地", fill="white", font=load_font(26), anchor="mm")
    objects["base"] = (1120, 260, 1236, 460)

    # Place 2-3 towers above/below road.
    tower_slots = [(220, 180), (540, 180), (860, 520)]
    tower_names = ["箭塔", "冰塔", "炮塔"]
    tower_colors = ["#0284c7", "#06b6d4", "#dc2626"]
    n_towers = rng.randint(2, 3)
    for i in range(n_towers):
        tx, ty = tower_slots[i]
        d.rectangle((tx, ty, tx + 96, ty + 84), fill=tower_colors[i], outline="#f8fafc", width=3)
        _track_text(d, text_boxes, (tx + 48, ty + 42), tower_names[i], fill="white", font=load_font(20), anchor="mm")
        objects[f"tower_{i}"] = (tx, ty, tx + 96, ty + 84)

    # Place 3-5 monsters along the road, non-overlapping.
    n_monsters = rng.randint(3, 5)
    xs = sorted(rng.sample(range(140, 1020, 110), n_monsters))
    for i, mx in enumerate(xs):
        d.ellipse((mx, 330, mx + 60, 390), fill="#7e22ce", outline="#fef08a", width=3)
        _track_text(d, text_boxes, (mx + 30, 360), str(i + 1), fill="white", font=load_font(20), anchor="mm")
        objects[f"monster_{i}"] = (mx, 330, mx + 60, 390)

    # How many tower types are affordable with current gold.
    affordable_towers = [
        name for name, cost in (("箭塔", arrow_cost), ("冰塔", ice_cost), ("炮塔", cannon_cost)) if gold >= cost
    ]
    can_buy_count = len(affordable_towers)
    hp_if_all_leak = max(0, base_hp - n_monsters)

    questions = [
        _q("玩家当前有多少金币？", rf"\b{gold}\b", "数值", f"{gold}"),
        _q("基地当前还剩多少生命值？", rf"\b{base_hp}\b", "数值", f"{base_hp}"),
        _q("现在是第几波进攻？", rf"\b{wave}\b", "数值", f"{wave}"),
        _q("道路上总共有几只紫色怪物？", rf"\b{n_monsters}\b", "数值", f"{n_monsters}"),
        _q("场上已经建造了几座防御塔？", rf"\b{n_towers}\b", "数值", f"{n_towers}"),
        _q("蓝色的“基地”在画面的左边还是右边？", r"右", "位置", "右"),
        _q("守卫游戏的目标是什么？", r"基地|怪物|防守", "目标", "保护基地"),
        _q(
            "按当前金币和上方造价，几种防御塔里能买得起几种？",
            rf"\b{can_buy_count}\b",
            "下一步",
            f"{can_buy_count}",
            reasoning=True,
        ),
        _q(
            "如果道路上这些怪物每只扣 1 点生命且全部冲进基地，基地生命还剩多少（最低 0）？",
            rf"\b{hp_if_all_leak}\b",
            "危险",
            f"{hp_if_all_leak}",
            reasoning=True,
        ),
        _q("画面里有没有飞行敌人？没有就回答“没有”。", r"没有|无|不存在", "不存在", "没有"),
    ]
    meta = {
        "kind": "tower_defense",
        "gold": gold,
        "base_hp": base_hp,
        "wave": wave,
        "monsters": n_monsters,
        "towers": n_towers,
        "can_buy_count": can_buy_count,
        "hp_if_all_leak": hp_if_all_leak,
        "objects": objects,
        "text_boxes": text_boxes,
    }
    return img, questions, meta


def _build_shop_inventory(rng: random.Random) -> tuple[Image.Image, list[dict[str, Any]], dict[str, Any]]:
    img = Image.new("RGB", (WIDTH, HEIGHT), "#0f172a")
    d = ImageDraw.Draw(img)
    objects: dict[str, tuple[int, int, int, int]] = {}
    text_boxes: list[tuple[int, int, int, int]] = []

    gold = rng.randint(30, 150)
    capacity = 10
    inv_items = [
        ("木棒", rng.randint(1, 3)),
        ("面包", rng.randint(1, 4)),
        ("绳索", rng.randint(0, 2)),
    ]
    inv_items = [(n, q) for n, q in inv_items if q > 0]
    used_slots = sum(q for _, q in inv_items)
    used_slots = min(used_slots, capacity)
    free_slots = capacity - used_slots

    shop_items = [
        ("药草", rng.randint(15, 35), "#16a34a"),
        ("短剑", rng.randint(55, 85), "#2563eb"),
        ("皮甲", rng.randint(90, 130), "#ea580c"),
        ("宝石", rng.randint(140, 200), "#7c3aed"),
    ]

    # Header bar.
    d.rectangle((0, 0, WIDTH, 80), fill="#1e293b")
    _track_text(d, text_boxes, (40, 40), f"背包与商店", fill="#f8fafc", font=load_font(28), anchor="lm")
    _track_text(d, text_boxes, (680, 40), f"金币：{gold}", fill="#fde047", font=load_font(26), anchor="mm")
    _track_text(d, text_boxes, (1080, 40), f"背包容量：{used_slots}/{capacity}", fill="#38bdf8", font=load_font(24), anchor="mm")

    # Left panel: Inventory.
    d.rectangle((48, 112, 608, 672), fill="#1e293b", outline="#475569", width=3)
    _track_text(d, text_boxes, (328, 152), "背包", fill="#e2e8f0", font=load_font(26), anchor="mm")
    objects["inventory_panel"] = (48, 112, 608, 672)
    for i, (name, qty) in enumerate(inv_items):
        y0 = 200 + i * 116
        d.rectangle((84, y0, 572, y0 + 88), fill="#334155", outline="#64748b", width=2)
        _track_text(d, text_boxes, (124, y0 + 44), f"{name}", fill="#f8fafc", font=load_font(24), anchor="lm")
        _track_text(d, text_boxes, (528, y0 + 44), f"x {qty}", fill="#86efac", font=load_font(24), anchor="rm")
        objects[f"inv_{i}"] = (84, y0, 572, y0 + 88)

    # Right panel: Shop.
    d.rectangle((672, 112, 1232, 672), fill="#1e293b", outline="#475569", width=3)
    _track_text(d, text_boxes, (952, 152), "商店", fill="#e2e8f0", font=load_font(26), anchor="mm")
    objects["shop_panel"] = (672, 112, 1232, 672)
    for i, (name, price, col) in enumerate(shop_items):
        y0 = 200 + i * 110
        d.rectangle((708, y0, 1196, y0 + 84), fill="#334155", outline=col, width=3)
        _track_text(d, text_boxes, (744, y0 + 42), name, fill="#f8fafc", font=load_font(24), anchor="lm")
        _track_text(d, text_boxes, (1160, y0 + 42), f"{price} 金币", fill="#fde047", font=load_font(24), anchor="rm")
        objects[f"shop_{i}"] = (708, y0, 1196, y0 + 84)

    most_exp = max(shop_items, key=lambda x: x[1])
    affordable_names = [n for n, p, _ in shop_items if p <= gold]
    herb_price = shop_items[0][1]
    gold_after_herb = gold - herb_price if gold >= herb_price else gold

    questions = [
        _q("玩家现在有多少金币？", rf"\b{gold}\b", "数值", f"{gold}"),
        _q("背包总容量是多少？", rf"\b{capacity}\b", "数值", f"{capacity}"),
        _q("背包区域在画面的左边还是右边？", r"左", "位置", "左"),
        _q("商店里最贵的商品是什么？", rf"{most_exp[0]}", "目标", most_exp[0]),
        _q("商店里“药草”卖多少金币？", rf"\b{herb_price}\b", "数值", f"{herb_price}"),
        _q("按当前金币，商店里一共买得起几件不同的商品？", rf"\b{len(affordable_names)}\b", "下一步", f"{len(affordable_names)}", reasoning=True),
        _q("背包还能再放几件物品？", rf"\b{free_slots}\b", "数值", f"{free_slots}", reasoning=True),
        _q(
            "如果买一株“药草”（金币够才买，不够则不买），买完后玩家还剩多少金币？",
            rf"\b{gold_after_herb}\b",
            "下一步",
            f"{gold_after_herb}",
            reasoning=True,
        ),
        _q("画面里有没有“钓鱼竿”？没有就回答“没有”。", r"没有|无|不存在", "不存在", "没有"),
    ]
    meta = {
        "kind": "shop_inventory",
        "gold": gold,
        "free_slots": free_slots,
        "most_expensive": most_exp[0],
        "affordable_count": len(affordable_names),
        "gold_after_herb": gold_after_herb,
        "objects": objects,
        "text_boxes": text_boxes,
    }
    return img, questions, meta


_BUILDERS = {
    "platformer": _build_platformer,
    "maze": _build_maze,
    "rpg_battle": _build_rpg_battle,
    "card_battle": _build_card_battle,
    "tower_defense": _build_tower_defense,
    "shop_inventory": _build_shop_inventory,
}


def scene_with_data(kind: str, seed: int) -> tuple[Image.Image, list[dict[str, Any]], dict[str, Any]]:
    """Build a scene image, QA list, and structured ground-truth metadata for tests."""
    if kind not in _BUILDERS:
        raise ValueError(f"Unknown scene kind: {kind!r}. Valid kinds: {KINDS}")
    rng = random.Random(f"{kind}:{seed}")
    return _BUILDERS[kind](rng)


def scene(kind: str, seed: int) -> tuple[Image.Image, list[dict[str, Any]]]:
    """Return ``(PIL.Image 1280x720, questions)`` for the given scene ``kind`` and ``seed``."""
    img, questions, _ = scene_with_data(kind, seed)
    return img, questions


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="生成虚构游戏测试画面与问答（不调用模型）")
    ap.add_argument("--save", type=Path, required=True, help="图片输出目录")
    ap.add_argument("--seed", type=int, default=42, help="随机种子，默认 42")
    args = ap.parse_args(argv)

    args.save.mkdir(parents=True, exist_ok=True)
    for kind in KINDS:
        img, questions = scene(kind, args.seed)
        out_path = args.save / f"{kind}_{args.seed}.png"
        img.save(out_path)
        print(f"已保存：{out_path}（{len(questions)} 题）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
