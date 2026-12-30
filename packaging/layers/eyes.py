"""eyes.py PARTS FINE: her eyes made anew, six times as fine as the figure. One iris is drawn and used for both, so they are equal by birth. PARTS gets the
same layers in the size of the figure, and their places in parts.txt; FINE gets the large ones."""
import sys, os
import numpy as np
from PIL import Image
from scipy import ndimage as nd
parts, fine = sys.argv[1:3]; F, SS = 6, 2; Z = F * SS; X0, Y0, w, h = 336, 142, 132, 76; os.makedirs(fine, exist_ok=True)
rows = [l.split() for l in open(parts + '/parts.txt') if l[0] != '#']; L = {r[0]: r for r in rows}
yy, xx = np.mgrid[:h * Z, :w * Z]; px, py = X0 + (xx + .5) / Z, Y0 + (yy + .5) / Z
def old(n):
    p = Image.new('RGBA', (832, 1216)); p.paste(Image.open(f'{parts}/{n}.webp').convert('RGBA'), (int(L[n][2]), int(L[n][3]))); a = np.asarray(p.crop((X0, Y0, X0 + w, Y0 + h))).astype(float); k = a[..., 3:] / 255
    big = lambda c: np.asarray(Image.fromarray(c.astype('float32')).resize((w * Z, h * Z), Image.BICUBIC)); al = big(a[..., 3] / 255); return np.dstack([big(a[..., i] * k[..., 0]) / np.maximum(al, .02) for i in range(3)]).clip(0, 255), al.clip(0, 1)
step = lambda v, a, b: (lambda t: t * t * (3 - 2 * t))(np.clip((v - a) / (b - a), 0, 1)); mix = lambda a, b, k: a * (1 - k[..., None]) + np.array(b, float) * k[..., None]
new = {}
for s, (cx, cy, turn) in dict(l=(377.9, 188.4, -.12), r=(433.2, 175.7, -.12)).items():
    side = px < 405.5 if s == 'l' else px >= 405.5
    _, slot = old('white_' + s); slot = step(nd.gaussian_filter(slot, Z * .55), .38, .62) * side
    # the white is not white: under the lid it lies in the shade
    top = np.where(slot.max(0) > .5, (slot > .5).argmax(0), 1e6); depth = (yy - top[None, :]) / Z; white = mix(np.full(slot.shape + (3,), 252.), (168, 164, 204), step(-depth, -8.5, -1.) * .75); white = mix(white, (232, 222, 236), step(np.abs(px - cx), 9, 15) * .5); new['white_' + s] = (white, slot)
    c, n = np.cos(turn), np.sin(turn); u = ((px - cx) * c + (py - cy) * n) / 10.9; v = (-(px - cx) * n + (py - cy) * c) / 13.0; r = np.hypot(u, v); a = np.arctan2(v, u)
    i = mix(np.full(slot.shape + (3,), 0.) + np.array([74, 68, 138.]), (118, 120, 206), step(v, -.75, .05)); i = mix(i, (158, 172, 244), step(v, .0, .85)); i *= (1 + .025 * np.sin(a * 23) * step(r, .3, .8) + .015 * np.sin(a * 41 + 1))[..., None]
    i = mix(i, (206, 222, 255), step(-np.hypot(u / .62, (v - .56) / .34), -1, -.25) * .8); i = mix(i, (244, 214, 238), step(-np.hypot(u / .30, (v - .66) / .17), -1, -.2) * .55)
    i = mix(i, (38, 32, 82), step(-np.hypot(u / .36, (v + .04) / .42), -1.12, -.86)); i = mix(i, (92, 84, 168), step(-np.hypot(u / .14, (v + .10) / .16), -1.2, -.4) * .35)
    i = mix(i, (50, 44, 98), step(r, .84, .97) * .92); i = mix(i, (40, 34, 84), step(-v, .30, .95) * .62); new['iris_' + s] = (i, step(-r, -1.03, -.97))
    hi = np.maximum(step(-np.hypot((u + .30) / .23, (v + .42) / .25), -1.08, -.92), step(-np.hypot((u - .36) / .10, (v - .40) / .10), -1.15, -.8) * .85); new['shine_' + s] = (np.full(slot.shape + (3,), 255.), hi)
    # the lashes: one smooth stroke along the lid, fine at the inner end, full over the iris, with a wing at the outer corner; then the fold above and a hint below
    out = -1 if s == 'l' else 1; q = ((px - cx) * c + (py - cy) * n) * out; k = -(px - cx) * n + (py - cy) * c; t_ = (q + 12.6) / 29.; inside = (t_ > 0) & (t_ < 1); lid = -12.6 + 15.5 * np.abs((q - .6) / 15.2) ** 2.3 - .10 * q
    full = 3.5 * np.clip(np.sin(np.pi * np.clip(t_, 0, 1) ** .78), 0, 1) ** .62 + 1.3 * step(t_, .55, .9) * (1 - step(t_, .93, 1)); edge = .22
    band = step(-np.abs(k - lid + full * .36), -full / 2 - edge, -full / 2 + edge) * inside
    for at, long_, tip in ((14.2, 4.6, .55), (12.0, 4.0, .8), (9.2, 3.0, 1.0)):       # three lashes at the outer corner
        root = -12.6 + 15.5 * np.abs((at - .6) / 15.2) ** 2.3 - .10 * at; e1, e2 = q - at, k - root + 1.2; along = (e1 * .82 - e2 * .57 * tip) / long_; off = e1 * .57 * tip + e2 * .82; band = np.maximum(band, step(-np.abs(off), -(1.05 * (1 - np.clip(along, 0, 1))) - .15, -(1.05 * (1 - np.clip(along, 0, 1))) + .15) * (along > -.15) * (along < 1))
    fold = step(-np.abs(k - lid + 6.3), -.55, -.05) * step(t_, .12, .35) * (1 - step(t_, .86, 1)) * .42; low = 11.9 - 9.5 * (np.abs(q - .5) / 14.5) ** 2.6; under = step(-np.abs(k - low), -.5, -.05) * step(t_, .38, .6) * (1 - step(t_, .88, 1)) * .5
    ink = mix(np.full(slot.shape + (3,), 0.) + np.array([52, 34, 62.]), (112, 66, 82), np.maximum(step(np.abs(q), 9, 17) * .7, step(-(k - lid), .2, 2.6) * .45)); al = np.maximum(band, np.maximum(fold, under)); ink = mix(ink, (150, 100, 108), (np.maximum(fold, under) > band).astype(float)); new['lash_' + s] = (ink, al)
    # the opening of the eye is what the lashes frame, no longer the ragged edge of the small picture
    slot = step(k - lid, -.3, .3) * step(low - k, -.3, .3) * step(t_, .02, .06) * (1 - step(t_, .90, .95)); depth = k - lid; white = mix(np.full(slot.shape + (3,), 252.), (170, 166, 206), (1 - step(depth, .5, 7.5)) * .8); white = mix(white, (234, 224, 238), step(np.abs(q), 9, 15) * .5); new['white_' + s] = (white, slot)
