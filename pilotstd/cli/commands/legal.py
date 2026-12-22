"""法规数据域 CLI：legal sync / legal runs。"""

# 命令约定：
# 一、legal runs 只读台账，始终返回 0（参数错除外）。
# 二、legal sync 只负责调用同步服务并映射退出码。
# 三、退出码零表示完成、二表示暂停可续、一表示失败或参数错误。
# 四、参数解析错误在全局主入口对 legal 特判为一，避免与暂停的退出码二冲突。
# 五、输出文本/JSON 都来自台账汇总，不在命令层重新计算业务状态。
# 六、数据库连接由测试可替换的工厂获取，验收使用临时库。

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from pilotstd.legal import sync_repository as repo


def _get_db() -> Any:
    """按默认数据目录打开库（测试覆盖此函数以使用临时库，不碰生产）。"""
    from pilotstd.core.config import get_db_path
    from pilotstd.core.db import Database

    return Database(get_db_path())


def _load_config() -> Any:
    from pilotstd.core.config import ConfigManager

    return ConfigManager()


def _build_service(db: Any, args: argparse.Namespace) -> Any:
    """按 --source 选择 P1 flk 服务或部委 SourceSyncService；其它来源归部委注册表。"""
    source = getattr(args, "source", "flk")
    # 部委来源不能用 flk 服务，避免把 SAMR run 写进 flk 状态机。
    if source != "flk":
        from pilotstd.legal.source_jobs import build_ministry_service

        return build_ministry_service(db, source, config=_load_config())
    from pilotstd.legal.sync_jobs import _service_from_config

    return _service_from_config(db, _load_config())


def _exit_code(status: str) -> int:
    """0=completed；2=paused（可 resume）；1=failed/有失败（不与 argparse 参数错混淆）。"""
    if status == "completed":
        return 0
    if status == "paused":
        return 2
    return 1


def _print_sync_result(result: dict[str, Any], fmt: str) -> None:
    """按文本或 JSON 输出一次同步结果。"""
    if fmt == "json":
        print(json.dumps(result, ensure_ascii=False))
        return
    jobs = result.get("jobs", {})
    print(
        f"run #{result.get('id')} {result.get('mode')} status={result.get('status')} "
        f"total_at_start={result.get('total_at_start')} done={jobs.get('done', 0)} "
        f"pending={jobs.get('pending', 0)} failed={jobs.get('failed', 0)}"
    )
    if result.get("window_start") or result.get("window_end"):
        print(f"window={result.get('window_start')}..{result.get('window_end')}")
    if result.get("last_error"):
        print(f"last_error={result.get('last_error')}", file=sys.stderr)


def _cmd_runs(args: argparse.Namespace) -> int:
    """查询最近的法规同步运行台账并输出。"""
    db = _get_db()
    try:
        rows = repo.list_runs(db, getattr(args, "source", "flk"), getattr(args, "limit", 20))
        payload = [repo.run_summary(db, int(r["id"])) for r in rows]
    finally:
        db.close()
    if getattr(args, "format", "text") == "json":
        print(json.dumps(payload, ensure_ascii=False))
        return 0
    # 没有运行记录时只打印提示并成功返回，避免空列表被误当命令失败。
    if not payload:
        print("no legal sync runs")
        return 0
    for item in payload:
        jobs = item.get("jobs", {})
        print(
            f"#{item['id']} {item['source_site']} {item['mode']} {item['status']} "
            f"{item.get('window_start') or '-'}..{item.get('window_end') or '-'} "
            f"done={jobs.get('done', 0)} pending={jobs.get('pending', 0)} failed={jobs.get('failed', 0)}"
        )
    return 0


