"""Makes 澪汐: full.vrm / full.glb and bust.vrm / bust.glb, from a CC0 body with bones and faces and from the rules below.

    python tools/avatar/build_lingxi.py --base HairSample_Female.vrm [--bake folder] [--out assets/avatar]

Body, bones and shapes of the face: VRoid sample "HairSample_Female" by pixiv, CC0 (the file says so itself). Everything else, the
clothes, the hair, the eyes and all colours, is made here. What clothes hide is taken out of the body. With --bake the depth that
bake_occlusion.py found in Blender is laid over the colours.
"""

from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy.ndimage import gaussian_filter

sys.path.insert(0, str(Path(__file__).parent))
import glb  # noqa: E402
from cloth import Sheet, Skin, Torso, curve, lock, normals, soft, unit  # noqa: E402

rgb = lambda h: np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)], float) / 255
WHITE, PALE, SKY, NAVY, NIGHT, INK = map(rgb, ("#fdfcff", "#cfe3fb", "#8dbcf3", "#39457f", "#232c5c", "#4a4f86"))
TURN = np.array([-1, 1, -1.0])            # the base looks the other way
ATLAS = 4096
QUICK = False                              # for trying things: small pictures, hardly packed


# ---------------------------------------------------------------- the base
class Base:
    def __init__(self, path):
        self.doc, self.blob = d, b = glb.read(path)
        meta = d["extensions"]["VRM"]["meta"]
        if meta["licenseName"] != "CC0":
            raise SystemExit(f"the base has to be free: it says {meta['licenseName']}")
        self.nodes = [dict(name=n["name"], move=np.array(n.get("translation", [0, 0, 0]), float) * TURN, parent=-1) for n in d["nodes"]]
        for i, n in enumerate(d["nodes"]):
            for c in n.get("children", []):
                self.nodes[c]["parent"] = i
        self.bones = {h["bone"]: h["node"] for h in d["extensions"]["VRM"]["humanoid"]["humanBones"]}
        self.groups = {g["name"]: g for g in d["extensions"]["VRM"]["blendShapeMaster"]["blendShapeGroups"]}
        self.primitives = []
        for m, mesh in enumerate(d["meshes"]):
            skin = next(n["skin"] for n in d["nodes"] if n.get("mesh") == m)
            joints = np.array(d["skins"][skin]["joints"])
            for p in mesh["primitives"]:
                a = p["attributes"]; A = lambda i: glb.numbers(d, b, i); f = A(p["indices"]).reshape(-1, 3).astype(int)
                used, g = np.unique(f, return_inverse=True)
                self.primitives.append(dict(mesh=mesh["name"], material=d["materials"][p["material"]]["name"], p=A(a["POSITION"])[used] * TURN, n=A(a["NORMAL"])[used] * TURN, uv=A(a["TEXCOORD_0"])[used].astype(float), f=g.reshape(-1, 3),
                                            j=joints[A(a["JOINTS_0"])[used].astype(int)], w=A(a["WEIGHTS_0"])[used].astype(float), morphs=[A(t["POSITION"])[used] * TURN for t in p.get("targets", [])]))
        extra = d["meshes"][0]["primitives"][0].get("extras") or d["meshes"][0].get("extras")
        self.shapes = [n.split("Fcl_")[-1] for n in extra["targetNames"]]

    def world(self, i):
        return self.nodes[i]["move"] + (self.world(self.nodes[i]["parent"]) if self.nodes[i]["parent"] >= 0 else 0)

    def picture(self, name):
        i = next(i for i in self.doc["images"] if i["name"] == name)
        return Image.open(io.BytesIO(glb.view(self.doc, self.blob, i["bufferView"]))).convert("RGBA")


def cuter(p):
    """Rounder and larger eyes, a smaller nose and a softer chin. For the shapes of the face too, so that they still fit."""
    q = np.array(p, float); x, y, z = q.T; side = np.sign(x)
    front = soft(.030, .055, z)
    dx, dy = np.abs(x) - .0375, y - 1.4795
    near = np.exp(-(dx / .034) ** 2 - (dy / .030) ** 2) * front
    q[:, 1] += (dy * .34 + .0010) * near; q[:, 0] += side * dx * .13 * near
    nose = np.exp(-(x / .011) ** 2 - ((y - 1.4545) / .013) ** 2) * soft(.088, .098, z); q[:, 2] -= .0030 * nose
    q[:, 1] += .070 * np.clip(1.4400 - np.maximum(y, 1.385), 0, None) * soft(-.01, .03, z)
    cheek = np.exp(-((y - 1.432) / .018) ** 2) * soft(0, .05, z) * np.clip(np.abs(x) / .03, 0, 1); q[:, 0] += side * .0026 * cheek
    return q


def larger(p, by=.11):
    """A head a little larger than life is what makes a drawn figure look young and friendly. Everything above the collar grows."""
    p = np.array(p, float); k = soft(1.365, 1.430, p[..., 1])[..., None]; return p + k * by * (p - [0, 1.400, -.004])


# ---------------------------------------------------------------- colours
def noise(shape, blur, seed, wrap=True):
    n = gaussian_filter(np.random.default_rng(seed).standard_normal(shape), blur, mode="wrap" if wrap else "nearest"); return n / np.abs(n).max()


def mix(a, b, t):
    t = np.asarray(t, float)[..., None]; return np.asarray(a) * (1 - t) + np.asarray(b) * t


