# 模块：项目/查询/路由/v2指标脚本
# 阶段四：v2 路由决策埋点 — 异步 JSONL 写入，不阻塞主查询链路。

from __future__ import annotations

import hashlib
import json
import logging
import queue
import threading
import time
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

#: 埋点文件名（目录由宿主路径端口派生，见 `log_path()`）
LOG_FILENAME = "router_v2_decisions.jsonl"


def log_path() -> Path:
    """返回埋点 JSONL 的落盘路径：**宿主注入的 logs 目录**（冻结态=数据目录）。

    2026-12-07（#6）：旧实现是模块级常量
    `Path(__file__).../logs/router_v2_decisions.jsonl` ⇒ 便携 exe 下写**程序目录**
    （U 盘/只读目录直接失败，且日志落在会被覆盖/无法审计的位置）。改为每次写盘时
    从 `host_paths.current().log_dir` 派生：
    - 桌面入口 `configure_portable_paths()` 注入 exe 同级 logs/ 或 `%APPDATA%`/`%TEMP%` 回退；
    - 开发/服务端未注入时 `host_paths` 默认=仓库根 `logs/`，源码树开发模式不变；
    - **不得在 import 期缓存**：注入发生在入口初始化，可能晚于本模块首次 import。
    """
    # 惰性导入：避免 core.config 包初始化与 query 模块在 import 期形成环
    from pilotstd.core.config.host_paths import current

    return Path(current().log_dir) / LOG_FILENAME

# 异步缓冲队列：主线程 put，后台线程批量 flush，避免阻塞查询
_queue: "queue.Queue[str]" = queue.Queue()
_writer_started = False
_writer_lock = threading.Lock()


def _start_writer() -> None:
    """启动后台写入线程（惰性单次启动）。"""
    global _writer_started
    with _writer_lock:
        if _writer_started:
            return
        _writer_started = True
        t = threading.Thread(target=_write_loop, daemon=True)
        t.start()


def _write_loop() -> None:
    """后台消费队列，逐行写 JSONL（目录在每次写盘时派生，见 `log_path()`）。"""
    while True:
        line = _queue.get()
        try:
            path = log_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as f:
                f.write(line + "\n")
        except Exception as e:
            # 埋点失败不阻断主链路，但静默会让"没有决策日志"无法归因
            logger.debug("router metrics write failed: %s", e)
        finally:
            _queue.task_done()


def flush_pending(timeout_seconds: float = 2.0) -> bool:
    """等待队列中的埋点写完（退出/测试前用；返回是否在超时内排空）。"""
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        # unfinished_tasks = 已入队但未 task_done（含正在写盘的一条）
        if _queue.unfinished_tasks == 0:
            return True
        time.sleep(0.01)
    return False


def record_decision(payload: dict) -> None:
    """异步记录一条 v2 路由决策（非阻塞）。"""
    _start_writer()
    payload.setdefault("timestamp", time.strftime("%Y-%m-%dT%H:%M:%S%z"))
    try:
        _queue.put(json.dumps(payload, ensure_ascii=False))
    except Exception as e:
        logger.debug("router metrics enqueue failed: %s", e)


def hash_query(query: str) -> str:
    """返回查询的 sha256 前 8 位（不记录原始 query，保护隐私）。"""
    return hashlib.sha256(query.encode("utf-8")).hexdigest()[:8]


def record_v2_skip(query: str, reason: str, hit_site: Optional[str] = None) -> None:
    """记录“v2 已开启但未进入路由”的原因（cache_hit / preferred_site）。

    这不是一条 v2 路由决策，而是采样缺口证据：v2 窗口内有多少查询被缓存/
    指定站点提前截走。`routing_version=v2_skipped` 与真实 v2 决策分开统计。
    """
    record_decision(
        {
            "query_hash": hash_query(query),
            "reason": reason,
            "hit_site": hit_site or "",
            "routing_version": "v2_skipped",
        }
    )


def record_v1_brief(query: str, hit_site: Optional[str], total_latency_ms: float) -> None:
    """记录 v1 精简对比日志（仅 query_hash/hit_site/latency，供 4.4 回归对比）。"""
    record_decision(
        {
            "query_hash": hash_query(query),
            "hit_site": hit_site,
            "total_latency_ms": round(total_latency_ms, 2),
            "routing_version": "v1",
        }
    )


def build_decision(
    query: str,
    intent,
    route_chain: list[str],
    attempted_sites: list[str],
    hit_site: Optional[str],
    fallback_count: int,
    quota_skipped_sites: list[str],
    total_latency_ms: float,
) -> dict:
    """构造 v2 埋点字段。"""
    return {
        "query_hash": hash_query(query),
        "intent": {
            "std_type": intent.std_type,
            "industry": intent.industry,
            "is_international": intent.is_international,
        },
        "route_chain": route_chain,
        "attempted_sites": attempted_sites,
        "hit_site": hit_site,
        "fallback_count": fallback_count,
        "quota_skipped_sites": quota_skipped_sites,
        "total_latency_ms": round(total_latency_ms, 2),
        "routing_version": "v2",
    }
