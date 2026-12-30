# P2-03/P2-04/P2-05/P3-08 证据运行脚本（仅运行 pytest + 聚合，不改产品代码、不 commit）
# 用法：pwsh -File docs/audits/evidence/2026-12-29-win-local-hits-closure/p2-03-i18n-a11y/scripts/run_evidence.ps1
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
    # P2-05 覆盖率 SQL 对照（测试位于 states 文件）
    & $Python -m pytest tests/gui/test_aggregate_local_pdf_states.py -k 'p2_05' -v --tb=short `
        --timeout=120 --timeout_method=thread -p no:cacheprovider 2>&1 |
        Tee-Object -FilePath (Join-Path $dir 'pytest-p2-05.log')
    $p205Exit = $LASTEXITCODE

    # 默认 DPI：i18n×主题矩阵 + P2-04 + P3-08 + 键盘无障碍
    & $Python -m pytest tests/gui/test_aggregate_local_pdf_i18n_a11y.py -v --tb=short `
        --timeout=120 --timeout_method=thread -p no:cacheprovider 2>&1 |
        Tee-Object -FilePath (Join-Path $dir 'pytest-i18n-a11y.log')
    $defaultExit = $LASTEXITCODE

    # QT_SCALE_FACTOR=1.5：仅重跑矩阵（12 组合）
    $env:QT_SCALE_FACTOR = '1.5'
    & $Python -m pytest tests/gui/test_aggregate_local_pdf_i18n_a11y.py -k 'i18n_theme_matrix' -v --tb=short `
        --timeout=120 --timeout_method=thread -p no:cacheprovider 2>&1 |
        Tee-Object -FilePath (Join-Path $dir 'pytest-i18n-dpi1.5.log')
    $dpi15Exit = $LASTEXITCODE

    # QT_SCALE_FACTOR=2：仅重跑矩阵（12 组合）
    $env:QT_SCALE_FACTOR = '2'
    & $Python -m pytest tests/gui/test_aggregate_local_pdf_i18n_a11y.py -k 'i18n_theme_matrix' -v --tb=short `
        --timeout=120 --timeout_method=thread -p no:cacheprovider 2>&1 |
        Tee-Object -FilePath (Join-Path $dir 'pytest-i18n-dpi2.0.log')
    $dpi20Exit = $LASTEXITCODE
    Remove-Item Env:QT_SCALE_FACTOR -ErrorAction SilentlyContinue

    & $Python (Join-Path $here 'collect_evidence.py.txt') --raw $raw --out-dir $dir --repo-root $RepoRoot
    $collectExit = $LASTEXITCODE

    Write-Host "exit codes: p2_05=$p205Exit default=$defaultExit dpi1.5=$dpi15Exit dpi2.0=$dpi20Exit collect=$collectExit"
    if ($p205Exit -ne 0 -or $defaultExit -ne 0 -or $dpi15Exit -ne 0 -or $dpi20Exit -ne 0 -or $collectExit -ne 0) { exit 1 }
    # 成功时 raw JSONL 只是中间产物（聚合结果已含 checks 与关键实际值）；失败时保留 raw 便于取证。
    Remove-Item -Recurse -Force $raw -ErrorAction SilentlyContinue
    exit 0
}
finally {
    Pop-Location
    Remove-Item Env:PILOTSTD_EVIDENCE_RAW_DIR -ErrorAction SilentlyContinue
    Remove-Item Env:QT_QPA_PLATFORM -ErrorAction SilentlyContinue
    Remove-Item Env:QT_SCALE_FACTOR -ErrorAction SilentlyContinue
}
