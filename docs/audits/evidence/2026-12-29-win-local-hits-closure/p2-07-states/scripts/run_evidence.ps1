# P2-07 状态矩阵证据运行脚本（仅运行 pytest + 聚合，不改产品代码、不 commit）
# 用法：pwsh -File docs/audits/evidence/2026-12-29-win-local-hits-closure/p2-07-states/scripts/run_evidence.ps1
# 可选：-Python <venv python> -RepoRoot <worktree>
param(
    [string]$Python = 'D:\PilotStd\.venv\Scripts\python.exe',
    [string]$RepoRoot = ''
)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$here = $PSScriptRoot
$dir = (Resolve-Path (Join-Path $here '..')).Path
if (-not $RepoRoot) { $RepoRoot = (Resolve-Path (Join-Path $here '..\..\..\..\..\..')).Path }
$raw = Join-Path $dir 'raw'
if (Test-Path $raw) { Remove-Item -Recurse -Force $raw }
New-Item -ItemType Directory -Force $raw | Out-Null
$env:QT_QPA_PLATFORM = 'offscreen'
$env:PILOTSTD_EVIDENCE_RAW_DIR = $raw
Remove-Item Env:QT_SCALE_FACTOR -ErrorAction SilentlyContinue
Push-Location $RepoRoot
try {
    & $Python -m pytest tests/gui/test_aggregate_local_pdf_states.py -k 'not p2_05' -v --tb=short `
        --timeout=120 --timeout_method=thread -p no:cacheprovider 2>&1 |
        Tee-Object -FilePath (Join-Path $dir 'pytest-states.log')
    $statesExit = $LASTEXITCODE

    # P2-08/P2-09/P3-07 既有测试（root 另含 worker 超时本地化回归）
    & $Python -m pytest tests/gui/test_aggregate_local_pdf.py -v --tb=short `
        --timeout=120 --timeout_method=thread -p no:cacheprovider 2>&1 |
        Tee-Object -FilePath (Join-Path $dir 'pytest-existing-local-pdf.log')
    $existingExit = $LASTEXITCODE

    & $Python (Join-Path $here 'collect_evidence.py.txt') --raw $raw --out-dir $dir --repo-root $RepoRoot
    $collectExit = $LASTEXITCODE

    & $Python -m ruff check --output-format=concise tests/gui/helpers/aggregate_local_pdf_evidence.py `
        tests/gui/test_aggregate_local_pdf_states.py tests/gui/test_aggregate_local_pdf_i18n_a11y.py 2>&1 |
        Tee-Object -FilePath (Join-Path $dir 'ruff-check.log')
    $ruffExit = $LASTEXITCODE

    Write-Host "exit codes: states=$statesExit existing=$existingExit collect=$collectExit ruff=$ruffExit"
    if ($statesExit -ne 0 -or $existingExit -ne 0 -or $collectExit -ne 0 -or $ruffExit -ne 0) { exit 1 }
    # 成功时 raw JSONL 只是中间产物（聚合结果已含完整/所需证据）；失败时保留 raw 便于取证。
    Remove-Item -Recurse -Force $raw -ErrorAction SilentlyContinue
    exit 0
}
finally {
    Pop-Location
    Remove-Item Env:PILOTSTD_EVIDENCE_RAW_DIR -ErrorAction SilentlyContinue
    Remove-Item Env:QT_QPA_PLATFORM -ErrorAction SilentlyContinue
}
