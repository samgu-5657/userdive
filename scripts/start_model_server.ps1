# Starts the user's existing ROCm llama.cpp server with UI-TARS-1.5-7B (text + vision).
# The agent itself never starts or swaps models; this script is a convenience for the user.
param(
    [string]$RocmDir = "C:\Users\samgu\Desktop\rocm",
    [string]$Model = "UI-TARS-1.5-7B.Q8_0.gguf",
    [string]$MmProj = "UI-TARS-1.5-7B.mmproj-f16.gguf",
    [int]$Port = 8080,
    [int]$Ctx = 32768
)
Set-Location $RocmDir
$mm = @()
if ($MmProj -and (Test-Path $MmProj)) { $mm = @("--mmproj", $MmProj) } else { Write-Warning "mmproj not found; starting text-only." }
# KV cache stays at the llama.cpp default (F16). Do NOT add -ctk/-ctv q4_0:
# with q4_0 KV cache UI-TARS produced garbage text and broken vision output (tested 2026-12-23).
.\llama-server -m $Model @mm -ngl 99999 -fa on --port $Port -c $Ctx -np 1 --fit off
