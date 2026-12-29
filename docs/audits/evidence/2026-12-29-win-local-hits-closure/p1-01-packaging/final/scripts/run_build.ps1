param(
    [string]$Root = 'C:\Temp\pilotstd-win-exe-final-20261229',
    [string]$Python = 'D:\PilotStd\.venv\Scripts\python.exe'
)
# Final P1-01 PyInstaller onefile build driver (clean export of bc9d8a42 in $Root\src).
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
    source_commit = 'bc9d8a42be4f6252255d2c5d100f1644e0bcea54'
    start_time = $start.ToString('yyyy-MM-ddTHH:mm:ss.fffK')
    end_time = $end.ToString('yyyy-MM-ddTHH:mm:ss.fffK')
    elapsed_seconds = [math]::Round(($end - $start).TotalSeconds, 1)
    exit_code = $code
}
$info | ConvertTo-Json | Set-Content -Encoding utf8 (Join-Path $logs 'build-timing.json')
exit $code
