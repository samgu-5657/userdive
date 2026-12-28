$o = @()
$o += (Get-CimInstance Win32_Process | Where-Object { $_.Name -match 'llama' } | Select-Object ProcessId,ParentProcessId,Name,CreationDate,CommandLine | Format-List | Out-String -Width 400)
$o += (Get-NetTCPConnection -LocalPort 8080 -State Listen -ErrorAction SilentlyContinue | Select-Object LocalAddress,OwningProcess | Out-String)
$o | Out-File -Encoding utf8 "$PSScriptRoot\list_llama.out.txt"
