"""归档 PDF 历史回填的 Web 控制核心（后台单飞、dry-run、状态/报告摘要）。

边界：
- 只被 admin Web API 调用；不接受客户端 DB/库根/state/report 路径，全部由服务端 ``mgr.db.path``
  与配置解析；CLI ``archive-pdf-backfill`` 语义不变。
- 当前部署为单 uvicorn 进程（``docker/entrypoint.sh`` 无 ``--workers``）；``BackfillController``
  是进程内 threading 互斥，只保证单个 Web 进程内不会双跑。多 worker/多副本，或 CLI 与 Web 同时
  运行，均不互斥（未来扩多 worker 需换 DB/文件级锁）；运行期间不要另起 CLI 回填同一 DB。
- 后台线程使用独立 ``Database(db_path)`` 调既有 ``run_backfill``；state 与 CLI 默认同名
  ``<db>.backfill-state.json`` 以支持断点续跑；Web 额外写 ``<db>.backfill-report.json``（脱敏报告）
  与 ``<db>.backfill-web-status.json``（运行状态，供重启后监控）。
- dry-run 只读：``ReadOnlyDatabase`` + ``run_backfill(dry_run=True)``，不写 DB/state/report/status。
- 状态/报告摘要只返回白名单计数字段，不返回路径/items/PDF 正文/片段/凭据；完整异常仅写服务端日志。
"""

from __future__ import annotations

import logging
import os
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from pilotstd.core.config.defaults import FACTORY_DEFAULTS
from pilotstd.core.db import Database
from pilotstd.core.time_utils import iso_now

from .b_backfill import DEFAULT_BATCH_SIZE, DEFAULT_MIN_INTERVAL_SECONDS, ReadOnlyDatabase, run_backfill
from .b_config import BChannelConfig
from .b_coverage import local_pdf_coverage
from .b_settings import config_from_settings
from .b_web_summary import (
    STATUS_KIND,
    STATUS_SCHEMA_VERSION,
    _atomic_write_json,
    _coverage_summary,
    _read_report,
    _read_state,
    _read_status_doc,
    _report_summary,
    _selection_summary,
    _state_summary,
)

logger = logging.getLogger(__name__)

_RUN_STATUSES = ("completed", "failed", "stopped")


class BackfillControlError(RuntimeError):
    """回填控制的前置/冲突错误；``code`` 是对外安全机器码，不携带路径或堆栈。"""

    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code
        self.detail = detail
        super().__init__(detail or code)


@dataclass(frozen=True)
class BackfillPaths:
    """服务器派生的运行文件路径；客户端无法指定。"""

    state: Path
    report: Path
    status: Path


@dataclass(frozen=True)
class BackfillRunRequest:
    """一次后台回填的不可变上下文（配置/路径已在请求线程解析完毕）。"""

    db_path: str
    config: BChannelConfig
    library_root: str
    state_path: Path
    report_path: Path
    status_path: Path
    stop_event: Any
    started_at: str


def paths_for(db_path: str) -> BackfillPaths:
    """由服务端 DB 路径派生 state/report/status 文件；state 与 CLI 默认同名。"""
    # 与 Database.path / CLI 默认的 abspath 口径一致（不解析符号链接），确保续跑能命中同一 state。
    base = os.path.abspath(os.path.normpath(str(db_path)))
    return BackfillPaths(
        state=Path(f"{base}.backfill-state.json"),
        report=Path(f"{base}.backfill-report.json"),
        status=Path(f"{base}.backfill-web-status.json"),
    )


def _resolve_config(cfg: Any) -> BChannelConfig:
    """从服务端配置组装 B 通道配置；配置坏时显式失败，不用默认阈值猜。"""
    try:
        return config_from_settings(cfg)
    # 配置读取/校验异常统一转安全机器码，避免把配置值或路径透给前端。
    except Exception as exc:
        raise BackfillControlError("config_invalid") from exc


def _resolve_db_path(db_path: Any) -> str:
    """解析服务端 DB 路径（只做绝对化/规范化，不接受客户端传入的非服务端值）。"""
    text = str(db_path or "").strip()
    # 服务端 manager 未提供 DB 路径时直接拒绝，避免用相对路径在进程 CWD 生成空库。
    if not text:
        raise BackfillControlError("db_not_found")
    return os.path.abspath(os.path.normpath(text))


