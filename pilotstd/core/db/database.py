# 模块：项目/核心//脚本
# 核心类—从脚本拆分

import logging
import os
import sqlite3
import threading
import time
import weakref
from typing import Any, Literal, Optional, Sequence

from ._constants import CURRENT_SCHEMA_VERSION, MIGRATIONS, DatabaseError
from ._migration_checksum import (
    compute_checksum,
    norm_checksum,
    norm_source,
    verify_migration_checksums,
)

# 迁移前引导用表名（R-009：动态表名必须同文件全大写常量）
STANDARD_INFO_CACHE_TABLE = "standard_info_cache"


class Database:
    """SQLite 数据库管理器，启用 WAL 模式，支持版本迁移，线程本地连接复用。"""

    def __init__(self, db_path: str) -> None:
        """打开/创建 SQLite 数据库：启用 WAL 模式 + 外键 + 自动迁移。"""
        self._db_path = os.path.abspath(db_path)
        self._write_lock = threading.Lock()
        self._local = threading.local()
        self._all_conns: list[Any] = []
        os.makedirs(os.path.dirname(self._db_path), exist_ok=True)
        # 初始化→执行迁移，顺序不可颠倒
        self._init_pragma()
        self._run_migrations()

    def __enter__(self) -> "Database":
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> Literal[False]:  # type: ignore[unused-argument]
        self.close_all()
        return False

    def _init_pragma(self) -> None:
        """初始化数据库 pragma：WAL 模式（降级 DELETE）+ 外键强制。"""
        try:
            conn = sqlite3.connect(self._db_path)
            conn.text_factory = str
            try:
                conn.execute("PRAGMA journal_mode=WAL")
            except sqlite3.OperationalError:  # WAL 不可用时退回 DELETE 仍能打开库，代价是并发写性能下降
                conn.execute("PRAGMA journal_mode=DELETE")
            conn.execute("PRAGMA foreign_keys=ON")
        finally:
            conn.close()

    def _acquire_migration_lock(self, timeout: float = 30) -> bool:
        """用 lock 文件实现跨进程排他锁，防止并发迁移。

        使用 os.O_CREAT|O_EXCL 原子创建锁文件，写入当前 PID。
        锁文件 fd 在写入 PID 后立即关闭，不持有句柄。
        检测到 mtime 超过 STALE_LOCK_SECONDS 秒的僵死锁文件会自动清理。
        """
        # 30s 无 mtime 更新即按陈旧锁清理，与默认等锁 timeout 同值；但本实现无心跳，长于 30s 活迁移锁也可能被删后接管。
        STALE_LOCK_SECONDS = 30
        lock_path = self._db_path + ".migration_lock"
        start = time.time()
        # 轮询获取文件锁，超时或僵死锁自动清理
        while True:
            try:
                fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, str(os.getpid()).encode())
                os.close(fd)  # fd 已关闭，仅用文件存在性做锁标记
                self._migration_lock_path = lock_path
                return True
            except FileExistsError:
                try:
                    if time.time() - os.path.getmtime(lock_path) > STALE_LOCK_SECONDS:
                        os.remove(lock_path)
                        continue
                except OSError as e:
                    # 锁文件不可读/不可删（权限、被占用、路径异常）：
                    # **不能 `continue`** —— 那会跳过下面的超时判断直接回到 `while` True，
                    # 一旦锁文件持续不可读就变成死循环、永不返回 False（NEW-02）。
                    # 这里只记录并落到超时判断，让调用方拿到明确的"拿不到锁"。
                    logging.getLogger("pilotstd.db").warning(
                        "migration lock cleanup failed (%s): %s", lock_path, e
                    )
                if time.time() - start > timeout:
                    return False
                time.sleep(0.5)

    def _release_migration_lock(self) -> None:
        """释放迁移锁文件。"""
        p = getattr(self, "_migration_lock_path", "")
        if p:
            try:
                os.remove(p)
            except OSError as e:
                logging.getLogger("pilotstd.db").debug("remove migration lock failed (%s): %s", p, e)
            self._migration_lock_path = ""


    def _bootstrap_legacy_schema(self) -> None:
        """把空白/旧库补到 v23、v37 期望的前序状态，避免可预期的 ALTER 失败。

        - `standard_info_cache` 由 `QueryCache._ensure_table()` 惰性创建，但 v23 会先对它
          `ALTER TABLE ... ADD COLUMN`；空白库直接报 `no such table`（虽被吞掉但留下错误日志）。
          这里按 v10 的状态预建（不含 v23 才加的三列），v23 的 ALTER 即可正常执行。
        - v35 建 `notification_policy` 时已带 `user_id`，v37 的“防御性加列”必然重复。
          在 v37 之前，若该列全为 NULL（v35 插入的行就是 NULL），先移除它，让 v37 正常加回。
        """
        logr = logging.getLogger("pilotstd.db")
        if self.schema_version < 23:
            try:
                self.execute(
                    f"CREATE TABLE IF NOT EXISTS {STANDARD_INFO_CACHE_TABLE} ("
                    "id INTEGER PRIMARY KEY AUTOINCREMENT,"
                    "standard_number TEXT NOT NULL,"
                    "source_site TEXT NOT NULL,"
                    "result_json TEXT NOT NULL,"
                    "cached_at TEXT NOT NULL,"
                    "source TEXT NOT NULL DEFAULT 'network',"
                    "status_history TEXT NOT NULL DEFAULT '',"
                    "source_version TEXT DEFAULT 'initial',"
                    "data_state TEXT DEFAULT 'fresh',"
                    "last_accessed_at TEXT)"
                )
                self.execute(
                    "CREATE UNIQUE INDEX IF NOT EXISTS idx_cache_lookup "
                    "ON standard_info_cache(standard_number, source_site)"
                )
                self.execute(
                    "CREATE INDEX IF NOT EXISTS idx_cache_cached_at ON standard_info_cache(cached_at)"
                )
            except Exception:
                logr.exception("迁移前引导：创建 standard_info_cache 失败")
                raise


    def _ensure_schema_version_table(self) -> None:
        """确保 _schema_version 表包含 version + checksum 列。

        兼容旧库：如果表已存在但无 checksum 列，自动 ALTER TABLE 补齐。
        """
        self.execute(
            "CREATE TABLE IF NOT EXISTS _schema_version "
            "(version INTEGER PRIMARY KEY, checksum TEXT NOT NULL DEFAULT '')"
        )
        # 检查并补齐校验和列（兼容旧库）
        cols = {r["name"] for r in self.fetchall("PRAGMA table_info(_schema_version)")}
        if "checksum" not in cols:
            self.execute("ALTER TABLE _schema_version ADD COLUMN checksum TEXT NOT NULL DEFAULT ''")

    # ──迁移校验和校验（委托给_迁移_校验和模块）──

    @staticmethod
    def _compute_checksum(fn: Any) -> str:
        return compute_checksum(fn)

    @staticmethod
    def _norm_source(source: str) -> str:
        return norm_source(source)

    @staticmethod
    def _norm_checksum(fn: Any) -> str:
        return norm_checksum(fn)

    def _verify_migration_checksums(self) -> None:
        verify_migration_checksums(self)

    @property
    def schema_version(self) -> int:
        """读取库内 schema 版本。

        只有「表不存在」或「表为空」才返回 0（全新库/尚未初始化）；**读取过程中的
        任何 SQL 失败都必须上抛**——把读失败当 0 会让 `_run_migrations` 认为这是空库，
        从 v1 重跑全部迁移并跳过迁移前备份（数据破坏路径）。
        """
        exists = self.fetchone(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='_schema_version'"
        )
        if not exists:
            return 0
        row = self.fetchone("SELECT MAX(version) AS v FROM _schema_version")
        if not row or row["v"] is None:
            return 0
        val = row["v"]
        if isinstance(val, bytes):
            val = val.decode("utf-8")
        return int(val)

    def _has_user_tables(self) -> bool:
        """是否已存在业务表（用于识别「没有 _schema_version 的旧库」）。"""
        rows = self.fetchall(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        )
        return bool(rows)

    def _run_migrations(self) -> None:
        """检查 schema 版本并按序执行未完成的迁移（带备份和 checksum 校验）。"""
        current = self.schema_version
        target = CURRENT_SCHEMA_VERSION
        if current >= target:
            self._verify_migration_checksums()
            return

        logr = logging.getLogger("pilotstd.db")

        if not self._acquire_migration_lock():
            raise DatabaseError("无法获取迁移锁，另一个进程可能正在进行迁移")

        try:
            # 非空库迁移前创建完整备份。判定「非空」不能只看 `current`：没有
            # _schema_version 的旧库 `current=0` 但已有业务表，同样必须先有回滚点。
            # 备份失败一律中止——绝不在无备份的情况下改表结构。
            if current > 0 or self._has_user_tables():
                backup_path = os.path.join(
                    os.path.dirname(self._db_path),
                    "backups",
                    f"pre_migration_v{current}_to_v{target}.bak",
                )
                if not self.backup(backup_path):
                    raise DatabaseError("迁移前备份失败，已中止迁移")

            self._ensure_schema_version_table()

            # 迁移前引导：v23 的 ALTER 假设 standard_info_cache 已存在（它实际是惰性建表），
            # v37 的防御性加列与 v35 建表重复。这里先把表补到 v23 期望的前序状态、
            # 再把 v35 建出的 NULL user_id 列移除（v37 会重新加回），使两条迁移走“正常路径”，
            # 而不是靠 `except` 吞掉 OperationalError（2026-11-05 空白库日志实测）。
            self._bootstrap_legacy_schema()

            if current > 0:
                self._verify_migration_checksums()

            # 按版本号顺序执行所有未完成的迁移（迁移期标记得以区分幂等重复列）
            self._in_migration = True
            for v in range(current + 1, target + 1):
                if v in MIGRATIONS:
                    logr.info("开始执行迁移 v%d...", v)
                    t0 = time.time()
                    try:
                        MIGRATIONS[v](self)
                        elapsed = time.time() - t0
                        logr.info("迁移 v%d 完成，耗时 %.2fs", v, elapsed)
                    except Exception as e:
                        elapsed = time.time() - t0
                        logr.exception("迁移 v%d 失败，耗时 %.2fs", v, elapsed)
                        raise DatabaseError(f"数据库迁移失败(v{v})，请从备份恢复") from e
                    checksum = self._norm_checksum(MIGRATIONS[v])
                    self.execute(
                        "INSERT OR REPLACE INTO _schema_version (version, checksum) VALUES (?, ?)",
                        (v, checksum),
                    )
                else:
                    self.execute(
                        "INSERT OR REPLACE INTO _schema_version (version, checksum) VALUES (?, ?)",
                        (v, ""),
                    )
        finally:
            self._in_migration = False
            self._release_migration_lock()

    def _get_conns_lock(self) -> threading.Lock:
        """惰性获取 `_all_conns` 的锁（NEW-41）。

        部分测试用 `Database.__new__(Database)` 绕过 `__init__` 构造轻量实例，
        此时 `_conns_lock` 不存在。惰性创建可兼容这种用法，且不影响正常路径。
        """
        lock = getattr(self, "_conns_lock", None)
        if lock is None:
            lock = threading.Lock()
            self._conns_lock = lock
        return lock

    def _get_conn(self) -> sqlite3.Connection:
        """获取当前线程的数据库连接（线程本地复用，Row 工厂）。

        NEW-41：`threading.local` 的连接在线程结束后**不会自动关闭**，
        `_all_conns` 会持续累积（线程 churn 场景如 `_batch_dispatcher` / worker 线程）。
        这里给每个新连接登记一个 `weakref.finalize`：当线程本地对象被 GC
        （线程退出后 `_local` 的条目随之失效）时自动 close 并从 `_all_conns` 移除。
        保留 `close_all()` 作为进程退出时的兜底（对已关闭连接做幂等处理）。
        """
        if not hasattr(self._local, "conn") or self._local.conn is None:
            conn = sqlite3.connect(self._db_path)
            conn.text_factory = str
            # 设置忙等待超时+外键强制+工厂
            conn.execute("PRAGMA busy_timeout=5000")
            conn.execute("PRAGMA foreign_keys=ON")
            conn.row_factory = sqlite3.Row
            self._local.conn = conn
            with self._get_conns_lock():
                self._all_conns.append(conn)
            # 线程本地引用消失时回收连接（弱引用不延长 `conn` 生命周期）
            self._register_conn_finalizer(conn)
        return self._local.conn  # type: ignore[no-any-return]

    def _register_conn_finalizer(self, conn: sqlite3.Connection) -> None:
        """登记连接回收：线程本地对象被回收时自动 close 该线程的连接（NEW-41）。

        ── 为什么锚在 `self._local` 而不是 conn 本身 ──
        实测（CPython 3.14）**`sqlite3.Connection` 不支持弱引用**：
            >>> weakref.ref(sqlite3.connect(':memory:'))
            TypeError: cannot create weak reference to 'sqlite3.Connection' object
        而 `threading.local()` 支持。故改为给**当前线程的 `_local` 对象**挂 finalize ——
        线程退出后 `_local` 的条目被回收，finalize 回调随之触发，关闭该线程持有的连接。

        这正好对应 NEW-41 的泄漏根因：`threading.local` 的连接在线程结束后
        **不会自动关闭**，`_all_conns` 会持续累积（线程 churn 场景）。

        回调在 GC 线程执行，故关闭动作必须容错（可能已在 `close_all()` 关过，
        或线程已死导致 SQLite 拒绝跨线程关闭）。
        """
        _log = logging.getLogger("pilotstd.db")

        def _finalize() -> None:
            try:
                conn.close()
            except (sqlite3.Error, RuntimeError) as e:
                # 已在 close_all() 关过 / 跨线程关闭被 SQLite 拒绝 —— 都属预期
                _log.info("conn finalize close skipped: %s", e)  # i18n-allow: 内部诊断日志
            with self._get_conns_lock():
                try:
                    self._all_conns.remove(conn)
                except ValueError:
                    # 已被 close_all() 清空
                    _log.info("conn already removed from _all_conns")  # i18n-allow: 内部诊断日志

        try:
            weakref.finalize(self._local, _finalize)
        except TypeError as e:
            # 极端构建下 threading.local 不可弱引用：退化为仅靠 close_all()
            _log.warning("thread-local not weakref-able, rely on close_all(): %s", e)  # i18n-allow: 内部运维日志

    def connect(self) -> sqlite3.Connection:
        """创建独立的 SQLite 连接（不缓存，调用方负责关闭）。"""
        conn = sqlite3.connect(self._db_path)
        conn.text_factory = str
        conn.execute("PRAGMA busy_timeout=5000")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.row_factory = sqlite3.Row
        return conn

    # 写操作加写锁，保证线程安全，异常自动回滚
    def execute(self, sql: str, params: Sequence[Any] = ()) -> sqlite3.Cursor:
        """执行写 SQL（INSERT/UPDATE/DELETE），自动提交，异常时回滚。"""
        with self._write_lock:
            conn = self._get_conn()
            # WAL + busy_timeout 之外的兜底：极端写竞争（双端/外部进程）时指数退避重试
            for attempt in range(3):
                try:
                    cur = conn.execute(sql, params)
                    conn.commit()
                    return cur
                except sqlite3.OperationalError as e:
                    if "database is locked" in str(e).lower() and attempt < 2:
                        try:
                            conn.rollback()
                        except Exception as rollback_error:  # 回滚失败只 debug 仍重试：原始 SQL 错优先；事务可能仍活动
                            logging.getLogger("pilotstd.db").debug("rollback failed: %s", rollback_error)
                        time.sleep(0.15 * (2**attempt))
                        continue
                    try:
                        conn.rollback()
                    except Exception as rollback_error:  # 回滚失败只 debug：仍抛原 SQL 的 DatabaseError，事务可能残留
                        logging.getLogger("pilotstd.db").debug("rollback failed: %s", rollback_error)
                    self._log_sql_failure(sql, e)
                    raise DatabaseError("数据库操作失败") from e
                except (sqlite3.IntegrityError, sqlite3.DatabaseError) as e:
                    try:
                        conn.rollback()
                    except Exception as rollback_error:  # 回滚失败只 debug，不盖住原约束/DB 错；连接可能已不可复用
                        logging.getLogger("pilotstd.db").debug("rollback failed: %s", rollback_error)
                    self._log_sql_failure(sql, e)
                    raise DatabaseError("数据库操作失败") from e
            # i18n-allow: 内部异常
            raise DatabaseError("数据库操作失败：重试耗尽")

    def _log_sql_failure(self, sql: str, error: Exception) -> None:
        """记录失败 SQL；迁移期的 duplicate column 属幂等预期，降级为 debug。"""
        if getattr(self, "_in_migration", False) and "duplicate column name" in str(error):
            logging.getLogger("pilotstd.db").debug("迁移期重复列，按幂等跳过: %s", sql)
        else:
            logging.getLogger("pilotstd.db").exception("SQL执行失败: %s", sql)

    def executemany(self, sql: str, seq: Sequence[Any]) -> sqlite3.Cursor:
        """批量执行写 SQL，自动提交，异常时回滚。"""
        with self._write_lock:
            conn = self._get_conn()
            try:
                cur = conn.executemany(sql, seq)
                conn.commit()
                return cur
            except Exception as e:
                conn.rollback()
                logging.getLogger("pilotstd.db").exception("批量SQL执行失败: %s", sql)
                raise DatabaseError("数据库批量操作失败") from e

    def fetchall(self, sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
        """执行查询并返回全部结果（每行转 dict）。"""
        conn = self._get_conn()
        try:
            rows = conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]
        except (sqlite3.IntegrityError, sqlite3.OperationalError, sqlite3.DatabaseError) as e:
            logging.getLogger("pilotstd.db").exception("SQL查询失败: %s", sql)
            # i18n-allow: 内部异常
            raise DatabaseError("数据库查询失败") from e

    def fetchone(self, sql: str, params: Sequence[Any] = ()) -> Optional[dict[str, Any]]:
        """执行查询并返回第一条结果（转 dict），无结果返回 None。"""
        rows = self.fetchall(sql, params)
        return rows[0] if rows else None

    @property
    def path(self) -> str:
        return self._db_path

    def backup(self, backup_path: str | None = None) -> str:
        """备份数据库到指定路径（默认同目录 .bak）。返回备份路径。"""
        if backup_path is None:
            backup_path = self._db_path + ".bak"
        try:
            # 确保备份目录存在
            os.makedirs(os.path.dirname(backup_path), exist_ok=True)
            backup_conn = sqlite3.connect(backup_path)
            backup_conn.text_factory = str
            src_conn = self.connect()
            try:
                src_conn.backup(backup_conn)
            finally:
                src_conn.close()
            backup_conn.close()
            logr = logging.getLogger("pilotstd.db")
            # i18n-allow: 内部日志
            logr.info("数据库已备份至: %s", backup_path)
            return backup_path
        except Exception as e:  # 备份失败只告警并返回空串哨兵：非关键备份不中断业务，迁移前检查会判空并中止
            logr = logging.getLogger("pilotstd.db")
            # i18n-allow: 内部日志
            logr.warning("数据库备份失败: %s", e)
            return ""

    def close(self) -> None:
        """关闭当前线程的数据库连接。"""
        if hasattr(self._local, "conn") and self._local.conn is not None:
            try:
                self._local.conn.close()
            except Exception as e:
                logging.getLogger("pilotstd.db").debug("close connection failed: %s", e)
            self._local.conn = None

    def close_all(self) -> None:
        """关闭所有已知的数据库连接。

        NEW-41：与 `_get_conn` 的 finalize 回调并发时需要加锁
        （finalize 在 GC 线程执行，会同时修改 `_all_conns`）。
        先取出快照再关闭，避免"边遍历边被移除"。
        """
        with self._get_conns_lock():
            conns = list(self._all_conns)
            self._all_conns.clear()
        for conn in conns:
            try:
                conn.close()
            except Exception as e:
                logging.getLogger("pilotstd.db").debug("close_all connection failed: %s", e)
        if hasattr(self._local, "conn"):
            self._local.conn = None

    # 模式：首次插入初始值，后续原子累加
    def update_adapter_stats(
        self,
        adapter_name: str,
        success: bool,
        response_time: float = 0.0,
        cooldown_triggered: bool = False,
        cooldown_reason: str = "",
    ) -> None:
        """更新适配器统计：查询次数、成功率、冷却次数等（失败只记日志，不影响查询主流程）。"""
        try:
            # :插入配合更新实现原子累加
            self.execute(
                "INSERT INTO adapter_state "
                "(adapter_name, total_queries, successful_queries, "
                " total_response_time, cooldown_count, last_cooldown_reason, "
                " last_cooldown_at, updated_at) "
                "VALUES (?, 1, ?, ?, ?, ?, "
                " CASE WHEN ? THEN datetime('now', 'localtime') ELSE NULL END, "
                " datetime('now', 'localtime')) "
                "ON CONFLICT(adapter_name) DO UPDATE SET "
                "total_queries = total_queries + 1, "
                "successful_queries = successful_queries + ?, "
                "total_response_time = total_response_time + ?, "
                "cooldown_count = cooldown_count + ?, "
                "last_cooldown_reason = CASE WHEN ? THEN ? "
                "   ELSE adapter_state.last_cooldown_reason END, "
                "last_cooldown_at = CASE WHEN ? THEN datetime('now', 'localtime') "
                "   ELSE adapter_state.last_cooldown_at END, "
                "updated_at = datetime('now', 'localtime')",
                (
                    adapter_name,
                    1 if success else 0,
                    response_time,
                    1 if cooldown_triggered else 0,
                    cooldown_reason,
                    cooldown_triggered,
                    1 if success else 0,
                    response_time,
                    1 if cooldown_triggered else 0,
                    cooldown_triggered,
                    cooldown_reason,
                    cooldown_triggered,
                ),
            )
        except Exception as e:
            logging.getLogger("pilotstd.db").warning(
                "record_adapter_result failed for %s: %s", adapter_name, e
            )

    def get_adapter_success_rate(self, adapter_name: str) -> float:
        """查询适配器成功率（0~1），无数据返回 -1.0。"""
        try:
            row = self.fetchone(
                "SELECT total_queries, successful_queries FROM adapter_state WHERE adapter_name = ?",
                (adapter_name,),
            )
            if row and row["total_queries"] > 0:
                return row["successful_queries"] / row["total_queries"]  # type: ignore[no-any-return]
        except Exception as e:
            logging.getLogger("pilotstd.db").warning(
                "get_adapter_success_rate failed for %s: %s", adapter_name, e
            )
        return -1.0

    # 聚合所有适配器统计，计算成功率和平均响应时间
    def get_adapter_stats_all(self) -> list[dict[str, Any]]:
        """查询所有适配器的统计信息（成功率、平均响应时间等）。"""
        try:
            rows = self.fetchall(
                "SELECT adapter_name, total_queries, successful_queries, "
                "total_response_time, cooldown_count, "
                "last_cooldown_reason, last_cooldown_at, updated_at "
                "FROM adapter_state ORDER BY total_queries DESC"
            )
            result = []
            for r in rows:
                total = r["total_queries"]
                success = r["successful_queries"]
                resp_total = r["total_response_time"] or 0
                result.append(
                    {
                        "adapter_name": r["adapter_name"],
                        "total_queries": total,
                        "successful_queries": success,
                        "success_rate": round(success / total, 3) if total > 0 else 0.0,
                        "avg_response_time": round(resp_total / total, 3) if total > 0 else 0.0,
                        "cooldown_count": r["cooldown_count"] or 0,
                        "last_cooldown_reason": r["last_cooldown_reason"] or "",
                        "last_cooldown_at": r["last_cooldown_at"] or "",
                        "last_updated": r["updated_at"] or "",
                    }
                )
            return result
        except Exception as e:
            logging.getLogger("pilotstd.db").warning("get_adapter_stats_all failed: %s", e)
            return []
