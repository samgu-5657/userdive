"""see_through.py IMAGE RES STEPS SEED OUT [offload]: layers of one picture, with times and memory."""
import sys, time, os, faulthandler
os.environ['HF_HUB_OFFLINE'] = '1'; os.environ['HF_HUB_DISABLE_PROGRESS_BARS'] = '1'; os.environ['TQDM_DISABLE'] = '1'; faulthandler.dump_traceback_later(75, repeat=True)
import lean, torch
from utils import inference_utils as iu
from utils.torch_utils import seed_everything
from modules.layerdiffuse import diffusers_kdiffusion_sdxl as kd
img, res, steps, seed, out = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), sys.argv[5]
t = time.time()
def say(*a):
    print(f'{time.time()-t:5.0f}s', *a, f'| now {torch.cuda.memory_allocated()/2**30:.1f} peak {torch.cuda.max_memory_allocated()/2**30:.1f} GB', flush=True); torch.cuda.reset_peak_memory_stats()
enc = kd.vae_encode
def encode(*a, **k):
    say('before encode'); r = enc(*a, **k); torch.cuda.empty_cache(); say('encoded'); return r
kd.vae_encode = encode
load = kd.KDiffusionStableDiffusionXLPipeline.from_pretrained
def loaded(*a, **k):
    p = load(*a, **k); say('loaded'); p.vae.enable_tiling(); n = [0]
    def tell(*_): n[0] += 1; say('step', n[0])
    p.unet.register_forward_hook(tell); d = p.trans_vae.decoder
    d.register_forward_pre_hook(lambda *_: torch.cuda.empty_cache()); d.register_forward_hook(lambda *_: say('decoded')); return p
kd.KDiffusionStableDiffusionXLPipeline.from_pretrained = loaded
torch.cuda.set_per_process_memory_fraction(0.90)            # rather an error than an overflow into slow memory
seed_everything(seed)
with torch.inference_mode():
    iu.apply_layerdiff(img, 'models/layerdiff', save_dir=out, seed=seed, resolution=res, num_inference_steps=steps, disable_progressbar=True, group_offload='offload' in sys.argv)
say('layers done')
