"""cut_fine.py: cuts the drawn figure along its own lines. Every part has a few marks; from them the parts grow until they meet at a line."""
import sys, json
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as nd
from skimage.segmentation import watershed
W, H = 832, 1216
im = np.asarray(Image.open('in/tide.png')).astype(float); alpha = im[..., 3] / 255
rgb = im[..., :3] * alpha[..., None] + 255 * (1 - alpha[..., None])
at = {'h': (280, 10, 5), 'm': (130, 240, 3), 'l': (0, 560, 2), 'e': (345, 145, 14), 'r': (460, 140, 4), 'q': (0, 240, 3)}
# places read off three enlargements: h head, m middle, l below; every inner list is one stroke
MARKS = dict(
 ahoge=[('h', [(505, 235), (480, 185), (540, 125), (650, 90), (740, 115), (778, 165)])],
 lock_l=[('h', [(420, 380), (330, 520), (250, 680), (190, 860), (210, 1000)]), ('h', [(400, 480), (340, 700), (300, 850), (330, 1040), (400, 1100)]), ('h', [(270, 1080), (330, 1160), (390, 1170)])],
 bang_a=[('h', [(465, 440), (440, 560), (425, 700), (420, 770)])],
 fringe=[('h', [(570, 380), (570, 540), (560, 660), (520, 770)]), ('h', [(600, 520), (650, 620), (660, 740)]), ('h', [(480, 640), (470, 790)])],
 bang_r=[('h', [(665, 420), (720, 540), (770, 630)])],
 crown_r=[('h', [(660, 300), (800, 340), (930, 450), (1000, 570)]), ('h', [(760, 440), (860, 560), (960, 540)])],
 shell=[('h', [(850, 660), (900, 640), (950, 650), (900, 710)])],
 flower=[('h', [(1010, 650), (1060, 660), (1090, 720), (1030, 730), (1000, 770)])],
 tuft=[('h', [(190, 680), (150, 780), (120, 890)])],
 face=[('h', [(620, 860), (640, 960), (560, 1040), (650, 1120), (780, 1000)]), ('h', [(720, 640), (740, 700)])],
 ear_r=[('h', [(940, 850), (950, 900), (900, 940)])], ear_l=[('h', [(380, 950), (400, 1000), (425, 1035)])],
 neck=[('h', [(650, 1200), (740, 1180), (700, 1270)])],
 hand=[('m', [(480, 95), (540, 90), (590, 50)]), ('h', [(20, 1010), (60, 1170)]), ('h', [(75, 980), (90, 1130)])], forearm=[('m', [(450, 190), (360, 320), (280, 460)])],
 collar_l=[('m', [(660, 100), (720, 130), (740, 215)]), ('m', [(625, 130), (700, 220)])], collar_r=[('m', [(960, 110), (900, 190), (840, 235)]), ('m', [(1060, 130), (960, 200)])],
 inner=[('m', [(800, 170), (850, 150)])], bow_l=[('m', [(650, 300), (740, 270)])], bow_r=[('m', [(900, 340), (820, 285)])],
 tail_l=[('m', [(750, 310), (715, 420), (690, 510)])], tail_r=[('m', [(795, 310), (825, 400), (862, 495)])],
 top=[('m', [(620, 390), (640, 440)]), ('m', [(780, 340), (780, 430)]), ('m', [(960, 400), (1000, 480)]), ('m', [(1000, 230), (960, 300)])],
 sleeve_l=[('m', [(560, 170), (520, 260), (500, 380)]), ('m', [(530, 480), (520, 420)])], sleeve_l_in=[('m', [(440, 420), (430, 560), (360, 700)])],
 sleeve_l_out=[('m', [(180, 340), (120, 480), (150, 640), (250, 820)]), ('m', [(340, 560), (290, 700)])],
 sleeve_r=[('m', [(1110, 200), (1190, 400), (1300, 600), (1400, 720), (1380, 930)]), ('m', [(1080, 420), (1130, 620)])],
 cuff_r=[('m', [(1580, 810), (1690, 790)]), ('m', [(1580, 960), (1490, 1080), (1440, 1000)])], hand_r=[('m', [(1550, 890), (1650, 880), (1690, 930)])],
 belt=[('m', [(620, 500), (780, 530), (930, 520)])],
 over_l=[('m', [(590, 620), (450, 760), (300, 950), (180, 1140)]), ('m', [(540, 800), (420, 930)])], over_r=[('m', [(900, 610), (960, 800), (1050, 900)]), ('m', [(1000, 640), (1200, 860), (1350, 1100)]), ('l', [(1080, 150), (1280, 220)])],
 fold_l=[('m', [(400, 1000), (360, 1060), (420, 1130)]), ('l', [(310, 230), (290, 200)])], fold_r=[('m', [(1110, 960), (1190, 1040)]), ('l', [(1310, 270), (1330, 300)])],
 ruffle_l=[('l', [(500, 220), (380, 330), (250, 410)]), ('l', [(270, 440), (290, 480)])], ruffle_r=[('l', [(1020, 180), (1120, 260), (1300, 350)])],
 skirt=[('m', [(760, 640), (780, 900), (760, 1200)]), ('l', [(640, 300), (520, 650), (330, 800)]), ('l', [(800, 400), (900, 700), (880, 830)]), ('l', [(1100, 420), (1350, 550), (1500, 580)]), ('l', [(650, 700), (560, 930)]), ('l', [(1100, 620), (1200, 620)])],
 side_l=[('m', [(500, 960), (480, 1150)]), ('l', [(420, 420), (280, 600), (200, 780)])], side_r=[('m', [(1060, 960), (1090, 1120)])],
 hem=[('l', [(130, 930), (320, 990), (600, 1070)]), ('l', [(760, 960), (1000, 830), (1120, 790)]), ('l', [(1250, 760), (1450, 660), (1580, 660)]), ('l', [(1200, 870), (1220, 830)])],
 hem_back=[('l', [(1580, 760), (1400, 900), (1150, 1000), (980, 1110)]), ('l', [(720, 1110), (760, 1090)])],
 foot=[('l', [(820, 1080), (830, 1140), (850, 1230)])], foot_back=[('l', [(900, 1030), (895, 1070)])],
 # the eyes
 iris_l=[('e', [(370, 600), (400, 700), (500, 730), (560, 650), (480, 660), (400, 520)])], iris_r=[('e', [(1150, 430), (1190, 540), (1300, 550), (1340, 430), (1250, 480), (1290, 330)])],
 white_l=[('e', [(270, 600), (280, 700), (380, 785)])], white_r=[('e', [(1420, 400), (1430, 500), (1370, 580)]), ('e', [(1085, 440), (1100, 500)])],
 lash_l=[('e', [(120, 590), (220, 490), (330, 435), (430, 435), (510, 475), (555, 530)]), ('e', [(215, 560), (215, 640)])], lash_r=[('e', [(1075, 370), (1130, 285), (1240, 235), (1350, 255), (1450, 330), (1490, 440)])],
 # the hair on her right side of the picture: from the ear outwards, lock by lock
 lock_r1=[('r', [(100, 150), (130, 250), (250, 400), (400, 530), (640, 610), (780, 690), (760, 780), (660, 880), (480, 1030)])],
 lock_r2=[('r', [(190, 200), (270, 290)]), ('r', [(230, 300), (380, 350), (460, 430), (450, 490)])],
 shade_r1=[('r', [(20, 300), (60, 430), (130, 500)])], shade_r2=[('r', [(320, 640), (400, 780), (380, 870)]), ('r', [(560, 700), (610, 800), (540, 760)])],
 lock_r3=[('r', [(400, 630), (490, 710), (500, 810), (430, 930)])], lock_r4=[('r', [(740, 900), (850, 970), (880, 1050)])], shade_r3=[('r', [(610, 1060), (700, 1070), (620, 1100)])],
 lock_r5=[('r', [(620, 1150), (850, 1110), (1010, 1080), (1150, 1130), (1230, 1240)])], lock_r6=[('r', [(900, 1170), (990, 1240), (1040, 1340), (1030, 1400)])], shade_r4=[('r', [(760, 1210), (860, 1230), (890, 1300)])],
 curl_r=[('r', [(980, 1155), (1080, 1160), (1120, 1260), (1100, 1330)])], lock_r7=[('r', [(1040, 1440), (1140, 1390), (1230, 1430), (1220, 1540), (1040, 1620)])],
 lock_r8=[('l', [(1430, 70), (1530, 110), (1570, 170), (1500, 220)])], lock_r9=[('l', [(1440, 330), (1500, 420)]), ('l', [(1590, 400), (1580, 440)])], shade_r5=[('l', [(1300, 160), (1380, 190)])],
 shade_b=[('h', [(200, 1130), (440, 1150), (540, 1190)])], shade_m=[('r', [(40, 1170), (60, 1220)]), ('m', [(565, 510), (590, 500)])],
 # and on her left side
 lock_l1=[('m', [(350, 90), (335, 170)])], lock_l2=[('q', [(500, 320), (590, 280), (690, 255)])], lock_l3=[('q', [(290, 740), (350, 685), (420, 700)])],
 lock_l4=[('q', [(150, 880), (170, 810), (280, 790), (420, 780)]), ('q', [(210, 900), (240, 960)])], lock_l5=[('q', [(290, 940), (300, 1010), (400, 1080), (510, 1130)])], shade_l1=[('q', [(420, 900), (540, 880), (580, 1000)])],
 lock_l6=[('q', [(150, 1130), (170, 1200), (280, 1250), (400, 1250)])], curl_l=[('q', [(290, 1130), (310, 1190), (420, 1190)])], lock_l7=[('q', [(220, 1330), (250, 1390), (360, 1430)])], shade_l2=[('q', [(330, 1330), (400, 1360)])],
 lock_l8=[('q', [(210, 1560), (210, 1640), (260, 1690)])], lock_l9=[('q', [(370, 1690), (270, 1740), (180, 1810), (150, 1900), (250, 2020)])], shade_l3=[('q', [(270, 1870), (320, 1900), (390, 1790)])],
)
names = list(MARKS); seed = Image.new('L', (W, H), 0); d = ImageDraw.Draw(seed)
for i, n in enumerate(names, 1):
    for z, line in MARKS[n]:
        ox, oy, k = at[z]; p = [(ox + x / k, oy + y / k) for x, y in line]
        d.line(p, fill=i, width=3) if len(p) > 1 else d.point(p, fill=i)
