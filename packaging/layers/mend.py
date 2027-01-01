"""Mends three layers after export.py: the raised hand, the closed hand, and small leaks in the hair.

    python mend.py PORTRAIT OUT        # reads PORTRAIT (Assets/Portrait/tide), writes the mended files to OUT

The hand is cut out of the whole picture anew, along an outline that was drawn over the picture: hair, collar and the paper between
the fingers have nearly the same colours as the hand, and no knife that goes by colour finds the way between them. The four fingers are
drawn anew, evenly spread. The closed hand was a tangle of fingers; another one takes its place. Hair is
filled where the whole picture has colour but the layers together have none, and where a hole is too small to be a gap between two locks.
"""
import os
import sys

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as nd

HAND = (232, 182, 366, 306)                      # left, top, right, bottom of the piece that is worked on
FINE = 8                                         # the outline is drawn on a picture so many times as large
LINE = np.array([134, 82, 70.])                  # the colour of her outline
PALM = [(279.3, 292), (278, 281), (275.6, 271), (272.9, 263.5), (270.4, 257.8), (268.1, 253.4), (267.6, 250), (270, 245.5), (281, 242.5), (292, 238.5), (303, 236),
        (308.2, 238), (309, 243), (310.2, 250), (312.3, 254.6), (315.4, 256.7), (319, 256.2), (324, 253.8), (330, 250.6), (336, 247.6), (341, 246.2),
        (345.5, 246.2), (348.2, 247), (348, 248.6), (345, 250.2), (340.5, 252.6), (336, 256), (332, 260.8), (328.6, 266), (325, 271.4), (321.2, 277),
        (316.6, 282.6), (311.6, 288), (308, 292)]                               # with the thumb, from the wrist round to the wrist
# Little, ring, middle and index finger: where it begins, how long it is, how far it leans to the left in degrees. The steps between
# them are the same, and so the gaps are; the ring finger is a little shorter than in the painting. As painted they are no sticks: each rises from the
# palm and then bends over to the left, by BEND degrees on its way.
BEND = 26
FINGERS = [((271.2, 249.4), 31.5, 40), ((281.9, 246.6), 42.5, 29.5), ((292.6, 243.2), 45.5, 19), ((303.2, 240.4), 43.5, 8.5)]
THICK = [(0, 4.5), (.25, 4.25), (.55, 3.9), (.8, 3.35), (1, 2.55)]               # half of the breadth on the way to the tip
SKIN = np.array([253, 246, 239.])
FIST = (612, 492, 722, 580)
# The closed hand is a picture of its own, closed_hand.png: this piece of the figure, four times as large.
CUFF = [(697.4, 524.6), (699.6, 531), (701, 539), (700.8, 548), (698.6, 556), (695, 562), (690.6, 567.4)]                          # the edge of the sleeve behind the hand
FLAKE = (121, 521)                               # a white snowflake in the hair that was taken for paper
SPECK = 90                                       # a hole in the hair with fewer pixels is a mistake


def rgba(file):
    return np.asarray(Image.open(file).convert("RGBA")).astype(float)


def spread(rgb, good):
    """Colours run on from where they are good."""
    iy, ix = nd.distance_transform_edt(~good, return_distances=False, return_indices=True)
    return rgb[iy, ix]


def boxes(home):
    with open(f"{home}/parts/parts.txt", encoding="utf-8") as f:
        return {p[0]: tuple(map(int, p[2:6])) for p in map(str.split, f) if p[0] != "#"}


def layer(home, name, box, shape):
    whole = np.zeros((*shape, 4))
    whole[box[1]:box[3], box[0]:box[2]] = rgba(f"{home}/parts/{name}.webp")
    return whole


def over(base, top):
    a = top[..., 3:] / 255
    alpha = a + base[..., 3:] / 255 * (1 - a)
    rgb = (top[..., :3] * a + base[..., :3] * base[..., 3:] / 255 * (1 - a)) / np.maximum(alpha, 1e-6)
    return np.dstack([rgb, alpha * 255])


def rounded(points, times=2, closed=True):
    """Corners cut off, twice: a smooth line through nearly the same places."""
    ends = points[0], points[-1]
    for _ in range(times):
        a, b = np.array(points), np.roll(np.array(points), -1, 0)
        points = np.stack([a * .75 + b * .25, a * .25 + b * .75], 1).reshape(-1, 2)
        if not closed:
            points = np.array([ends[0], *points[:-2], ends[1]])
    return points


