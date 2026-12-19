"""下载任务持久化：落 task_queue，服务重启后重建待重试任务。"""

# 设计：复用通用 task_queue，不新增下载专属表；`task_type=download` 区分。
# 任务状态与错误留在同一行，UI/运维可直接查；重试次数放在 result_json。

from __future__ import annotations

import hashlib
import json
import logging
from typing import Any, List

from ..core.time_utils import iso_now
from .models import DownloadTask

logger = logging.getLogger(__name__)


class DownloadTaskStore:
    """把 DownloadTask 状态映射到通用 task_queue 表（task_type=download）。"""

    def __init__(self, db: Any) -> None:
        self._db = db

    def persist(self, task: DownloadTask) -> None:
        """写入/更新一行下载任务；失败只告警，不影响主下载链路。"""
        if self._db is None:
            return
        try:
            now = iso_now()
            # task_id 按站点 + 标准号稳定生成，同一任务多次更新不膨胀
            task_id = "download:" + hashlib.sha1(
                f"{getattr(task, 'source_site', '')}|{task.standard_number}".encode(),
                usedforsecurity=False,
            ).hexdigest()[:16]
            status = task.status.value
            completed = 1 if status in ("success", "skipped") else 0
            failed = 1 if status == "failed" else 0
            payload = json.dumps(
                {
                    "standard_number": task.standard_number,
                    "standard_name": getattr(getattr(task, "query_result", None), "std_name", "") or "",
                    "source_site": getattr(task, "source_site", "") or "",
                    "download_url": getattr(task, "download_url", "") or "",
                    "retry_count": int(getattr(task, "retry_count", 0)),
                    "max_retries": int(getattr(task, "max_retries", 3)),
                    "saved_path": getattr(task, "saved_path", "") or "",
                    "error_message": getattr(task, "error_message", "") or "",
                    # 失败分类与重试队列（推荐#6；旧读取方忽略未知键，向后兼容）
                    "reason_code": getattr(task, "reason_code", "") or "",
                    "retryable": bool(getattr(task, "retryable", False)),
                    "next_retry_at": getattr(task, "next_retry_at", "") or "",
                    "queue_attempts": int(getattr(task, "queue_attempts", 0) or 0),
                },
                ensure_ascii=False,
            )
            self._db.execute(
                "INSERT INTO task_queue (task_id, task_type, status, total_items, completed_items, "
                "failed_items, created_at, updated_at, result_json, error_log) "
                "VALUES (?, 'download', ?, 1, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(task_id) DO UPDATE SET status=excluded.status, "
                "completed_items=excluded.completed_items, failed_items=excluded.failed_items, "
                "updated_at=excluded.updated_at, result_json=excluded.result_json, "
                "error_log=excluded.error_log",
                (task_id, status, completed, failed, now, now, payload, getattr(task, "error_message", "") or ""),
            )
            self._record_attempt(task_id, task, status)
        # 任务状态快照落 task_queue 失败只告警，避免一次写库异常打断正在进行的下载。
        # 代价是 status、retry_count 等仍是旧值，重启恢复和面板进度会失准，需后续 persist 覆盖或人工核对。
        except Exception as exc:
            logger.warning("下载任务持久化失败: %s (%s)", task.standard_number, exc)  # i18n-allow: 内部运维日志

    def _record_attempt(self, task_id: str, task: DownloadTask, status: str) -> None:
        """把一次终态尝试追加到 `download_attempts`（B5；失败不影响主状态）。

        只记录 failed/retrying/success/skipped；pending/running 不是一次“尝试结果”。
        """
        if status not in ("failed", "retrying", "success", "skipped"):
            return
        try:
            self._db.execute(
                "INSERT INTO download_attempts"
                " (task_id, standard_number, status, reason_code, error_message, attempted_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (
                    task_id,
                    task.standard_number,
                    status,
                    getattr(task, "reason_code", "") or "",
                    (getattr(task, "error_message", "") or "")[:1000],
                    iso_now(),
                ),
            )
        except Exception as exc:
            # 旧库尚未迁移/表缺失：不阻断 task_queue 主状态
            logger.warning("下载尝试历史写入失败: %s (%s)", task.standard_number, exc)  # i18n-allow: 内部运维日志

    def load_attempts(self, task_id: str, limit: int = 20) -> List[dict[str, Any]]:
        """按 task_id 读取最近尝试历史（只读；B5 补读侧）。"""
        if self._db is None:
            return []
        try:
            rows = self._db.fetchall(
                "SELECT task_id, standard_number, status, reason_code, error_message, attempted_at"
                " FROM download_attempts WHERE task_id=? ORDER BY id DESC LIMIT ?",
                (task_id, max(1, min(int(limit), 100))),
            )
        except Exception as exc:
            logger.warning("读取下载尝试历史失败: %s", exc)  # i18n-allow: 内部运维日志
            return []
        return [dict(row) for row in rows]

    def load_retryable(self, limit: int, default_max_retries: int) -> List[DownloadTask]:
        """重建未完成任务；retry_count 已到上限的任务不再返回。"""
        if self._db is None:
            return []
        try:
            rows = self._db.fetchall(
                "SELECT task_id, status, result_json, error_log FROM task_queue "
                "WHERE task_type='download' AND status IN ('pending','running','failed','retrying') "
                "ORDER BY updated_at LIMIT ?",
                (limit,),
            )
        # 读取待恢复任务失败只告警并返回空列表，调用方会以为什么都不需要恢复。
        # 代价是 pending/running/failed/retrying 的下载本轮都重建不了，只能等数据库恢复后下一次触发再重试。
        except Exception as exc:
            logger.warning("读取待重试下载任务失败: %s", exc)  # i18n-allow: 内部运维日志
            return []
        recovered: List[DownloadTask] = []
        for row in rows:
            try:
                data = json.loads(row.get("result_json") or "{}")
            # 单条 result_json 不是合法 JSON 时静默跳过该行：一条坏数据不会让整个恢复队列中断；但这条任务不会重试，
            # 也没有任何日志，只能靠巡检发现。
            except (TypeError, ValueError):
                continue
            retry_count = int(data.get("retry_count", 0) or 0)
            max_retries = int(data.get("max_retries", default_max_retries) or default_max_retries)
            # 达到上限保持 `failed`，避免重启后无限重试
            if retry_count >= max_retries:
                continue
            recovered.append(
                DownloadTask(
                    standard_number=str(data.get("standard_number", "") or ""),
                    source_site=str(data.get("source_site", "") or ""),
                    download_url=str(data.get("download_url", "") or ""),
                    retry_count=retry_count + 1,
                    max_retries=max_retries,
                    error_message=str(data.get("error_message", "") or ""),
                    # 延续分类与队列预算（启动补跑也走同一套退避，不重置历史）
                    reason_code=str(data.get("reason_code", "") or ""),
                    retryable=bool(data.get("retryable", False)),
                    queue_attempts=int(data.get("queue_attempts", 0) or 0),
                )
            )
        return recovered

    @staticmethod
    def _payload_of(row: Any) -> dict[str, Any]:
        """解析一行 task_queue 的 result_json；损坏行返回空 dict（调用方跳过）。"""
        try:
            data = json.loads(row.get("result_json") or "{}")
        except (TypeError, ValueError):
            logger.warning("下载任务 payload 解析失败，跳过该行")  # i18n-allow: 内部运维日志
            return {}
        return data if isinstance(data, dict) else {}

    def load_failed_rows(self, limit: int = 200) -> List[dict[str, Any]]:
        """读取最近 `limit` 条失败下载行（含 result_json 展开），供失败列表/重试队列消费。"""
        if self._db is None:
            return []
        try:
            rows = self._db.fetchall(
                "SELECT task_id, status, result_json, error_log, updated_at FROM task_queue "
                "WHERE task_type='download' AND status='failed' "
                "ORDER BY updated_at DESC LIMIT ?",
                (limit,),
            )
        # 读取失败任务列表异常时只告警并返回空列表，页面会把查询失败当成“没有失败任务”；失败记录被隐藏，
        # 界面看起来和确实没有失败任务一样，只能凭告警日志与数据库实际状态区分。
        except Exception as exc:
            logger.warning("读取下载失败任务失败: %s", exc)  # i18n-allow: 内部运维日志
            return []
        return [self._row_to_dict(row) for row in rows if self._payload_of(row)]

    def load_rows_by_ids(self, task_ids: list[str]) -> List[dict[str, Any]]:
        """按 task_id 精确读取下载行（手动重试入口用；不存在的 id 静默跳过）。"""
        ids = [str(i) for i in task_ids if i]
        if self._db is None or not ids:
            return []
        try:
            placeholders = ",".join("?" for _ in ids)
            rows = self._db.fetchall(
                "SELECT task_id, status, result_json, error_log, updated_at FROM task_queue "
                f"WHERE task_type='download' AND task_id IN ({placeholders})",
                tuple(ids),
            )
        # 按 task_id 精确读取异常时只告警并返回空列表：手动重试入口会把选中的任务当成不存在、表现为没有可重试项，
        # 实际是数据库读失败，只能从告警日志区分。
        except Exception as exc:
            logger.warning("按 id 读取下载失败任务失败: %s", exc)  # i18n-allow: 内部运维日志
            return []
        return [self._row_to_dict(row) for row in rows if self._payload_of(row)]

    def _row_to_dict(self, row: Any) -> dict[str, Any]:
        """把 task_queue 行展开成「元数据 + payload 字段」的扁平 dict。"""
        data = self._payload_of(row)
        return {
            "task_id": str(row.get("task_id", "") or ""),
            "status": str(row.get("status", "") or ""),
            "updated_at": str(row.get("updated_at", "") or ""),
            "error_log": str(row.get("error_log", "") or ""),
            **data,
        }
