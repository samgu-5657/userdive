"""export.py OUT SHOW: every part with what was painted under its neighbours, cut to its box, and a list that says how it hangs."""
import sys, os, json, shutil
import numpy as np
from PIL import Image
from scipy import ndimage as nd
out, show = sys.argv[1:3]; H, W = 1216, 832; yy, xx = np.mgrid[:H, :W]
src = np.asarray(Image.open('in/tide.png')).astype(float); lab = np.load('out/fine.npy'); names = json.load(open('out/fine.json')); idx = {n: i for i, n in enumerate(names, 1)}
def rgba(f): return np.asarray(Image.open(f).convert('RGBA')).astype(float)
def group(*keys): return [n for n in names if any(n == k or k.endswith('*') and n.startswith(k[:-1]) for k in keys)]
plates = {f[3:-4]: f for f in os.listdir('plates') if not f.endswith('_hole.png')}
paper = np.load('out/paper.npy'); body = nd.binary_erosion((src[..., 3] > 246) & ~nd.binary_dilation(paper, iterations=1), iterations=1); inside = np.clip(nd.gaussian_filter(body.astype(float), .6) * 1.6 - .6, 0, 1)
def poly(p, soft=2.):
    from PIL import ImageDraw
    m = Image.new('L', (W * 2, H * 2), 0); ImageDraw.Draw(m).polygon([(x * 2, y * 2) for x, y in p], fill=255); return nd.gaussian_filter(np.asarray(m.resize((W, H), Image.BOX)) / 255., soft)
# behind the fingers there is nothing but air: no hair may be painted left of this line
AIR = poly([(330, 150), (330, 188), (323, 206), (313, 222), (309, 240), (306, 254), (292, 264), (262, 258), (240, 268), (228, 304), (200, 348), (160, 376), (0, 420), (0, 1216), (832, 1216), (832, 0), (330, 0)])
FLOWER = 1 - np.clip(nd.gaussian_filter(nd.binary_dilation((lab == idx['flower']) & (xx > 486), iterations=2).astype(float), 1.2) * 1.3, 0, 1)      # behind the outer half of the flower there is air too
SLEEVE = poly([(336, 261), (326, 263), (312, 269), (299, 278), (287, 290), (276, 303), (262, 315), (248, 323), (232, 329), (130, 360), (130, 700), (832, 700), (832, 261)], .7)     # no cloth above her shoulder
HAIR = {'hair_back', 'hair_locks', 'crown', 'fringe', 'lock_front'}
def plate(n):
    p = rgba(('filled/' if os.path.exists('filled/' + plates[n]) else 'plates/') + plates[n]); hole = np.asarray(Image.open('plates/' + plates[n][:-4] + '_hole.png')) > 0
    seen = ~hole & (p[..., 3] > 5); whole = np.pad(hole | seen, 12, mode='edge')
    ball = np.hypot(*np.mgrid[-5:6, -5:6]) <= 5.2; calm = nd.binary_opening(nd.binary_closing(whole, ball), ball)[12:-12, 12:-12]      # no rags: what is painted ends in a round line
    k = np.clip(nd.gaussian_filter((calm & (hole | seen)).astype(float), 1.6) * 2 - .75, 0, 1) * inside * (AIR * FLOWER if n in HAIR else SLEEVE if n in ('sleeve_out', 'sleeve_in', 'sleeve_l', 'collar', 'top') else 1)
    near_seen = nd.distance_transform_edt(~seen) < 1.6; k = np.where(near_seen, np.maximum(k, inside), k)
    p[..., 3] = np.where(hole, p[..., 3] * k, p[..., 3]); return p
def st(n, like=None):
    s = rgba(f'st/{n}.png')
    if like is not None:                                      # the same colours as the drawing, seen from afar
        m = (like & (s[..., 3] > 240)).astype(float); g = nd.gaussian_filter(m, 14) + 1e-4
        for c in range(3): s[..., c] = (s[..., c] + nd.gaussian_filter((src[..., c] - s[..., c]) * m, 14) / g * np.clip(g * 8, 0, 1)).clip(0, 255)
    return s