def shape():
    """The hand as a mask, FINE times as large, and how near to a finger tip each point is, 0 to 1."""
    x0, y0, x1, y1 = HAND
    at = lambda x, y: ((x - x0) * FINE, (y - y0) * FINE)  # noqa: E731
    drawn = Image.new("L", ((x1 - x0) * FINE, (y1 - y0) * FINE))
    pen = ImageDraw.Draw(drawn)
    pen.polygon([at(x, y) for x, y in rounded(PALM)], fill=255)
    tip = np.zeros((drawn.height, drawn.width))
    fy, fx = np.mgrid[:drawn.height, :drawn.width] / FINE
    for (x, y), long, lean in FINGERS:
        n = 160
        turn = np.radians(lean + BEND * (long / 46) * (np.linspace(0, 1, n) - .5))
        step = (long - THICK[-1][1]) / n
        xs, ys = x - np.cumsum(np.sin(turn)) * step, y - np.cumsum(np.cos(turn)) * step
        for t, cx, cy in zip(np.linspace(0, 1, n), xs, ys):
            r = np.interp(t, *zip(*THICK))
            pen.ellipse([*at(cx - r, cy - r), *at(cx + r, cy + r)], fill=255)
        end = np.array([xs[-1], ys[-1]])
        tip = np.maximum(tip, np.clip(1 - np.hypot(fx + x0 - end[0], fy + y0 - end[1]) / 13, 0, 1))
    mask = nd.gaussian_filter(np.pad(np.asarray(drawn) / 255., 40, mode="edge"), FINE * .55)[40:-40, 40:-40] > .5           # round corners between them
    return mask, tip


def hand(figure, old):
    x0, y0, x1, y1 = HAND
    piece = Image.fromarray(figure[y0:y1, x0:x1].astype("uint8"))
    big = np.asarray(piece.resize((piece.width * FINE, piece.height * FINE), Image.BICUBIC)).astype(float)
    mask, tip = shape()
    inside = nd.distance_transform_edt(np.pad(mask, 1, mode="edge"))[1:-1, 1:-1] / FINE
    warm = big[..., 0] - big[..., 2]
    light = big[..., :3] @ np.array([.3, .59, .11])
    good = (inside > 1.5) & (warm > 5) & (big[..., 3] > 250) & (light > 205)
    skin = spread(big[..., :3], good)
    deep = np.clip((inside - 1.6) / .8, 0, 1)[..., None]                          # further in: the picture itself with its folds
    rgb = skin * (1 - deep) + np.where((warm > 0)[..., None], big[..., :3], skin) * deep
    fy = np.mgrid[:mask.shape[0], :mask.shape[1]][0] / FINE + y0
    plain = np.clip((256 - fy) / 5, 0, 1)[..., None] * np.clip((np.mgrid[:mask.shape[0], :mask.shape[1]][1] / FINE + x0 < 312).astype(float), 0, 1)[..., None]
    blush = (tip ** 1.3 * .55)[..., None]
    rgb = rgb * (1 - plain) + (SKIN * (1 - blush) + np.array([248, 208, 194.]) * blush) * plain                 # the old lines between the fingers are gone
    stroke = np.clip((1.45 - inside) / .5, 0, 1)[..., None] * .92
    rgb = rgb * (1 - stroke) + LINE * stroke
    small = lambda a: a.reshape(y1 - y0, FINE, x1 - x0, FINE, -1).mean((1, 3))  # noqa: E731
    alpha = small(mask.astype(float))
    colour = small(rgb * mask[..., None]) / np.maximum(alpha, 1e-6)
    new = np.zeros_like(old)
    new[y0:y1, x0:x1] = np.dstack([np.where(alpha > .02, colour, spread(colour, alpha[..., 0] > .3)), alpha * 255])
    yy, _ = np.mgrid[:old.shape[0], :old.shape[1]]
    wrist = np.clip((yy - 281) / 6, 0, 1)[..., None]                              # the old piece from the wrist on: it fits the arm
    return old * wrist + new * (1 - wrist)


