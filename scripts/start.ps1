# The way in for the user: a small menu that starts what is needed, in the right order, and tidies up afterwards.
# Double-click start.cmd in the project folder, or run this file.
param([ValidateSet("", "1", "2", "3", "4", "5", "0")][string]$Choice = "")
$root = Split-Path $PSScriptRoot -Parent
$python = Join-Path $root ".venv\Scripts\python.exe"
$url = "http://127.0.0.1:8080/health"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$env:PYTHONIOENCODING = "utf-8"
Set-Location $root

function Test-Model {
    try { return (Invoke-RestMethod $url -TimeoutSec 2).status -eq "ok" } catch { return $false }
}

# Ties the model to this menu: Windows ends it when the menu ends, also when its window is closed with the X.
Add-Type -TypeDefinition @'
using System; using System.Runtime.InteropServices;
public static class MenuJob {
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)] static extern IntPtr CreateJobObject(IntPtr a, string name);
    [DllImport("kernel32.dll")] static extern bool SetInformationJobObject(IntPtr job, int kind, byte[] info, int size);
    [DllImport("kernel32.dll")] static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);
    static IntPtr job = IntPtr.Zero;                    // kept open on purpose: closing the last handle ends the job
    public static bool Add(IntPtr process) {
        if (job == IntPtr.Zero) {
            job = CreateJobObject(IntPtr.Zero, null);
            byte[] info = new byte[IntPtr.Size == 8 ? 144 : 112];              // JOBOBJECT_EXTENDED_LIMIT_INFORMATION
            BitConverter.GetBytes(0x2000).CopyTo(info, 16);                    // LimitFlags = KILL_ON_JOB_CLOSE
            if (!SetInformationJobObject(job, 9, info, info.Length)) return false;
        }
        return AssignProcessToJobObject(job, process);
    }
}
'@

function Start-Model {
    # Returns the process if it was started here, $null if one was already running.
    if (Test-Model) { Write-Host "本地模型已经在运行。"; return $null }
    Write-Host "正在启动本地模型 Muse，约需十几秒到一分钟（窗口会最小化，请不要关）..."
    $script = Join-Path $PSScriptRoot "start_muse_server.ps1"
    $p = Start-Process powershell -PassThru -WindowStyle Minimized -ArgumentList "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$script`""
    if (-not [MenuJob]::Add($p.Handle)) { Write-Host "提示：用完请选 0 退出，直接关窗口的话模型会留在后台。" }
    for ($i = 0; $i -lt 120; $i++) {
        if (Test-Model) { Write-Host "模型准备好了。"; return $p }
        if ($p.HasExited) { break }
        Start-Sleep -Seconds 1
    }
    Stop-Model $p
    throw "模型没有启动成功。请看看显存是不是被别的程序占满了，再试一次。"
}

function Stop-Model($p) {
    # Only the server this menu started: its window and the llama-server inside it.
    if ($null -eq $p) { return }
    Get-CimInstance Win32_Process -Filter "ParentProcessId=$($p.Id) AND Name='llama-server.exe'" |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    if (-not $p.HasExited) { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue }
}

if (-not (Test-Path $python)) { Write-Host "没有找到运行环境 $python"; exit 1 }
$model = $null
try {
    while ($true) {
        $c = $Choice
        if (-not $c) {
            Write-Host ""
            Write-Host "  1  用说的（按 Ctrl+Alt+Shift+V 开始和结束）"
            Write-Host "  2  用打字的"
            Write-Host "  3  打字试试看，只显示计划，不操作电脑"
            Write-Host "  4  看 AI 玩扫雷（3 局）"
            Write-Host "  5  看 AI 玩接金币（3 局）"
            Write-Host "  0  退出"
            $c = (Read-Host "选一个").Trim()
        }
        if ($c -in "1", "2", "3" -and ($null -eq $model -or -not (Test-Model))) {
            Stop-Model $model                            # its window may have been closed in the meantime
            $model = $null
            $model = Start-Model
        }
        if ($c -in "4", "5") { Write-Host "3 秒后开始，请放开鼠标键盘。动一下鼠标就会停。"; Start-Sleep -Seconds 3 }
        switch ($c) {
            "1" { & $python scripts\voice.py --live }
            "2" { & $python scripts\agent.py --live }
            "3" { & $python scripts\agent.py }
            "4" { & $python scripts\play_minesweeper.py --games 3 }
            "5" { & $python scripts\play_catcher.py }
            "0" { return }
            default { Write-Host "请输入 0 到 5。" }
        }
        if ($Choice) { return }
    }
}
catch { Write-Host $_.Exception.Message }
finally {
    if ($null -ne $model) { Write-Host "正在关闭本地模型..."; Stop-Model $model }
}