class Paper:
    """One large picture that many sheets share: for each a rectangle, with colour and with what the outfit may dye."""

    def __init__(self, size):
        self.size, self.c, self.m, self.boxes = size, np.ones((size, size, 3)) * .9, np.zeros((size, size, 3)), {}
        self.x = self.y = self.row = 0

    def place(self, name, w, h):
        gap = 8
        if self.x + w + gap > self.size:
            self.x, self.y, self.row = 0, self.y + self.row, 0
        if self.y + h + gap > self.size:
            raise ValueError(f"no room for {name}")
        self.boxes[name] = (self.x + gap // 2, self.y + gap // 2, w, h); self.x += w + gap; self.row = max(self.row, h + gap)
        x, y, w, h = self.boxes[name]; return (x / self.size, y / self.size, (x + w) / self.size, (y + h) / self.size)

    def paint(self, name, colour, main=0, second=0, third=0):
        """colour(u, v) for a grid: u across, v down the sheet, both 0 to 1."""
        x, y, w, h = self.boxes[name]; v, u = np.meshgrid((np.arange(-4, h + 4) + .5) / h, (np.arange(-4, w + 4) + .5) / w, indexing="ij"); s = np.s_[y - 4:y + h + 4, x - 4:x + w + 4]
        self.c[s] = np.clip(colour(np.clip(u, 0, 1), np.clip(v, 0, 1)), 0, 1)
        for k, m in enumerate((main, second, third)):
            self.m[s][..., k] = m(np.clip(u, 0, 1), np.clip(v, 0, 1)) if callable(m) else m

    def png(self, a, size=None):
        im = Image.fromarray((np.clip(a, 0, 1) * 255).round().astype("u1")); size = min(size or self.size, 2048 if QUICK else self.size)
        return png(im.resize((size, size), Image.BILINEAR if QUICK else Image.LANCZOS) if size != self.size else im)


def jpg(raw):
    """Pictures without holes: a tenth of the size, and nobody sees it."""
    f = io.BytesIO(); Image.open(io.BytesIO(raw)).convert("RGB").save(f, "JPEG", quality=93, subsampling=0, optimize=True); return f.getvalue()


def png(im):
    f = io.BytesIO(); im.save(f, "PNG", **(dict(compress_level=1) if QUICK else dict(optimize=True))); return f.getvalue()


def lighter(im, to=(255, 240, 232), mean=(244, 215, 194), keep=.62):
    """Her skin is nearly white; what is drawn in it stays, more softly."""
    a = np.asarray(im, float).copy(); k = a[..., :3] / np.array(mean, float); a[..., :3] = np.array(to) * np.clip(1 + (k - 1) * keep, 0, 1.06); return Image.fromarray(a.clip(0, 255).round().astype("u1"), "RGBA")


def dyed(im, dark, light):
    a = np.asarray(im, float).copy(); k = (a[..., :3].mean(-1) / 255)[..., None]; a[..., :3] = (np.array(dark) * (1 - k) + np.array(light) * k) * 255; return Image.fromarray(a.clip(0, 255).round().astype("u1"), "RGBA")


def eyes():
    """Both irises, where the base has them: 1024 x 512, middles at (252, 246) and (764, 246) of the picture as it is used."""
    big = 4; W, H = 1024 * big, 512 * big; y, x = np.mgrid[0:H, 0:W] / big; out = np.zeros((H, W, 4))
    for cx in (253, 765):
        u, v = (x - cx) / 118, (y - 258) / 133; r = np.hypot(u, v); a = np.arctan2(v, u)
        c = mix(rgb("#4d4c9c"), rgb("#8f93ea"), soft(-.75, .25, v)); c = mix(c, rgb("#d7d3ff"), soft(.15, .95, v) * .85)
        rays = .5 + .5 * np.sin(a * 23 + np.sin(a * 7) * 1.5); c = mix(c, rgb("#c9ccff"), rays * soft(.35, .6, r) * soft(.95, .7, r) * .32)
        c = mix(c, rgb("#fff3cf"), np.exp(-(u / .42) ** 2 - ((v - .56) / .24) ** 2) * .62)                       # a warm glow below
        c = mix(c, rgb("#2b2a63"), soft(.40, .33, np.hypot(u / .92, (v + .02) / 1.08)) * .92)                      # pupil
        c = mix(c, rgb("#6d6fd0"), np.exp(-(u / .22) ** 2 - ((v - .10) / .12) ** 2) * .55)
        c = mix(c, rgb("#35337a"), soft(.80, .97, r) * .88); c = mix(c, rgb("#2d2b68"), soft(-.30, -.95, v) * .62)  # rim, and the shadow of the lid
        alpha = soft(1.0, .975, r); out[..., :3] = np.where(alpha[..., None] > 0, c, out[..., :3]); out[..., 3] = np.maximum(out[..., 3], alpha)
    near = out[..., 3:] > 0; out[..., :3] = np.where(near, out[..., :3], rgb("#35337a"))
    return Image.fromarray((out * 255).round().astype("u1"), "RGBA").resize((1024, 512), Image.LANCZOS)


def glints():
    im = Image.new("RGBA", (4096, 2048), (255, 255, 255, 0)); d = ImageDraw.Draw(im)
    for cx in (253, 765):
        for x, y, rx, ry in ((-34, -52, 27, 33), (36, 44, 13, 15), (20, 66, 6, 7)):
            d.ellipse([(cx + x - rx) * 4, (258 + y - ry) * 4, (cx + x + rx) * 4, (258 + y + ry) * 4], fill=(255, 255, 255, 255))
    return im.resize((1024, 512), Image.LANCZOS)


# ---------------------------------------------------------------- clothes
CHAINS, SKIRT = 12, [1.02, .82, .60, .38, .17]          # how many strings of joints hold the skirt, and at which heights


def skirt_radius(y):
    return np.interp(y, [.14, .30, .55, .80, .95, 1.03, 1.06], [.345, .315, .262, .200, .150, .112, .100])


def around(y, a, k=1.0, more=0.0):
    r = skirt_radius(y) * k + more; return np.stack([np.sin(a) * r, np.broadcast_to(y, a.shape), np.cos(a) * r * .94 + .012], -1)


def clothes(torso, paper, bust):
    sheets = []
    full = np.linspace(-np.pi, np.pi, 145)

    # The blouse: from the round neck over the shoulders down to a loose edge above the waist
    def path(a, n=60):
        s, c = np.abs(np.sin(a)), np.cos(a)
        neck = np.stack([np.sin(a) * .058, 1.352 - .030 * soft(-.1, 1, c) + .002 * s, c * .050 - .012], -1)
        lean = 1.318 - .012 * s - .010 * soft(.2, 1, c)
        top = torso.at(1.262 + .0 * s, a, .010); top[..., 1] = lean - .022; mid = neck * .42 + top * .58; mid[..., 1] = lean + .010 * s
        low = [torso.at(y, a, e + .006 * np.maximum(0, 1 - (y - 1.12) / .1)) for y, e in ((1.262, .010), (1.215, .012), (1.165, .020), (1.128, .030), (1.100, .038))]
        return curve(np.array([neck, mid, *low]), n)
    blouse = np.stack([path(a) for a in full], 1)
    fold = soft(.55, 1, np.linspace(0, 1, 60))[:, None] * (.0042 * np.sin(full * 9 + .6) + .0026 * np.sin(full * 17 + 2)); mid = blouse * [0, 1, 0] + [0, 0, .01]; blouse = blouse + unit(blouse - mid) * fold[..., None]
    box = paper.place("blouse", 1600, 640); shade = noise((640, 1600), (60, 14), 3)
    def white(u, v):
        n = np.sin((u - .5) * 2 * np.pi * 9 + .6) * soft(.5, 1, v); c = mix(WHITE, rgb("#dfe4f8"), np.clip(-n, 0, 1) * .55 + .10 * v); seam = np.exp(-((v - .035) / .010) ** 2); return mix(mix(c, rgb("#9db7ec"), seam), rgb("#c6cff0"), np.exp(-((v - .975) / .012) ** 2) * .6)
    paper.paint("blouse", white); sheets.append(Sheet("OutfitUpper", blouse, box, "cloth", closed=True))

    # The sailor collar lies on the blouse: a V in front, a square behind
    get = lambda i, a: np.stack([np.interp(a, full, blouse[:, :, k][j]) for j, k in ()], -1)
    def on(a, s, lift):
        """A point of the blouse, a: angle, s: how far down (0 to 1)."""
        j = np.clip(s, 0, 1) * 59; j0 = np.minimum(j.astype(int), 58); i = (a + np.pi) / (2 * np.pi) * 144; i0 = np.clip(i.astype(int), 0, 143); u, v = (j - j0)[..., None], (i - i0)[..., None]
        p = (blouse[j0, i0] * (1 - u) + blouse[j0 + 1, i0] * u) * (1 - v) + (blouse[j0, i0 + 1] * (1 - u) + blouse[j0 + 1, i0 + 1] * u) * v
        return p + unit(p - np.array([0, 1.20, 0]) * 1.0) * lift
    a = np.linspace(-np.pi, np.pi, 181); f = np.abs(a)
    inner = np.where(f < .62, .015 + .50 * np.maximum(1 - f / .62, 0) ** 1.15, .012); outer = np.interp(f, [0, .10, .30, .62, 1.0, 1.5, 1.9, 2.3, 2.62, np.pi], [.535, .53, .50, .455, .405, .385, .43, .56, .62, .62])
    rows = np.linspace(0, 1, 13); collar = np.stack([on(a, inner * (1 - t) + outer * t, .0035 + .0075 * np.sin(np.pi * min(t * 1.0, 1)) ** .8) for t in rows])
    box = paper.place("collar", 1600, 300)
    def navy(u, v):
        c = mix(rgb("#3a4788"), rgb("#5465ae"), v ** 1.5 * .8); c = mix(c, NIGHT, np.exp(-(v / .12) ** 2) * .5)
        for at, w in ((.86, .018), (.76, .010)): c = mix(c, rgb("#f3f5ff"), soft(w + .008, w, np.abs(v - at)))
        return c
    paper.paint("collar", navy, main=lambda u, v: 1 - np.maximum(soft(.026, .018, np.abs(v - .86)), soft(.018, .010, np.abs(v - .76)))); sheets.append(Sheet("Collar", collar, box, "cloth", closed=True))

    # Bow: two loops, two long ends, one pearl; where the collar meets
    knot = on(np.array([0.0]), np.array([.545]), .016)[0]; front = np.array([0, 0, 1.0])
    box = paper.place("ribbon", 256, 512); paper.paint("ribbon", lambda u, v: mix(mix(rgb("#6fa6ea"), rgb("#b9d9fb"), soft(.2, 1, v)), rgb("#4d7fd0"), np.abs(u - .5) ** 3 * 4 + .30 * np.exp(-((u - .5) / .05) ** 2) * (1 - v)), second=1)
    for e in (-1, 1):
        q = curve([knot, knot + [e * .024, .011, .006], knot + [e * .058, .006, -.004], knot + [e * .066, -.010, -.010], knot + [e * .036, -.012, .010], knot + [0, -.002, .006]], 26); w = np.interp(np.linspace(0, 1, 26), [0, .35, .55, .8, 1], [.006, .013, .0145, .011, .005])
        d = unit(np.gradient(q, axis=0)); s = unit(np.cross(d, front) * .25 + [0, 1, .0]); loop = np.stack([q - s * w[:, None], q, q + s * w[:, None]], 1); sheets.append(Sheet("Ribbon", loop, box, "cloth", joints="upperChest", v=np.linspace(0, .4, 26)))
        q = curve([knot, knot + [e * .012, -.026, .012], knot + [e * .026, -.074, .026], knot + [e * .038, -.150, .034]], 24); w = np.interp(np.linspace(0, 1, 24), [0, .2, 1], [.005, .009, .0145])
        s = unit(np.array([1, .12 * e, .0])); end = np.stack([q - s * w[:, None], q + front * .0016, q + s * w[:, None]], 1); sheets.append(Sheet("Ribbon", end, box, "cloth", joints=f"ribbon{'RL'[e > 0]}"))
    sheets.append(ball("Pearl", knot + [0, 0, .008], .0085, paper, "upperChest"))

    # Sleeves: wide bells that hang from the elbow
    for e, name in ((1, "L"), (-1, "R")):
        t = np.linspace(0, 1, 44); x = np.interp(t, [0, 1], [.072, .468]); b = np.linspace(0, 2 * np.pi, 73)                          # b = 0 below, half way round above
        up, down, wide = np.interp(x, [.07, .11, .20, .30, .40, .47], [.036, .046, .046, .046, .052, .058]), np.interp(x, [.07, .11, .20, .30, .40, .47], [.046, .058, .078, .108, .150, .182]), np.interp(x, [.07, .11, .20, .30, .40, .47], [.044, .054, .062, .074, .094, .108])
        c, s = np.cos(b), np.sin(b); h = np.where(c[None] > 0, -down[:, None] * c[None], -up[:, None] * c[None]); wavy = soft(.45, 1, t)[:, None]
        y = np.interp(x, [.07, .33, .47], [1.300, 1.297, 1.297])[:, None] + h * (1 + .05 * wavy * np.sin(b * 8 + 1)); z = -.004 + wide[:, None] * s[None] * (1 + .12 * wavy * np.sin(b * 6))
        xs = np.broadcast_to(x[:, None], y.shape) + .012 * wavy * np.sin(b * 9) * wavy + .020 * soft(.3, 1, t)[:, None] * np.maximum(c, 0)
        box = paper.place("sleeve" + name, 1024, 900)
        def bell(u, v, e=e):
            down_ = .5 + .5 * np.cos(u * 2 * np.pi); k = soft(.42, 1.05, v + .10 * down_); c = mix(WHITE, rgb("#a9d0f8"), k); c = mix(c, rgb("#7ea6ee"), soft(.80, 1, v) * .75); c = mix(c, rgb("#cfd6f3"), np.clip(np.sin(u * 2 * np.pi * 8 + 1), 0, 1) ** 3 * .40 * soft(.15, .6, v) * (1 - k * .6)); return mix(c, rgb("#5a7ed2"), soft(.978, .990, v))
        paper.paint("sleeve" + name, bell, second=lambda u, v: soft(.45, .95, v)); p = np.stack([xs * e, y, np.broadcast_to(z, y.shape)], -1); sheets.append(Sheet("Sleeve" + name, p, box, "cloth", joints="sleeve" + name, closed=True, out=e))

    # The sash
    ys = np.linspace(1.128, 1.030, 14); sash = np.stack([torso.at(y, full, .010 + .004 * np.sin(np.pi * i / 13)) for i, y in enumerate(ys)]); box = paper.place("sash", 1600, 200)
    stars = np.random.default_rng(5); dots = [(stars.normal(m, .020), stars.uniform(.18, .92), stars.uniform(.0011, .0030)) for m in (.455, .545) for _ in range(22)]
    def band(u, v):
        c = mix(rgb("#2f3a75"), rgb("#465596"), .5 + .5 * np.sin(v * 9)); c = mix(c, NIGHT, np.abs(v - .5) * .7)
        for x, y, r in dots: c = mix(c, rgb("#ffffff"), soft(r * 1.25, r * .8, np.hypot(u - x, (v - y) * .125)))
        return c
    paper.paint("sash", band, main=.9); sheets.append(Sheet("Sash", sash, box, "cloth", closed=True))
    if bust:
        return sheets

    # The skirt: white in the middle, blue frills below, a navy one over it that opens in front, and a pale one between
    wide = np.linspace(-np.pi, np.pi, 241)
    def layer(name, top, low, k, folds, deep, box, colour, frill=0.0, under=0.0, a=wide, joints="skirt", scallop=0.0, rows=44, **dye):
        v = np.linspace(0, 1, rows); y = top + (low - top) * v; p = []
        for i, t in enumerate(v):
            w = np.sin(a * folds + .8 * np.sin(a * 3)) * deep * t ** 1.2 + np.sin(a * folds * 2.7 + t * 2) * frill * soft(.55, 1, t); edge = scallop * np.abs(np.sin(a * folds * 1.5)) * soft(.8, 1, t)
            p.append(around(np.full_like(a, y[i]) - edge, a, k + w - under * soft(.62, .30, t)))
        paper.place(name, *box); paper.paint(name, colour, **dye); sheets.append(Sheet(name, np.stack(p), tuple(q / paper.size for q in (paper.boxes[name][0], paper.boxes[name][1], paper.boxes[name][0] + box[0], paper.boxes[name][1] + box[1])), "cloth", joints=joints, closed=np.isclose(a[-1] - a[0], 2 * np.pi)))
    crease = lambda u, f, d: np.clip(-np.sin((u - .5) * 2 * np.pi * f + .8 * np.sin((u - .5) * 6 * np.pi)), 0, 1) * d
    bubbles = [(stars.uniform(.02, .98), stars.uniform(.70, .93), stars.uniform(.004, .010)) for _ in range(46)]
    def front_(u, v):
        c = mix(WHITE, rgb("#f3ecff"), soft(.45, .85, v)); c = mix(c, rgb("#c9d3f5"), crease(u, 11, .62) * soft(.02, .4, v)); c = mix(c, rgb("#cfdcfa"), soft(.86, 1, v) * .6)
        for x, y, r in bubbles:
            d = np.hypot(u - x, (v - y) * .62); c = mix(c, rgb("#ffffff"), soft(r, r * .9, d) * .85); c = mix(c, rgb("#b9c6f2"), np.exp(-((d - r) / (r * .16)) ** 2) * .75)
        return mix(c, rgb("#93a9e6"), soft(.985, .994, v))
    layer("OutfitSkirt", 1.055, .215, .985, 11, .050, (2000, 1100), front_, scallop=.012)
    def blue(u, v):
        c = mix(rgb("#8fb4ee"), rgb("#b9dbfb"), soft(.0, .55, v)); c = mix(c, rgb("#7eaaf0"), soft(.55, 1, v) * .8); c = mix(c, rgb("#6d8fe0"), crease(u, 24, .55)); return mix(c, rgb("#4e6fc6"), soft(.955, .975, v))
    layer("Frill", .400, .128, 1.000, 24, .055, (1900, 420), blue, frill=.030, under=.20, scallop=.012, rows=26, second=1)
    b = np.linspace(.52, 2 * np.pi - .52, 201)
    def opening(top, low, start, end, k, folds, deep, frill, scallop, rows=34):
        v = np.linspace(0, 1, rows); p = []
        for t in v:
            o = start + (end - start) * t ** .8; a_ = np.linspace(o, 2 * np.pi - o, 201); w = np.sin(a_ * folds) * deep * t + np.sin(a_ * folds * 2.3 + 1) * frill * soft(.5, 1, t)
            y = top + (low - top) * t - scallop * np.abs(np.sin(np.linspace(0, 1, 201) * np.pi * 26)) * soft(.85, 1, t) + .10 * (np.cos(a_) * .5 + .5) * t * (low < .7)
            p.append(around(y, a_, k + w, .004)); p[-1][:, :] = p[-1]
        return np.stack(p)
    glitter = [(stars.uniform(.01, .99), stars.uniform(.35, .97), stars.uniform(.0008, .0022)) for _ in range(260)]
    def over(u, v):
        c = mix(rgb("#2f3b79"), rgb("#4a5aa6"), soft(.1, .62, v)); c = mix(c, rgb("#8a9fdf"), soft(.60, 1, v) * .85); c = mix(c, NIGHT, np.clip(-np.sin(u * 2 * np.pi * 13), 0, 1) * .45 * (1 - .5 * v))
        for x, y, r in glitter:
            s = np.s_[int(max((y - .02) * c.shape[0], 0)):int((y + .02) * c.shape[0]) + 1, int(max((x - .01) * c.shape[1], 0)):int((x + .01) * c.shape[1]) + 1]; c[s] = mix(c[s], rgb("#ffffff"), soft(r * 1.3, r * .7, np.hypot(u[s] - x, (v[s] - y) * .45)) * .9)
        return mix(c, rgb("#2b3568"), soft(.982, .990, v))
    def pale(u, v):
        c = mix(rgb("#b5c8f4"), rgb("#d3e4fc"), soft(.3, .9, v)); c = mix(c, rgb("#8fa8e6"), np.clip(-np.sin(u * 2 * np.pi * 13), 0, 1) * .55); return mix(c, rgb("#7f9ae0"), soft(.980, .990, v))
    for name, shape, box, colour, dye in (("SkirtPale", opening(1.050, .400, .42, .98, 1.045, 13, .055, .028, .014), (1700, 560), pale, dict(second=1)), ("SkirtNavy", opening(1.058, .560, .34, .80, 1.10, 13, .050, .026, .014), (1700, 560), over, dict(main=1))):
        uv = paper.place(name, *box); paper.paint(name, colour, **dye); sheets.append(Sheet(name, shape, uv, "cloth", joints="skirt"))
    return sheets


def ball(name, at, r, paper, joints, box=None, slot="", part="", squash=(1, 1, 1)):
    v, u = np.meshgrid(np.linspace(0, np.pi, 13), np.linspace(0, 2 * np.pi, 21), indexing="ij"); p = np.asarray(at) + np.stack([np.sin(v) * np.sin(u), np.cos(v), np.sin(v) * np.cos(u)], -1) * r * np.array(squash)
    if "pearl" not in paper.boxes:
        paper.place("pearl", 64, 64); paper.paint("pearl", lambda u, v: mix(rgb("#ffffff"), rgb("#d5dcf6"), v))
    x, y, w, h = paper.boxes["pearl"]; return Sheet(name, p, (x / paper.size, y / paper.size, (x + w) / paper.size, (y + h) / paper.size), "cloth", joints=joints, slot=slot, part=part)


# ---------------------------------------------------------------- hair
HEAD, SKULL = np.array([0, 1.530, .012]), np.array([.0925, .0930, .1060])           # middle and half axes of the head, measured on the base
HAIR = [-168, -146, -124, -102, 102, 124, 146, 168]                                   # where strings of joints hang down, in degrees
FALL = [1.440, 1.310, 1.170, 1.030, .890, .760, .640]


def skull(az, el, lift):
    """A point over the head: az 0 in front, 90 at her left; el 90 on top."""
    a, e = np.radians(az), np.radians(el); d = np.stack([np.sin(a) * np.cos(e), np.sin(e), np.cos(a) * np.cos(e)], -1); return HEAD + d * (SKULL + np.asarray(lift)[..., None])


def back_line(az, y, spread=1.0):
    """How the long hair falls behind her: over the shoulders, then outwards."""
    a = np.radians(az); t = np.clip((1.47 - y) / .83, 0, 1); r = np.interp(t, [0, .10, .22, .5, .8, 1], [.096, .094, .125, .215, .300, .335]) * spread
    x = np.sin(a) * r * np.interp(t, [0, .3, 1], [1, 1.15, 1.50]); z = np.interp(t, [0, .12, .25, .5, 1], [np.cos(a) * .098 + .004, -.062 + np.cos(a) * .02, -.098, -.128, -.165]) + (1 + np.cos(a)) * .05 * t * 0 - .015 * np.abs(np.cos(a)) * t
    return np.stack([x, y, z], -1)


def hair(paper):
    """-> sheets. Strands and tone are painted for every lock by itself."""
    out, r, n = [], np.random.default_rng(11), [0]
    def add(name, path, width, thick, face, joints="head", tip=.8, root=.4, rows=30, length=1.0, end=.0, bend=.10, slot="hair", part="long", dark=0.0):
        key = f"lock{n[0]}"; n[0] += 1; w = int(np.clip(width * 2600, 40, 150)); h = 1000 if rows > 34 else 640; box = paper.place(key, w, h); seed = r.integers(1 << 30)
        g = gaussian_filter(np.random.default_rng(seed).standard_normal((9, w + 8)), (1.6, 1.0), mode="wrap"); g = g / np.abs(g).max(); light = r.uniform(-.035, .035)
        def strands(u, v, w=w, h=h):
            i = np.clip(v * 8, 0, 7.999); i0 = i.astype(int); k = (i - i0); col = np.broadcast_to(np.arange(u.shape[1])[None], u.shape); s = g[i0, col] * (1 - k) + g[i0 + 1, col] * k
            c = mix(rgb("#98a5ee"), rgb("#a9b8f7"), soft(0, .30, v)); c = mix(c, rgb("#b4b6f6"), soft(.30, .75, v)); c = mix(c, rgb("#e6c4f3"), soft(.50, 1.02, v) * end)
            c = mix(c, rgb("#7f89dc"), np.clip(-s, 0, 1) ** 1.3 * .46); c = mix(c, rgb("#d3dbff"), np.clip(s, 0, 1) ** 1.6 * .46); c = mix(c, rgb("#8089dc"), soft(.10, 0, v) * .5 + dark)
            x = np.abs((u * 2) % 1 - .5) * 2; return mix(c, rgb("#7a83d8"), soft(.86, 1.0, x) * .40) + light      # one side of a lock is one half of the picture
        paper.paint(key, strands); out.append(Sheet(name, lock(path, width, thick, face, rows, 10, tip, root, bend), box, "hair", joints=joints, slot=slot, part=part, out=-1, u=np.linspace(0, 1, 11)))
    out_ = lambda p: unit(np.asarray(p) - HEAD * [1, 1, 1])

    # A cap under everything, so that no skin shines through
    az, el = np.meshgrid(np.linspace(-180, 180, 61), np.linspace(90, -24, 26)); low = np.interp(np.abs(az), [0, 40, 62, 85, 110, 180], [34, 30, 14, 4, -22, -26]); el = 90 - (90 - low) * (90 - el) / 114; cap = skull(az, el, .0065)
    box = paper.place("cap", 512, 256); paper.paint("cap", lambda u, v: mix(rgb("#7a84da"), rgb("#8b96e6"), .5 + .5 * np.sin(u * 300) * .4)); out.append(Sheet("HairCap", cap, box, "hair", joints="head", closed=True))

    # The back of the head and long hair. Two layers: the inner one fills, the outer one shows
    for layer, count, lift, width in ((0, 14, .010, .092), (1, 22, .019, .074)):
        for i in range(count):
            q = -176 + 352 * (i + .5) / count; side = 1 if q >= 0 else -1; az = side * (180 - np.abs(q) * .52); az = side * np.clip(np.abs(az), 92, 180) + r.uniform(-2, 2)      # from ear to ear, behind
            if layer == 1 and 100 > np.abs(az): az = side * 100
            up = [skull(az * .97, e, lift + .004) for e in (87, 62, 32, 6)]; wave = r.uniform(0, 6); big = (.030 if layer else .016); down = []
            for j, y in enumerate(np.linspace(1.455, r.uniform(.66, .80) + .10 * (1 - layer) + .06 * np.abs(np.cos(np.radians(az))), 9)):
                t = j / 8; p = back_line(az, y, 1.0 + .06 * layer); s = np.sin(t * 9.5 + wave) * big * (.25 + 1.5 * t); p = p + [np.cos(np.radians(az)) * s * -1 + np.sign(np.sin(np.radians(az))) * abs(s) * .4, 0, (.010 if layer else .0) * -1 + np.cos(t * 6 + wave) * big * .8 * t]; down.append(p)
            path = np.array(up + down); face = np.array([out_(p) for p in up] + [unit([np.sin(np.radians(az)) * .75, 0, -1.0])] * len(down))
            add("HairBack", path, width * r.uniform(.92, 1.12), .013, face, joints=("fall", az), rows=60, tip=.34, end=.95, bend=.16, part="long", dark=0 if layer else .28)
    # The same head with short hair, for whoever likes it better
    for i in range(20):
        q = -176 + 352 * (i + .5) / 20; side = 1 if q >= 0 else -1; az = side * np.clip(180 - np.abs(q) * .55, 88, 180); a = np.radians(az)
        up = [skull(az * .97, e, .016) for e in (87, 62, 32, 6)]; down = [np.array([np.sin(a) * .098 * k, y, np.cos(a) * .104 * k + .008]) for y, k in ((1.452, 1.06), (1.410, 1.06), (1.372, .94))]
        add("HairShort", np.array(up + down), .062, .013, np.array([out_(p) for p in up + down]), rows=34, tip=.40, end=.35, part="short")

    # From the parting over the crown to the sides
    for e in (-1, 1):
        for i, az in enumerate(np.linspace(58, 118, 6)):
            path = [skull(e * az * .6 + 6, 87, .013), skull(e * az * .86, 60, .023), skull(e * az, 34, .025), skull(e * az, 8, .022), skull(e * (az + 3), -14, .017)]; path = np.array(path)
            add("HairSide", path, .046, .012, np.array([out_(p) for p in path]), rows=30, tip=.35, end=0, part="")
    # Locks beside the face: in front of the ears, down to the collar bone, curved inwards
    for e in (-1, 1):
        for i, (az, y1, x1, z1, w) in enumerate(((60, 1.335, .070, .052, .034), (70, 1.300, .086, .040, .036), (80, 1.262, .098, .024, .034))):
            path = np.array([skull(e * az * .55 + 6, 86, .014), skull(e * az * .84, 56, .025), skull(e * az, 26, .027), skull(e * az, 2, .021), [e * (.101 - .004 * i), 1.455, HEAD[2] + .050 - .018 * i], [e * (.096 + .003 * i), 1.395, .058 - .016 * i], [e * x1, y1, z1]])
            add("HairFront", path, w, .012, np.array([out_(p * [1, .3, 1] + [0, HEAD[1] * .7, 0]) for p in path]), joints=("side", e), rows=40, tip=.62, end=.55, part="")
    # The fringe: from a point behind the forehead, a little to her left, down to the brows
    root = 14
    for i, az in enumerate((-58, -47, -37, -27, -18, -9, 0, 9, 24, 34, 45, 57)):
        long_ = np.interp(az, [-58, -40, -10, 9, 24, 40, 58], [-17, -11, -8.5, -7.0, 0, -8, -16]) + r.uniform(-1.3, 1.3); lean = (az - root) * .14
        path = np.array([skull(root + (az - root) * .30, 85, .013), skull(root + (az - root) * .66, 60, .025), skull(az * .97, 36, .030), skull(az + lean * .5, 14, .027), skull(az + lean, long_, .018)])
        add("HairFringe", path, r.uniform(.034, .041), .009, np.array([out_(p) for p in path]), rows=34, tip=.24, root=.26, end=.42, part="", bend=.06)
    for i, az in enumerate((-50, -31, -13, 4, 29, 51)):                                    # thinner ones over it
        lean = (az - root) * .10; path = np.array([skull(root + (az - root) * .20, 77, .016), skull(root + (az - root) * .6, 58, .030), skull(az, 36, .034), skull(az + lean * .6, 18, .030), skull(az + lean * 1.3, np.interp(az, [-50, 0, 29, 51], [-14, -10, -4, -13]), .022)])
        add("HairFringe", path, .015, .007, np.array([out_(p) for p in path]), rows=30, tip=.5, root=.3, end=.45, part="", bend=.0)
    # The one that never lies down
    top = skull(6, 82, .012); path = top + np.array([[0, -.004, 0], [-.014, .030, .004], [-.006, .062, .010], [.028, .078, .012], [.056, .062, .012], [.060, .036, .010]])
    add("HairAhoge", path, .017, .007, np.tile([-.3, .1, 1.0], (6, 1)), joints="ahoge", rows=34, tip=.7, root=.6, end=.2, part="")
    return out


def ornaments(paper):
    """Things in her hair, to choose from: a shell with pearls, or a ribbon."""
    out = []; at = skull(52, 30, .050); n = unit(at - HEAD); x = unit(np.cross([0, 1, 0], n)); y = np.cross(n, x)
    box = paper.place("shell", 256, 256); paper.paint("shell", lambda u, v: mix(mix(rgb("#ffffff"), rgb("#e6e9fb"), v * .5), rgb("#b9c3ee"), np.clip(-np.cos((u - .5) * np.pi * 12), 0, 1) ** 5 * .55 * soft(0, .2, v) + soft(.93, 1, v) * .5))
    s, a = np.meshgrid(np.linspace(.04, 1, 14), np.linspace(-1.25, 1.25, 41), indexing="ij"); ribs = np.cos(a / 1.25 * np.pi * 6); w = .027 * s * (1 + .05 * ribs * s ** 3); q = at + x * (np.sin(a) * w)[..., None] + y * (np.cos(a) * w - .014)[..., None] + n * (.011 * np.sin(s * np.pi * .80) + .0012 * ribs * s)[..., None]
    out.append(Sheet("Shell", q, box, "cloth", joints="head", slot="accessory", part="shell", out=-1))
    for dx, dy, r in ((.030, -.004, .0062), (.036, -.017, .0048), (.030, -.028, .0036), (-.026, -.012, .0046)): out.append(ball("ShellPearl", skull(52 + dx * 500, 30 + dy * 500, .036), r, paper, "head", slot="accessory", part="shell"))
    k = skull(66, 34, .036); m = unit(k - HEAD); x = unit(np.cross([0, 1, 0], m)); y = np.cross(m, x); b = paper.boxes["ribbon"]; box = (b[0] / paper.size, b[1] / paper.size, (b[0] + b[2]) / paper.size, (b[1] + b[3]) / paper.size)
    for e in (-1, 1):
        q = curve([k, k + x * e * .020 + y * .013 + m * .006, k + x * e * .042 + y * .010, k + x * e * .046 - y * .008, k + x * e * .022 - y * .010 + m * .008, k + m * .004], 26); w = np.interp(np.linspace(0, 1, 26), [0, .35, .55, .8, 1], [.005, .013, .015, .011, .005])[:, None]; out.append(Sheet("HairRibbon", np.stack([q - y * w, q, q + y * w], 1), box, "cloth", joints="head", slot="accessory", part="ribbon", v=np.linspace(0, .4, 26)))
        q = curve([k, k + x * e * .008 - y * .024 + m * .004, k + x * e * .020 - y * .062 + m * .002], 18); w = np.interp(np.linspace(0, 1, 18), [0, 1], [.005, .010])[:, None]; out.append(Sheet("HairRibbon", np.stack([q - x * w, q + m * .001, q + x * w], 1), box, "cloth", joints="head", slot="accessory", part="ribbon"))
    out.append(ball("HairRibbonPearl", k + m * .006, .0065, paper, "head", slot="accessory", part="ribbon"))
    return out


def outwards(s):
    """Turns a sheet so that its front is where one looks at it; the baked depth of the back would be black."""
    p, r = s.p, s.p.shape[0]
    if s.material == "hair" and s.name != "HairCap":
        away = p - p[:, :-1].mean(1, keepdims=True)                                  # a lock has its own middle
    elif s.name.startswith("Sleeve"):
        away = p - p[:, :-1].mean(1, keepdims=True)
    elif s.name.startswith(("Pearl", "ShellPearl", "HairRibbonPearl")):
        away = p - p.reshape(-1, 3).mean(0)
    elif s.name == "Ribbon":
        away = np.broadcast_to([0, 0, 1.0], p.shape)
    elif s.name in ("HairCap", "Shell", "HairRibbon"):
        away = p - HEAD
    else:
        away = p * [1, 0, 1] + [0, .15 if s.name in ("OutfitUpper", "Collar") else 0, 0]
    if (s.normals() * away.reshape(-1, 3)).sum(1).mean() < 0:
        s.f = s.f[:, ::-1]
    return s


# ---------------------------------------------------------------- putting it together
class Builder:
    def __init__(self, base, bust):
        self.base, self.bust, self.nodes, self.springs, self.pieces = base, bust, [dict(n) for n in base.nodes], [], []
        # the hair of the sample, and empty nodes that only held its meshes: other programs take the first joint for the root
        gone = {i for i, n in enumerate(self.nodes) if n["name"].startswith(("Hair", "J_Sec", "HairJoint")) or "secondary" in n["name"].lower() or n["name"] in ("Face", "Body")}
        self.alive = [i for i in range(len(self.nodes)) if i not in gone and not any(a in gone for a in self.above(i))]
        self.where = {i: larger(base.world(i)) for i in self.alive}
        self.names = {}
        for i in self.alive:
            self.nodes[i]["move"] = self.where[i] - (self.where[self.nodes[i]["parent"]] if self.nodes[i]["parent"] >= 0 else 0)

    def above(self, i):
        while (i := self.nodes[i]["parent"]) >= 0:
            yield i

    def joint(self, name, parent, at):
        at = larger(at); self.nodes.append(dict(name=name, move=at - self.where[parent], parent=parent)); i = len(self.nodes) - 1
        self.where[i] = at; self.alive.append(i); self.names[name] = i; return i

    def chain(self, name, parent, points, **spring):
        ids = []
        for k, p in enumerate(points):
            ids.append(self.joint(f"{name}_{k}", ids[-1] if ids else parent, p))
        self.springs.append(dict(name=name, joints=ids, **spring)); return ids

    def rig(self):
        B = self.base.bones
        for i, a in enumerate(HAIR):
            self.chain(f"Hair_{i}", B["head"], [back_line(a, y) for y in FALL], stiffness=1.35, drag=.42, gravity=.04, radius=.020, avoid=("chest", "hips"))
        for e, n in ((1, "L"), (-1, "R")):
            self.chain(f"HairSide{n}", B["head"], [[e * .100, 1.462, .050], [e * .098, 1.400, .046], [e * .088, 1.335, .044], [e * .086, 1.270, .040]], stiffness=.9, drag=.45, gravity=.10, radius=.012, avoid=("chest",))
        t = skull(6, 82, .012); self.chain("HairAhoge", B["head"], [t, t + [-.010, .034, .006], t + [.012, .072, .011], t + [.060, .040, .010]], stiffness=1.9, drag=.22, gravity=0, radius=0, avoid=())
        for e, n in ((1, "L"), (-1, "R")):
            self.chain(f"Ribbon{n}", B["upperChest"], self.ribbon[n], stiffness=.7, drag=.4, gravity=.25, radius=.006, avoid=("chest",))
            self.chain(f"Sleeve{n}", B["leftLowerArm" if e > 0 else "rightLowerArm"], [[e * .335, 1.255, -.004], [e * .400, 1.215, -.004], [e * .470, 1.165, -.004]], stiffness=.10, drag=.45, gravity=.90, radius=.012, avoid=("hips", "chest"))
        if not self.bust:
            for i in range(CHAINS):
                a = np.array(2 * np.pi * i / CHAINS); self.chain(f"Skirt_{i}", B["hips"], [around(y, a) for y in SKIRT], stiffness=1.5, drag=.45, gravity=.12, radius=.012, avoid=("legs",))

    def weights(self, sheet, skin):
        """-> joints and weights of every point of a sheet."""
        p, B, N = sheet.points, self.base.bones, self.names; w = np.zeros((len(p), len(self.nodes))); how = sheet.joints
        def along(ids, y, t):
            """Between the joints of a string by height."""
            h = np.array([self.where[i][1] for i in ids]); k = np.clip(np.interp(-y, -h, np.arange(len(ids))), 0, len(ids) - 1.001) if len(ids) > 1 else np.zeros(len(y)); k0 = k.astype(int); f = soft(0, 1, k - k0); np.add.at(w, (np.arange(len(y)), np.array(ids)[k0]), t * (1 - f)); np.add.at(w, (np.arange(len(y)), np.array(ids)[np.minimum(k0 + 1, len(ids) - 1)]), t * f)
        if how is None:
            w[:, :skin.w.shape[1]] = skin.near(p)
        elif how in B:
            w[:, B[how]] = 1
        elif isinstance(how, str) and how.startswith("ribbon"):
            along([N[f"Ribbon{how[-1]}_{k}"] for k in range(3)], p[:, 1], np.ones(len(p)))
        elif isinstance(how, str) and how.startswith("sleeve"):
            e = 1 if how[-1] == "L" else -1; x = p[:, 0] * e; arm, fore = (B[s + n] for s in ("left" if e > 0 else "right",) for n in ("UpperArm", "LowerArm")); body = skin.near(p); k = soft(.135, .085, x)          # at the shoulder it moves with the blouse
            bend = soft(.270, .375, x); low = soft(1.300, 1.235, p[:, 1]) * soft(.285, .40, x)
            w[:, :skin.w.shape[1]] += body * k[:, None]; w[:, arm] += (1 - k) * (1 - bend) * (1 - low); w[:, fore] += (1 - k) * bend * (1 - low); s = soft(.36, .45, x); w[:, N[f"Sleeve{how[-1]}_0"]] += (1 - k) * low * (1 - s); w[:, N[f"Sleeve{how[-1]}_1"]] += (1 - k) * low * s
        elif how == "skirt":
            a = np.arctan2(p[:, 0], (p[:, 2] - .012) / .94) % (2 * np.pi) / (2 * np.pi) * CHAINS; i = a.astype(int) % CHAINS; f = a - np.floor(a); hold = soft(.93, 1.03, p[:, 1])
            for k in range(CHAINS):
                t = np.where(i == k, 1 - f, 0) + np.where((i + 1) % CHAINS == k, f, 0); along([N[f"Skirt_{k}_{j}"] for j in range(len(SKIRT))], p[:, 1], t * (1 - hold))
            w[:, B["hips"]] += hold * soft(1.075, 1.02, p[:, 1]); w[:, B["spine"]] += hold * (1 - soft(1.075, 1.02, p[:, 1]))
        elif how == "ahoge":
            along([N[f"HairAhoge_{k}"] for k in range(3)], np.repeat(np.linspace(0, -1, sheet.grid[0]), sheet.grid[1]) * 0 + 0, np.zeros(len(p))); t = np.repeat(np.linspace(0, 1, sheet.grid[0]), sheet.grid[1]); ids = [N[f"HairAhoge_{k}"] for k in range(3)]; k = np.clip(t * 2.6 - .2, 0, 1.999); k0 = k.astype(int); w[np.arange(len(p)), np.array(ids)[k0]] += 1 - (k - k0); w[np.arange(len(p)), np.array(ids)[k0 + 1]] += k - k0
        elif how[0] == "fall":
            hold = soft(1.425, 1.475, p[:, 1]); w[:, B["head"]] += hold; a = how[1] % 360; g = np.array(HAIR) % 360; o = np.argsort(g); at = np.clip(np.interp(a, g[o], np.arange(len(g))), 0, len(g) - 1.001); i = int(at); f = at - i
            for k, t in ((o[i], 1 - f), (o[i + 1], f)): along([N[f"Hair_{k}_{j}"] for j in range(len(FALL))], p[:, 1], t * (1 - hold))
        elif how[0] == "side":
            hold = soft(1.435, 1.475, p[:, 1]); w[:, B["head"]] += hold; along([N[f"HairSide{'L' if how[1] > 0 else 'R'}_{j}"] for j in range(4)], p[:, 1], 1 - hold)
        four = np.argsort(-w, 1)[:, :4]; v = np.take_along_axis(w, four, 1); return four, v / v.sum(1, keepdims=True)


def build(base, bust, out, bake=None):
    skin_ = [p for p in base.primitives if p["material"].startswith("F00_002_02_Body")]
    bp = np.concatenate([p["p"] for p in skin_]); off = np.cumsum([0] + [len(p["p"]) for p in skin_]); bf = np.concatenate([p["f"] + o for p, o in zip(skin_, off)]); torso = Torso(bp, bf)
    cloth, strands = Paper(ATLAS), Paper(ATLAS); b = Builder(base, bust)
    sheets = clothes(torso, cloth, bust); tails = [s for s in sheets if isinstance(s.joints, str) and s.joints.startswith("ribbon")]; b.ribbon = {s.joints[-1]: s.p[[1, 10, 23], 1] for s in tails}
    sheets = [outwards(s) for s in sheets + hair(strands) + ornaments(cloth)]; b.rig()
    skin = Skin(bp, np.concatenate([p["j"] for p in skin_]), np.concatenate([p["w"] for p in skin_]), len(base.nodes))

    w = glb.Writer(); order = [i for i in b.alive]; new = {i: k for k, i in enumerate(order)}; count = len(order); nodes = []
    for i in order:
        n = b.nodes[i]; kids = [new[k] for k in order if b.nodes[k]["parent"] == i]; nodes.append(dict(name=n["name"], translation=[round(float(x), 6) for x in n["move"]], **({"children": kids} if kids else {})))
    pictures, textures = {}, []
    def texture(name, raw):
        if name not in pictures:
            solid = name in ("cloth", "hair", "face", "body", "shoes") or name.endswith("_depth"); textures.append(dict(sampler=0, source=w.picture(jpg(raw) if solid else raw, name, "image/jpeg" if solid else "image/png"))); pictures[name] = len(textures) - 1
        return pictures[name]
    size = 2048
    pic = dict(cloth=lambda: cloth.png(cloth.c, 4096 if not bust else 2048), cloth_mask=lambda: cloth.png(cloth.m, 1024), hair=lambda: strands.png(strands.c, 4096 if not bust else 2048),
               face=lambda: png(lighter(base.picture("F00_000_00_Face_00"))), body=lambda: png(lighter(base.picture("F00_002_02_Body_00").resize((size, size), Image.LANCZOS))), mouth=lambda: png(base.picture("F00_000_00_FaceMouth_00")),
               eyewhite=lambda: png(lighter(base.picture("F00_000_00_EyeWhite_00"), (253, 252, 255), (240, 220, 205), .55)), iris=lambda: png(eyes()), glint=lambda: png(glints()), line=lambda: png(dyed(base.picture("F00_000_00_FaceEyeline_00"), (.27, .21, .36), (.62, .46, .56))),
               lash=lambda: png(dyed(base.picture("F00_000_00_FaceEyelash_00"), (.27, .21, .36), (.60, .46, .58))), brow=lambda: png(dyed(base.picture("F00_000_00_FaceBrow_00"), (.40, .38, .66), (.60, .58, .82))), shoes=lambda: png(dyed(base.picture("F00_002_01_Shoes_01"), (.14, .17, .40), (.36, .44, .80))))
    T = lambda n: dict(index=texture(n, pic[n]()))
    depth = lambda n: {"occlusionTexture": dict(index=texture(n + "_depth", (Path(bake) / f"{'bust' if bust else 'full'}_{n}.png").read_bytes()))} if bake else {}
    materials, known = [], {}
    def material(name, tex, shade, alpha="OPAQUE", two=False, line=0.0, ink=(.29, .28, .52), depth_=None, mask=None, shift=-.05, toony=.90, queue=0, cutoff=.5):
        if name not in known:
            m = dict(name=name, pbrMetallicRoughness=dict(baseColorTexture=T(tex), metallicFactor=0, roughnessFactor=1), alphaMode=alpha, doubleSided=two, **({"alphaCutoff": cutoff} if alpha == "MASK" else {}), **(depth(depth_) if depth_ else {}),
                     extensions={"KHR_materials_unlit": {}, "VRMC_materials_mtoon": dict(specVersion="1.0", transparentWithZWrite=False, renderQueueOffsetNumber=queue, shadeColorFactor=[round(float(x), 4) for x in shade], shadeMultiplyTexture=T(tex), shadingShiftFactor=shift, shadingToonyFactor=toony, giEqualizationFactor=.9,
                                 parametricRimColorFactor=[.10, .10, .20], parametricRimFresnelPowerFactor=3.5, rimLightingMixFactor=1, outlineWidthMode="worldCoordinates" if line else "none", outlineWidthFactor=line, outlineColorFactor=list(ink), outlineLightingMixFactor=0)})
            if mask:
                m["extras"] = dict(userdive=dict(mask=texture(mask, pic[mask]())))
            materials.append(m); known[name] = len(materials) - 1
        return known[name]
    used = set()
    def primitive(p, n, uv, f, j, k, mat, morphs=()):
        j = np.vectorize(lambda i: new.get(i, 0))(j); a = dict(POSITION=w.put(p, "VEC3", ends=True), NORMAL=w.put(n, "VEC3"), TEXCOORD_0=w.put(uv, "VEC2"), JOINTS_0=w.put(j, "VEC4", 5123), WEIGHTS_0=w.put(k / k.sum(1, keepdims=True), "VEC4")); r = dict(attributes=a, indices=w.put(f.ravel(), "SCALAR", 5125, 34963), material=mat, mode=4)
        if len(morphs):
            r["targets"] = [dict(POSITION=w.put(m, "VEC3", ends=True)) for m in morphs]
        return r
    meshes = []
    def mesh(name, prims, slot="", part="", **more):
        meshes.append(dict(name=name, primitives=prims, extras=dict(more, **({"userdive": dict(slot=slot, part=part)} if slot else {})))); nodes.append(dict(name=name, mesh=len(meshes) - 1, skin=0)); return len(nodes) - 1

    # The face with its shapes
    skinline = dict(line=.0009, ink=(.62, .42, .46))
    look = {"FaceMouth": ("Mouth", "mouth", (.80, .62, .68), "OPAQUE", 0), "EyeWhite": ("EyeWhite", "eyewhite", (.84, .82, .94), "OPAQUE", 0), "FaceEyeline": ("EyeLine", "line", (1, 1, 1), "BLEND", 2), "FaceEyelash": ("EyeLash", "lash", (1, 1, 1), "BLEND", 3), "FaceBrow": ("Brow", "brow", (1, 1, 1), "BLEND", 1),
            "EyeIris": ("EyeIris", "iris", (.90, .88, .98), "MASK", 0), "EyeHighlight": ("EyeHighlight", "glint", (1, 1, 1), "BLEND", 4), "Face_00": ("FaceSkin", "face", (.985, .845, .855), "OPAQUE", 0)}
    faces = []
    for p in base.primitives:
        key = next((k for k in look if k in p["material"]), None)
        if not p["mesh"].startswith("Face") or key is None:
            continue
        name, tex, shade, alpha, queue = look[key]; q = larger(cuter(p["p"])); m = [larger(cuter(p["p"] + d)) - q for d in p["morphs"]]; n = p["n"] if key != "Face_00" else unit(p["n"] * .55 + unit(q - [0, 1.49, -.02]) * .45)      # shade on a face follows a ball, not every small hill
        faces.append(primitive(q, n, p["uv"], p["f"], p["j"], p["w"], material(name, tex, shade, alpha, two=alpha == "BLEND", queue=queue, cutoff=.4, **(dict(depth_="face", shift=.05, toony=.93, **skinline) if key == "Face_00" else {})), m))
    face = mesh("HeadSkin", faces, targetNames=base.shapes)

    # Of the body only what can be seen
    seen = []
    for p in skin_:
        c = p["p"][p["f"]]; x, y = np.abs(c[..., 0]), c[..., 1]; keep = (x.min(1) > .235) | ((y.min(1) > 1.305) & (x.max(1) < .085)); f = p["f"][keep]
        if len(f):
            k, g = np.unique(f, return_inverse=True); seen.append(primitive(larger(p["p"][k]), p["n"][k], p["uv"][k], g.reshape(-1, 3), p["j"][k], p["w"][k], material("BodySkin", "body", (.985, .835, .845), depth_="body", shift=.02, **skinline)))
    mesh("BodySkin", seen)
    if not bust:
        legs = []
        for p in skin_:
            c = p["p"][p["f"]]; f = p["f"][c[..., 1].max(1) < .62]
            if len(f):
                k, g = np.unique(f, return_inverse=True); legs.append(primitive(p["p"][k], p["n"][k], p["uv"][k], g.reshape(-1, 3), p["j"][k], p["w"][k], material("BodySkin", "body", (.985, .835, .845))))
        mesh("Legs", legs)
        mesh("Shoes", [primitive(p["p"], p["n"], p["uv"], p["f"], p["j"], p["w"], material("Shoes", "shoes", (.70, .70, .86), line=.0011)) for p in base.primitives if "Shoes" in p["material"]])

    for key in dict.fromkeys((s.name, s.slot, s.part) for s in sheets):
        group = [s for s in sheets if (s.name, s.slot, s.part) == key]; at = 0; P, N, U, F, J, W = [], [], [], [], [], []
        for s in group:
            j, k = b.weights(s, skin); s.p = larger(s.p); n = s.normals()
            if s.material == "hair" and s.name != "HairCap":
                n = unit(n * .60 + unit(s.points - larger(HEAD)) * .40 * soft(1.30, 1.45, s.points[:, 1])[:, None] + n * .40 * (1 - soft(1.30, 1.45, s.points[:, 1]))[:, None])
            P.append(s.points); N.append(n); U.append(s.uv); F.append(s.f + at); J.append(j); W.append(k); at += len(s.points)
        m = material("Hair", "hair", (.835, .820, .955), line=.0008, ink=(.40, .41, .72), depth_="hair", shift=.0, toony=.88) if group[0].material == "hair" else material("Cloth", "cloth", (.815, .825, .945), two=True, line=.0012, depth_="cloth", mask="cloth_mask", shift=.02, toony=.86)
        slot, part = (key[1], key[2]) if key[2] else ("", "")
        P, N, U, F, J, W = map(np.concatenate, (P, N, U, F, J, W))
        if bust:                                                             # long hair ends with the picture, a hand's breadth below the waist
            F = F[P[F][..., 1].min(1) > .82]; keep, F = np.unique(F, return_inverse=True); F = F.reshape(-1, 3); P, N, U, J, W = P[keep], N[keep], U[keep], J[keep], W[keep]
        mesh(key[0], [primitive(P, N, U, F, J, W, m)], slot, part)

    root = [k for k, i in enumerate(order) if b.nodes[i]["parent"] < 0] + list(range(count, len(nodes))); ibm = np.tile(np.eye(4), (count, 1, 1)); ibm[:, 3, :3] = -np.array([b.where[i] for i in order])
    skins = [dict(joints=list(range(count)), inverseBindMatrices=w.put(ibm, "MAT4", target=None), skeleton=new[base.bones["hips"]])]

    # The words of VRM: bones, faces, what hangs, and what one may do with her
    shape = {n: i for i, n in enumerate(base.shapes)}; binds = lambda *s: dict(morphTargetBinds=[dict(node=face, index=shape[n], weight=v) for n, v in s], isBinary=False, overrideBlink="none", overrideLookAt="none", overrideMouth="none")
    preset = dict(happy=binds(("ALL_Joy", 1)), angry=binds(("ALL_Angry", 1)), sad=binds(("ALL_Sorrow", 1)), relaxed=binds(("ALL_Fun", 1)), surprised=binds(("ALL_Surprised", 1)), aa=binds(("MTH_A", 1)), ih=binds(("MTH_I", 1)), ou=binds(("MTH_U", 1)), ee=binds(("MTH_E", 1)), oh=binds(("MTH_O", 1)),
                  blink=binds(("EYE_Close", 1)), blinkLeft=binds(("EYE_Close_L", 1)), blinkRight=binds(("EYE_Close_R", 1)), neutral=binds())
    rename = {"leftThumbProximal": "leftThumbMetacarpal", "leftThumbIntermediate": "leftThumbProximal", "rightThumbProximal": "rightThumbMetacarpal", "rightThumbIntermediate": "rightThumbProximal"}
    B = base.bones; at = lambda n: b.where[B[n]]
    colliders = dict(chest=[("upperChest", [0, -.02, -.012], [0, .045, -.022], .098), ("neck", [0, -.01, -.004], [0, .05, 0], .046), ("leftUpperArm", [0, -.015, 0], [.10, -.015, 0], .050), ("rightUpperArm", [0, -.015, 0], [-.10, -.015, 0], .050)], hips=[("hips", [0, .06, -.01], [0, -.10, 0], .125)],
                     legs=[(f"{s}UpperLeg", [0, -.03, .01], (at(f"{s}LowerLeg") - at(f"{s}UpperLeg")).tolist(), .082) for s in ("left", "right")] + [(f"{s}LowerLeg", [0, 0, 0], (at(f"{s}Foot") - at(f"{s}LowerLeg")).tolist(), .058) for s in ("left", "right")])
    cs, groups = [], []
    for name, all_ in colliders.items():
        groups.append(dict(name=name, colliders=list(range(len(cs), len(cs) + len(all_))))); cs += [dict(node=new[B[n]], shape=dict(capsule=dict(offset=o, tail=[float(x) for x in t], radius=r))) for n, o, t, r in all_]
    springs = [dict(name=s["name"], colliderGroups=[list(colliders).index(c) for c in s["avoid"]], joints=[dict(node=new[j], hitRadius=s["radius"], stiffness=s["stiffness"], gravityPower=s["gravity"], gravityDir=[0, -1, 0], dragForce=s["drag"]) for j in s["joints"]]) for s in b.springs]
    meta = dict(name="澪汐 Lingxi", version="1.0", authors=["Userdive Contributors"], copyrightInformation="Copyright (c) 2026 Userdive Contributors", references=["Body, bones and face shapes: VRoid sample HairSample_Female, CC0"], thirdPartyLicenses="VRoid sample HairSample_Female: CC0 1.0", licenseUrl="https://vrm.dev/licenses/1.0/", otherLicenseUrl="https://opensource.org/licenses/MIT",
                avatarPermission="everyone", allowExcessivelyViolentUsage=False, allowExcessivelySexualUsage=False, commercialUsage="corporation", allowPoliticalOrReligiousUsage=False, allowAntisocialOrHateUsage=False, creditNotation="unnecessary", allowRedistribution=True, modification="allowModificationRedistribution")
    vrm = {"VRMC_vrm": dict(specVersion="1.0", meta=meta, humanoid=dict(humanBones={rename.get(n, n): dict(node=new[i]) for n, i in B.items()}), firstPerson=dict(meshAnnotations=[]), lookAt=dict(offsetFromHeadBone=[0, .06, .02], type="bone", **{f"rangeMap{k}": dict(inputMaxValue=90, outputScale=10) for k in ("HorizontalInner", "HorizontalOuter", "VerticalDown", "VerticalUp")}), expressions=dict(preset=preset)),
           "VRMC_springBone": dict(specVersion="1.0", colliders=cs, colliderGroups=groups, springs=springs)}
    doc = dict(asset=dict(version="2.0", generator="userdive tools/avatar/build_lingxi.py", copyright="MIT, Userdive Contributors; body: CC0"), scene=0, scenes=[dict(nodes=root)], nodes=nodes, meshes=meshes, skins=skins, materials=materials, textures=textures, samplers=[dict(magFilter=9729, minFilter=9987, wrapS=10497, wrapT=10497)])
    name = "bust" if bust else "full"; plain = ["KHR_materials_unlit"]
    w.write(Path(out) / f"{name}.vrm", dict(doc, extensionsUsed=plain + ["VRMC_materials_mtoon", "VRMC_vrm", "VRMC_springBone"], extensions=vrm)); w.write(Path(out) / f"{name}.glb", dict(doc, extensionsUsed=plain + ["VRMC_materials_mtoon"]))
    return describe(Path(out), name)


def describe(folder, name):
    """What manifest.json says about a finished figure."""
    d, _ = glb.read(folder / f"{name}.vrm"); prims = [p for m in d["meshes"] for p in m["primitives"]]; count = lambda i: d["accessors"][i]["count"]; slots = {}
    for m in d["meshes"]:
        if (u := m.get("extras", {}).get("userdive")) and u["part"] not in slots.setdefault(u["slot"], []): slots[u["slot"]].append(u["part"])
    return dict(vrm=f"{name}.vrm", glb=f"{name}.glb", vertices=sum(count(p["attributes"]["POSITION"]) for p in prims), triangles=sum(count(p["indices"]) // 3 for p in prims), joints=len(d["skins"][0]["joints"]), baked=any("occlusionTexture" in m for m in d["materials"]),
                parts=[m["name"] for m in d["meshes"]], slots=slots, vrm_bytes=(folder / f"{name}.vrm").stat().st_size, glb_bytes=(folder / f"{name}.glb").stat().st_size)


def note(folder):
    """manifest.json for the figures that are there."""
    text = dict(license="MIT", base="VRoid sample HairSample_Female (CC0)", variants={n: describe(folder, n) for n in ("full", "bust") if (folder / f"{n}.vrm").exists()}); (folder / "manifest.json").write_text(json.dumps(text, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main():
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0]); a.add_argument("--base", type=Path, required=True); a.add_argument("--out", type=Path, default=Path("assets/avatar")); a.add_argument("--bake", type=Path); a.add_argument("--only", choices=("full", "bust")); a.add_argument("--quick", action="store_true"); a = a.parse_args()
    global QUICK
    QUICK = a.quick
    base = Base(a.base); made = {n: build(base, n == "bust", a.out, a.bake) for n in ("full", "bust") if a.only in (None, n)}
    note(a.out)
    print(json.dumps(made, ensure_ascii=False))


if __name__ == "__main__":
    main()
