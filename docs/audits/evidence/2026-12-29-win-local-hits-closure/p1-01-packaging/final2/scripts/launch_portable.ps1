# Final2 P1-01: launch the packaged portable exe (04308ba1) against the isolated final2 temp env.
# Usage: pwsh -NoProfile -File C:\Temp\pilotstd-win-exe-final2-20261229\launch_portable.ps1
# Only temp paths; no real library/config/credentials/production.
$root = 'C:\Temp\pilotstd-win-exe-final2-20261229\run'
$exe = Join-Path $root 'PilotStd.exe'
if (-not (Test-Path -LiteralPath $exe)) { throw "missing exe: $exe" }
$env:STANDARD_ROOT = Join-Path $root 'library'
$env:SUPERUSER = 'superadmin'
$env:PYTHONIOENCODING = 'utf-8'
Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue
$p = Start-Process -FilePath $exe -WorkingDirectory $root -PassThru
Write-Host ("launched pid={0} exe={1}" -f $p.Id, $exe)
Write-Host ("STANDARD_ROOT={0}; SUPERUSER={1}" -f $env:STANDARD_ROOT, $env:SUPERUSER)
