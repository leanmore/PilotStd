param(
    [string]$Root = 'C:\Temp\pilotstd-win-exe-20261229',
    [string]$Python = 'D:\PilotStd\.venv\Scripts\python.exe'
)
# P1-01 PyInstaller onefile build driver (HEAD export in $Root\src; artifacts to $Root\dist).
# Does not modify the worktree, venv, spec, or production code.
$ErrorActionPreference = 'Continue'
$src = Join-Path $Root 'src'
$logs = Join-Path $Root 'logs'
$dist = Join-Path $Root 'dist'
$work = Join-Path $Root 'build'
$env:PYTHONPATH = $src
$env:PYTHONIOENCODING = 'utf-8'
Set-Location $src
$start = Get-Date
& $Python -m PyInstaller desktop\PilotStd.spec --noconfirm --clean --distpath $dist --workpath $work *> (Join-Path $logs 'build.log')
$code = $LASTEXITCODE
$end = Get-Date
$info = [ordered]@{
    command = "$Python -m PyInstaller desktop\PilotStd.spec --noconfirm --clean --distpath $dist --workpath $work"
    cwd = $src
    pythonpath = $src
    start_time = $start.ToString('yyyy-MM-ddTHH:mm:ss.fffK')
    end_time = $end.ToString('yyyy-MM-ddTHH:mm:ss.fffK')
    elapsed_seconds = [math]::Round(($end - $start).TotalSeconds, 1)
    exit_code = $code
}
$info | ConvertTo-Json | Set-Content -Encoding utf8 (Join-Path $logs 'build-timing.json')
exit $code