def _resolve_library_root(cfg: Any) -> str:
    """按 CLI 同口径解析库根：STANDARD_ROOT → storage.root_dir → 默认；只解析不 mkdir。"""
    raw = os.environ.get("STANDARD_ROOT")
    if not raw and cfg is not None:
        try:
            raw = cfg.get("storage.root_dir")
        # 库根读取异常按配置无效处理，避免回落到错误目录扫文件。
        except Exception as exc:
            raise BackfillControlError("config_invalid") from exc
    root = raw or FACTORY_DEFAULTS["storage.root_dir"]
    return str(Path(os.path.abspath(os.path.normpath(os.path.expanduser(str(root))))).resolve())


class BackfillController:
    """进程内单飞的后台回填控制器（uvicorn 单进程假设，见模块 docstring）。"""

    def __init__(
        self,
        *,
        runner: Callable[[BackfillRunRequest], dict[str, Any]] | None = None,
        clock: Callable[[], str] = iso_now,
        thread_factory: Callable[..., threading.Thread] = threading.Thread,
    ) -> None:
        self._runner = runner or self._run_job
        self._clock = clock
        self._thread_factory = thread_factory
        self._guard = threading.Lock()
        self._active: dict[str, Any] | None = None

    def is_running(self) -> bool:
        """当前是否有 Web 发起的回填在运行。"""
        with self._guard:
            return self._active is not None

    def _run_job(self, request: BackfillRunRequest) -> dict[str, Any]:
        """后台缺省执行：独立 Database + 既有 run_backfill，默认从 state 续跑。"""
        database = Database(request.db_path)
        try:
            return run_backfill(
                database,
                request.config,
                library_root=request.library_root,
                state_path=request.state_path,
                batch_size=DEFAULT_BATCH_SIZE,
                min_interval_seconds=DEFAULT_MIN_INTERVAL_SECONDS,
                dry_run=False,
                fresh=False,
                stop_event=request.stop_event,
            )
        finally:
            close = getattr(database, "close_all", None)
            # 关闭失败不覆盖回填结果/状态（状态已由 run_backfill 落盘），仅记录告警。
            if callable(close):
                try:
                    close()
                # 关闭失败不能覆盖回填结果；仅记日志，避免收尾异常影响调用方。
                except Exception:
                    logger.warning("关闭回填数据库连接失败", exc_info=True)  # i18n-allow: 内部日志

    def dry_run(self, db_path: Any, cfg: Any) -> dict[str, Any]:
        """只读候选检查；不写 DB/state/report/status。"""
        path = _resolve_db_path(db_path)
        config = _resolve_config(cfg)
        root = _resolve_library_root(cfg)
        # 只读预览要求库/库根已存在；否则显式失败，不创建空库或空目录。
        if not Path(path).is_file():
            raise BackfillControlError("db_not_found")
        # 库根缺失同样直接拒绝，避免扫错目录或把 0 候选误判成已完成。
        if not Path(root).is_dir():
            raise BackfillControlError("library_root_missing")
        ro = ReadOnlyDatabase(path)
        try:
            report = run_backfill(ro, config, library_root=root, state_path=None, dry_run=True)
            coverage = self._coverage_of(ro)
        finally:
            ro.close()
        return {
            "dry_run": True,
            "generated_at": str(report.get("generated_at") or self._clock()),
            "selection": _selection_summary(report.get("selection")),
            "coverage": coverage,
        }

    def _coverage_of(self, db: Any) -> dict[str, Any] | None:
        """读取覆盖率；失败降级 None（覆盖率只是辅助信息，不阻断 dry-run/status）。"""
        try:
            return _coverage_summary(local_pdf_coverage(db).to_dict())
        # 覆盖率 SQL 失败不影响回填控制的主结果，调用方以 null 明确表示“不可用”。
        except Exception:
            logger.warning("读取归档 PDF 覆盖率失败", exc_info=True)  # i18n-allow: 内部日志
            return None

    def _write_status(
        self, path: Path, *, status: str, run_id: str, started_at: str, finished_at: str,
        stop_requested: bool, error_code: str, updated_at: str = "",
    ) -> None:
        """写 Web 运行状态文件（原子写）；只含机器码/时间/计数，不含路径。"""
        _atomic_write_json(path, {
            "schema_version": STATUS_SCHEMA_VERSION,
            "kind": STATUS_KIND,
            "status": status,
            "run_id": run_id,
            "started_at": started_at,
            "finished_at": finished_at,
            "updated_at": updated_at or finished_at or started_at,
            "stop_requested": bool(stop_requested),
            "error_code": error_code,
        })

    def _safe_status(self, path: Path, **kwargs: Any) -> None:
        """状态落盘失败只告警，避免收尾异常盖住已完成的后台回填。"""
        try:
            self._write_status(path, **kwargs)
        # 监控落盘失败不影响回填本身：仅告警，保留 state/report 供监控兜底，避免收尾异常中断流程。
        except Exception:
            logger.warning("写回填 Web 状态文件失败", exc_info=True)  # i18n-allow: 内部日志

    def _safe_report(self, path: Path, report: dict[str, Any]) -> None:
        """报告落盘失败只告警，不把已完成的回填改报失败。"""
        try:
            _atomic_write_json(path, report)
        # 报告文件是派生摘要，落盘失败不影响回填结果与 state；下次运行会重写，避免把已完成改报失败。
        except Exception:
            logger.warning("写回填报告文件失败", exc_info=True)  # i18n-allow: 内部日志

    def start(self, db_path: Any, cfg: Any) -> dict[str, Any]:
        """启动后台回填；已有 Web 回填在跑时拒绝（单飞），默认从既有 state 续跑。"""
        path = _resolve_db_path(db_path)
        config = _resolve_config(cfg)
        root = _resolve_library_root(cfg)
        # 真实回填必须在已存在的库/库根上执行；缺失时前置拒绝，避免创建空库或扫错目录。
        if not Path(path).is_file():
            raise BackfillControlError("db_not_found")
        # 库根缺失同样前置拒绝，避免在错误目录启动回填或误扫库根。
        if not Path(root).is_dir():
            raise BackfillControlError("library_root_missing")
        paths = paths_for(path)
        started_at = self._clock()
        stop_event = threading.Event()
        request = BackfillRunRequest(
            db_path=path, config=config, library_root=root, state_path=paths.state,
            report_path=paths.report, status_path=paths.status, stop_event=stop_event, started_at=started_at,
        )
        with self._guard:
            # 单飞检查与占位在同一把锁内完成，避免两个并发 start 都看到空闲。
            if self._active is not None:
                raise BackfillControlError("already_running")
            self._active = {"started_at": started_at, "stop_event": stop_event, "thread": None}
        try:
            self._write_status(
                paths.status, status="running", run_id="", started_at=started_at, finished_at="",
                stop_requested=False, error_code="",
            )
            thread = self._thread_factory(
                target=self._worker, args=(request,), daemon=True, name="archive-pdf-backfill-web",
            )
            with self._guard:
                active = self._active
                # 线程可能瞬间结束并清空 active；仅在仍属本次启动时挂上 thread 引用。
                if active is not None and active.get("stop_event") is stop_event:
                    active["thread"] = thread
            thread.start()
        except Exception as exc:
            # 状态写入/线程创建失败必须释放单飞占位，否则后续 start 永远被 already_running 拒绝。
            logger.exception("启动归档 PDF 回填失败")  # i18n-allow: 内部日志
            with self._guard:
                if self._active is not None and self._active.get("stop_event") is stop_event:
                    self._active = None
            self._safe_status(
                paths.status, status="failed", run_id="", started_at=started_at, finished_at=self._clock(),
                stop_requested=False, error_code="start_failed",
            )
            raise BackfillControlError("start_failed") from exc
        return {"started": True, "reason": ""}

    def stop(self) -> dict[str, Any]:
        """请求停止当前 Web 回填；仅置事件，worker 在文件边界收口。"""
        with self._guard:
            active = self._active
            # 没有运行中的回填时返回 false（幂等），不伪造停止成功。
            if active is None:
                return {"stop_requested": False, "running": False}
            event = active.get("stop_event")
            if event is not None:
                event.set()
            return {"stop_requested": True, "running": True}

    def _worker(self, request: BackfillRunRequest) -> None:
        """后台线程：执行回填、写报告/终态状态，并在 finally 释放单飞占位。"""
        final_status: str = "failed"
        error_code = ""
        report: dict[str, Any] | None = None
        try:
            report = self._runner(request)
            # runner 必须返回 dict 报告；返回非 dict 属程序错误，按失败兜底处理，避免把异常结果当完成。
            if not isinstance(report, dict):
                raise TypeError("backfill runner must return a report dict")
            interrupted = bool((report.get("run") or {}).get("interrupted"))
            final_status = "stopped" if interrupted else "completed"
            self._safe_report(request.report_path, report)
        # 后台线程没有调用方接收异常：完整栈写日志，对外只留安全 error_code。
        except Exception:
            logger.exception("归档 PDF 回填后台执行失败")  # i18n-allow: 内部日志
            final_status, error_code = "failed", "backfill_failed"
        finally:
            finished_at = self._clock()
            run_id = str(report.get("run_id") or "") if isinstance(report, dict) else ""
            if not run_id:
                state_doc = _read_state(request.state_path)
                if state_doc:
                    run_id = str(state_doc.get("run_id") or "")
            self._safe_status(
                request.status_path, status=final_status, run_id=run_id, started_at=request.started_at,
                finished_at=finished_at, stop_requested=request.stop_event.is_set(),
                error_code=error_code, updated_at=finished_at,
            )
            with self._guard:
                # 只清自己的占位；避免极短运行结束后误清新一轮的 active（当前单飞下不会并发 start）。
                if self._active is not None and self._active.get("stop_event") is request.stop_event:
                    self._active = None

    def run_info(self, db_path: str) -> dict[str, Any]:
        """当前/最近运行信息：运行中优先内存态；残留 running 视为 interrupted。"""
        paths = paths_for(db_path)
        with self._guard:
            active = dict(self._active) if self._active is not None else None
        status_doc = _read_status_doc(paths.status)
        state_doc = _read_state(paths.state)
        state_run_id = str(state_doc.get("run_id") or "") if state_doc else ""
        # 内存有活动任务时优先内存态，避免等待状态文件更新而误报空闲。
        if active is not None:
            event = active.get("stop_event")
            return {
                "status": "running", "running": True,
                "run_id": str((status_doc or {}).get("run_id") or state_run_id),
                "started_at": str(active.get("started_at") or ""), "finished_at": "",
                "updated_at": str((status_doc or {}).get("updated_at") or (state_doc or {}).get("updated_at") or ""),
                "stop_requested": bool(event is not None and event.is_set()), "error_code": "",
            }
        # 无活动任务时以最近状态文件兜底；状态文件缺失才回到 idle/state 推导。
        if status_doc is not None:
            status = str(status_doc.get("status") or "idle")
            # 进程重启/崩溃后状态文件可能停在 running；不能误报运行中，按中断展示，state 仍可续跑。
            if status == "running":
                status = "interrupted"
            if status not in _RUN_STATUSES and status != "interrupted":
                status = "idle"
            return {
                "status": status, "running": False,
                "run_id": str(status_doc.get("run_id") or state_run_id),
                "started_at": str(status_doc.get("started_at") or (state_doc or {}).get("started_at") or ""),
                "finished_at": str(status_doc.get("finished_at") or ""),
                "updated_at": str(status_doc.get("updated_at") or (state_doc or {}).get("updated_at") or ""),
                "stop_requested": bool(status_doc.get("stop_requested")),
                "error_code": str(status_doc.get("error_code") or ""),
            }
        return {
            "status": "idle", "running": False, "run_id": state_run_id,
            "started_at": str((state_doc or {}).get("started_at") or ""), "finished_at": "",
            "updated_at": str((state_doc or {}).get("updated_at") or ""), "stop_requested": False, "error_code": "",
        }

    def status(self, db_path: Any, *, coverage: Any = None) -> dict[str, Any]:
        """构造监控响应：运行信息 + 覆盖率 + state/report 摘要（全为白名单字段）。"""
        path = _resolve_db_path(db_path)
        paths = paths_for(path)
        run_info = self.run_info(path)
        return {
            "running": bool(run_info.get("running")),
            "run": run_info,
            "coverage": _coverage_summary(coverage),
            "state": _state_summary(_read_state(paths.state)),
            "report": _report_summary(_read_report(paths.report)),
        }

    def reset_for_tests(self) -> None:
        """仅测试清理：停掉并等待当前后台线程，丢弃内存占位（生产不得调用）。"""
        with self._guard:
            active = self._active
            self._active = None
        if active is None:
            return
        event = active.get("stop_event")
        if event is not None:
            event.set()
        thread = active.get("thread")
        if isinstance(thread, threading.Thread) and thread.is_alive():
            thread.join(timeout=5.0)


_default_controller = BackfillController()


def dry_run(db_path: Any, cfg: Any) -> dict[str, Any]:
    """模块级入口：dry-run（API 单例使用）。"""
    return _default_controller.dry_run(db_path, cfg)


def start(db_path: Any, cfg: Any) -> dict[str, Any]:
    """模块级入口：启动后台回填（API 单例使用）。"""
    return _default_controller.start(db_path, cfg)


def stop() -> dict[str, Any]:
    """模块级入口：请求停止（API 单例使用）。"""
    return _default_controller.stop()


def status(db_path: Any, *, coverage: Any = None) -> dict[str, Any]:
    """模块级入口：状态/覆盖率/state/report 摘要（API 单例使用）。"""
    return _default_controller.status(db_path, coverage=coverage)


def is_running() -> bool:
    """模块级入口：当前是否有 Web 回填在跑。"""
    return _default_controller.is_running()


def reset_for_tests() -> None:
    """仅测试清理模块级单例占位。"""
    _default_controller.reset_for_tests()