parts = []                                                     # name, picture, kind, how near (parallax), how loose
def put(name, pic, kind, near=0., loose=1.): parts.append([name, pic, kind, near, loose])
def split(pl, keys, kind, near=0., loose=1., base=None):
    p = plate(pl) if base is None else base; g = group(*keys); own = np.stack([nd.distance_transform_edt(lab != idx[n]) if (lab == idx[n]).any() else np.full((H, W), 1e9) for n in g]); who = own.argmin(0)
    for i, n in enumerate(g):
        q = p.copy(); mine = (who == i) & (own[i] < 45); soft = np.clip(nd.gaussian_filter(nd.binary_dilation(mine, iterations=1).astype(float), .7) * 1.15, 0, 1) if len(g) > 1 else 1.   # neighbours overlap by a pixel: no gaps
        q[..., 3] *= soft; put(n, q, kind, near, loose(n) if callable(loose) else loose)
def over(base, top, mask):                                     # top laid upon base inside mask
    a = (top[..., 3] / 255 * mask)[..., None]; r = base.copy(); A = a + base[..., 3:] / 255 * (1 - a); r[..., :3] = (top[..., :3] * a + base[..., :3] * base[..., 3:] / 255 * (1 - a)) / np.maximum(A, 1e-3); r[..., 3] = A[..., 0] * 255; return r
lab = np.where(lab == idx['brow_l'], idx['bang_a'], lab)          # this brow is drawn upon the hair and stays there
own = lambda *k: np.isin(lab, [idx[n] for n in group(*k)])
back = st('back hair', own('lock_r*', 'lock_l1', 'lock_l4', 'lock_l5', 'shade_*')); back[..., 3] *= inside * AIR * FLOWER
def over(base, top, mask):                                     # top laid upon base inside mask
    a = (top[..., 3] / 255 * mask)[..., None]; r = base.copy(); A = a + base[..., 3:] / 255 * (1 - a); r[..., :3] = (top[..., :3] * a + base[..., :3] * base[..., 3:] / 255 * (1 - a)) / np.maximum(A, 1e-3); r[..., 3] = A[..., 0] * 255; return r
near_head = ['shade_b', 'shade_r1', 'shade_m']; nh = own(*near_head); good = nd.binary_erosion(nh, iterations=2) & ~nd.binary_dilation((src[..., :3].min(2) > 168) & (xx < 360) & (yy < 262), iterations=2); d, (iy, ix) = nd.distance_transform_edt(~good, return_indices=True); q = src.copy(); q[..., :3] = src[iy, ix, :3]; q[..., 3] = 255
put('hair_back', over(back, q, np.clip(nd.gaussian_filter((nh | ((d < 5) | (d < 60) & (xx < 366) & (yy > 140) & (yy < 262)) & (back[..., 3] > 128)).astype(float), 1.2) * 1.4 - .3, 0, 1)), 'hair')
split('hair_back', ['shade_r2', 'shade_r3', 'shade_r4', 'shade_r5', 'shade_l*'], 'lock', -.3, .5)
split('hair_locks', ['lock_r*', 'lock_l1', 'lock_l2', 'lock_l3', 'lock_l4', 'lock_l5', 'lock_l6', 'lock_l7', 'lock_l8', 'lock_l9', 'curl_*', 'wisp_*'], 'lock', 0, lambda n: 2.4 if n.startswith('wisp') else 1.6 if n.startswith('curl') else 1.)
for pl, keys, loose in (('hem_back', ['hem_back'], 1.0), ('feet', ['foot_back', 'foot'], 0), ('hem', ['hem'], 1.25), ('skirt', ['side_*', 'skirt'], 1.0), ('ruffle', ['ruffle_*'], .8), ('fold', ['fold_*'], .7), ('over', ['over_*'], .6), ('belt', ['belt'], 0)): split(pl, keys, 'body', 0, loose)
split('sleeve_out', ['sleeve_l_out'], 'sleeve_l', 0, 1.2); split('sleeve_in', ['sleeve_l_in'], 'sleeve_l', 0, 1.)
split('cuff', ['cuff_r'], 'sleeve_r', 0, 1.2); split('hand_r', ['hand_r'], 'sleeve_r', 0, 0); split('sleeve_r', ['sleeve_r'], 'sleeve_r')
nk = st('neck'); nk = np.roll(nk, 3, 0); neck = over(plate('neck') * 0, nk, np.ones((H, W))); neck = over(neck, src, nd.gaussian_filter(own('neck').astype(float), .5)); put('neck', neck, 'neck', 0, 0)
split('sleeve_l', ['sleeve_l'], 'sleeve_l'); split('inner', ['inner'], 'body', 0, 0); split('top', ['top'], 'body', 0, 0); split('collar', ['collar_*'], 'body', .15, 0); split('bow', ['tail_*'], 'body', .3, 2.); split('bow', ['bow_*'], 'body', .4, .5)
# the face: skin without eyes, then each thing on it for itself
# ---- the face. Round things are cut with round knives: shapes drawn four times as large, so that no edge is a staircase.
from PIL import ImageDraw
from skimage.morphology import convex_hull_image
def big(draw): m = Image.new('L', (W * 4, H * 4), 0); draw(ImageDraw.Draw(m)); return np.asarray(m.resize((W, H), Image.BOX)) / 255.
def oval(cx, cy, rx, ry, turn=0., grow=0.):
    t = np.linspace(0, 2 * np.pi, 90); x, y = (rx + grow) * np.cos(t), (ry + grow) * np.sin(t); c, s = np.cos(turn), np.sin(turn); return big(lambda d: d.polygon([((cx + u * c - v * s + .5) * 4, (cy + u * s + v * c + .5) * 4) for u, v in zip(x, y)], fill=255))
