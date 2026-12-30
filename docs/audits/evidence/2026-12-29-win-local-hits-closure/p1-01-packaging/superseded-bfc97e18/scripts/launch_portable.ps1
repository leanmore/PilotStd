# P1-01: launch the packaged portable exe against the isolated temp env.
# Usage: pwsh -NoProfile -File C:\Temp\pilotstd-win-exe-20261229\launch_portable.ps1
# Only temp paths are used; no real library/config/credentials/production.
$root = 'C:\Temp\pilotstd-win-exe-20261229\run'
$exe = Join-Path $root 'PilotStd.exe'
if (-not (Test-Path -LiteralPath $exe)) { throw "missing exe: $exe" }
$env:STANDARD_ROOT = Join-Path $root 'library'
$env:SUPERUSER = 'superadmin'
$env:PYTHONIOENCODING = 'utf-8'
# Do not inherit any dev PYTHONPATH for the frozen exe.
Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue
$p = Start-Process -FilePath $exe -WorkingDirectory $root -PassThru
Write-Host ("launched pid={0} exe={1}" -f $p.Id, $exe)
Write-Host ("STANDARD_ROOT={0}; SUPERUSER={1}" -f $env:STANDARD_ROOT, $env:SUPERUSER)
