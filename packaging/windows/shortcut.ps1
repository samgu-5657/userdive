# Makes the link for the Start menu. An MSI link can only show an icon that is shipped with it; this one points to the
# icon of Windows' own installer on the computer where it is used.
param([Parameter(Mandatory)][string]$To)
$ErrorActionPreference = 'Stop'
$link = (New-Object -ComObject WScript.Shell).CreateShortcut($To)
$link.TargetPath = '%LOCALAPPDATA%\Programs\Userdive\Userdive.exe'
$link.WorkingDirectory = '%LOCALAPPDATA%\Programs\Userdive'
$link.IconLocation = '%SystemRoot%\System32\msiexec.exe,0'
$link.Description = 'Userdive'
$link.Save()