def spread(rgb, good):                                         # colours run on from where they are good
    d, (iy, ix) = nd.distance_transform_edt(~good, return_indices=True); r = rgb[iy, ix]; k = np.clip(d / 2, 0, 1)[..., None]; return r * (1 - k) + np.dstack([nd.gaussian_filter(r[..., c], 1.4) for c in range(3)]) * k
EYES = dict(l=(377.7, 188.6, 9.4, 11.5, -.12), r=(433.4, 175.8, 9.6, 12.2, -.12)); lum = src[..., :3] @ np.array([.3, .59, .11])
marks = own('iris_*', 'white_*', 'lash_*', 'pupil_*', 'shine_*', 'glow_*', 'brow_r', 'mouth', 'nose', 'lid_r', 'lower_*'); round_eyes = sum(oval(x, y + 1, 24, 21) for x, y, *_ in EYES.values()) > .5
skin = own('face') & ~nd.binary_dilation(marks, iterations=2) & ~round_eyes; fc = st('face', skin)
tone = np.median(src[176:182, 392:408, :3].reshape(-1, 3), 0); under = nd.gaussian_filter((nd.distance_transform_edt(~own('face', 'iris_*', 'white_*', 'lash_*')) > 1.5).astype(float), 1.5)[..., None] * .9
fc[..., :3] = fc[..., :3] * (1 - under) + (tone * np.array([.985, .955, .965])) * under                     # beneath the fringe: the same skin, a little in the shade
clean = spread(src[..., :3], skin & (np.abs(src[..., :3] - tone).sum(2) < 60)); near_eye = nd.gaussian_filter(round_eyes.astype(float), 1.5)[..., None]; fc[..., :3] = fc[..., :3] * (1 - near_eye) + np.dstack([nd.gaussian_filter(clean[..., c], 3) for c in range(3)]) * near_eye
face = over(fc, src, np.clip(nd.gaussian_filter(nd.binary_erosion(skin, iterations=1).astype(float), .8), 0, 1))
split('ears', ['ear_*'], 'face', 0, 0); put('face', face, 'face', 0, 0)
for s, (cx, cy, rx, ry, turn) in EYES.items():
    seen = own('iris_' + s, 'pupil_' + s, 'shine_' + s, 'glow_' + s); white = own('white_' + s)
    # the opening of the eye: everything the lashes frame, a little under the upper lash
    hull = convex_hull_image(white | seen & (oval(cx, cy, rx, ry, turn) > .5)); slot = np.clip(nd.gaussian_filter(np.kron(hull, np.ones((4, 4))).astype(float), 3).reshape(H, 4, W, 4).mean((1, 3)) * 2.2 - .45, 0, 1); slot = np.maximum(slot, oval(cx, cy - 1, rx, ry - 2.5, turn, .6))
    pure = white & (lum > 225) & (oval(cx, cy, rx, ry, turn, 2.4) < .02); w = src.copy(); w[..., :3] = spread(src[..., :3], pure); shade = np.clip((cy - 3 - yy) / 10, 0, 1)[..., None] * slot[..., None]; w[..., :3] = w[..., :3] * (1 - .16 * shade * np.array([1.2, 1.1, .6])); w[..., 3] = slot * 255; put('white_' + s, w, 'eye', .03, 0); print('eye', s, 'opening', round(float((slot > .5).any(0).sum()), 1), 'x', int((slot > .5).any(1).sum()))
    ball = oval(cx, cy, rx, ry, turn); good = seen & ~own('shine_' + s) & (oval(cx, cy, rx, ry, turn, -.4) > .6); i = src.copy(); i[..., :3] = spread(src[..., :3], good); rim = np.clip(ball - oval(cx, cy, rx, ry, turn, -1.1), 0, 1)[..., None] * .3; i[..., :3] = i[..., :3] * (1 - rim) + np.array([92, 92, 138.]) * rim; i[..., 3] = ball * 255; put('iris_' + s, i, 'iris', .03, 0)
    hy, hx = np.where(own('shine_' + s)); q = np.zeros((H, W, 4)); q[..., :3] = 255; q[..., 3] = oval(hx.mean(), hy.mean(), 1.45, 1.7) * 245; put('shine_' + s, q, 'iris', .03, -.3)
    # all the lines round the eye in one piece: upper lash with its tip, fold of the lid, lower lash
    zone = (oval(cx, cy - 1, 27, 24, turn) > .5) & own('face', 'lash_' + s, 'white_' + s, 'iris_' + s, 'lid_r', 'lower_' + s, 'pupil_' + s) & ~nd.binary_dilation(own('ear_*'), iterations=2); base = face[..., :3] @ np.array([.3, .59, .11]); inner = nd.gaussian_filter((oval(cx, cy, rx, ry, turn, .8) > .5).astype(float), .5)
    dark = np.clip((base - lum - 7) / 120, 0, 1); lash = own('lash_' + s); al = np.where(lash, np.clip(dark * 1.35, 0, 1), dark * (1 - slot) * (1 - inner)) * zone; al = np.maximum(al, nd.gaussian_filter((lash & (lum < 150)).astype(float), .45) * .98) ; al *= np.clip(nd.gaussian_filter(zone.astype(float), .6) * 1.6 - .3, 0, 1)
    al = np.where(slot > .5, np.maximum(al, nd.gaussian_filter(al, .7) * .9), al); q = src.copy(); ink = src[..., :3]; q[..., :3] = np.where(al[..., None] > .05, (ink - face[..., :3] * (1 - al[..., None])) / np.maximum(al[..., None], .05), ink).clip(0, 255); q[..., :3] = np.minimum(q[..., :3], ink); q[..., 3] = al * 255; put('lash_' + s, q, 'eye', .03, 0)
