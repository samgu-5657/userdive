"""Shapes made of rows and columns: cloth that lies on the body, sleeves, skirts and locks of hair. Only numpy and scipy.

Metres, y up, she looks along +Z, her left is +X. An angle of 0 is her front, 90 degrees her left.
"""

from __future__ import annotations

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.ndimage import gaussian_filter, maximum_filter1d
from scipy.spatial import cKDTree

unit = lambda v: v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)
soft = lambda a, b, x: (lambda t: t * t * (3 - 2 * t))(np.clip((np.asarray(x, float) - a) / (b - a), 0, 1))


def curve(points, n, power=.5):
    """A smooth line through points, in n even steps."""
    p = np.asarray(points, float)
    t = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p[:, :3], axis=0), axis=1) ** power)]
    fine = PchipInterpolator(t, p)(np.linspace(0, t[-1], 40 * len(p))) if len(p) > 2 else p[0] + (p[1] - p[0]) * np.linspace(0, 1, 80)[:, None]
    # Pchip keeps corners calm but a little stiff: round them
    fine[1:-1] = gaussian_filter(fine, (len(fine) / len(p) / 3.5, 0), mode="nearest")[1:-1]
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(fine[:, :3], axis=0), axis=1))]
    return np.stack([np.interp(np.linspace(0, s[-1], n), s, fine[:, k]) for k in range(p.shape[1])], 1)


class Sheet:
    """rows x columns points with a place in a picture, joints, and a normal at every point."""

    def __init__(self, name, p, box, material, joints=None, closed=False, slot="", part="", out=1, v=None, u=None):
        self.name, self.p, self.box, self.material, self.closed, self.slot, self.part = name, np.asarray(p, float), box, material, closed, slot, part
        r, c = self.p.shape[:2]
        a, b = np.meshgrid(np.linspace(0, 1, r) if v is None else v, np.linspace(0, 1, c) if u is None else u, indexing="ij")
        x0, y0, x1, y1 = box
        self.uv = np.stack([x0 + (x1 - x0) * b, y0 + (y1 - y0) * a], -1).reshape(-1, 2)
        i = np.arange((r - 1) * c).reshape(r - 1, c)[:, :-1].ravel()
        quads = np.stack([i, i + c, i + c + 1, i + 1], 1)
        self.f = np.concatenate([quads[:, [0, 1, 2]], quads[:, [0, 2, 3]]])[:, ::out]
        self.joints = joints                       # (points, {name: weight per point}) is filled in by the builder
        self.grid = (r, c)

    @property
    def points(self):
        return self.p.reshape(-1, 3)

    def normals(self):
        return normals(self.points, self.f)


def normals(p, f):
    """Smooth, also across the seam where a closed sheet has two points in one place."""
    n = np.zeros_like(p)
    k = np.cross(p[f[:, 1]] - p[f[:, 0]], p[f[:, 2]] - p[f[:, 0]])
    for j in range(3):
        np.add.at(n, f[:, j], k)
    _, same = np.unique(p.round(6), axis=0, return_inverse=True)
    same = same.ravel()
    total = np.zeros((same.max() + 1, 3))
    np.add.at(total, same, n)
    return unit(total[same])