def small(rgb, al, k):                                         # smaller by k, colours weighed by how solid they are
    f = lambda q: q.reshape(q.shape[0] // k, k, q.shape[1] // k, k).mean((1, 3)); a = f(al); return np.dstack([f(rgb[..., i] * al) / np.maximum(a, 1e-4) for i in range(3)] + [a * 255]).round().clip(0, 255).astype('uint8')
for n, (rgb, al) in new.items():
    one, big = small(rgb, al, Z), small(rgb, al, SS); ys, xs = np.where(one[..., 3] > 2); b = max(xs.min() - 1, 0), max(ys.min() - 1, 0), min(xs.max() + 2, w), min(ys.max() + 2, h)
    Image.fromarray(one).crop(b).save(f'{parts}/{n}.webp', quality=95, alpha_quality=98, method=6, exact=True); Image.fromarray(big).crop([v * F for v in b]).save(f'{fine}/{n}.webp', quality=93, alpha_quality=97, method=6, exact=True); L[n][2:6] = [str(b[0] + X0), str(b[1] + Y0), str(b[2] + X0), str(b[3] + Y0)]
open(parts + '/parts.txt', 'w', newline='\n').write('# name kind left top right bottom root-x root-y length near loose; from the back to the front\n' + '\n'.join(' '.join(r) for r in rows) + '\n')
# as she looks with them
p = Image.new('RGBA', (w * F, h * F)); fc = Image.new('RGBA', (832, 1216), (247, 248, 252, 255))
for r in rows:
    if r[1] in ('eye', 'iris'): continue
    q = Image.new('RGBA', fc.size); q.paste(Image.open(f'{parts}/{r[0]}.webp').convert('RGBA'), (int(r[2]), int(r[3])))
    if r[0] not in ('laugh',): fc.alpha_composite(q)
    if r[0] == 'face': break
back = fc.crop((X0, Y0, X0 + w, Y0 + h)).resize((w * F, h * F), Image.LANCZOS); out = np.asarray(back).astype(float)[..., :3]
for s in 'lr':
    for n in ('white_', 'iris_', 'shine_', 'lash_'): rgb, al = new[n + s]; q = small(rgb, al, SS).astype(float); a = q[..., 3:] / 255 * (small(*new['white_' + s], SS)[..., 3:] / 255. if n in ('iris_', 'shine_') else 1); out = out * (1 - a) + q[..., :3] * a
Image.fromarray(out.round().astype('uint8')).resize((1584, 912), Image.LANCZOS).save(sys.argv[3])
