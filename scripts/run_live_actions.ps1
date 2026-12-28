# Runs the LIVE desktop tests (real mouse/keyboard) without the Notepad test.
# Do not touch mouse or keyboard while it runs. Every run writes new, timestamped reports.
$root = Split-Path $PSScriptRoot -Parent
Set-Location -LiteralPath $root
$ts = Get-Date -Format "yyyyMMdd_HHmmss"
$runs = Join-Path $root "reports\runs"
$logs = Join-Path $root "logs\live_actions"
New-Item -ItemType Directory -Force -Path $runs, $logs | Out-Null
$py = Join-Path $root ".venv\Scripts\python.exe"

# keep a copy of reports written before per-run files existed
foreach ($n in "phase2_live_actions.json", "pytest_phase2_live.txt", "phase1_live_tests.json") {
    $src = Join-Path $root "reports\$n"; $dst = Join-Path $runs "archived_$n"
    if ((Test-Path -LiteralPath $src) -and -not (Test-Path -LiteralPath $dst)) { Copy-Item -LiteralPath $src -Destination $dst }
}

& $py scripts\notepad_snapshot.py (Join-Path $logs "notepad_before_$ts.json")
$env:LCA_LIVE_ACTIONS = "1"
Remove-Item Env:LCA_LIVE_NOTEPAD -ErrorAction SilentlyContinue

$fixLog = Join-Path $runs "pytest_safety_fixes_$ts.txt"
& $py -m pytest -q -p no:cacheprovider -x -rA -m live_actions tests\live_actions\test_live_safety_fixes.py *> $fixLog
$fix = $LASTEXITCODE
$reg = "not run"
if ($fix -eq 0) {   # after any failure (e.g. a real takeover) no further input is sent
    $regLog = Join-Path $runs "pytest_regression_$ts.txt"
    & $py -m pytest -q -p no:cacheprovider -x -rA -m live_actions tests\live_actions\test_live_actions.py *> $regLog
    $reg = $LASTEXITCODE
}
$sim = "not run"
if ($reg -eq 0) {   # Phase 2.5: input hooks with simulated user input, Alt fallback
    $simLog = Join-Path $runs "pytest_takeover_sim_$ts.txt"
    & $py -m pytest -q -p no:cacheprovider -x -rA -m live_actions tests\live_actions\test_live_takeover_sim.py *> $simLog
    $sim = $LASTEXITCODE
}
Remove-Item Env:LCA_LIVE_ACTIONS
& $py scripts\notepad_snapshot.py (Join-Path $logs "notepad_after_$ts.json")
"ts=$ts`nfixes_exit=$fix`nregression_exit=$reg`ntakeover_sim_exit=$sim" | Out-File -Encoding utf8 (Join-Path $env:TEMP "lca_live_run.txt")
