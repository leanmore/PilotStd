"""NEW-47 静态契约：后端 CI 失败可诊断、可自愈一次，且不掩盖真失败。

背景（2026-11-26）：``test-backend`` 在 PR 上间歇性假红；Actions job 日志 API 404、
check-run 注解常为空 → 只能盲 rerun。本测试锁定 workflow 的关键结构：
1. ``Run backend tests`` 必须 ``continue-on-error: true``（否则重试机会不存在）；
2. 必须有 ``Retry failed backend tests once`` 且只在首跑失败时触发；
3. 重试必须**只跑失败用例**（`junit` 解析出 nodeid），而不是整跑一遍；
4. ``Backend failures summary`` 必须 ``if: always()`` 并写 ``$GITHUB_STEP_SUMMARY``
   （check-run 页面可见，不依赖 actions:read）；
5. （2026-11-29 加固）nodeid 解析必须走 ``scripts/ci_failed_nodes.py``（可单测），
   且重跑用 bash 数组按行传递——nodeid 含空格的参数化用例占本仓约 3%，
   旧写法 ``pytest $(cat ...)`` 会被 shell 词分割导致重跑直接报错。
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CI = ROOT / ".github" / "workflows" / "ci.yml"
PARSER = ROOT / "scripts" / "ci_failed_nodes.py"


def _job_text() -> str:
    text = CI.read_text(encoding="utf-8")
    start = text.index("  test-backend:")
    end = text.find("\n  # ═", start)
    return text[start : end if end > 0 else len(text)]


def test_backend_tests_step_tolerates_first_failure() -> None:
    job = _job_text()
    assert "id: backend-tests" in job
    assert "continue-on-error: true" in job


def test_retry_step_only_reruns_failed_tests() -> None:
    job = _job_text()
    assert "Retry failed backend tests once (flake guard)" in job
    assert "steps.backend-tests.outcome == 'failure'" in job
    assert "/tmp/failed_nodes.txt" in job, "重试必须基于 junit 解析出的失败 nodeid"
    assert "if [ ! -s /tmp/failed_nodes.txt ]" in job, "解析不到失败用例时必须显式失败（不掩盖）"


def test_retry_uses_testable_parser() -> None:
    """nodeid 还原必须走可单测脚本，而不是 workflow 内嵌 heredoc。"""
    job = _job_text()
    assert PARSER.exists(), "缺少 scripts/ci_failed_nodes.py"
    assert "python scripts/ci_failed_nodes.py /tmp/junit-full.xml" in job
    assert "import xml.etree.ElementTree as ET" not in job, "解析逻辑不应再内嵌在 workflow"


def test_retry_writes_its_own_junit() -> None:
    """重跑必须落独立 junit（/tmp/junit-retry.xml）：摘要据此区分 flake 与真失败。"""
    job = _job_text()
    assert "--junitxml=/tmp/junit-retry.xml" in job
    # 首跑报告固定名，重跑报告不得覆盖它（否则 artifact 只剩重跑结果，无法对照）
    assert "--junitxml=/tmp/junit-full.xml" in job


def test_retry_preserves_spaces_in_nodeids() -> None:
    """含空格的参数化 nodeid 必须按行传递（bash 数组），不得被 shell 词分割。"""
    job = _job_text()
    assert "mapfile -t FAILED_NODES < /tmp/failed_nodes.txt" in job
    assert 'python -m pytest "${FAILED_NODES[@]}"' in job
    assert "python -m pytest $(cat" not in job, (
        "旧写法会被 shell 词分割：nodeid 含空格时重跑命令直接报错"
    )


def test_failure_summary_is_always_visible() -> None:
    job = _job_text()
    assert "Backend failures summary" in job
    assert "GITHUB_STEP_SUMMARY" in job, "失败用例必须写入 step summary（check-run 页面可见）"
    # 旧实现是 if: failure()，在「首跑失败但重试通过」的 run 里永远不会执行
    idx = job.index("Backend failures summary")
    block = job[idx : idx + 200]
    assert "if: always()" in block, "summary 必须 always 运行"


def test_summary_distinguishes_flake_from_real_failure() -> None:
    """summary 必须区分「重试已消化」与「真失败」，否则假红记录仍无法归因。"""
    job = _job_text()
    assert "RETRY_OUTCOME" in job
    assert "steps.backend-retry.outcome" in job
    assert "id: backend-retry" in job