seed = np.asarray(seed).astype(int) * (alpha > .3)
# lines are dark against what surrounds them; colour changes count too
lum = rgb @ np.array([.3, .59, .11]); dark = np.clip(nd.grey_closing(lum, size=7) - lum, 0, 90) / 90
edge = sum(nd.gaussian_gradient_magnitude(rgb[..., c], .8) for c in range(3)) / 90
cost = dark * 1.6 + np.clip(edge, 0, 1.2); lab = watershed((cost * 1000).astype(int), seed, mask=alpha > .02, compactness=0)

# ---- what is a line or a dot rather than a surface: told by its colour inside a small field
yy, xx = np.mgrid[:H, :W]
def field(points, wide):
    m = Image.new('L', (W * 4, H * 4), 0); ImageDraw.Draw(m).line([((345 + x / 14 + .5) * 4, (145 + y / 14 + .5) * 4) for x, y in points], fill=255, width=int(wide * 4)); return np.asarray(m.resize((W, H), Image.BOX)) > 100
def add(name, where):
    names.append(name); lab[where & (alpha > .5)] = len(names)
is_ = lambda *n: np.isin(lab, [names.index(k) + 1 for k in n])
iris = is_('iris_l', 'iris_r'); left = xx < 405
for s, side in (('l', left), ('r', ~left)):
    ex, ey = ((377.4, 182.6) if s == 'l' else (432.6, 170.2))
    add('pupil_' + s, is_('iris_' + s) & (np.hypot(xx - ex, (yy - ey - 1.5) * .8) < 4.2) & (lum < 125))
    add('shine_' + s, (is_('iris_' + s) | is_('pupil_' + s)) & (np.hypot(xx - ex, yy - ey) < 3.2) & (lum > 185))
    add('glow_' + s, is_('iris_' + s) & (np.hypot(xx - ex - 1.2, (yy - ey - 9) * 1.0) < 4.6) & (lum > 205))
