"""steady.py GUIDES DRAWN OUT: takes the trembling out of a drawn movement. What the painter added to a guide is compared with what it added to the
neighbours, carried along with the movement; the middle one of five is kept. So a pearl that is there in one picture only goes away."""
import sys, os
import numpy as np, cv2
from concurrent.futures import ThreadPoolExecutor
guides, drawn, out = sys.argv[1:4]; os.makedirs(out, exist_ok=True); read = lambda f: cv2.imread(f).astype(np.float32)
def side(s):
    g = [read(f'{guides}/{s}_{i:02}.png') for i in range(1, 61)]; a = [read(f'{drawn}/{s}_{i:02}.png') - g[i - 1] for i in range(1, 61)]; gray = [cv2.cvtColor(x.astype(np.uint8), cv2.COLOR_BGR2GRAY) for x in g]; yy, xx = np.mgrid[:1024, :1024].astype(np.float32); res = []
    for i in range(60):
        near = [a[i]]
        for k in (-2, -1, 1, 2):
            j = i + k
            if not 0 <= j < 60: continue
            f = cv2.resize(cv2.calcOpticalFlowFarneback(cv2.resize(gray[i], (512, 512)), cv2.resize(gray[j], (512, 512)), None, .5, 4, 21, 2, 5, 1.1, 0), (1024, 1024)) * 2; near.append(cv2.remap(a[j], xx + f[..., 0], yy + f[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE))
        m = np.median(np.stack(near), 0); res.append(m); cv2.imwrite(f'{out}/{s}_{i+1:02}.png', (g[i] + m).clip(0, 255))
    t = lambda r: np.mean([np.abs(p - q)[60:740, 150:850].mean() for p, q in zip(r, r[1:])]); return f'{s}: trembling {t(a):.2f} before, {t(res):.2f} after'
with ThreadPoolExecutor(2) as p: print(*p.map(side, ('left', 'right')), sep='\n')
