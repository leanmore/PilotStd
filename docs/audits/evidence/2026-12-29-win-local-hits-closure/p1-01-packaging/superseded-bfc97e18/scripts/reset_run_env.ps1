# Reset the isolated run env to the pristine, exe-compatible baseline.
# Use when the previous CUA round left state (logs, .fernet_key, backups, test queries) behind.
# Requires: no PilotStd.exe running from run\; build artifacts in dist\ present.
param(
    [string]$Root = 'C:\Temp\pilotstd-win-exe-20261229'
)
$ErrorActionPreference = 'Stop'
$python = 'D:\PilotStd\.venv\Scripts\python.exe'
$running = @(Get-CimInstance Win32_Process -Filter "Name='PilotStd.exe'" | Where-Object { $_.CommandLine -like "*$Root*" })
if ($running.Count -gt 0) {
    $running | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Start-Sleep -Seconds 2
}
& $python (Join-Path $Root 'scripts\prepare_run_env.py') | Out-Null
if ($LASTEXITCODE -ne 0) { throw "prepare_run_env.py failed: $LASTEXITCODE" }
& (Join-Path $Root 'scripts\create_fresh_db.ps1') | Out-Null
if (-not (Test-Path (Join-Path $Root 'db-init\data\pilotstd.db'))) { throw 'fresh exe DB not created' }
& $python (Join-Path $Root 'scripts\inject_index_rows.py') | Out-Null
if ($LASTEXITCODE -ne 0) { throw "inject_index_rows.py failed: $LASTEXITCODE" }
$env:PYTHONPATH = Join-Path $Root 'src'
& $python (Join-Path $Root 'scripts\check_expected_hits.py') 2>&1 | Out-Null
Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue
Write-Host 'run env reset: pristine exe-created DB + 2 indexed PDFs ready in run\'
Get-ChildItem (Join-Path $Root 'run') -Force | ForEach-Object { $_.Name + $(if ($_.PSIsContainer) { '\' } else { " ($($_.Length))" }) }
