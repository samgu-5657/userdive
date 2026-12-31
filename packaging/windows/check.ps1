# For the build machines: installs the MSI silently, starts the program in its self-check, takes a picture of the screen,
# uninstalls. Every failure is shown on the page of the run. Do not run it at home: it uninstalls the assistant.
param([Parameter(Mandatory)][string]$Msi, [Parameter(Mandatory)][string]$Picture)
$ErrorActionPreference = 'Stop'
$temp = if ($env:RUNNER_TEMP) { $env:RUNNER_TEMP } else { throw 'only for build machines' }
$report, $log = "$temp\check.txt", "$temp\install.log"
$exe = "$env:LOCALAPPDATA\Programs\Userdive\Userdive.exe"
$link = "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\澪汐.lnk"

function Show-Trouble([string]$text) { $text -split "`r?`n" | Where-Object { $_.Trim() } | Select-Object -Last 8 | ForEach-Object { "::error::$_" } }

try {
    'install'
    $p = Start-Process msiexec -ArgumentList '/i', "`"$Msi`"", '/qn', '/l*v', "`"$log`"" -Wait -PassThru
    if ($p.ExitCode) { throw "msiexec /i: $($p.ExitCode)`n" + ((Select-String -Path $log -Pattern 'error|return value 3' | Select-Object -Last 6 | ForEach-Object Line) -join "`n") }
    $voice = "$env:LOCALAPPDATA\Programs\Userdive\backend\voice\tts-server.exe"
    foreach ($f in $exe, $link, $voice) { if (-not (Test-Path $f)) { throw "not installed: $f" } }
    $said = (& cmd /c "`"$voice`" --help 2>&1") -join ' '
    if ($said -notmatch '--codec') { throw "the engine of the voice does not start: $said" }
    $back = "$env:LOCALAPPDATA\Programs\Userdive\backend"
    foreach ($m in (Get-Content "$PSScriptRoot\..\speech-models.json" -Raw | ConvertFrom-Json).models) {
        foreach ($f in $m.files.PSObject.Properties) {
            $there = "$back\speech\$($m.folder)\$($f.Name)"
            if ((Get-FileHash $there).Hash -ne $f.Value) { throw "not as it should be: $there" }
        }
    }
    $env:PYTHONPATH = "$back\src"
    & "$back\python\python.exe" -c "import tempfile; from pathlib import Path; from speech.ears import Ears; Ears(Path('nowhere'), Path(tempfile.mkdtemp()) / 'words.txt')"
    if ($LASTEXITCODE) { throw 'the models that listen cannot be loaded' }
    $env:PYTHONPATH = $null
    Copy-Item $link "$temp\link.lnk"            # the reader knows only file names in the code page of this Windows, here an English one
    $target = [Environment]::ExpandEnvironmentVariables((New-Object -ComObject WScript.Shell).CreateShortcut("$temp\link.lnk").TargetPath)
    if ($target -ne $exe) { throw "the link leads to $target" }

    'start'
    $env:USERDIVE_CHECK_REPORT, $env:USERDIVE_CHECK_PAUSE = $report, '6'
    $run = Start-Process $exe -ArgumentList '--check' -PassThru
    $null = $run.Handle
    for ($i = 0; $i -lt 90 -and -not $run.HasExited; $i++) {
        Start-Sleep 1
        if ($i -eq 14) {
            try {
                Add-Type -AssemblyName System.Windows.Forms, System.Drawing
                $s = [System.Windows.Forms.SystemInformation]::VirtualScreen
                $b = New-Object System.Drawing.Bitmap $s.Width, $s.Height
                [System.Drawing.Graphics]::FromImage($b).CopyFromScreen($s.Location, [System.Drawing.Point]::Empty, $s.Size)
                $b.Save($Picture)
            } catch { "no picture: $_" }
        }
    }
    if (-not $run.HasExited) { $run.Kill(); throw 'the check did not end' }
    if (-not (Test-Path $report)) {
        $why = Get-WinEvent -FilterHashtable @{ LogName = 'Application'; StartTime = (Get-Date).AddMinutes(-3) } -ErrorAction SilentlyContinue |
            Where-Object ProviderName -match 'NET Runtime|Application Error' | Select-Object -First 1 -ExpandProperty Message
        throw "ended with $($run.ExitCode) and no report`n$(($why -split "`n" | Select-Object -First 7) -join "`n")"
    }
    $said = (Get-Content $report -Raw -Encoding utf8).Trim()
    if ($said -ne 'ok') { throw $said }

    'uninstall'
    $p = Start-Process msiexec -ArgumentList '/x', "`"$Msi`"", '/qn' -Wait -PassThru
    if ($p.ExitCode) { throw "msiexec /x: $($p.ExitCode)" }
    foreach ($f in $exe, $link) { if (Test-Path $f) { throw "left behind: $f" } }
    'everything is there'
    exit 0                                     # or the page of the run takes over what the engine said to --help, which is 1
} catch {
    Show-Trouble "$_"
    exit 1
}
