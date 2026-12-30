"""turn.py GUIDES OUT DENOISE STEP..: she turns her head, sixty pictures to each side. The guides come from the test Her_turns_can_be_laid_out; ComfyUI draws
hair, outline and face over them, always with the same seed, so that neighbours stay alike. Her hand and her clothes are not touched."""
import sys, os
import numpy as np
from PIL import Image
from scipy import ndimage as nd
import paint
guides, out, free, steps = sys.argv[1], sys.argv[2], float(sys.argv[3]), sys.argv[4:]; os.makedirs(out, exist_ok=True); K = 2.56; P = 'out/parts_new/'
L = {w[0]: w for w in (l.split() for l in open(P + 'parts.txt') if l[0] != '#')}
def still(*names):                                             # what stands still and lies in front: her arm, collar and blouse
    m = np.zeros((1216, 832))
    for n in names: p = np.asarray(Image.open(f'{P}{n}.webp').convert('RGBA'))[..., 3] / 255.; x, y = int(L[n][2]), int(L[n][3]); m[y:y+p.shape[0], x:x+p.shape[1]] = np.maximum(m[y:y+p.shape[0], x:x+p.shape[1]], p)
    return np.asarray(Image.fromarray((m[7:407, 215:615] * 255).astype('uint8')).resize((1024, 1024), Image.LANCZOS)) / 255.
keep = nd.binary_dilation(still('hand', 'forearm', 'collar_l', 'collar_r', 'top', 'inner', 'sleeve_l', 'sleeve_r', 'bow_l', 'bow_r') > .4, iterations=3)
yy, xx = np.mgrid[:1024, :1024]; head = (((xx - 500) / 400) ** 2 + ((yy - 420) / 400) ** 2 < 1) & (yy < 740) & ~keep; places = {w[0]: [float(v) for v in w[1:]] for w in (l.split() for l in open(f'{guides}/places.txt'))}
def spot(x, y, a, b): return ((xx - x) / a) ** 2 + ((yy - y) / b) ** 2 < 1
def field(s):                                                  # her eyes and what she wears in her hair are hers: nothing of that is painted anew
    lx, ly, rx, ry, sx, sy, fx, fy, _ = places[s]; m = head & ~spot(lx, ly, 56, 52) & ~spot(rx, ry, 56, 52) & ~spot(sx, sy, 60, 58) & ~spot(fx, fy, 62, 66); return Image.fromarray((nd.gaussian_filter(m.astype(float), 5) * 255).astype('uint8'))
for s in steps:
    side, n = s.split('_'); v = abs(places[s][8]); way = 'to the left of the picture' if side == 'left' else 'to the right of the picture'
    words = ('1girl, solo, original, young adult woman, ' + ('face forward, ' if v < .3 else 'head slightly turned, ' if v < .65 else 'three-quarter view, head turned, ') + f'{way.replace("to the ", "looking ")}, periwinkle hair, long wavy hair, ahoge, indigo eyes, light blush, gentle smile, sailor collar, waving')
    im = paint.paint(Image.open(f'{guides}/{s}.png').convert('RGB'), field(s), words, seeds=(21,), denoise=free, bad='from behind, profile, extra ears, animal ears, hat, asymmetrical eyes, tears, stars, petals, sparkles, flower, hair clip', soft=8)[0]; im.save(f'{out}/{s}.png'); print(s, flush=True)
