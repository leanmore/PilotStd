"""repo-compliance 文本编码门禁的受控反例测试。"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHECKER = ROOT / "scripts" / "check_text_encoding.py"
COMPLIANCE = ROOT / ".github" / "scripts" / "check-repo-compliance.sh"


def _git(repo: Path, *args: str) -> None:
    """在临时仓库执行 git 命令，失败直接抛出测试错误。"""
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True)


def _init_repo(repo: Path) -> None:
    """建立最小 git 仓库并配置测试身份。"""
    repo.mkdir(parents=True)
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "encoding-test")
    _git(repo, "config", "user.email", "encoding-test@example.com")


def _clean_env(tmp_path: Path) -> dict[str, str]:
    """清理宿主 GITHUB_EVENT_PATH，避免测试受外层工作流上下文影响。"""
    env = os.environ.copy()
    env.pop("GITHUB_EVENT_PATH", None)
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def test_tracked_file_bom_is_rejected(tmp_path: Path) -> None:
    """跟踪文件含 UTF-8 BOM 必须红。"""
    repo = tmp_path / "repo"
    _init_repo(repo)
    (repo / "note.md").write_bytes(b"\xef\xbb\xbfhello\n")
    _git(repo, "add", "note.md")
    _git(repo, "commit", "-m", "init")
    result = subprocess.run(
        [sys.executable, str(CHECKER), "--repo", str(repo)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", env=_clean_env(tmp_path),
    )
    assert result.returncode == 1
    assert "note.md" in result.stdout and "BOM" in result.stdout


def test_three_question_marks_pr_title_makes_repo_compliance_fail(tmp_path: Path) -> None:
    """反例：故意造一个问号三连的 PR 标题，repo-compliance 必须红。"""
    repo = tmp_path / "repo"
    _init_repo(repo)
    (repo / "scripts").mkdir()
    shutil.copy2(CHECKER, repo / "scripts" / "check_text_encoding.py")
    (repo / ".github" / "scripts").mkdir(parents=True)
    shutil.copy2(COMPLIANCE, repo / ".github" / "scripts" / "check-repo-compliance.sh")
    (repo / "placeholder.py").write_text("x = 1\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "init")
    (repo / "new_file.py").write_text("y = 2\n", encoding="utf-8")
    _git(repo, "add", "new_file.py")
    _git(repo, "commit", "-m", "add new file")

    event = tmp_path / "event.json"
    event.write_text(
        json.dumps({"pull_request": {"title": "???", "body": "counterexample"}}, ensure_ascii=False),
        encoding="utf-8",
    )
    env = _clean_env(tmp_path)
    env.update(
        {
            "BASE_BRANCH": "main",
            "COMPLIANCE_RANGE": "HEAD~1..HEAD",
            "GITHUB_EVENT_PATH": str(event),
            "PYTHON": sys.executable,
        }
    )
    result = subprocess.run(
        ["bash", str(repo / ".github" / "scripts" / "check-repo-compliance.sh")],
        cwd=repo, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env,
    )
    assert result.returncode == 1
    assert "PR title" in result.stdout


def test_replacement_character_pr_body_is_rejected(tmp_path: Path) -> None:
    """PR 正文含 U+FFFD 也必须红。"""
    repo = tmp_path / "repo"
    _init_repo(repo)
    (repo / "ok.txt").write_text("ok\n", encoding="utf-8")
    _git(repo, "add", "ok.txt")
    _git(repo, "commit", "-m", "init")
    event = tmp_path / "event.json"
    event.write_text(
        json.dumps({"pull_request": {"title": "ok", "body": "bad \ufffd body"}}, ensure_ascii=False),
        encoding="utf-8",
    )
    result = subprocess.run(
        [sys.executable, str(CHECKER), "--repo", str(repo), "--event-file", str(event)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", env=_clean_env(tmp_path),
    )
    assert result.returncode == 1
    assert "U+FFFD" in result.stdout


def test_bad_commit_message_in_range_is_rejected(tmp_path: Path) -> None:
    """commit message 含问号三连也必须红。"""
    repo = tmp_path / "repo"
    _init_repo(repo)
    (repo / "ok.txt").write_text("ok\n", encoding="utf-8")
    _git(repo, "add", "ok.txt")
    _git(repo, "commit", "-m", "???")
    result = subprocess.run(
        [sys.executable, str(CHECKER), "--repo", str(repo), "--commit-range", "HEAD"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", env=_clean_env(tmp_path),
    )
    assert result.returncode == 1
    assert "commit" in result.stdout