def _cmd_sync(args: argparse.Namespace) -> int:
    """执行或续跑一次合规法规同步，并把结果映射为进程退出码。"""
    from pilotstd.core.task_single_flight import acquire, release
    from pilotstd.legal.source_sync import SourceSyncError
    from pilotstd.legal.sync import LEGAL_SYNC_LOCK, SyncError

    if args.resume is None and args.retry_failed:
        print("--retry-failed requires --resume RUN_ID", file=sys.stderr)
        return 1
    # 续跑沿用原 run 的日期窗口，禁止同时给新窗口以免覆盖历史口径。
    if args.resume is not None and (args.window_start is not None or args.window_end is not None):
        print("--window-start/--window-end cannot be used with --resume", file=sys.stderr)
        return 1
    # 批次与续跑语义冲突，不能把 batch 当已有 run 续跑以免覆盖清单口径。
    if args.resume is not None and args.mode == "batch":
        print("--mode batch cannot be used with --resume", file=sys.stderr)
        return 1
    db = _get_db()
    try:
        # resume 未显式带 --source 时按 run 台账推断来源，避免误用 flk 服务操作部委 run。
        if args.resume is not None and getattr(args, "source", "flk") == "flk":
            existing_run = repo.get_run(db, int(args.resume))
            if existing_run is not None:
                args.source = str(existing_run["source_site"])
        # 同进程已有同步在跑时必须拒绝并发，避免重复入队与配额互相消耗。
        if not acquire(LEGAL_SYNC_LOCK):
            print("legal sync is already running in this process", file=sys.stderr)
            return 1
        try:
            service = _build_service(db, args)
            if args.mode == "batch":
                if getattr(args, "source", "flk") == "flk":
                    raise ValueError("--mode batch is only for ministry sources")
                manifest_path = getattr(args, "manifest", None)
                # 批次必须提供清单路径，否则不能证明条目来源/操作人。
                if not manifest_path:
                    raise ValueError("--mode batch requires --manifest PATH")
                raw_main = Path(manifest_path).read_bytes()
                manifest = json.loads(raw_main.decode("utf-8"))
                # manifest 结构非法必须拒绝，避免不可追溯的条目进入抓取。
                if not isinstance(manifest, dict) or not isinstance(manifest.get("entries"), list):
                    raise ValueError("manifest must be JSON object with entries list")
                result = service.run_batch(
                    manifest["entries"],
                    operator=str(manifest.get("operator") or ""),
                    batch_id=str(manifest.get("batch_id") or ""),
                    manifest_sha256=hashlib.sha256(raw_main).hexdigest(),
                    max_jobs=args.max_jobs,
                )
            elif args.resume is not None:
                result = service.resume_run(
                    int(args.resume), max_jobs=args.max_jobs, retry_failed=bool(args.retry_failed)
                )
            else:
                result = service.run_new(
                    args.mode,
                    window_start=args.window_start,
                    window_end=args.window_end,
                    max_jobs=args.max_jobs,
                )
        finally:
            release(LEGAL_SYNC_LOCK)
    # 同步或校验错误要显式失败并返回 1，不能把 failed 当成功。
    except (SyncError, SourceSyncError, ValueError, OSError) as exc:
        print(f"legal sync error: {exc}", file=sys.stderr)
        return 1
    finally:
        db.close()
    _print_sync_result(result, getattr(args, "format", "text"))
    return _exit_code(str(result.get("status", "")))


def _cmd_sources(args: argparse.Namespace) -> int:
    """列出已取证登记的法规来源（flk + 部委栏目）。"""
    from pilotstd.legal.sources.registry import SOURCE_REGISTRY

    payload = [{"source_site": "flk", "label": "国家法律法规数据库", "kind": "flk"}]  # i18n-allow: 来源展示标签
    payload.extend({"source_site": k, "label": v["label"], "kind": v["kind"]} for k, v in SOURCE_REGISTRY.items())
    if getattr(args, "format", "text") == "json":
        print(json.dumps(payload, ensure_ascii=False))
        return 0
    for item in payload:
        print(f"{item['source_site']}\t{item['kind']}\t{item['label']}")
    return 0


def _cmd_validity_enrich(args: argparse.Namespace) -> int:
    """拉 SAMR 官方规章有效性目录并回写唯一匹配的已有规章（无匹配保持待确认）。"""
    from pilotstd.legal.sources.http import SourceHttpError
    from pilotstd.legal.sources.samr_validity import run_samr_rule_validity_enrichment

    db = _get_db()
    try:
        result = run_samr_rule_validity_enrichment(db, config=_load_config())
    # 目录/网络/参数异常显式报错并返回 1，不能把拉取失败当“无更新”。
    except (ValueError, OSError, SourceHttpError) as exc:
        print(f"legal validity-enrich error: {exc}", file=sys.stderr)
        return 1
    finally:
        db.close()
    if getattr(args, "format", "text") == "json":
        print(json.dumps(result, ensure_ascii=False))
        return 0
    print(
        f"directory={result.get('directory_titles')} total={result.get('total')} "
        f"updated={result.get('updated')} unmatched={result.get('unmatched')} "
        f"conflict={result.get('conflict')} unknown={result.get('unknown_status')}"
    )
    return 0


def cmd_legal(args: argparse.Namespace) -> int:
    """CLI 统一派发：legal runs / legal sync。"""
    command = getattr(args, "legal_command", "")
    if command == "runs":
        return _cmd_runs(args)
    if command == "sync":
        return _cmd_sync(args)
    if command == "sources":
        return _cmd_sources(args)
    if command == "validity-enrich":
        return _cmd_validity_enrich(args)
    print("usage: pilotstd legal {sync,runs,sources,validity-enrich}", file=sys.stderr)
    return 1
