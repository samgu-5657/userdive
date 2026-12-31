"""Mends two layers after export.py: the raised hand, and small leaks in the hair.

    python mend.py PORTRAIT OUT        # reads PORTRAIT (Assets/Portrait/tide), writes the mended files to OUT

The hand is cut out of the whole picture anew, along an outline that was drawn by hand over the picture: hair, collar and the paper between
the fingers have nearly the same colours as the hand, and no knife that goes by colour finds the way between them. Hair is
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
OUTLINE = [(279.3, 292), (278, 281), (275.8, 271), (272.8, 262.5), (269.3, 256.5), (264.8, 250), (259.8, 243.5), (255, 237.5), (251, 232.5),
           (248.4, 229), (247.9, 227), (249.4, 226), (251.8, 226.3), (255, 228.8), (260, 233.8), (265.5, 239.8), (271, 245.3), (275.6, 248.6),      # little finger
           (275.2, 245), (272.8, 238), (269.5, 230), (266, 222), (262.8, 214), (260.5, 208.5), (260.2, 206), (261.6, 204.8), (263.4, 205.6),
           (265.5, 208.2), (268.5, 212.2), (272, 218.2), (275.5, 225.5), (279, 233.5), (282.5, 241), (285, 245), (287.6, 246.5),                    # ring finger
           (289.6, 244), (289.8, 239), (287, 232.5), (283.8, 225.5), (280.5, 218.5), (277.3, 211), (274.5, 205), (273.4, 202), (274.4, 200.3),
           (276.4, 200.2), (278.8, 201), (281.4, 203.5), (284.6, 208.5), (288.2, 214.8), (291.2, 220.8), (293.6, 227), (295.4, 233), (296.8, 238.2),
           (298, 239.3), (298.4, 235), (297.8, 228), (296.6, 221), (294.6, 213.5), (292.2, 206), (291, 201), (291.6, 198.4), (293.6, 197.2),        # middle finger
           (295.8, 198), (298.4, 202), (301.4, 208), (304.2, 214.5), (306.2, 221), (307.4, 228), (308.2, 236), (309, 243), (310.2, 250),            # index finger
           (312.3, 254.6), (315.4, 256.7), (319, 256.2), (324, 253.8), (330, 250.6), (336, 247.6), (341, 246.2), (345.5, 246.2), (348.2, 247),
           (348, 248.6), (345, 250.2), (340.5, 252.6), (336, 256), (332, 260.8), (328.6, 266), (325, 271.4), (321.2, 277), (316.6, 282.6),      # thumb
           (311.6, 288), (308, 292)]
FINGERS = [(249, 225), (261, 203), (275, 198.5), (293, 196), (296, 213), (299, 236), (296, 243), (287, 249), (277, 252)]       # air lies between them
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


def rounded(points, times=2):
    """Corners cut off, twice: a smooth line through nearly the same places."""
    for _ in range(times):
        a, b = np.array(points), np.roll(np.array(points), -1, 0)
        points = np.stack([a * .75 + b * .25, a * .25 + b * .75], 1).reshape(-1, 2)
    return points


def hand(figure, old):
    x0, y0, x1, y1 = HAND
    piece = Image.fromarray(figure[y0:y1, x0:x1].astype("uint8"))
    big = np.asarray(piece.resize((piece.width * FINE, piece.height * FINE), Image.BICUBIC)).astype(float)
    drawn = Image.new("L", (big.shape[1], big.shape[0]))
    ImageDraw.Draw(drawn).polygon([((x - x0) * FINE, (y - y0) * FINE) for x, y in rounded(OUTLINE)], fill=255)
    mask = np.asarray(drawn) > 0
    inside = nd.distance_transform_edt(np.pad(mask, 1, mode="edge"))[1:-1, 1:-1] / FINE
    warm = big[..., 0] - big[..., 2]
    light = big[..., :3] @ np.array([.3, .59, .11])
    good = (inside > 1.5) & (warm > 5) & (big[..., 3] > 250) & (light > 205)
    skin = spread(big[..., :3], good)
    deep = np.clip((inside - 1.6) / .8, 0, 1)[..., None]                          # further in: the picture itself with its folds
    fy, fx = np.mgrid[:mask.shape[0], :mask.shape[1]] / FINE
    fold = np.exp(-(((fx + x0 - 294.5) / 5) ** 2 + ((fy + y0 - 241.5) / 3.2) ** 2) ** 2)[..., None]       # a blot below the middle finger
    deep = deep * (1 - .8 * fold)
    rgb = skin * (1 - deep) + np.where((warm > 0)[..., None], big[..., :3], skin) * deep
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
    layers["forearm"] = clean(layers["forearm"])
    save(layers["forearm"], box["forearm"], f"{out}/parts/forearm.webp")
    layers["hand"] = clean(hand(figure, layers["hand"]))
    save(layers["hand"], box["hand"], f"{out}/parts/hand.webp")
    ys, xs = np.where(layers["hand"][..., 3] > 5)
    print("hand", xs.min(), ys.min(), xs.max() + 1, ys.max() + 1, "in", box["hand"])
    back, leak, dull = hair(figure, layers.values(), layers["hair_back"])
    save(back, box["hair_back"], f"{out}/parts/hair_back.webp")
    specks = nd.binary_dilation(leak & (figure[..., 3] < 200), iterations=2)
    under = np.dstack([dull, np.clip(nd.gaussian_filter(specks.astype(float), .7) * 1.25, 0, 1) * 255])
    figure = over(under, figure)
    gaps = Image.new("L", (figure.shape[1] * 4, figure.shape[0] * 4))
    ImageDraw.Draw(gaps).polygon([(x * 4, y * 4) for x, y in FINGERS], fill=255)
    gaps = np.asarray(gaps.resize((figure.shape[1], figure.shape[0]), Image.BOX)) / 255
    figure[..., 3] *= 1 - gaps
    figure = over(figure, layers["hand"])
    save(figure, (0, 0, figure.shape[1], figure.shape[0]), f"{out}/figure.webp")


if __name__ == "__main__":
    main(*sys.argv[1:3])
