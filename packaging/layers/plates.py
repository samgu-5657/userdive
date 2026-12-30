"""plates.py: the parts sorted into plates from the back to the front, each with the places that something in front of it hides and that movement will uncover."""
import sys, json, os
import numpy as np
from PIL import Image
from scipy import ndimage as nd
im = np.asarray(Image.open('in/tide.png')).astype(float); lab = np.load('out/fine_raw.npy'); names = json.load(open('out/fine.json')); a = im[..., 3] / 255; H, W = lab.shape
def part(*keys): return np.isin(lab, [i for i, n in enumerate(names, 1) if any(n == k or k.endswith('*') and n.startswith(k[:-1]) for k in keys)])
# back to front; reach: how many pixels may come to light when what lies in front moves away
PLATES = [('hair_back', ['shade_*'], 60), ('hair_locks', ['lock_r*', 'lock_l1', 'lock_l2', 'lock_l3', 'lock_l4', 'lock_l5', 'lock_l6', 'lock_l7', 'lock_l8', 'lock_l9', 'curl_*', 'wisp_*'], 26),
 ('hem_back', ['hem_back'], 26), ('feet', ['foot', 'foot_back'], 30), ('hem', ['hem'], 26), ('skirt', ['skirt', 'side_*'], 26), ('ruffle', ['ruffle_*'], 24), ('fold', ['fold_*'], 20), ('over', ['over_*'], 18), ('belt', ['belt'], 14),
 ('sleeve_out', ['sleeve_l_out'], 60), ('sleeve_in', ['sleeve_l_in'], 24), ('cuff', ['cuff_r'], 24), ('hand_r', ['hand_r'], 12), ('sleeve_r', ['sleeve_r'], 14), ('sleeve_l', ['sleeve_l'], 50), ('neck', ['neck'], 34), ('inner', ['inner'], 16), ('top', ['top'], 30), ('collar', ['collar_*'], 16), ('bow', ['bow_*', 'tail_*'], 8),
 ('ears', ['ear_*'], 12), ('face', ['face'], 34), ('features', ['iris_*', 'white_*', 'lash_*', 'pupil_*', 'shine_*', 'glow_*', 'brow_*', 'mouth', 'nose', 'lid_r', 'lower_*'], 0),
 ('crown', ['crown_r', 'tuft'], 14), ('fringe', ['fringe', 'bang_*'], 12), ('lock_front', ['lock_l'], 10), ('ornament', ['shell', 'flower'], 6), ('ahoge', ['ahoge'], 4), ('arm', ['forearm', 'hand'], 6)]
done = set(); [done.update(np.unique(lab[part(*k)])) for _, k, _ in PLATES]; print('in no plate:', [n for i, n in enumerate(names, 1) if i not in done and (lab == i).any()])
# A line between two parts belongs whole to the one in front, or half of it would stay behind when that one moves.
rank = np.full(len(names) + 1, -1); [rank.__setitem__(np.unique(lab[part(*k)]), i) for i, (_, k, _) in enumerate(PLATES)]; rank[0] = -1
tone = im[..., :3] @ np.array([.3, .59, .11]); dark = nd.grey_closing(tone, size=9) - tone
for _ in range(3):
    best, who = rank[lab].copy(), lab.copy()
    for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
        o = np.roll(lab, (dy, dx), (0, 1)); better = rank[o] > best; best = np.where(better, rank[o], best); who = np.where(better, o, who)
    fine = np.isin(lab, [i for i, n in enumerate(names, 1) if n.startswith(('iris', 'white', 'lash', 'pupil', 'shine', 'glow', 'brow', 'mouth', 'nose', 'lid', 'lower'))]); small = np.isin(who, [i for i, n in enumerate(names, 1) if n.startswith(('white', 'pupil', 'shine', 'glow', 'nose', 'brow', 'mouth', 'lower', 'lid'))])
    lab = np.where((lab > 0) & (rank[who] > rank[lab]) & (dark > 14) & ~fine & ~small, who, lab)
