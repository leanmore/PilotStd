"""Release 记录的 Markdown 渲染（纯函数，便于单测）。"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

LOCAL_TZ = ZoneInfo("Asia/Shanghai")
RECORD_DIR = "docs/audits/evidence"


def _local_dt(raw: str | None) -> datetime | None:
    # 缺发布时间返回 None，让调用方回退到生成日期，避免生成空日期。
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    # 非 ISO 时间无法解析时返回 None，避免异常中断记录生成。
    except ValueError:
        parsed = None
    # 无法解析的无效时间返回 None，让调用方回退而不是生成错误时间点。
    if parsed is None:
        return None
    # 缺时区的时间按 UTC 解释，避免与 GitHub API 的 ISO 语义不一致。
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(LOCAL_TZ)


def _local_date(raw: str | None, fallback: datetime) -> str:
    parsed = _local_dt(raw)
    return (parsed or fallback).strftime("%Y-%m-%d")


def record_path_for(release: dict[str, Any], version: str, now: datetime) -> str:
    return f"{RECORD_DIR}/{_local_date(release.get('published_at'), now)}-release-v{version}.md"


def _cell(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def build_record(
    *,
    repo: str,
    release: dict[str, Any],
    commit: dict[str, Any],
    run: dict[str, Any],
    jobs: list[dict[str, Any]],
    tag_commit: str,
    version: str,
    generated_at: datetime,
) -> str:
    tag = str(release.get("tag_name") or f"v{version}")
    release_url = str(release.get("html_url") or f"https://github.com/{repo}/releases/tag/{tag}")
    run_url = str(run.get("html_url") or "")
    published_raw = str(release.get("published_at") or "")
    published_local = _local_dt(published_raw)
    published_text = published_local.strftime("%Y-%m-%d %H:%M:%S %Z") if published_local else "—"
    commit_message = str((commit.get("commit") or {}).get("message", "")).splitlines()
    commit_title = _cell(commit_message[0] if commit_message else "—")
    commit_url = str(commit.get("html_url") or f"https://github.com/{repo}/commit/{tag_commit}")
    release_state = (
        f"**{tag}**，draft={bool(release.get('draft'))}、prerelease={bool(release.get('prerelease'))}；"
        f"[Release 页]({release_url})"
    )
    ci_state = (
        f"run **`{run.get('id', '—')}`**（`{run.get('event', '—')}`，{run.get('conclusion', '—')}）；"
        f"[run 页面]({run_url})"
    )

    lines = [
        f"# Release {tag} 发布记录（自动生成）",
        "",
        "> 本记录由 GitHub Actions `Release Record` 在正式 Release 发布后自动生成：",
        "> 只记录已发生事实，不修改 VERSION、tag、Release 资产或生产环境。",
        "",
        "## 发布事实",
        "",
        "| 项 | 值 |",
        "|---|---|",
        f"| Release | {release_state} |",
        f"| 发布时间 | `{_cell(published_raw or '—')}`（Asia/Shanghai {published_text}） |",
        f"| tag → commit | `{tag}` → commit [`{tag_commit[:12]}`]({commit_url}) |",
        f"| 发布提交 | {commit_title} |",
        f"| 版本锚点 | `VERSION` = `{version}`（发布提交核对） |",
        f"| CI run | {ci_state} |",
        f"| 生成时间 | {generated_at.strftime('%Y-%m-%d %H:%M:%S %Z')} |",
        "",
        "## 资产",
        "",
    ]
    assets = release.get("assets") or []
    # 没有资产时明确写“未返回”，避免读者误以为记录生成时资产为空。
    if assets:
        lines.extend(["| 资产 | 大小（bytes） | digest |", "|---|---|---|"])
        for asset in assets:
            name = str(asset.get("name") or "—")
            link = str(asset.get("browser_download_url") or "")
            label = f"[{name}]({link})" if link else name
            size = asset.get("size")
            # 非数字大小显示占位符，避免误报为 0 字节。
            size_text = f"{int(size):,}" if isinstance(size, int) else "—"
            digest = str(asset.get("digest") or "—")
            lines.append(f"| {_cell(label)} | {size_text} | `{_cell(digest)}` |")
    else:
        lines.append("Release API 未返回资产；本记录不推断资产是否存在。")

    lines.extend(["", "## CI 作业结果", "", "| 作业 | 结论/状态 |", "|---|---|"])
    for job in sorted(jobs, key=lambda item: str(item.get("name", ""))):
        state = job.get("conclusion") or job.get("status") or "unknown"
        lines.append(f"| `{_cell(job.get('name', ''))}` | {_cell(state)} |")

    lines.extend([
        "",
        "## 边界与生成说明",
        "",
        "- 仅记录正式 Release（`prerelease=false`、`draft=false`）；预发布与草稿不生成记录。",
        "- 同一版本已有记录或 PR 时跳过（幂等）；CI 未成功、tag 未指向本次 main 提交时跳过。",
        "- 生成身份是 GitHub App 安装令牌；记录 PR 需通过必需检查，符合分支保护后由 auto-merge 合并，不绕过门禁。",
        "- 本记录不替代质量判断，也不代表已部署生产或已执行历史数据回填。",
        "- 数据来自 GitHub Releases API、Actions API、Git refs/commits API；未在本地重新下载资产校验 digest。",
        "",
    ])
    return "\n".join(lines)


def build_pr_body(*, repo: str, release: dict[str, Any], run: dict[str, Any], record_path: str, version: str) -> str:
    """生成记录 PR 的正文：只指向 Release/CI 与记录文件，并写清边界。"""
    tag = str(release.get("tag_name") or f"v{version}")
    release_url = str(release.get("html_url") or "")
    run_url = str(run.get("html_url") or "")
    return "\n".join([
        f"自动生成 `{tag}` 的发布记录，仅新增 `{record_path}`。",
        "",
        f"- Release：{release_url}",
        f"- CI run：{run_url}",
        "- 生成来源：GitHub Actions `Release Record`（workflow_run）",
        "",
        "边界：只记录正式 Release；不修改 VERSION/tag/Release 资产/生产环境；不替代质量判断或部署/回填证据。",
        "本 PR 由 GitHub App 创建，必需检查通过后按 auto-merge 设置完成；不绕过分支保护。",
        "",
    ])


def render_summary(result: dict[str, Any]) -> str:
    """把 execute 结果渲染成 GitHub Actions step summary（跳过/演练/已建 PR）。"""
    status = result.get("status")
    if status == "skipped":
        return f"## Release Record\n\n跳过：{result.get('reason', '未知原因')}\n"
    content = str(result.get("content", ""))
    if status == "dry_run":
        head = f"## Release Record\n\n**dry-run**：未创建分支/PR。拟写入 `{result.get('record_path')}`。\n\n"
        return head + content + "\n"
    lines = [
        "## Release Record",
        "",
        f"已创建发布记录 PR：{result.get('pr_url')}",
        f"记录文件：`{result.get('record_path')}`",
    ]
    warning = result.get("warning")
    if warning:
        lines.append(f"注意：{warning}（PR 已创建，等待人工处理）")
    return "\n".join(lines) + "\n\n" + content + "\n"