add('brow_l', field([(150, 235), (300, 145), (450, 145)], 2.6) & (lum < nd.median_filter(lum, 9) - 9))
add('brow_r', (yy > 140) & (yy < 148) & (xx > 416) & (xx < 436) & is_('face') & (lum < 205))
add('mouth', (field([(750, 1015), (860, 1050)], 4) | field([(935, 1035), (1070, 950)], 4)) & (lum < 225))
add('nose', (np.hypot(xx - 405, yy - 205.8) < 2.2)); add('lid_r', field([(1040, 265), (1200, 185), (1360, 195)], 3) & is_('face') & (lum < 228))
add('lower_l', field([(320, 815), (400, 815), (530, 795)], 3) & (lum < 232)); add('lower_r', field([(1190, 630), (1300, 632), (1430, 580)], 3) & (lum < 232))
# ---- loose hair: whatever is thinner than a finger, each wisp for itself
hairy = is_(*[n for n in names if n.startswith(('lock_', 'curl_', 'shade_')) and n != 'lock_l']); solid = alpha > .35
thick = nd.binary_dilation(nd.binary_opening(np.pad(solid, 8), np.hypot(*np.mgrid[-4:5, -4:5]) <= 4.3), iterations=2)[8:-8, 8:-8]
bits, n = nd.label(hairy & solid & ~thick, np.ones((3, 3))); count = 0
for i in range(1, n + 1):
    m = bits == i; ys, xs = np.where(m)
    if m.sum() > 45 and max(np.ptp(ys), np.ptp(xs)) > 14: count += 1; add(f'wisp_{count:02}', m)