def line(n, near):                                             # lines without the skin round them: how dark they are is how solid they are
    m = nd.binary_dilation(own(n), iterations=1); q = src.copy(); base = face[..., :3] @ np.array([.3, .59, .11]); al = np.clip((base - lum) / np.maximum(base - np.percentile(lum[own(n)], 12), 8), 0, 1) * m
    q[..., :3] = np.where(al[..., None] > .02, ((src[..., :3] - face[..., :3] * (1 - al[..., None])) / np.maximum(al[..., None], .02)).clip(0, 255), src[..., :3]); q[..., 3] = al * 255; put(n, q, 'face', near, 0)
sp = np.zeros((H, W, 4)); pic = rgba(sys.argv[3] + '/speaking.webp'); fx, fy = 415 - 88, 195 - 88; sp[fy:fy+176, fx:fx+176] = pic
near_mouth = np.clip(nd.gaussian_filter((oval(412, 221, 17, 12, -.12) > .5).astype(float), 1.6), 0, 1); gap = np.median((sp[..., :3] - face[..., :3])[(near_mouth > .1) & (near_mouth < .4)], 0); sp[..., :3] = (sp[..., :3] - gap).clip(0, 255); sp[..., 3] *= near_mouth; put('laugh', sp, 'face', .10, 0)
for n, near in (('mouth', .10), ('nose', .30), ('brow_r', .05)): line(n, near)
cr = plate('crown'); cr[..., 3] *= np.clip((xx - 372) / 8, 0, 1); split('crown', ['crown_r'], 'front', -.1, base=cr); split('fringe', ['bang_*', 'fringe'], 'front', .12); ll = own('lock_l'); sf = st('front hair', ll); reach = nd.gaussian_filter((nd.distance_transform_edt(~ll) < 16).astype(float), 2) * np.clip((xx - 304) / 6, 0, 1) * (xx < 352) * np.clip((yy - 214) / 8, 0, 1); sf[..., 3] *= reach * AIR * np.clip((nd.minimum_filter(sf[..., :3] @ np.array([.3, .59, .11]), 3) - 118) / 20, 0, 1)
strand = src.copy(); strand[..., 3] *= np.clip(nd.gaussian_filter(ll.astype(float), .5) * 1.3 - .3, 0, 1); put('lock_l', over(sf, strand, np.ones((H, W))), 'front', .06, 1.5); 
split('ornament', ['shell', 'flower'], 'front', .2, 0); split('ahoge', ['ahoge'], 'front', 0, 1); split('arm', ['forearm', 'hand'], 'arm', 0, 0)
# ---- where each lock hangs: the end that is nearest to the crown
def root(p, kind):
    ys, xs = np.where(p[..., 3] > 90); d = np.hypot(xs - 420, (ys - 110) * 1.0); r = d <= np.percentile(d, 6); return float(xs[r].mean()), float(ys[r].mean()), float(np.percentile(np.hypot(xs - xs[r].mean(), ys - ys[r].mean()), 97))
