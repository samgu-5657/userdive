<#
.SYNOPSIS
Generate offline Chinese test WAV files using Windows System.Speech (never plays audio).

.DESCRIPTION
Reads a JSON array of command objects (each with "id" and "text") and synthesizes
16000 Hz, 16-bit, mono PCM WAV files using Microsoft Huihui Desktop. Writes a
manifest.json into the output directory containing id, text, rate, file, duration_s,
and sha256 for every generated file.
#>
param(
    [string]$Commands = "tests/data/commands_zh.json",
    [string[]]$Rates = @("-2", "0", "3"),
    [int]$Limit = 0,
    [string]$Out = "logs/speech"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$TargetVoice = "Microsoft Huihui Desktop"
$SampleRate = 16000

# Parse comma-separated or array -Rates values cleanly in PowerShell 5.1.
$ParsedRates = New-Object System.Collections.Generic.List[int]
foreach ($item in $Rates) {
    foreach ($part in ($item -split ",")) {
        $trimmed = $part.Trim()
        if ($trimmed -eq "") { continue }
        $rateVal = 0
        if (-not [int]::TryParse($trimmed, [ref]$rateVal)) {
            [Console]::Error.WriteLine("错误：语速参数无效：$trimmed（必须是 -10 到 10 的整数）")
            exit 1
        }
        if ($rateVal -lt -10 -or $rateVal -gt 10) {
            [Console]::Error.WriteLine("错误：语速超出范围（-10 到 10）：$rateVal")
            exit 1
        }
        $ParsedRates.Add($rateVal)
    }
}
if ($ParsedRates.Count -eq 0) {
    [Console]::Error.WriteLine("错误：-Rates 至少需要一个语速值。")
    exit 1
}

if (-not (Test-Path -LiteralPath $Commands)) {
    [Console]::Error.WriteLine("错误：找不到指令文件：$Commands")
    exit 1
}

function Get-WavDurationSeconds {
    param([string]$Path)
    $bytes = [System.IO.File]::ReadAllBytes($Path)
    if ($bytes.Length -lt 44) { return 0.0 }
    $byteRate = [System.BitConverter]::ToInt32($bytes, 28)
    if ($byteRate -le 0) { return 0.0 }
    $offset = 12
    while ($offset + 8 -le $bytes.Length) {
        $chunkId = [System.Text.Encoding]::ASCII.GetString($bytes, $offset, 4)
        $chunkSize = [System.BitConverter]::ToInt32($bytes, $offset + 4)
        if ($chunkId -eq "data") {
            return [Math]::Round($chunkSize / [double]$byteRate, 4)
        }
        if ($chunkSize -lt 0) { break }
        $offset += 8 + $chunkSize
        if (($chunkSize % 2) -eq 1) { $offset += 1 }
    }
    return 0.0
}

Add-Type -AssemblyName System.Speech
$synth = $null
try {
    $synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
    $installed = $null
    try {
        $installed = $synth.GetInstalledVoices()
    }
    catch {
        [Console]::Error.WriteLine("错误：无法读取 Windows 语音列表，未找到中文声音 `"$TargetVoice`"。详情：$($_.Exception.Message)")
        exit 1
    }

    $foundVoice = $false
    foreach ($v in $installed) {
        if ($v.Enabled -and $v.VoiceInfo.Name -eq $TargetVoice) {
            $foundVoice = $true
            break
        }
    }
    if (-not $foundVoice) {
        [Console]::Error.WriteLine("错误：未找到中文声音 `"$TargetVoice`"。请先在 Windows 设置中安装中文（简体）语音包；脚本不会改用其他声音。")
        exit 1
    }

    $synth.SelectVoice($TargetVoice)

    $rawJson = [System.IO.File]::ReadAllText((Resolve-Path -LiteralPath $Commands).Path, [System.Text.Encoding]::UTF8)
    $items = $rawJson | ConvertFrom-Json
    if ($null -eq $items) {
        [Console]::Error.WriteLine("错误：指令文件为空或无法解析。")
        exit 1
    }
    $itemList = @($items)
    if ($Limit -gt 0 -and $Limit -lt $itemList.Count) {
        $itemList = @($itemList[0..($Limit - 1)])
    }

    if (-not (Test-Path -LiteralPath $Out)) {
        New-Item -ItemType Directory -Path $Out -Force | Out-Null
    }
    $outDir = (Resolve-Path -LiteralPath $Out).Path

    $format = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(
        $SampleRate,
        [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,
        [System.Speech.AudioFormat.AudioChannel]::Mono
    )

    $manifest = New-Object System.Collections.Generic.List[object]
    foreach ($entry in $itemList) {
        $id = [string]$entry.id
        $text = [string]$entry.text
        $safeId = ($id -replace '[^A-Za-z0-9._-]', '_')
        foreach ($rate in $ParsedRates) {
            $synth.Rate = $rate
            $rateTag = if ($rate -ge 0) { "p$rate" } else { "m$([Math]::Abs($rate))" }
            $fileName = "${safeId}_r${rateTag}.wav"
            $wavPath = Join-Path $outDir $fileName
            $synth.SetOutputToWaveFile($wavPath, $format)
            $synth.Speak($text)
            $synth.SetOutputToNull()

            $duration = Get-WavDurationSeconds -Path $wavPath
            $hash = (Get-FileHash -LiteralPath $wavPath -Algorithm SHA256).Hash.ToLowerInvariant()
            $manifest.Add([ordered]@{
                id = $id
                text = $text
                rate = $rate
                file = $fileName
                duration_s = $duration
                sha256 = $hash
            })
        }
    }

    $manifestPath = Join-Path $outDir "manifest.json"
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    $manifestJson = ($manifest | ConvertTo-Json -Depth 4) + "`n"
    [System.IO.File]::WriteAllText($manifestPath, $manifestJson, $utf8NoBom)
    Write-Output "已生成 $($manifest.Count) 个 wav 文件，清单：$manifestPath"
}
finally {
    if ($null -ne $synth) {
        $synth.SetOutputToNull()
        $synth.Dispose()
    }
}
