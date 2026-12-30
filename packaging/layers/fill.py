"""fill.py: paints the hidden part of every plate. First what See-through saw behind things, else colours that run on; then ComfyUI draws strands and folds."""
import sys, os, time
import numpy as np
from PIL import Image, ImageFilter
from scipy import ndimage as nd
import paint
H, W = 1216, 832
paint.BAD += ', ribbon, bow, collar, buttons, face, eyes, hands, arms'
def rgba(f): return np.asarray(Image.open(f).convert('RGBA')).astype(float)
# plate: (layer of See-through or None, words, how freely to paint)
JOBS = {
 'hair_back': ('back hair', 'long flowing wavy hair, hair strands, back hair, periwinkle hair, indigo shadows, close-up of hair only, no humans', .5),
 'hair_locks': ('back hair', 'long wavy curly hair, hair strands, periwinkle and pink gradient hair, close-up of hair only, no humans', .5),
 'hem': (None, 'light blue pleated frilled skirt hem, soft fabric folds, close-up of fabric, no humans', .55),
 'hem_back': (None, 'inside of a blue skirt, shaded fabric folds, close-up of fabric, no humans', .5),
 'skirt': (None, 'long white skirt, soft vertical folds, close-up of fabric, no humans', .5),
 'ruffle': (None, 'pale blue ruffled skirt layer, soft vertical folds, close-up of fabric, no humans', .5),
 'over': (None, 'navy blue overskirt, vertical folds, close-up of fabric, no humans', .5),
 'top': (None, 'plain white cloth, soft folds, close-up of fabric, no humans', .4),
 'sleeve_out': (None, 'wide blue sleeve, soft folds, close-up of fabric, no humans', .45),
 'sleeve_l': (None, 'white wide sleeve, soft folds, close-up of fabric, no humans', .45),
 'crown': ('front hair', 'periwinkle hair, shiny hair strands, close-up of hair only, no humans', .45),
}
files = {f[3:-4]: f for f in sorted(os.listdir('plates')) if not f.endswith('_hole.png')}
os.makedirs('filled', exist_ok=True); t0 = time.time(); shows = []
for name in (sys.argv[2].split(',') if len(sys.argv) > 2 else JOBS):
    src, words, free = JOBS[name]; f = files[name]; p = rgba('plates/' + f); hole = np.asarray(Image.open('plates/' + f[:-4] + '_hole.png')) > 0
    rgb, al = p[..., :3].copy(), p[..., 3] / 255
    if src:                                                   # grey noise is what See-through gives where it saw nothing: do not take that
        s = rgba(f'st/{src}.png'); grey = nd.uniform_filter(s[..., :3].max(2) - s[..., :3].min(2), 9) < 22; dull = grey & (s[..., :3].mean(2) < 200)
        use = hole & (s[..., 3] > 200) & ~dull; k = nd.gaussian_filter(use.astype(float), 1.5)[..., None] * hole[..., None]; rgb = rgb * (1 - k) + s[..., :3] * k
        if name.startswith('hair'): hole &= s[..., 3] > 60; al = np.where(hole, np.minimum(al, s[..., 3] / 255), al)      # hair ends where See-through lets it end
    ys, xs = np.where(hole)
    white = rgb * al[..., None] + 255 * (1 - al[..., None]); done = white.copy()
    # squares of at most 420 pixels: painted large, so that lines come out fine
    size = 416; y0, y1, x0, x1 = ys.min(), ys.max(), xs.min(), xs.max(); step = 340; tiles = 0
    for ty in range(max(0, y0 - 38), max(1, y1 - 38 + 1), step):
        for tx in range(max(0, x0 - 38), max(1, x1 - 38 + 1), step):
            cy, cx = min(ty, H - size), min(tx, W - size); box = (cx, cy, cx + size, cy + size); m = hole[cy:cy+size, cx:cx+size]
            if m.sum() < 60: continue
            out = paint.paint(Image.fromarray(done.round().clip(0, 255).astype('uint8')).crop(box), Image.fromarray((m * 255).astype('uint8')), words, seeds=(7,), denoise=free)[0]
            done[cy:cy+size, cx:cx+size] = np.asarray(out).astype(float); tiles += 1
    k = (nd.gaussian_filter(hole.astype(float), .8) * hole)[..., None]; rgb = rgb * (1 - k) + done * k
    Image.fromarray(np.dstack([rgb, al * 255]).round().clip(0, 255).astype('uint8')).save(f'filled/{f}'); print(f'{time.time()-t0:4.0f}s {name}: {tiles} squares', flush=True)