def fist(old):
    """The sleeve lies over its left end."""
    x0, y0, x1, y1 = FIST
    large = rgba(os.path.join(os.path.dirname(os.path.abspath(__file__)), "closed_hand.png"))
    small = lambda a: a.reshape(y1 - y0, 4, x1 - x0, 4, -1).mean((1, 3))  # noqa: E731
    alpha = small(large[..., 3] / 255)
    colour = small(large[..., :3] * large[..., 3:] / 255) / np.maximum(alpha, 1e-6)
    new = np.zeros_like(old)
    new[y0:y1, x0:x1] = np.dstack([np.where(alpha > .02, colour, spread(colour, alpha[..., 0] > .3)), alpha * 255])
    return new


def cuff(old):
    """What was painted behind the old hand was a blur: clean cloth, and an edge to it."""
    yy, xx = np.mgrid[:old.shape[0], :old.shape[1]]
    spot = (xx > 678) & (yy > 519) & (yy < 567)
    good = (old[..., 3] > 250) & ~spot & (old[..., 2] - old[..., 0] > 45) & (xx > 640) & (yy > 505) & (yy < 590)
    near = nd.gaussian_filter(good.astype(float), 7) + 1e-6
    cloth = np.dstack([nd.gaussian_filter(old[..., c] * good, 7) / near for c in range(3)])
    how = np.clip(nd.gaussian_filter(spot.astype(float), 1.6), 0, 1)[..., None] * (old[..., 2:3] - old[..., 0:1] > -80)
    dark = old[..., :3].mean(2) < 118
    how = np.where((dark & ((yy < 524) | (yy > 566)))[..., None], 0, how)
    new = old.copy()
    new[..., :3] = old[..., :3] * (1 - how) + cloth * how
    edge = rounded(CUFF, 3, closed=False)
    border = np.interp(yy[:, 0] + .5, edge[:, 1], edge[:, 0])[:, None]
    here = (yy >= 525) & (yy <= 566)
    new[..., 3] = np.where(here, np.clip(border - xx, 0, 1) * 255 * (xx > 660) + old[..., 3] * (xx <= 660), old[..., 3])
    ink = np.where(here & (xx > 680), np.clip(1.5 - np.abs(border - .9 - xx - .5), 0, 1), 0)[..., None] * .85
    new[..., :3] = new[..., :3] * (1 - ink) + np.array([78, 66, 142.]) * ink
    return new


def clean(arm):
    """Without the crumbs of paper along its edge."""
    solid = arm[..., 3] > 60
    edge = solid & (nd.distance_transform_edt(solid) < 3.2)
    solid &= ~(edge & (arm[..., 0] - arm[..., 2] < 9))
    marks, count = nd.label(solid)
    solid = marks == 1 + int(np.argmax(nd.sum_labels(solid, marks, range(1, count + 1))))
    keep = np.clip(nd.gaussian_filter(nd.binary_fill_holes(solid).astype(float), .6) * 1.5 - .25, 0, 1)
    new = arm.copy()
    new[..., 3] = np.minimum(arm[..., 3], keep * 255)
    return new


def hair(figure, layers, back):
    """The hair behind everything, with what the layers together leave open."""
    seen = np.zeros_like(figure)
    for one in layers:
        seen = over(seen, one)
    open_ = seen[..., 3] < 200
    marks, count = nd.label(open_)
    size = nd.sum_labels(np.ones_like(marks), marks, range(count + 1))
    yy, _ = np.mgrid[:figure.shape[0], :figure.shape[1]]
    room = (yy > 250) & (yy < 1000) & (nd.binary_closing(np.pad(seen[..., 3] > 200, 40), iterations=22)[40:-40, 40:-40])       # among the locks
    leak = open_ & (figure[..., 3] > 235) & room
    leak = nd.binary_opening(leak, iterations=1) | (open_ & room & (size[marks] < SPECK))
    flake = open_ & (marks == marks[FLAKE[1], FLAKE[0]]) & (marks > 0) & (size[marks] < 400)
    leak |= flake
    solid = figure[..., 3] > 235
    rgb = np.where(solid[..., None], figure[..., :3], 0)
    dull = spread(np.dstack([nd.gaussian_filter(rgb[..., c], 5) / np.maximum(nd.gaussian_filter(solid.astype(float), 5), .05) for c in range(3)]), solid)
    colour = np.where((nd.binary_erosion(solid, iterations=1))[..., None], figure[..., :3], dull)
    colour = np.where(flake[..., None], 255 - (255 - dull) * .25, colour)
    grown = nd.binary_dilation(leak, iterations=4) & (nd.binary_dilation(leak, iterations=1) | (seen[..., 3] > 235))
    fill = np.dstack([colour, np.clip(nd.gaussian_filter(grown.astype(float), .7) * 1.25, 0, 1) * 255])
    print("leaks", nd.label(leak)[1], "with", int(leak.sum()), "pixels")
    return over(fill, back), leak, colour