shutil.rmtree(out, ignore_errors=True); os.makedirs(out); rows = []; see = np.zeros((H, W, 4))
for name, p, kind, near, loose in parts:
    p = p.clip(0, 255); m = p[..., 3] > 5
    if m.sum() < 4: print('empty', name); continue
    ys, xs = np.where(m); b = max(xs.min() - 2, 0), max(ys.min() - 2, 0), min(xs.max() + 3, W), min(ys.max() + 3, H); q = p.copy()
    d, (iy, ix) = nd.distance_transform_edt(p[..., 3] < 24, return_indices=True); q[..., :3] = p[iy, ix, :3]            # colours run on under the clear rim: no pale seams
    Image.fromarray(q.round().astype('uint8')).crop(b).save(f'{out}/{name}.webp', quality=92, alpha_quality=96, method=6, exact=True)
    rx, ry, far = root(p, kind); rows.append(f'{name} {kind} {b[0]} {b[1]} {b[2]} {b[3]} {rx:.0f} {ry:.0f} {max(far, 4):.0f} {near:g} {loose:g}'); see = over(see, p, np.ones((H, W)))
open(out + '/parts.txt', 'w', newline='\n').write('# name kind left top right bottom root-x root-y length near loose; from the back to the front\n' + '\n'.join(rows) + '\n')
flat = lambda p: p[..., :3] * p[..., 3:] / 255 + np.array([200, 212, 202.]) * (1 - p[..., 3:] / 255)
ref = src.copy(); ref[np.load('out/paper.npy'), 3] = 0; diff = np.abs(flat(see) - flat(ref)).max(2); print(len(rows), 'layers,', sum(os.path.getsize(f'{out}/{f}') for f in os.listdir(out)) // 1024, 'KB; pixels that differ much from the drawing:', int((diff > 40).sum()), f'= {(diff > 40).sum() / (src[..., 3] > 20).sum():.2%}')
Image.fromarray(np.hstack([flat(ref), flat(see), np.repeat(255 - diff[..., None].clip(0, 85) * 3, 3, 2)]).astype('uint8')).save(show + '/together.png'); Image.fromarray(np.hstack([flat(ref)[20:300, 260:560], flat(see)[20:300, 260:560]]).astype('uint8')).resize((1800, 840), Image.LANCZOS).save(show + '/together_head.png')
