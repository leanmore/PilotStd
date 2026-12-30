# P1-01: initialize a fresh DB using the packaged exe itself (offscreen, isolated copy).
# Why: frozen migration checksums are computed from bytecode (no source files in _MEIPASS), so a DB
# created by source/dev code fails the frozen exe's migration-checksum check. A DB created by the
# exe itself is the correct "clean temp data" baseline for the target entry validation.
param(
    [string]$Root = 'C:\Temp\pilotstd-win-exe-20261229',
    [int]$MaxWaitSeconds = 80
)
$ErrorActionPreference = 'Continue'
$src = Join-Path $Root 'run'
$dir = Join-Path $Root 'db-init'
if (Test-Path $dir) { Remove-Item $dir -Recurse -Force }
New-Item -ItemType Directory -Force -Path $dir | Out-Null
foreach ($d in 'config', 'library', 'inbox') { Copy-Item -Recurse (Join-Path $src $d) (Join-Path $dir $d) }
# remove anything that could carry state from the prepared env
foreach ($f in 'config\site_capabilities.yaml', 'config\.fernet_key', 'config\.env') { if (Test-Path (Join-Path $dir $f)) { Remove-Item (Join-Path $dir $f) -Force } }
Copy-Item (Join-Path $src 'PilotStd.exe') (Join-Path $dir 'PilotStd.exe')

$env:QT_QPA_PLATFORM = 'offscreen'
$env:STANDARD_ROOT = Join-Path $dir 'library'
$env:SUPERUSER = 'superadmin'
$env:PYTHONIOENCODING = 'utf-8'
Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue
$t0 = Get-Date
$p = Start-Process -FilePath (Join-Path $dir 'PilotStd.exe') -WorkingDirectory $dir -PassThru `
    -RedirectStandardOutput (Join-Path $Root 'logs\db-init-stdout.txt') `
    -RedirectStandardError (Join-Path $Root 'logs\db-init-stderr.txt')
$appLog = Join-Path $dir 'logs\app.log'
$started = $false
$initFailed = $false
$deadline = (Get-Date).AddSeconds($MaxWaitSeconds)
while ((Get-Date) -lt $deadline) {
    Start-Sleep -Seconds 2
    if (Test-Path $appLog) {
        $content = Get-Content $appLog -Raw -Encoding utf8 -ErrorAction SilentlyContinue
        if ($content -and $content.Contains('PilotStd 启动完成')) { $started = $true }
        if ($content -and $content.Contains('核心初始化失败')) { $initFailed = $true }
        if ($started -or $initFailed) { break }
    }
    if ($p.HasExited) { break }
}
Start-Sleep -Seconds 5
$alive = -not $p.HasExited
$children = @(Get-CimInstance Win32_Process -Filter "Name='PilotStd.exe'" | Where-Object { $_.CommandLine -like "*$dir*" })
foreach ($t in ($children | Sort-Object ProcessId -Descending)) { Stop-Process -Id $t.ProcessId -Force -ErrorAction SilentlyContinue }
if (-not $p.HasExited) { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue }
Start-Sleep -Seconds 2
$left = @(Get-CimInstance Win32_Process -Filter "Name='PilotStd.exe'" | Where-Object { $_.CommandLine -like "*$dir*" })
$db = Join-Path $dir 'data\pilotstd.db'
$lines = @(
    "started_marker_seen=$started",
    "core_init_failed=$initFailed",
    "process_alive=$alive",
    "elapsed_seconds=$([math]::Round(((Get-Date) - $t0).TotalSeconds,1))",
    "leftover_processes=$($left.Count)",
    "db_present=$(Test-Path $db)",
    "db_size=$((Get-Item $db -ErrorAction SilentlyContinue).Length)",
    "crash_log_present=$(Test-Path (Join-Path $dir 'logs\crash_log.txt'))",
    "fernet_key_present=$(Test-Path (Join-Path $dir 'config\.fernet_key'))",
    "capability_book_present=$(Test-Path (Join-Path $dir 'config\site_capabilities.yaml'))"
)
$lines | Set-Content -Encoding utf8 (Join-Path $Root 'logs\db-init-meta.txt')
$lines
Write-Host '--- errors in app.log (sanitized) ---'
if (Test-Path $appLog) {
    Select-String -Path $appLog -Pattern '\[E\]|Traceback|DatabaseError|核心初始化失败|启动完成|迁移 v.* 完成' -Encoding utf8 | Select-Object -Last 12 | ForEach-Object { $_.Line -replace '<USER>','<USER>' -replace 'DESKTOP-[A-Z0-9]+','<HOST>' }
}