def save(whole, box, file):
    x0, y0, x1, y1 = box
    piece = whole[y0:y1, x0:x1].copy()
    piece[..., :3] = spread(piece[..., :3], piece[..., 3] > 24)
    Image.fromarray(piece.clip(0, 255).round().astype("uint8")).save(file, quality=92, alpha_quality=96, method=6, exact=True)


def main(home, out):
    os.makedirs(f"{out}/parts", exist_ok=True)
    figure, box = rgba(f"{home}/figure.webp"), boxes(home)
    layers = {n: layer(home, n, b, figure.shape[:2]) for n, b in box.items()}
    x0, y0, x1, y1 = HAND
    was = layers["hand"][..., 3] > 60
    yy, xx = np.mgrid[:figure.shape[0], :figure.shape[1]]
    was |= (xx > x0) & (xx < 300) & (yy > y0) & (yy < 250) & (figure[..., 3] > 5) & (figure[..., 0] - figure[..., 2] > 5)
    was |= (xx > 290) & (xx < 313) & (yy > 176) & (yy < 224) & (figure[..., :3].min(2) > 222)                      # paper between hand and hair
    layers["forearm"] = clean(layers["forearm"])
    save(layers["forearm"], box["forearm"], f"{out}/parts/forearm.webp")
    layers["hand"] = clean(hand(figure, layers["hand"]))
    save(layers["hand"], box["hand"], f"{out}/parts/hand.webp")
    ys, xs = np.where(layers["hand"][..., 3] > 5)
    print("hand", xs.min(), ys.min(), xs.max() + 1, ys.max() + 1, "in", box["hand"])
    closed_was = layers["hand_r"][..., 3] > 5
    layers["hand_r"] = fist(layers["hand_r"])
    save(layers["hand_r"], box["hand_r"], f"{out}/parts/hand_r.webp")
    layers["cuff_r"] = cuff(layers["cuff_r"])
    save(layers["cuff_r"], box["cuff_r"], f"{out}/parts/cuff_r.webp")
    ys, xs = np.where(layers["hand_r"][..., 3] > 5)
    print("closed hand", xs.min(), ys.min(), xs.max() + 1, ys.max() + 1, "in", box["hand_r"])
    back, leak, dull = hair(figure, layers.values(), layers["hair_back"])
    save(back, box["hair_back"], f"{out}/parts/hair_back.webp")
    specks = nd.binary_dilation(leak & (figure[..., 3] < 200), iterations=2)
    under = np.dstack([dull, np.clip(nd.gaussian_filter(specks.astype(float), .7) * 1.25, 0, 1) * 255])
    figure = over(under, figure)
    behind = np.zeros_like(figure)
    for name, one in layers.items():
        if name != "hand":
            behind = over(behind, back if name == "hair_back" else one)
    was = nd.binary_dilation(was, iterations=4) | (layers["hand"][..., 3] > 5)
    zone = np.clip(nd.gaussian_filter(was.astype(float), .8) * 1.6 - .3, 0, 1)[..., None]                       # where the painted hand was: what lies behind it
    zone[287:] = 0
    figure = np.dstack([np.where(zone > .5, behind[..., :3], figure[..., :3]), figure[..., 3:] * (1 - zone) + behind[..., 3:] * zone])
    figure = over(figure, layers["hand"])
    together = np.zeros_like(figure)
    for name, one in layers.items():
        together = over(together, back if name == "hair_back" else one)
    zone = nd.binary_dilation(closed_was | (layers["hand_r"][..., 3] > 5), iterations=3) & (xx > 630)
    zone = np.clip(nd.gaussian_filter(zone.astype(float), .8) * 1.6 - .3, 0, 1)[..., None]
    figure = figure * (1 - zone) + together * zone
    save(figure, (0, 0, figure.shape[1], figure.shape[0]), f"{out}/figure.webp")


if __name__ == "__main__":
    main(*sys.argv[1:3])
