"""blink.py guides|paint|sheet [levels]: thirty pictures of one slow blink. The lids are first put where they belong, then drawn by ComfyUI with one and the same seed."""
import sys, os
import numpy as np
from PIL import Image
from scipy import ndimage as nd
P, K = 'out/parts_new/', 4; X0, Y0, N = 295, 75, 220                    # the square of the drawing that is painted, and how much larger the guides are
L = {w[0]: w for w in (l.split() for l in open(P + 'parts.txt') if l[0] != '#')}
def layer(n):
    p = Image.new('RGBA', (832, 1216)); p.paste(Image.open(f'{P}{n}.webp').convert('RGBA'), (int(L[n][2]), int(L[n][3]))); return np.asarray(p.crop((X0, Y0, X0 + N, Y0 + N)).resize((N * K, N * K), Image.LANCZOS)).astype(float)
def on(base, top, mask=1.): a = (top[..., 3] / 255 * mask)[..., None]; return base * (1 - a) + top[..., :3] * a
# closing 0 to 1 over 16 pictures, opening over 14, each of them a place of its own
ease = lambda t: t * t * (3 - 2 * t); LEVELS = [ease(i / 15) for i in range(16)] + [1 - ease((i + .5) / 14) for i in range(14)]
order = list(L); yy, xx = np.mgrid[:N * K, :N * K].astype(float)
back = np.full((N * K, N * K, 3), 250.)
for n in order:
    if L[n][1] in ('eye', 'iris', 'front', 'arm'): continue
    back = on(back, layer(n))
front = [layer(n) for n in order if L[n][1] == 'front']; EYE = {s: {k: layer(f'{k}_{s}') for k in ('white', 'iris', 'shine', 'lash')} for s in 'lr'}
MID = dict(l=(377.7, 188.6), r=(433.4, 175.8)); GEO = {}
for s, e in EYE.items():
    open_ = e['white'][..., 3] > 128; cols = np.where(open_.any(0))[0]; top = np.array([np.where(open_[:, c])[0][0] for c in cols]); low = np.array([np.where(open_[:, c])[0][-1] for c in cols]); x = (cols - cols.mean()) / (np.ptp(cols) / 2)
    GEO[s] = (cols.mean(), np.ptp(cols) / 2, np.polyfit(x, top, 2), np.polyfit(x, low, 2))
def picture(level, lids_only=False):
    im = back.copy(); cover = {}
    for s, e in EYE.items():
        cx, half, top, low = GEO[s]; u = np.clip((xx - cx) / half, -1.25, 1.25); up, down = np.polyval(top, u), np.polyval(low, u); goal = up + (down - up) * .86; edge = up + (goal - up) * level
        near = (np.abs(xx - cx) < half * 1.75) & (np.abs(yy - (up + down) / 2) < 34 * K)
        soft = np.clip((yy - edge) / 2.5 + .5, 0, 1)                      # 1 below the edge of the lid, where the eye is still seen
        for k in ('white', 'iris', 'shine'): im = on(im, e[k], soft * (e['white'][..., 3] / 255 if k != 'white' else 1))
        # the upper lash rides on the edge and grows a little thinner; the lower one stays
        shift = (edge - up); upper = np.clip((up + (down - up) * .55 - yy) / 6 + .5, 0, 1); squash = 1 - .25 * level
        lash = np.dstack([nd.map_coordinates(e['lash'][..., c] * (upper if c == 3 else 1), [up + (yy - edge) / squash, xx], order=1, mode='constant') for c in range(4)]); still = e['lash'].copy(); still[..., 3] *= 1 - upper
        fold = e['lash'].copy(); fold[..., 3] *= upper * np.clip((up - 9 * K / 4 - yy) / 8, 0, 1) * (1 - level) * .9
        im = on(im, still); im = on(im, fold); im = on(im, lash * np.array([1, 1, 1, 1.])); cover[s] = near & (yy < edge + 2.2 * K)
    for f in front: im = on(im, f)
    return im, cover
WORDS = {0: 'open eyes', 1: 'half-closed eyes, drooping eyelids', 2: 'closed eyes, relaxed, long eyelashes'}
def zone():
    m = np.zeros((N * K, N * K))
    for s in 'lr':
        cx, half, top, low = GEO[s]; cy = (np.polyval(top, 0) + np.polyval(low, 0)) / 2; m = np.maximum(m, (((xx - cx) / (half * 1.55)) ** 2 + ((yy - cy) / (19 * K)) ** 2 < 1).astype(float))
    hair = np.max([f[..., 3] for f in front], 0) / 255; return np.clip(nd.gaussian_filter(m * (nd.gaussian_filter(hair, 2) < .3), 3), 0, 1)
if __name__ == '__main__':
    what = sys.argv[1]; which = [int(i) for i in sys.argv[2].split(',')] if len(sys.argv) > 2 else range(30); os.makedirs('blink', exist_ok=True); m = Image.fromarray((zone() * 255).astype('uint8'))
    for i in which:
        im, _ = picture(LEVELS[i]); g = Image.fromarray(im.round().clip(0, 255).astype('uint8')); g.save(f'blink/guide_{i:02}.png')
        if what == 'paint':
            import paint
            v = LEVELS[i]; w = WORDS[0 if v < .25 else 1 if v < .8 else 2]
            out = paint.paint(g, m, f'1girl, solo, original, young adult woman, face, close-up, {w}, indigo eyes, light blush, gentle smile, periwinkle hair', seeds=(11,), denoise=float(sys.argv[3]) if len(sys.argv) > 3 else .38, bad='asymmetrical eyes, thick eyebrows, tears, angry, heavy makeup', soft=6)[0]; out.save(f'blink/frame_{i:02}.png'); print(i, round(v, 2), flush=True)