# ---- white paper that was left standing between the locks
white = (rgb.min(2) > 243) & is_(*[n for n in names if n.startswith(('lock_', 'curl_', 'shade_', 'tuft')) and n != 'lock_l']); wl, n = nd.label(white)
paper = np.isin(wl, [i for i in range(1, n + 1) if (wl == i).sum() > 60]); paper = nd.binary_dilation(paper, iterations=1) & (rgb.min(2) > 225); lab[paper] = 0; np.save('out/paper.npy', paper); print('paper', int(paper.sum()), 'wisps', count)
np.save('out/fine.npy', lab); json.dump(names, open('out/fine.json', 'w'))
rs = np.random.RandomState(4); col = np.vstack([[230, 230, 230], rs.randint(30, 255, (len(names), 3))]).astype(float)
view = np.where((alpha > .02)[..., None], rgb * .45 + col[lab] * .55, 255); border = lab != nd.grey_erosion(lab, size=(2, 2)); view[border] = 0
v = Image.fromarray(view.astype('uint8')); v.save('out/fine.png'); print(len(names), 'parts;', {n: int((lab == i).sum()) for i, n in enumerate(names, 1) if (lab == i).sum() < 250})
out = sys.argv[1]
v.crop((345, 145, 465, 235)).resize((1440, 1080), Image.NEAREST).save(out + '/f_eyes.png'); v.crop((280, 10, 540, 270)).resize((1040, 1040), Image.NEAREST).save(out + '/f_head.png'); v.resize((W * 3 // 2, H * 3 // 2), Image.NEAREST).save(out + '/f_all.png')
