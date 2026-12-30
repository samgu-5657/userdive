"""behind.py PARTS: the hair behind her cheek and behind her hand, painted as hair and ended in one clean line; and the side lock without the colour of the ear."""
import sys
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as nd
import paint
P = sys.argv[1]; L = {w[0]: w for w in (l.split() for l in open(P + '/parts.txt') if l[0] != '#')}; W, H = 832, 1216; yy, xx = np.mgrid[:H, :W]
def full(n): p = Image.new('RGBA', (W, H)); p.paste(Image.open(f'{P}/{n}.webp').convert('RGBA'), (int(L[n][2]), int(L[n][3]))); return np.asarray(p).astype(float)
def back(n, a): b = [int(v) for v in L[n][2:6]]; Image.fromarray(a.round().clip(0, 255).astype('uint8')).crop(b).save(f'{P}/{n}.webp', quality=94, alpha_quality=97, method=6, exact=True)
def poly(p, s): m = Image.new('L', (W * 4, H * 4), 0); ImageDraw.Draw(m).polygon([(x * 4, y * 4) for x, y in p], fill=255); return nd.gaussian_filter(np.asarray(m.resize((W, H), Image.BOX)) / 255., s)
h = full('hair_back'); edge = [(345, 120), (333, 150), (326, 172), (320, 192), (314, 212), (309, 232), (306, 250), (304, 268)]; shape = poly(edge + [(420, 268), (420, 120)], .7); zone = poly([(296, 128), (296, 262), (384, 262), (376, 205), (372, 128)], 3)
base = np.array([146, 146, 214.]) * (1 - .16 * np.clip((yy - 150) / 110, 0, 1))[..., None]; streak = (np.sin((xx + (yy - 120) * .32) * .62) * 7 + np.sin((xx + (yy - 120) * .32) * 1.7 + 1) * 4)[..., None]; k = zone[..., None]
h[..., :3] = h[..., :3] * (1 - k) + (base + streak) * k; left = (xx < 384) & (yy > 124) & (yy < 266); h[..., 3] = np.where(left, h[..., 3] * (1 - zone) + 255 * shape * zone, h[..., 3])
a = h[..., 3:] / 255; flat = Image.fromarray((h[..., :3] * a + 255 * (1 - a)).round().astype('uint8')); box = (250, 100, 450, 300); mask = Image.fromarray(((zone * (h[..., 3] > 30)) * 255).astype('uint8'))
new = paint.paint(flat.crop(box), mask.crop(box), 'long flowing straight hair, hair strands hanging down, periwinkle hair, indigo shadows, close-up of hair only, no humans', seeds=(5,), denoise=.58, bad='face, eyes, hand, ornament, flower, stars', soft=6)[0]
n = h[..., :3].copy(); n[100:300, 250:450] = np.asarray(new).astype(float); solid = np.clip((h[..., 3] - 235) / 15, 0, 1)[..., None] * k; h[..., :3] = h[..., :3] * (1 - solid) + n * solid; back('hair_back', h)
for name in ('lock_l', 'bang_a'):                              # warm pixels at its edge are skin and ear, not hair
    q = full(name); warm = nd.binary_dilation((q[..., 0] > q[..., 2] - 8) & (q[..., :3].min(2) < 225) & (q[..., 3] > 0) & (yy > 140), iterations=1); good = (q[..., 3] > 200) & ~warm; d, (iy, ix) = nd.distance_transform_edt(~good, return_indices=True); q[..., :3] = np.where((warm | (q[..., 3] < 200))[..., None] & (yy > 140)[..., None], q[iy, ix, :3], q[..., :3]); back(name, q)
