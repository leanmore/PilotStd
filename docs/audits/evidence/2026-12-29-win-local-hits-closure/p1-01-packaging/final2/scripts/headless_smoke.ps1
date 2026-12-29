# Final P1-01 non-interactive GUI-path smoke: packaged exe + Qt offscreen in an isolated copy.
# No desktop/CUA interaction; `run\` itself is not modified.
param(
    [string]$Root = 'C:\Temp\pilotstd-win-exe-final2-20261229',
    [int]$MaxWaitSeconds = 80,
    [int]$SettleSeconds = 8
)
$ErrorActionPreference = 'Continue'
$src = Join-Path $Root 'run'
$dir = Join-Path $Root 'headless-check'
if (Test-Path $dir) { Remove-Item $dir -Recurse -Force }
New-Item -ItemType Directory -Force -Path $dir | Out-Null
foreach ($d in 'config', 'data', 'library', 'inbox') { Copy-Item -Recurse (Join-Path $src $d) (Join-Path $dir $d) }
foreach ($f in 'config\site_capabilities.yaml', 'config\.fernet_key', 'config\.env') { $p = Join-Path $dir $f; if (Test-Path $p) { Remove-Item $p -Force } }
# remove any WAL sidecars copied from run; DB is checkpointed
foreach ($s in '-wal', '-shm') { $p = Join-Path $dir ('data\pilotstd.db' + $s); if (Test-Path $p) { Remove-Item $p -Force } }
Copy-Item (Join-Path $src 'PilotStd.exe') (Join-Path $dir 'PilotStd.exe')
$dbBefore = (Get-FileHash (Join-Path $dir 'data\pilotstd.db') -Algorithm SHA256).Hash
$cfgBefore = (Get-FileHash (Join-Path $dir 'config\config.json') -Algorithm SHA256).Hash

$env:QT_QPA_PLATFORM = 'offscreen'
$env:STANDARD_ROOT = Join-Path $dir 'library'
$env:SUPERUSER = 'superadmin'
$env:PYTHONIOENCODING = 'utf-8'
Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue
$t0 = Get-Date
$p = Start-Process -FilePath (Join-Path $dir 'PilotStd.exe') -WorkingDirectory $dir -PassThru `
    -RedirectStandardOutput (Join-Path $Root 'logs\headless-stdout.txt') `
    -RedirectStandardError (Join-Path $Root 'logs\headless-stderr.txt')
$appLog = Join-Path $dir 'logs\app.log'
$started = $false
$failed = $false
$deadline = (Get-Date).AddSeconds($MaxWaitSeconds)
while ((Get-Date) -lt $deadline) {
    Start-Sleep -Seconds 1
    if (Test-Path $appLog) {
        $content = Get-Content $appLog -Raw -Encoding utf8 -ErrorAction SilentlyContinue
        if ($content -and $content.Contains('PilotStd 启动完成')) { $started = $true }
        if ($content -and ($content.Contains('核心初始化失败') -or $content.Contains('checksum 不匹配'))) { $failed = $true }
        if ($started -or $failed) { break }
    }
    if ($p.HasExited) { break }
}
$startedAt = Get-Date
if ($started) { Start-Sleep -Seconds $SettleSeconds }
$alive = -not $p.HasExited
$children = @(Get-CimInstance Win32_Process -Filter "Name='PilotStd.exe'" | Where-Object { $_.CommandLine -like "*$dir*" })
foreach ($t in ($children | Sort-Object ProcessId -Descending)) { Stop-Process -Id $t.ProcessId -Force -ErrorAction SilentlyContinue }
if (-not $p.HasExited) { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue }
Start-Sleep -Seconds 2
$left = @(Get-CimInstance Win32_Process -Filter "Name='PilotStd.exe'" | Where-Object { $_.CommandLine -like "*$dir*" })
$t1 = Get-Date
$dbAfter = (Get-FileHash (Join-Path $dir 'data\pilotstd.db') -Algorithm SHA256).Hash
$cfgAfter = (Get-FileHash (Join-Path $dir 'config\config.json') -Algorithm SHA256).Hash
$logText = ''
if (Test-Path $appLog) { $logText = Get-Content $appLog -Raw -Encoding utf8 -ErrorAction SilentlyContinue }
$lines = @(
    "started_marker_seen=$started",
    "startup_failure_marker_seen=$failed",
    "time_to_startup_seconds=$([math]::Round(($startedAt - $t0).TotalSeconds,1))",
    "process_alive_after_startup=$alive",
    "total_seconds=$([math]::Round(($t1 - $t0).TotalSeconds,1))",
    "exit_code_after_force_stop=$($p.ExitCode)",
    "leftover_processes=$($left.Count)",
    "db_changed=$($dbBefore -ne $dbAfter)",
    "config_changed=$($cfgBefore -ne $cfgAfter)",
    "crash_log_present=$(Test-Path (Join-Path $dir 'logs\crash_log.txt'))",
    "app_log_size=$((Get-Item $appLog -ErrorAction SilentlyContinue).Length)",
    "contains_worker_started=$($logText.Contains('archive_pdf worker 已启动'))",
    "contains_startup_selfcheck_ok=$($logText.Contains('启动自检通过'))",
    "contains_file_index_validation=$($logText.Contains('file_index 启动校验完成'))",
    "config_site_capabilities_present=$(Test-Path (Join-Path $dir 'config\site_capabilities.yaml'))",
    "config_fernet_key_present=$(Test-Path (Join-Path $dir 'config\.fernet_key'))",
    "top_level=$((Get-ChildItem $dir -Force | ForEach-Object { $_.Name }) -join ',')"
)
$lines | Set-Content -Encoding utf8 (Join-Path $Root 'logs\headless-smoke-meta.txt')
$lines
