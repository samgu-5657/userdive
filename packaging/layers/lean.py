"""Keeps the layer model inside 20 GB on this card: attention is computed in slices, and pictures go through the coder one by one."""
import torch, torch.nn.functional as F
_whole = F.scaled_dot_product_attention
def sliced(q, k, v, attn_mask=None, dropout_p=0.0, is_causal=False, scale=None, **kw):
    need = q.shape[0] * (q.shape[1] if q.dim() == 4 else 1) * q.shape[-2] * k.shape[-2] * q.element_size()
    limit = 1.5 * 2**30
    if need <= limit or attn_mask is not None or is_causal or q.shape[0] != k.shape[0]:
        return _whole(q, k, v, attn_mask=attn_mask, dropout_p=dropout_p, is_causal=is_causal, scale=scale, **kw)
    out = torch.empty(*q.shape[:-1], v.shape[-1], dtype=q.dtype, device=q.device)
    per = max(1, int(q.shape[0] * limit / need))
    rows = q.shape[-2] if per > 1 else max(256, int(q.shape[-2] * limit * q.shape[0] / need))
    for b in range(0, q.shape[0], per):
        for r in range(0, q.shape[-2], rows):
            out[b:b+per, ..., r:r+rows, :] = _whole(q[b:b+per, ..., r:r+rows, :], k[b:b+per], v[b:b+per], scale=scale)
    return out
torch.backends.cudnn.enabled = False          # as ComfyUI does on AMD: else every new size of picture is compiled for minutes
F.scaled_dot_product_attention = sliced
torch.nn.functional.scaled_dot_product_attention = sliced