class Torso:
    """The body from the neck to the hips as a distance from its middle, by height and angle; cloth keeps away from it."""

    HEIGHTS, ANGLES = np.linspace(.80, 1.36, 113), np.linspace(-np.pi, np.pi, 145)

    def __init__(self, p, f):
        t = p[f]
        w = np.random.default_rng(1).dirichlet((1, 1, 1), (len(f), 60))
        q = np.concatenate([np.einsum("nk,nkj->nj", w[:, k], t) for k in range(60)] + [p])
        arm = .100 + .05 * soft(1.24, 1.16, q[:, 1])                # the arms leave the body here
        q = q[(np.abs(q[:, 0]) < arm) | (q[:, 1] < 1.0)]
        self.middle = np.array([(lambda z: (z.max() + z.min()) / 2 if len(z) else np.nan)(q[np.abs(q[:, 1] - h) < .01][:, 2]) for h in self.HEIGHTS])
        self.middle = gaussian_filter(np.interp(self.HEIGHTS, self.HEIGHTS[~np.isnan(self.middle)], self.middle[~np.isnan(self.middle)]), 5)
        z = q[:, 2] - np.interp(q[:, 1], self.HEIGHTS, self.middle)
        a, r = np.arctan2(q[:, 0], z), np.hypot(q[:, 0], z)
        i = np.round((q[:, 1] - self.HEIGHTS[0]) / (self.HEIGHTS[1] - self.HEIGHTS[0])).astype(int); j = np.round((a + np.pi) / (self.ANGLES[1] - self.ANGLES[0])).astype(int)
        ok = (i >= 0) & (i < len(self.HEIGHTS)); g = np.zeros((len(self.HEIGHTS), len(self.ANGLES))); np.maximum.at(g, (i[ok], j[ok]), r[ok])
        g[:, 0] = g[:, -1] = np.maximum(g[:, 0], g[:, -1])
        g = maximum_filter1d(maximum_filter1d(g, 5, axis=1, mode="wrap"), 3, axis=0)
        self.r = gaussian_filter(g, (3, 4), mode=("nearest", "wrap"))

    def at(self, y, a, lift=0.0):
        """Points at heights y and angles a."""
        y, a = np.broadcast_arrays(np.asarray(y, float), np.asarray(a, float)); w = (a + np.pi) % (2 * np.pi)
        i = np.clip((y - self.HEIGHTS[0]) / (self.HEIGHTS[1] - self.HEIGHTS[0]), 0, len(self.HEIGHTS) - 1.001); j = w / (self.ANGLES[1] - self.ANGLES[0]); j = np.minimum(j, len(self.ANGLES) - 1.001)
        i0, j0 = i.astype(int), j.astype(int); u, v = i - i0, j - j0; g = self.r
        r = (g[i0, j0] * (1 - u) + g[i0 + 1, j0] * u) * (1 - v) + (g[i0, j0 + 1] * (1 - u) + g[i0 + 1, j0 + 1] * u) * v + lift
        return np.stack([np.sin(a) * r, y, np.cos(a) * r + np.interp(y, self.HEIGHTS, self.middle)], -1)


class Skin:
    """Which joints hold a point of the body; cloth near it is held the same way."""

    def __init__(self, p, joints, weights, count):
        self.tree = cKDTree(p); self.w = np.zeros((len(p), count)); np.add.at(self.w, (np.arange(len(p))[:, None], joints), weights)

    def near(self, q, k=12):
        d, i = self.tree.query(q, k); w = 1 / (d + .004) ** 2
        return (self.w[i] * w[..., None]).sum(1) / w.sum(1)[:, None]


def lock(path, width, thick, out, n=30, sides=8, tip=.85, root=.35, bend=0.0):
    """A lock of hair along a path: flat, thicker in the middle, ending in a point. out: which way it faces, for every point of the path or for all.
    -> rows x (sides + 1) points; column 0 and the last one are the same line at one edge."""
    c = curve(np.c_[np.asarray(path, float), np.broadcast_to(np.asarray(out, float), (len(path), 3))], n); c, face = c[:, :3], unit(c[:, 3:])
    t = np.linspace(0, 1, n); d = unit(np.gradient(c, axis=0)); face = unit(face - d * (face * d).sum(1)[:, None]); side = np.cross(d, face)
    grow = np.where(t < .35, root + (1 - root) * soft(0, .35, t), 1) * np.where(t > 1 - tip, 1 - (np.maximum(t - (1 - tip), 0) / tip) ** 2.4, 1); grow = np.maximum(grow, .015)
    a = np.linspace(0, 2 * np.pi, sides + 1) + np.pi
    w, h = width * grow / 2, thick * np.sqrt(grow) * np.minimum(1, grow * 4) / 2
    across = np.cos(a)
    return c[:, None] + side[:, None] * (across[None] * w[:, None])[..., None] + face[:, None] * (np.sin(-a)[None] * h[:, None] - bend * (across[None] ** 2) * w[:, None])[..., None]
