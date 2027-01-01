#!/usr/bin/env python3
"""Release 自动记录生成器。

由 `.github/workflows/release-record.yml` 在 main 的 CI/CD 成功后调用：读取正式
Release、tag、发布提交与 CI 作业结果，生成 `docs/audits/evidence/` 记录；使用
GitHub App 安装令牌创建专用分支与 docs-only PR，并尝试启用 auto-merge。

不修改 VERSION、tag、Release 资产或生产环境；预发布/草稿、非本次提交的 tag、
已有记录或 PR 都跳过，避免重复记录。
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable
from urllib import error, parse, request

from release_record_render import (
    LOCAL_TZ,
    RECORD_DIR,
    build_pr_body,
    build_record,
    record_path_for,
    render_summary,
)

API_URL = "https://api.github.com"
CI_WORKFLOW_NAME = "CI/CD"
DEFAULT_BRANCH = "main"
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
AUTO_MERGE_MUTATION = """
mutation($pullRequestId: ID!, $mergeMethod: PullRequestMergeMethod!) {
  enablePullRequestAutoMerge(input: {pullRequestId: $pullRequestId, mergeMethod: $mergeMethod}) {
    pullRequest { number url autoMergeRequest { enabledAt } }
  }
}
"""


class ReleaseRecordError(RuntimeError):
    """记录流程的基础设施错误；workflow 应显示失败，而不是静默生成不完整记录。"""


class GitHubClient:
    """最小 GitHub REST/GraphQL 客户端；只用标准库，不引入额外依赖。"""

    def __init__(self, token: str, api_url: str = API_URL) -> None:
        self._token = token
        self._api_url = api_url.rstrip("/")

    def request(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
        *,
        allow_404: bool = False,
    ) -> Any:
        url = path if path.startswith("http") else f"{self._api_url}{path}"
        body = None if payload is None else json.dumps(payload).encode("utf-8")
        req = request.Request(url, data=body, method=method)
        req.add_header("Accept", "application/vnd.github+json")
        req.add_header("X-GitHub-Api-Version", "2022-11-28")
        req.add_header("User-Agent", "PilotStd-release-record")
        if self._token:
            req.add_header("Authorization", f"Bearer {self._token}")
        try:
            with request.urlopen(req, timeout=30) as response:
                raw = response.read().decode("utf-8")
                return json.loads(raw) if raw else None
        except error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:500]
            # 仅对显式允许的查询把 404 当“不存在”；写入失败的 404 仍必须暴露。
            if exc.code == 404 and allow_404:
                return None
            raise ReleaseRecordError(f"GitHub API {method} {path} -> HTTP {exc.code}: {detail}") from exc
        except error.URLError as exc:
            raise ReleaseRecordError(f"GitHub API {method} {path} 不可达: {exc.reason}") from exc

    def get(self, path: str, *, allow_404: bool = False) -> Any:
        return self.request("GET", path, allow_404=allow_404)

    def post(self, path: str, payload: dict[str, Any]) -> Any:
        return self.request("POST", path, payload)

    def put(self, path: str, payload: dict[str, Any]) -> Any:
        return self.request("PUT", path, payload)

    def patch(self, path: str, payload: dict[str, Any]) -> Any:
        return self.request("PATCH", path, payload)

    def graphql(self, query: str, variables: dict[str, Any]) -> Any:
        return self.request("POST", "/graphql", {"query": query, "variables": variables})


def _quote(value: str) -> str:
    return parse.quote(value, safe="")


def _skip(reason: str, *, tag: str = "", version: str = "") -> dict[str, Any]:
    return {"status": "skipped", "reason": reason, "tag": tag, "version": version}


def read_version(client: Any, repo: str, ref: str) -> str:
    data = client.get(f"/repos/{repo}/contents/VERSION?ref={_quote(ref)}")
    # 只接受 GitHub Contents API 的 base64 文件响应，避免把目录/错误响应当版本号。
    if not isinstance(data, dict) or data.get("encoding") != "base64":
        raise ReleaseRecordError(f"无法读取 {ref} 的 VERSION")
    try:
        version = base64.b64decode(data.get("content", "")).decode("utf-8").strip()
    except (ValueError, UnicodeDecodeError) as exc:
        raise ReleaseRecordError(f"{ref} 的 VERSION 无法解码") from exc
    # VERSION 必须是三段语义化版本；否则 tag 推导会出错，应直接失败。
    if not SEMVER_RE.fullmatch(version):
        raise ReleaseRecordError(f"{ref} 的 VERSION 格式非法: {version!r}")
    return version


def main_head(client: Any, repo: str) -> str:
    ref = client.get(f"/repos/{repo}/git/ref/heads/{DEFAULT_BRANCH}")
    sha = (ref or {}).get("object", {}).get("sha")
    # 没有 main 头提交就无法核对/创建分支，直接失败而不是生成无依据记录。
    if not sha:
        raise ReleaseRecordError("无法读取 main 头提交")
    return sha


def resolve_tag_commit(client: Any, repo: str, tag: str) -> str | None:
    """解析 annotated/lightweight tag 到 commit SHA；不存在返回 None。"""
    ref = client.get(f"/repos/{repo}/git/ref/tags/{_quote(tag)}", allow_404=True)
    # tag 不存在时返回 None，交给上层按“无 tag”跳过，避免把缺失当基础设施错误。
    if not ref:
        return None
    obj = ref.get("object") or {}
    # annotated tag 需再解一层；限定 5 层防止异常 tag 链造成无限循环。
    for _ in range(5):
        if obj.get("type") == "commit":
            return obj.get("sha")
        # 非 commit/tag 的异常对象不继续追踪，避免把未知类型误当提交。
        if obj.get("type") != "tag":
            return None
        tag_obj = client.get(f"/repos/{repo}/git/tags/{obj.get('sha')}")
        obj = (tag_obj or {}).get("object") or {}
    return None


def fetch_release(client: Any, repo: str, tag: str) -> dict[str, Any] | None:
    return client.get(f"/repos/{repo}/releases/tags/{_quote(tag)}", allow_404=True)


def find_existing_record(client: Any, repo: str, version: str) -> str | None:
    listing = client.get(f"/repos/{repo}/contents/{RECORD_DIR}?ref={DEFAULT_BRANCH}", allow_404=True)
    # 目录不存在时视为没有旧记录，让首次发布仍可生成记录。
    if not isinstance(listing, list):
        return None
    suffix = f"-release-v{version}.md"
    for entry in listing:
        name = str(entry.get("name", ""))
        if name.endswith(suffix):
            return f"{RECORD_DIR}/{name}"
    return None


def find_pr(client: Any, repo: str, branch: str) -> dict[str, Any] | None:
    owner = repo.split("/", 1)[0]
    pulls = client.get(
        f"/repos/{repo}/pulls?head={_quote(owner)}:{_quote(branch)}&state=all&per_page=100"
    )
    # 只要有历史 PR（开着或已关）就跳过，避免重复/冲突；需人工处理时再重跑。
    if isinstance(pulls, list) and pulls:
        return pulls[0]
    return None


def find_ci_run(client: Any, repo: str, head_sha: str, run_id: str = "") -> dict[str, Any] | None:
    # workflow_run 事件直接给 run id，优先用它，避免按 SHA 查错到其它工作流。
    if run_id:
        return client.get(f"/repos/{repo}/actions/runs/{run_id}", allow_404=True)
    runs = client.get(f"/repos/{repo}/actions/runs?head_sha={head_sha}&event=push&per_page=50")
    for run in (runs or {}).get("workflow_runs", []):
        if (
            run.get("name") == CI_WORKFLOW_NAME
            and run.get("head_branch") == DEFAULT_BRANCH
            and run.get("conclusion") == "success"
        ):
            return run
    return None


def list_jobs(client: Any, repo: str, run_id: Any) -> list[dict[str, Any]]:
    jobs: list[dict[str, Any]] = []
    page = 1
    # 分页拉全；CI 作业超过 100 个时不能只记录第一页。
    while True:
        data = client.get(f"/repos/{repo}/actions/runs/{run_id}/jobs?per_page=100&page={page}")
        batch = (data or {}).get("jobs", [])
        jobs.extend(batch)
        # 不足一页说明已是最后一页；继续请求只会拿到空列表。
        if len(batch) < 100:
            return jobs
        page += 1


def publish_pr(
    client: Any,
    repo: str,
    *,
    branch: str,
    record_path: str,
    content: str,
    title: str,
    message: str,
    body: str,
) -> dict[str, Any]:
    base = client.get(f"/repos/{repo}/git/ref/heads/{DEFAULT_BRANCH}")
    base_sha = (base or {}).get("object", {}).get("sha")
    # 没有 main 头提交就不能建立基线分支，避免把记录挂到未知提交上。
    if not base_sha:
        raise ReleaseRecordError("无法读取 main 头提交，不能创建记录分支")
    existing_ref = client.get(f"/repos/{repo}/git/ref/heads/{_quote(branch)}", allow_404=True)
    # 分支已存在但没有 PR（上次失败残留）时重置到当前 main；已有 PR 的情况已在上层跳过。
    if existing_ref:
        client.patch(f"/repos/{repo}/git/refs/heads/{_quote(branch)}", {"sha": base_sha, "force": True})
    else:
        client.post(f"/repos/{repo}/git/refs", {"ref": f"refs/heads/{branch}", "sha": base_sha})
    client.put(
        f"/repos/{repo}/contents/{record_path}",
        {
            "message": message,
            "content": base64.b64encode(content.encode("utf-8")).decode("ascii"),
            "branch": branch,
        },
    )
    pr = client.post(
        f"/repos/{repo}/pulls",
        {"title": title, "head": branch, "base": DEFAULT_BRANCH, "body": body, "draft": False},
    )
    warning = ""
    try:
        client.graphql(
            AUTO_MERGE_MUTATION,
            {"pullRequestId": pr.get("node_id"), "mergeMethod": "MERGE"},
        )
    except ReleaseRecordError as exc:
        # PR 已创建是主结果；auto-merge 失败只降级为人工处理并显著提示，不丢失记录。
        warning = f"auto-merge 未启用：{exc}"
    return {"pr_url": pr.get("html_url"), "pr_number": pr.get("number"), "warning": warning}


def _resolve_target(
    read: Any,
    repo: str,
    tag: str,
    expected_head: str,
    wait_seconds: int,
    sleep: Callable[[float], None],
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """解析 tag/release 并确认其属于本次提交；返回 (target, skip)。"""
    expected_head = expected_head.strip()
    tag = tag.strip()
    if not tag:
        ref = expected_head or main_head(read, repo)
        expected_head = ref
        tag = f"v{read_version(read, repo, ref)}"
    # tag 必须是 v<semver>；否则版本锚点与记录路径都不可信，直接失败。
    if not tag.startswith("v") or not SEMVER_RE.fullmatch(tag[1:]):
        raise ReleaseRecordError(f"tag 必须是 v<主>.<次>.<修> 形式: {tag!r}")
    version = tag[1:]
    if not expected_head:
        tag_commit = resolve_tag_commit(read, repo, tag)
        # 手工只给 tag 时以 tag 自身提交为准；自动/手工带 head 时仍严格比对。
        if not tag_commit:
            return None, _skip(f"tag {tag} 不存在", tag=tag, version=version)
        expected_head = tag_commit
    tag_commit = resolve_tag_commit(read, repo, tag)
    # 二次解析仍无 tag 提交说明 tag 被删除/无法解析，跳过而不是生成无依据记录。
    if not tag_commit:
        return None, _skip(f"tag {tag} 不存在", tag=tag, version=version)
    # tag 提交不是本次 main 提交（未 bump 或旧 Release）时跳过，避免重复记录旧版本。
    if tag_commit != expected_head:
        return None, _skip(
            f"tag {tag} 指向 {tag_commit[:12]}，不是本次提交 {expected_head[:12]}（未 bump 版本或旧 Release）",
            tag=tag,
            version=version,
        )
    release = fetch_release(read, repo, tag)
    attempts = 0
    # 自动触发时 Release 可能比 workflow 完成晚几秒；仅在 tag 已指向本次提交时有限等待。
    while release is None and wait_seconds > 0 and attempts * 10 < wait_seconds:
        sleep(10)
        attempts += 1
        release = fetch_release(read, repo, tag)
    if release is None:
        return None, _skip(f"tag {tag} 还没有对应 Release", tag=tag, version=version)
    if release.get("draft") or release.get("prerelease"):
        return None, _skip("预发布或草稿 Release 不记录（只记录正式 Release）", tag=tag, version=version)
    version_at_commit = read_version(read, repo, tag_commit)
    # Release tag 与提交内 VERSION 不一致说明发布事实自相矛盾，拒绝生成误导性记录。
    if version_at_commit != version:
        raise ReleaseRecordError(
            f"Release {tag} 与发布提交 VERSION={version_at_commit} 不一致，拒绝生成可疑记录"
        )
    return {"tag": tag, "version": version, "tag_commit": tag_commit, "release": release}, None


def _find_existing(read: Any, repo: str, version: str, *, dry_run: bool) -> dict[str, Any] | None:
    # dry-run 用于验证生成内容，故意绕过“已有记录/PR”检查，便于对旧版本做演练。
    if dry_run:
        return None
    existing = find_existing_record(read, repo, version)
    if existing:
        return _skip(f"记录已存在：{existing}", tag=f"v{version}", version=version)
    branch = f"release-record/v{version}"
    existing_pr = find_pr(read, repo, branch)
    if existing_pr:
        return _skip(f"记录 PR 已存在：{existing_pr.get('html_url')}", tag=f"v{version}", version=version)
    return None


def _check_run(
    read: Any, repo: str, version: str, tag_commit: str, run_id: str
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    tag = f"v{version}"
    run = find_ci_run(read, repo, tag_commit, run_id)
    # 没有成功的 CI run 就无法核对发布事实，宁可跳过也不编造 CI 结果。
    if not run:
        return None, _skip("没有找到成功的 CI run，无法核对发布事实", tag=tag, version=version)
    # CI 未成功就不记录，防止把失败/取消的发布写成成功记录。
    if run.get("conclusion") != "success":
        return None, _skip(f"CI run {run.get('id')} 结论为 {run.get('conclusion')}，不记录", tag=tag, version=version)
    # CI run 与 tag 提交不一致时跳过，避免把错误的 CI 结果关联到本 Release。
    if run.get("head_sha") != tag_commit:
        return None, _skip(
            f"CI run {run.get('id')} 的 head {str(run.get('head_sha'))[:12]} 不等于 tag 提交 {tag_commit[:12]}",
            tag=tag,
            version=version,
        )
    return run, None


def execute(
    read: Any,
    write: Any,
    *,
    repo: str,
    tag: str = "",
    expected_head: str = "",
    run_id: str = "",
    dry_run: bool = False,
    wait_seconds: int = 0,
    sleep: Callable[[float], None] = time.sleep,
    now: datetime | None = None,
) -> dict[str, Any]:
    """执行一次记录判定；返回 created / dry_run / skipped 结果，不直接写文件。"""
    now = now or datetime.now(LOCAL_TZ)
    target, skip = _resolve_target(read, repo, tag, expected_head, wait_seconds, sleep)
    # 前置解析返回跳过原因（无 Release/tag 不匹配等）时直接返回，不再查 CI。
    if skip is not None:
        return skip
    assert target is not None
    tag, version, tag_commit, release = (
        target["tag"], target["version"], target["tag_commit"], target["release"]
    )
    skip = _find_existing(read, repo, version, dry_run=dry_run)
    # 同版本已有记录或 PR 时跳过，保持幂等并避免重复 PR。
    if skip is not None:
        return skip
    run, skip = _check_run(read, repo, version, tag_commit, run_id)
    # run 缺失或结论/提交不符时跳过，不生成无依据记录。
    if skip is not None:
        return skip
    assert run is not None
    jobs = list_jobs(read, repo, run.get("id"))
    commit = read.get(f"/repos/{repo}/commits/{tag_commit}")
    # 发布提交元数据缺失时不能生成可追溯记录，按基础设施错误处理。
    if not commit:
        raise ReleaseRecordError(f"无法读取发布提交 {tag_commit}")
    content = build_record(
        repo=repo,
        release=release,
        commit=commit,
        run=run,
        jobs=jobs,
        tag_commit=tag_commit,
        version=version,
        generated_at=now,
    )
    record_path = record_path_for(release, version, now)
    result: dict[str, Any] = {
        "status": "dry_run" if dry_run else "created",
        "tag": tag,
        "version": version,
        "record_path": record_path,
        "content": content,
        "pr_url": "",
        "warning": "",
    }
    if dry_run:
        return result
    # 非 dry-run 必须有 App 写入令牌；缺凭据时失败，避免误以为 PR 已创建。
    if write is None:
        raise ReleaseRecordError("缺少可写 GitHub App 令牌，不能创建记录 PR")
    title = f"docs(release): record v{version} release"
    published = publish_pr(
        write,
        repo,
        branch=f"release-record/v{version}",
        record_path=record_path,
        content=content,
        title=title,
        message=title,
        body=build_pr_body(repo=repo, release=release, run=run, record_path=record_path, version=version),
    )
    result["pr_url"] = published.get("pr_url") or ""
    result["warning"] = published.get("warning") or ""
    return result


def _write_summary(text: str) -> None:
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    # 本地运行没有 GITHUB_STEP_SUMMARY，跳过写入即可，不影响退出码。
    if not path:
        return
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(text)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成 PilotStd Release 发布记录 PR")
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""))
    parser.add_argument("--tag", default=os.environ.get("RELEASE_TAG_INPUT", ""))
    parser.add_argument("--head-sha", default=os.environ.get("EXPECTED_HEAD_SHA", ""))
    parser.add_argument("--run-id", default=os.environ.get("SOURCE_RUN_ID", ""))
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--wait-seconds", type=int, default=int(os.environ.get("RELEASE_WAIT_SECONDS", "0") or 0))
    parser.add_argument("--output-dir", default=".")
    args = parser.parse_args(argv)
    dry_run = args.dry_run or os.environ.get("DRY_RUN", "").lower() == "true"
    repo = args.repo or "leanmore/PilotStd"
    read = GitHubClient(os.environ.get("GITHUB_TOKEN", ""))
    write = GitHubClient(os.environ.get("RELEASE_RECORD_TOKEN", "") or os.environ.get("GITHUB_TOKEN", ""))
    try:
        result = execute(
            read,
            write,
            repo=repo,
            tag=args.tag,
            expected_head=args.head_sha,
            run_id=args.run_id,
            dry_run=dry_run,
            wait_seconds=args.wait_seconds,
        )
    # 已知基础设施错误写 ::error 并返回 1，避免 workflow 假绿。
    except ReleaseRecordError as exc:
        print(f"::error::release-record: {exc}")
        _write_summary(f"## Release Record\n\n失败：{exc}\n")
        return 1
    if result.get("content"):
        target = Path(args.output_dir) / str(result["record_path"])
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(str(result["content"]), encoding="utf-8")
    summary = render_summary(result)
    _write_summary(summary)
    print(
        f"release-record: status={result.get('status')} tag={result.get('tag')} "
        f"reason={result.get('reason', '')} pr={result.get('pr_url', '')}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
