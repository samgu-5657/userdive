# Makes the link for the Start menu. It shows the icon of the program, or, if that has none, the icon of Windows' own
# installer on the computer where it is used.
param([Parameter(Mandatory)][string]$To, [switch]$OwnIcon)
$ErrorActionPreference = 'Stop'
$link = (New-Object -ComObject WScript.Shell).CreateShortcut($To)
$link.TargetPath = '%LOCALAPPDATA%\Programs\Userdive\Userdive.exe'
$link.WorkingDirectory = '%LOCALAPPDATA%\Programs\Userdive'
$link.IconLocation = if ($OwnIcon) { '%LOCALAPPDATA%\Programs\Userdive\Userdive.exe,0' } else { '%SystemRoot%\System32\msiexec.exe,0' }
$link.Description = 'Userdive'
$link.Save()
