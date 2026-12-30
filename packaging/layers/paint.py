"""Paints what was hidden, with the local ComfyUI: paint(picture, mask, words, seeds, denoise) -> pictures of the same size."""
import io, json, time, urllib.request, uuid
from pathlib import Path
from PIL import Image, ImageFilter
HERE, URL = Path('comfy'), 'http://127.0.0.1:8199'          # the --base-directory of a ComfyUI on this computer
STYLE = 'soft colors, pastel, watercolor shading, delicate lineart, white background, simple background, safe, masterpiece, high score, great score, absurdres'
BAD = ('nsfw, lowres, worst quality, low quality, low score, bad score, text, signature, watermark, blurry, multiple views, dark, drop shadow, '
       'bad anatomy, bad hands, extra digits, photo, 3d')
def call(path, data=None):
    r = urllib.request.Request(URL + path, json.dumps(data).encode() if data is not None else None, {'Content-Type': 'application/json'})
    return json.load(urllib.request.urlopen(r, timeout=30))
def paint(picture, mask, words, seeds=(1, 2, 3), denoise=0.7, bad='', size=1024, soft=8):
    """picture: RGB, square; mask: L, white is painted anew. What is black in the mask comes back untouched."""
    key = uuid.uuid4().hex[:8]; w, h = picture.size
    big = picture.convert('RGB').resize((size, size * h // w // 8 * 8), Image.LANCZOS); hole = mask.convert('L').resize(big.size, Image.LANCZOS)
    big.save(HERE / f'input/{key}.png'); hole.filter(ImageFilter.GaussianBlur(soft)).convert('RGB').save(HERE / f'input/{key}-m.png')
    ids = []
    for s in seeds:
        g = {'1': ('CheckpointLoaderSimple', dict(ckpt_name='animagine-xl-4.0-opt.safetensors')),
             '2': ('CLIPTextEncode', dict(clip=['1', 1], text=words + ', ' + STYLE)), '3': ('CLIPTextEncode', dict(clip=['1', 1], text=BAD + ', ' + bad)),
             '10': ('LoadImage', dict(image=f'{key}.png')), '11': ('LoadImageMask', dict(image=f'{key}-m.png', channel='red')),
             '12': ('VAEEncode', dict(pixels=['10', 0], vae=['1', 2])), '13': ('SetLatentNoiseMask', dict(samples=['12', 0], mask=['11', 0])),
             '5': ('KSampler', dict(model=['1', 0], positive=['2', 0], negative=['3', 0], latent_image=['13', 0], seed=s, steps=28, cfg=5.0, sampler_name='euler_ancestral', scheduler='normal', denoise=denoise)),
             '6': ('VAEDecodeTiled', dict(samples=['5', 0], vae=['1', 2], tile_size=512, overlap=64, temporal_size=64, temporal_overlap=8)),
             '7': ('SaveImage', dict(images=['6', 0], filename_prefix=f'{key}-{s}'))}
        ids.append(call('/prompt', {'prompt': {k: dict(class_type=c, inputs=i) for k, (c, i) in g.items()}})['prompt_id'])
    out = []
    for i in ids:
        while i not in (q := call('/history/' + i)): time.sleep(0.4)
        if '7' not in q[i]['outputs']: raise RuntimeError(q[i]['status']['messages'][-1])
        im = Image.open(HERE / 'output' / q[i]['outputs']['7']['images'][0]['filename']).convert('RGB').resize((w, h), Image.LANCZOS)
        out.append(Image.composite(im, picture.convert('RGB'), mask.convert('L').filter(ImageFilter.GaussianBlur(1.2))))
    return out
