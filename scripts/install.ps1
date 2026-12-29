# Guided offline-safe setup script for Local Computer Agent.
# Checks Windows 11 64-bit, Python 3.12, creates/reuses .venv, installs requirements.txt,
# runs check_setup.py, and optionally asks whether to add a Desktop shortcut for start.cmd.
# Does not download models, modify system settings, registry, PATH, or execution policy.
param(
    [string]$ProjectRoot = "",
    [string]$RocmDir = "",
    [string]$Model = "",
    [string]$SpeechDir = ""
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONIOENCODING = "utf-8"

if ([string]::IsNullOrWhiteSpace($ProjectRoot)) {
    $ProjectRoot = Split-Path -Path $PSScriptRoot -Parent
}

function Write-Step([string]$Number, [string]$Message) {
    Write-Host ""
    Write-Host "[$Number/6] $Message"
}

Write-Host "=== Local Computer Agent 安装向导 ==="
Write-Host "项目目录：$ProjectRoot"

# Step 1: Check Windows 11, 64-bit.
Write-Step "1" "检查操作系统（需要 Windows 11 64 位）..."
$os = [Environment]::OSVersion
$onWindows = ($os.Platform -eq [PlatformID]::Win32NT)
$isWin11 = ($onWindows -and $os.Version.Major -ge 10 -and $os.Version.Build -ge 22000)
$is64Bit = [Environment]::Is64BitOperatingSystem
if (-not ($isWin11 -and $is64Bit)) {
    $arch = if ($is64Bit) { "64 位" } else { "32 位" }
    Write-Host "错误：需要 Windows 11 64 位系统，当前检测到：$($os.Platform) $($os.Version)（$arch）。"
    Write-Host "安装已停止，未做任何修改。"
    exit 1
}
Write-Host "通过：Windows 11（版本号 $($os.Version)），64 位。"

# Step 2: Check Python 3.12 via py launcher (never auto-install).
Write-Step "2" "检查 Python 3.12..."
$pyCmd = Get-Command -Name "py" -ErrorAction SilentlyContinue
$pyOutput = ""
$pyExit = 1
if ($null -ne $pyCmd) {
    $oldEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $rawOut = & py -3.12 --version 2>&1
        $pyExit = $LASTEXITCODE
        $pyLines = foreach ($item in $rawOut) {
            if ($item -is [System.Management.Automation.ErrorRecord]) {
                $item.Exception.Message
            }
            else {
                [string]$item
            }
        }
        $pyOutput = ($pyLines -join " ").Trim()
    }
    finally {
        $ErrorActionPreference = $oldEap
    }
}
if ($null -eq $pyCmd -or $pyExit -ne 0 -or $pyOutput -notmatch "Python\s+3\.12") {
    Write-Host "错误：没有找到 Python 3.12（py -3.12 --version 未通过）。"
    if ($pyOutput) {
        Write-Host "检查输出：$pyOutput"
    }
    Write-Host "请自己打开官网下载并安装 Python 3.12："
    Write-Host "  https://www.python.org/downloads/"
    Write-Host "安装时建议勾选安装 py 启动器（Python Launcher）以及加入 PATH，装好后重新运行 install.cmd。"
    Write-Host "本脚本不会替你安装 Python。安装已停止。"
    exit 1
}
Write-Host "通过：$pyOutput"

# Step 3: Create .venv if missing; reuse existing .venv without rebuilding.
Write-Step "3" "准备虚拟环境（.venv）..."
$venvDir = Join-Path -Path $ProjectRoot -ChildPath ".venv"
$venvPython = Join-Path -Path $venvDir -ChildPath "Scripts\python.exe"
if (Test-Path -LiteralPath $venvPython) {
    Write-Host "已存在 .venv，直接复用（不会重新创建）。"
}
elseif (Test-Path -LiteralPath $venvDir) {
    Write-Host "错误：目录 .venv 已存在，但里面没有 Scripts\python.exe。"
    Write-Host "为避免误删你的文件，本脚本不会自动重建 .venv。"
    Write-Host "请手动检查这个目录后重试：$venvDir"
    exit 1
}
else {
    Write-Host "正在创建 .venv..."
    $oldEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        & py -3.12 -m venv "$venvDir"
        $venvExit = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $oldEap
    }
    if ($venvExit -ne 0 -or -not (Test-Path -LiteralPath $venvPython)) {
        Write-Host "错误：创建 .venv 失败（退出码 $venvExit）。"
        Write-Host "请确认磁盘空间充足、目录有写入权限，然后重试。"
        exit 1
    }
    Write-Host "通过：已创建 .venv。"
}

