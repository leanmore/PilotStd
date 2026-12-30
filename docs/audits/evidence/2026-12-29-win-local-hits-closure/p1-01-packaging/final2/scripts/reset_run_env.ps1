# Reset the final run env to the pristine, exe-compatible baseline (fast; rebuilds from saved fresh exe DB).
# Use when a previous CUA round left state (logs, .fernet_key, backups, test queries) behind.
param(
    [string]$Root = 'C:\Temp\pilotstd-win-exe-final2-20261229'
)
$ErrorActionPreference = 'Stop'
$python = 'D:\PilotStd\.venv\Scripts\python.exe'
$running = @(Get-CimInstance Win32_Process -Filter "Name='PilotStd.exe'" | Where-Object { $_.CommandLine -like "*$Root*" })
if ($running.Count -gt 0) {
    $running | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Start-Sleep -Seconds 2
}
& $python (Join-Path $Root 'scripts\prepare_final_run.py') --fresh-db (Join-Path $Root 'exp\db\fresh-exe.db') | Out-Null
if ($LASTEXITCODE -ne 0) { throw "prepare_final_run.py failed: $LASTEXITCODE" }
$env:PYTHONPATH = Join-Path $Root 'src'
& $python (Join-Path $Root 'scripts\check_expected_hits.py') 2>&1 | Out-Null
Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue
Start-Sleep -Milliseconds 800
foreach ($s in '-wal', '-shm') {
    $f = Join-Path $Root ('run\data\pilotstd.db' + $s)
    if (Test-Path $f) { try { Remove-Item $f -Force -ErrorAction Stop } catch { } }
}
Write-Host 'final run env reset: pristine exe-created DB + 2 indexed PDFs ready in run\'
Get-ChildItem (Join-Path $Root 'run') -Force | ForEach-Object { $_.Name + $(if ($_.PSIsContainer) { '\' } else { " ($($_.Length))" }) }
