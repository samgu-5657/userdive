# Starts the local llama.cpp server with Muse-Glimmer-1.5-30B (text + vision). Run by the user; keep the window open.
# -Layers: layers kept on the graphics card. Measured 2026-12-28 on a 20 GB card with 1.7 GB used by the desktop:
#   all layers: 25 s for a new picture (the vision part no longer fits and spills into RAM), 40 tokens/s
# -ub 128: the server rereads the last batch of every prompt; with small batches a short command takes 0.8 s instead of
#   1.2 s, a new picture 11 s instead of 10 s.
#   50 layers:   7 s for a new picture, 30 tokens/s.  Lower it (48, 46) if other programs need graphics memory.
param(
    [string]$RocmDir = "$env:USERPROFILE\Desktop\rocm",
    [string]$Model = "$env:USERPROFILE\Desktop\Muse-Glimmer-1.5-30B-NVFP4.gguf",
    [string]$MmProj = "mmproj-Muse-Glimmer-1.5-30B-INT4.gguf",
    [int]$Port = 8080,
    [int]$Layers = 50,
    [int]$Ctx = 4096
)
Set-Location $RocmDir
.\llama-server -m $Model --mmproj $MmProj -ngl $Layers -fa on --host 127.0.0.1 --port $Port -c $Ctx -np 1 `
    -ub 128 --reasoning off --image-max-tokens 2116 --fit off -lm none