np.save('out/fine.npy', lab)
lab[lab == names.index('brow_l') + 1] = names.index('bang_a') + 1        # drawn upon the hair, stays with it
yy_, xx_ = np.mgrid[:H, :W]; f_ = names.index('face') + 1; thin = (lab == f_) & ~nd.binary_opening(lab == f_, np.hypot(*np.mgrid[-3:4, -3:4]) <= 3.2) & (yy_ < 173) & (xx_ > 380) & (xx_ < 419); lab[thin] = names.index('fringe') + 1      # slits between the ends of the fringe
t_ = names.index('tuft') + 1; pale = (lab == t_) & (im[..., :3].min(2) > 226); lab[nd.binary_opening(pale, iterations=1) | pale & (nd.uniform_filter(pale.astype(float), 5) > .45)] = 0; lab[lab == t_] = names.index('lock_l') + 1      # white paper beside her hair; the thin strands there go with the lock
own = [part(*k) for _, k, _ in PLATES]
h_ = names.index('hand') + 1; lab[(lab == h_) & (xx_ > 288) & (yy_ < 224) & ((im[..., 0] < im[..., 2] + 5) | (im[..., :3].min(2) > 243))] = 0         # a corner of paper and hair between the little finger and her head
lab[(lab == h_) & ~np.isin(nd.label(lab == h_)[0], [1 + int(np.argmax(nd.sum(lab == h_, nd.label(lab == h_)[0], range(1, nd.label(lab == h_)[1] + 1))))])] = 0
own = [part(*k) for _, k, _ in PLATES]
hair_i = names.index('lock_l2') + 1                                 # threads of hair beside the sleeve that were counted as cloth
for n in ('sleeve_l_out', 'top', 'sleeve_l'):
    l, c = nd.label(lab == names.index(n) + 1, np.ones((3, 3))); size = nd.sum(l > 0, l, range(1, c + 1))
    for i in np.where(size < size.max() * .2)[0]: lab[l == i + 1] = hair_i
np.save('out/fine.npy', lab)
own = [part(*k) for _, k, _ in PLATES]; os.makedirs('plates', exist_ok=True); total = 0
for i, (name, _, reach) in enumerate(PLATES):
    m = own[i]; front = np.any(own[i + 1:], axis=0) if i + 1 < len(own) else np.zeros_like(m)
    if not m.any(): print(name, 'EMPTY'); continue
    if reach and name not in ('features',): m = m & ~(nd.binary_dilation(front, iterations=1) & (dark > 5)) & ~(nd.binary_dilation(part('bow_*', 'tail_*'), iterations=2) if name in ('top', 'belt') else np.zeros_like(m))
    hole = (front | own[i] & ~m) & (nd.distance_transform_edt(~m) <= reach)
    if name in ('collar', 'top', 'inner'): hole &= ~((np.mgrid[:H, :W][1] < 332) & (np.mgrid[:H, :W][0] < 300))          # her collar ends there
    # start from the nearest colours, softer the further away: the painter gets something to go by
    tint = (im[..., 0] > im[..., 2] + 4) if name in ('sleeve_out', 'sleeve_in', 'sleeve_l') else np.zeros_like(m)          # the warm rim beside the arm is not cloth
    solid = nd.binary_erosion(m & (a > .9) & ~nd.binary_dilation(tint, iterations=2), iterations=1); solid = solid if solid.sum() > 30 else m & (a > .5); rgb = im[..., :3]; fill = np.zeros_like(rgb); w = np.zeros((H, W)); dist = nd.distance_transform_edt(~solid)
    for s in (2, 5, 11, 22, 44):
        g = nd.gaussian_filter(solid.astype(float), s) + 1e-7; t = np.clip(1 - np.abs(np.log2((dist + 1) / (s * 1.4))) / 1.6, 0, 1) * (g > 1e-5); w += t
        for c in range(3): fill[..., c] += nd.gaussian_filter(rgb[..., c] * solid, s) / g * t
    fill = np.where(w[..., None] > .01, fill / np.maximum(w, .01)[..., None], 255); alpha = np.where(m, a, hole.astype(float)); out = np.where(m[..., None], rgb, fill)
    Image.fromarray(np.dstack([out, alpha * 255]).round().astype('uint8')).save(f'plates/{i:02}_{name}.png'); Image.fromarray((hole * 255).astype('uint8')).save(f'plates/{i:02}_{name}_hole.png'); total += int(hole.sum())
    print(f'{i:02} {name:12} seen {int(m.sum()):7} hidden {int(hole.sum()):6}')
print('to paint', total)
ks = [f for f in sorted(os.listdir('plates')) if not f.endswith('_hole.png')]; sheet = Image.new('RGB', (208 * 10, 304 * 3), 'white')
for j, f in enumerate(ks):
    p = Image.open('plates/' + f); g = Image.new('RGBA', p.size, (140, 180, 150, 255)); g.alpha_composite(p); h = np.asarray(Image.open('plates/' + f[:-4] + '_hole.png')) > 0; q = np.asarray(g.convert('RGB')).copy(); e = h & ~nd.binary_erosion(h, iterations=2); q[e] = (255, 0, 0); sheet.paste(Image.fromarray(q).resize((208, 304), Image.LANCZOS), (j % 10 * 208, j // 10 * 304))
sheet.save(sys.argv[1] + '/plates.png')
