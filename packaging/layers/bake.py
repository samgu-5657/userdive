"""bake.py PARTS MAPS DRAWN OUT: brings what was painted over the key poses (straight, left, right) back to the layers it was painted on. Every pixel of a
layer knows where it went (map_*.bin from the test Her_turns_can_be_laid_out); where it was seen, it takes over what the painter changed there."""
import sys, os
import numpy as np, cv2
from PIL import Image
parts, maps, drawn, out = sys.argv[1:5]; rows = [l.split() for l in open(parts + '/parts.txt') if l[0] != '#']; read = lambda f: cv2.cvtColor(cv2.imread(f), cv2.COLOR_BGR2RGB).astype(np.float32)
TAKE = dict(lock_r1=1, lock_r2=2, crown_r=2, bang_a=2, fringe=2, bang_r=2, lock_l=2, ahoge=2, face=2, ear_r=2, ear_l=2)
pic = {r[0]: np.asarray(Image.open(f'{parts}/{r[0]}.webp').convert('RGBA')).astype(np.float32) for r in rows}
first = [r for r in rows if r[1] not in ('front', 'arm', 'eye', 'iris')]; eyes = [r for r in rows if r[1] in ('eye', 'iris')]; late = [r for r in rows if r[1] in ('front', 'arm')]; order = [r[0] for r in rows if r not in eyes and rows.index(r) < rows.index(late[0])] + [r[0] for r in eyes] + [r[0] for r in rows if r not in eyes and rows.index(r) >= rows.index(late[0])]
def pose(name):
    raw = np.fromfile(f'{maps}/map_{name}.bin', '<f4').reshape(-1, 2); m, at = {}, 0
    for r in rows: h, w = pic[r[0]].shape[:2]; m[r[0]] = raw[at:at + w * h].reshape(h, w, 2); at += w * h
    assert at == len(raw); top = np.full((1024, 1024), -1, np.int16); hidden = {'laugh'} | ({'ear_l'} if name == 'left_60' else set())
    for i, n in enumerate(order):
        if n in hidden: continue
        h, w = pic[n].shape[:2]; k = 4; a = cv2.resize(pic[n][..., 3], (w * k, h * k), interpolation=cv2.INTER_LINEAR); q = cv2.resize(m[n], (w * k, h * k), interpolation=cv2.INTER_LINEAR); x, y = q[..., 0].round().astype(int), q[..., 1].round().astype(int); ok = (a > 120) & (x >= 0) & (x < 1024) & (y >= 0) & (y < 1024); top[y[ok], x[ok]] = i
    near = cv2.dilate(np.isin(top, [order.index(n) for n in ('mouth', 'nose', 'brow_r')] + [order.index(e[0]) for e in eyes]).astype(np.uint8), np.ones((19, 19), np.uint8)) > 0; top[near & (top == order.index('face'))] = -1      # what was changed on mouth, nose and brow belongs to them, not to the skin round them
    change = read(f'{drawn}/{name}.png') - read(f'{maps}/{name}.png'); return m, top, change
def carry(n, p, s):                                            # what the painter changed on this layer, and where the layer was seen
    m, top, change = p; h, w = pic[n].shape[:2]; q = cv2.resize(m[n], (w * s, h * s), interpolation=cv2.INTER_LINEAR); seen = (top == order.index(n)).astype(np.uint8); seen = cv2.erode(cv2.morphologyEx(seen, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)), np.ones((5, 5), np.uint8)); seen = cv2.GaussianBlur(seen.astype(np.float32), (0, 0), 1.6)
    take = lambda im: cv2.remap(im, q[..., 0], q[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0); a = cv2.resize(pic[n][..., 3], (w * s, h * s)); return take(change), take(seen) * np.clip((a - 200) / 50, 0, 1)
P = {k: pose(k) for k in ('left_01', 'right_01', 'left_60', 'right_60')}
for d in ('fine', 'turned_l', 'turned_r'): os.makedirs(f'{out}/{d}', exist_ok=True)
for n, s in TAKE.items():
    h, w = pic[n].shape[:2]; base = cv2.resize(pic[n], (w * s, h * s), interpolation=cv2.INTER_CUBIC).clip(0, 255); a, b = carry(n, P['left_01'], s), carry(n, P['right_01'], s); v = np.maximum(a[1], b[1])[..., None]; mid = (a[0] * a[1][..., None] + b[0] * b[1][..., None]) / np.maximum(a[1] + b[1], 1e-3)[..., None]
    soft = cv2.GaussianBlur(cv2.resize(pic[n][..., 3], (w * s, h * s), interpolation=cv2.INTER_LINEAR) / 255, (0, 0), 1.1 * s); g = np.clip((soft - .30) / .34, 0, 1); edge = base[..., 3] if n in ('hair_back', 'lock_r1', 'lock_r2', 'ahoge') else 255 * np.where(soft < .97, g * g * (3 - 2 * g), 1)      # a round edge instead of stairs
    def save(d, rgb): Image.fromarray(np.dstack([rgb, edge]).round().clip(0, 255).astype('uint8')).save(f'{out}/{d}/{n}.webp', quality=90, alpha_quality=96, method=6, exact=True)
    front = base[..., :3] + mid * v; save('fine', front); line = f'{n:10} seen straight {v.mean():.0%}'
    for d, k in (('turned_l', 'left_60'), ('turned_r', 'right_60')): c, u = carry(n, P[k], s); u = u[..., None]; save(d, front * (1 - u) + (base[..., :3] + c) * u); line += f', {d[-1]} {u.mean():.0%}'
    print(line)
print(sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(out) for f in fs) // 1024, 'KB')
