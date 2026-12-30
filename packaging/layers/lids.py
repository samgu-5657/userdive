"""lids.py OUT: cuts the lids out of the thirty drawn pictures: a sheet of 6 x 5 for each eye, from open to shut, twice as fine as the figure."""
import sys
import numpy as np
from PIL import Image
from scipy import ndimage as nd
import blink as b
order = sorted(range(30), key=lambda i: (b.LEVELS[i], i)); zone = b.zone(); K = b.K; w, h = 64, 54
face = np.asarray(Image.open('blink/frame_00.png').convert('RGB')).astype(float)
for s in 'lr':
    cx, half, top, low = b.GEO[s]; mx, my = (b.MID[s][0] + .5 - b.X0) * K, (b.MID[s][1] + .5 - b.Y0) * K; sheet = Image.new('RGBA', (w * 2 * 6, h * 2 * 5))
    for j, i in enumerate(order):
        v = b.LEVELS[i]; f = np.asarray(Image.open(f'blink/frame_{i:02}.png').convert('RGB')).astype(float); u = np.clip((b.xx - cx) / half, -1.3, 1.3); up, down = np.polyval(top, u), np.polyval(low, u); edge = up + (down - up) * .86 * v
        lum = f @ np.array([.3, .59, .11]); body = np.clip((edge + 1.2 * K - b.yy) / (1.2 * K) + .5, 0, 1)            # the lid itself down to the root of the lashes
        hang = np.clip((165 - lum) / 60, 0, 1) * np.clip((edge + (3.2 + 3 * v) * K - b.yy) / K, 0, 1)                     # lashes that hang over the eye
        al = np.maximum(body, hang) if v < .7 else np.ones_like(body); al = al * zone * np.clip(v / .06, 0, 1) * np.clip((half * 1.6 - np.abs(b.xx - cx)) / (3 * K), 0, 1)
        p = Image.fromarray(np.dstack([f, al * 255]).round().clip(0, 255).astype('uint8')); box = (mx - w / 2 * K, my - 30 * K, mx + w / 2 * K, my + 24 * K); sheet.paste(p.resize((w * 2, h * 2), Image.LANCZOS, box=box), (j % 6 * w * 2, j // 6 * h * 2))
    sheet.save(f'{sys.argv[1]}/blink_{s}.webp', quality=92, alpha_quality=96, method=6)
v = [b.LEVELS[i] for i in order]; print(', '.join(f'{x:.4g}f' if x not in (0, 1) else str(int(x)) for x in v))