# Step 4: Install dependencies from requirements.txt.
Write-Step "4" "安装运行依赖（requirements.txt）..."
$reqFile = Join-Path -Path $ProjectRoot -ChildPath "requirements.txt"
if (-not (Test-Path -LiteralPath $reqFile)) {
    Write-Host "错误：找不到依赖文件：$reqFile"
    exit 1
}
$oldEap = $ErrorActionPreference
$ErrorActionPreference = "Continue"
try {
    & "$venvPython" -m pip install -r "$reqFile"
    $pipExit = $LASTEXITCODE
}
finally {
    $ErrorActionPreference = $oldEap
}
if ($pipExit -ne 0) {
    Write-Host "错误：安装依赖失败（pip 退出码 $pipExit）。"
    Write-Host "常见原因：网络断开或下载超时、磁盘空间不足、或安全软件拦截。"
    Write-Host "请处理后重新运行 install.cmd（已装好的内容会直接复用）。"
    exit 1
}
Write-Host "通过：运行依赖已安装。"

# Step 5: Run check_setup.py (never downloads models).
Write-Step "5" "检查模型与环境是否齐全（不会自动下载任何模型）..."
$checkScript = Join-Path -Path $ProjectRoot -ChildPath "scripts\check_setup.py"
$checkExit = 1
if (-not (Test-Path -LiteralPath $checkScript)) {
    Write-Host "错误：找不到检查脚本：$checkScript"
    exit 1
}
$checkArgs = @("$checkScript")
if (-not [string]::IsNullOrWhiteSpace($RocmDir)) {
    $checkArgs += @("--rocm", "$RocmDir")
}
if (-not [string]::IsNullOrWhiteSpace($Model)) {
    $checkArgs += @("--model", "$Model")
}
if (-not [string]::IsNullOrWhiteSpace($SpeechDir)) {
    $checkArgs += @("--speech", "$SpeechDir")
}
$oldEap = $ErrorActionPreference
$ErrorActionPreference = "Continue"
try {
    & "$venvPython" @checkArgs
    $checkExit = $LASTEXITCODE
}
finally {
    $ErrorActionPreference = $oldEap
}

# Step 6: Ask whether to create a Desktop shortcut to the home window (default: No).
Write-Step "6" "桌面快捷方式（可选）"
$homeScript = Join-Path -Path $ProjectRoot -ChildPath "scripts\home.py"
$pythonw = Join-Path -Path $venvDir -ChildPath "Scripts\pythonw.exe"
if (-not (Test-Path -LiteralPath $homeScript) -or -not (Test-Path -LiteralPath $pythonw)) {
    Write-Host "提示：没有找到 scripts\home.py 或 pythonw.exe，跳过创建快捷方式。"
}
else {
    $answer = ""
    try {
        $rawAnswer = Read-Host "要不要在桌面放一个「桌面助手」快捷方式？输入 y 创建，直接回车跳过 [默认：不放]"
        if ($null -ne $rawAnswer) {
            $answer = $rawAnswer.Trim()
        }
    }
    catch {
        $answer = ""
    }
    if ($answer -match "^(?i)(y|yes|是)$") {
        try {
            $desktopDir = [Environment]::GetFolderPath("Desktop")
            $shortcutPath = Join-Path -Path $desktopDir -ChildPath "桌面助手.lnk"
            $shell = New-Object -ComObject WScript.Shell
            # Saved under a plain name first: this old interface cannot write Chinese names on every Windows.
            $plainPath = Join-Path -Path $env:TEMP -ChildPath "lca_home.lnk"
            $shortcut = $shell.CreateShortcut($plainPath)
            $shortcut.TargetPath = $pythonw
            $shortcut.Arguments = "scripts\home.py"
            $shortcut.IconLocation = (Join-Path -Path $ProjectRoot -ChildPath "src\ui\ball.ico")
            $shortcut.WorkingDirectory = $ProjectRoot
            $shortcut.Description = "Local Computer Agent"
            $shortcut.Save()
            Move-Item -LiteralPath $plainPath -Destination $shortcutPath -Force
            Write-Host "已在桌面创建快捷方式：$shortcutPath"
        }
        catch {
            Write-Host "提示：创建桌面快捷方式失败：$($_.Exception.Message)"
        }
    }
    else {
        Write-Host "未创建桌面快捷方式。以后可以双击项目目录里的 start.cmd（文字菜单），或再运行一次 install.cmd。"
    }
}

Write-Host ""
if ($checkExit -eq 0) {
    Write-Host "=== 安装检查全部通过，可以开始使用：双击桌面上的「桌面助手」，或项目里的 start.cmd。==="
}
else {
    Write-Host "=== 基础环境步骤已完成，但还有缺少或待处理的文件（见上面第 5 步）。==="
    Write-Host "按上面的提示手动下载并放到对应位置后，再运行一次 install.cmd 检查。"
}
exit $checkExit
