# 模块：项目//_下载脚本
# 阶段4:收藏下载归档任务

import logging
import time
from pathlib import Path
from typing import Any, Optional, cast

from pilotstd.core.config import ConfigManager, get_db_path
from pilotstd.core.db._constants import DatabaseError
from pilotstd.core.db.database import Database
from pilotstd.core.name_resolution import fetch_resolved_name
from pilotstd.core.notification.context import NotificationContext
from pilotstd.core.registration_validity import TABLE_FILE_INDEX, classify_registration
from pilotstd.download.engine import ADOPTED_SKIP_MESSAGE
from pilotstd.organizer.industry_lookup import build_code_mapping
from pilotstd.scan.parser import StandardParser

logger = logging.getLogger(__name__)


def _user_context(user_id: int) -> NotificationContext | None:
    """收藏链路的事件归属：user_id 有效时按用户投递，否则退回旧行为（system/默认用户）。"""
    return NotificationContext(scope="user", user_id=user_id) if user_id and user_id > 0 else None
# 收藏下载归档过程中的异常


class FavoriteArchiveError(Exception):
    """收藏下载归档过程中的异常。"""

    pass


class FavoriteSkip(FavoriteArchiveError):
    """业务终态跳过：类别闸/版权闸决定该标准**永远不会**被自动下载。

    与普通失败的区别是"重试无意义"：采标标准版权受限、非国标无下载适配器，
    再等 7 天结果也一样。链路据此直接置终态并只通知一次，不消耗重试窗口、
    不产生每日失败通知（此前实测每条要空转 7 天）。
    """

    pass


def _get_inbox_dir() -> Path:
    """从配置中获取 inbox 目录路径。"""
    cfg = ConfigManager()
    return Path(cfg.get("storage.inbox_dir", "/inbox"))


def _get_standard_type(favorite_id: int, db: Database) -> str:
    """读取收藏下载记录的标准分类（v57 落库；无记录或未分类返回空串）。"""
    row = db.fetchone(
        "SELECT standard_type FROM favorite_downloads WHERE favorite_id = ?", (favorite_id,)
    )
    return str(row["standard_type"]) if row and row["standard_type"] else ""


def _load_cached_query_result(db: Database, standard_number: str) -> Optional[Any]:
    """从查询缓存取该标准的查询结果，仅限 std_gov 源。

    ⚠️ 这里的查询流程只为**可下载性判定**服务（`is_adopted` 采标闸）与"标准是否收录"，
    查询产出的 `pid`（历史上的 `hcno` 字段）**不是** openstd 下载所需的 `hcno`：
    两者是不同体系的标识，下载侧由适配器自己到 openstd 搜索页解析
    （见 `pilotstd/download/adapters/openstd_download.py` 的 `_lookup_hcno`，2026-09-26 实测）。
    不限定 source_site 会命中外站行（ahbz/njbz365 等无该标识）。
    """
    try:
        from pilotstd.query.cache import CacheRepository

        return CacheRepository(db).get(standard_number, "std_gov")
    except Exception as e:
        logger.warning("读取查询缓存失败 (%s): %s", standard_number, e)
        return None


def _query_std_gov(mgr: Any, standard_number: str) -> Optional[Any]:
    """缓存未命中时现场查询国标站点，取回含采标状态/收录标识的查询结果。"""
    try:
        results, _stats = mgr.query_by_numbers([standard_number], preferred_site="std_gov")
    except Exception as e:
        logger.warning("标准查询失败 (%s): %s", standard_number, e)
        return None
    for result in results or []:
        if getattr(result, "hcno", ""):
            return result
    return None


def _find_in_file_index(standard_number: str, db: Database) -> Optional[str]:
    """检查 file_index 中是否已有该标准的文件。

    2026-10-17（体检 D-11）：原实现 `except Exception: pass` 把"数据库查不了"与
    "库里没有"混为一谈——调用方据此判定"未下载过"，会对已归档的标准**重复下载**。
    现在：解析不出标准号（正常输入问题）返回 None；数据库错误原样抛出，
    由任务外层标记失败（宁可报错，也不重复下载）。
    """
    parser = None
    try:
        parser = StandardParser(build_code_mapping())
        parsed = parser.parse(standard_number)
    except Exception as e:  # 解析器异常属输入问题，不是"库里没有"；记警告后按未命中处理
        logger.warning("parse standard number failed (%s): %s", standard_number, e)
        return None
    if not parsed:
        return None
    rows = db.fetchall(
        "SELECT * FROM file_index"
        " WHERE logical_code = ? AND number = ? AND year = ?"
        " ORDER BY scanned_at DESC",
        (parsed.logical_code, parsed.number, parsed.year),
    )
    for row in rows:
        # 死账不当作“已下载”；路径存在但挂 missing 的旧账复活，避免重复下载/双份
        decision = classify_registration(db, TABLE_FILE_INDEX, dict(row))
        if decision.blocks:
            return cast("str | None", row["file_path"])
    return None


def _safe_filename(standard_number: str, suffix: str) -> str:
    """将标准号中的非法文件名字符替换后追加后缀，**并保证文件名仍可解析回原标准号**。

    技术债 TD-30 残留：把 `/` 也替换成 `_` 会让解析器把 `GB/T` 读成 `GB`
    （实测 `GB_T 5613-2026_….pdf` → `logical_code='GB'`）——监控（monitor）只能靠文件名
    识别 inbox 里的文件，归档时就会按错的 code 写 `file_index`，链路的 `GB/T` 查询永远查不到。
    改为**删除** `/`：解析器的 code 映射表认识 `GBT→GB/T`、`GBZ→GB/Z`
    （`organizer/industry_lookup` 的 `build_code_mapping`，实测含 `/` 的 code **124/124**
    都能被还原，且去掉 `/` 后与其它 code **零撞名**）。
    """
    safe = standard_number.replace("/", "")  # 删除而非替换：保住 code 的可解析性
    for ch in r'\:*?"<>|':  # 其余非法字符不影响标准号语义，仍转义为下划线
        safe = safe.replace(ch, "_")
    return f"{safe}_{suffix}.pdf"


def _fetch_std_meta(standard_number: str) -> dict[str, str]:
    """取通知要用的标准元信息（名称 + 分类），键名为**对外边界统一的全写形式**。

    为什么名称要走"回退链"：同一标准的名有多份副本、分属不同阶段
    （① 解析名 ``announcement_record.std_name`` / ② 查询名（缓存） / ③ 决策名
    ``announcement_record.final_name``）。历史实现只读 ①，于是"①无对应行或 ① 已过期"
    时通知就会**空名/旧名**。现统一交给 ``name_resolution.fetch_resolved_name``
    按 ③→②→① 取「当前可得的最高阶段名」——**不保证**来自 ③（批次一无 v66 迁移时
    自然回退到 ②/①，属预期行为）。

    为什么返回 dict 且键名用 ``standard_name``/``standard_type``：2026-10-05 命名裁定
    （D8/D3）要求**对外边界全写**（API 响应键、通知载荷键、spec/契约），而 DB 存储层
    列名本轮保持不变，转换只发生在这里。

    查不到任何名称时降级为空串、不抛错：通知链路不得因元信息缺失而失败。
    """
    try:
        db = Database(get_db_path())
        try:
            name, standard_type = fetch_resolved_name(db, standard_number)
            return {"standard_name": name, "standard_type": standard_type}
        finally:
            db.close()
    except Exception:
        return {"standard_name": "", "standard_type": ""}


def _notify_download_failed(
    user_id: int, standard_number: str, error: str, favorite_id: int, notify: bool = True
) -> None:
    """通知用户下载失败。"""
    if not notify:
        return
    try:
        from pilotstd.manager.facade import StandardManager  # noqa: E402

        meta = _fetch_std_meta(standard_number)
        StandardManager().notification_mgr.send_event(
            "download_failed",
            {
                "user_id": user_id,
                "standard_number": standard_number,
                "standard_name": meta["standard_name"],
                "standard_type": meta["standard_type"],
                "error": error,
                "favorite_id": favorite_id,
            },
            context=_user_context(user_id),
        )
    except Exception as e:
        logger.warning("发送下载失败通知失败: %s", e)


def _notify_download_started(user_id: int, standard_number: str, favorite_id: int, notify: bool = True) -> None:
    """通知用户下载开始。

    在下载任务进入执行阶段（状态置为 downloading 前）发送，
    让用户感知收藏的自动下载流程已启动；通知失败仅记录日志，
    绝不中断下载主流程。
    """
    if not notify:
        return
    try:
        from pilotstd.manager.facade import StandardManager  # noqa: E402

        meta = _fetch_std_meta(standard_number)
        StandardManager().notification_mgr.send_event(
            "download_started",
            {
                "user_id": user_id,
                "standard_number": standard_number,
                "standard_name": meta["standard_name"],
                "standard_type": meta["standard_type"],
                "favorite_id": favorite_id,
            },
            context=_user_context(user_id),
        )
    except Exception as e:
        logger.warning("发送下载开始通知失败: %s", e)


def _notify_download_complete(
    user_id: int, standard_number: str, favorite_id: int, local_path: str, notify: bool = True
) -> None:
    """通知用户下载归档完成。

    文件已在标准库 file_index 登记（done 状态）后发送；
    local_path 为归档后的实际存储路径，供用户直接定位。
    通知失败仅记录日志，不影响已完成的下载归档结果。
    """
    if not notify:
        return
    try:
        from pilotstd.manager.facade import StandardManager  # noqa: E402

        meta = _fetch_std_meta(standard_number)
        StandardManager().notification_mgr.send_event(
            "download_complete",
            {
                "user_id": user_id,
                "standard_number": standard_number,
                "standard_name": meta["standard_name"],
                "standard_type": meta["standard_type"],
                "favorite_id": favorite_id,
                "local_path": local_path,
                "status": "success",
            },
            context=_user_context(user_id),
        )
    except Exception as e:
        logger.warning("发送下载完成通知失败: %s", e)


# 下载__—收藏下载任务（44解耦后操作_下载表）
def _resolve_download_target(mgr: Any, db: Database, favorite_id: int, standard_number: str) -> Any:
    """下载前三闸：类别（仅国标）→ 查询结果（收录/采标判定）→ 采标。返回可下载的查询结果。

    ⚠️ 查询流程与下载流程是两条不同的链路：这里拿到的是 std_gov 的查询结果（含 `hcno` 字段，
    实为 `std.samr.gov.cn` 的 `pid`），它**不能**当作 openstd 下载标识使用
    （历史三次事故根因，见 `openstd_download.py` 模块 docstring）。下载所需的 hcno 由下载
    适配器到 openstd 搜索页按标准号解析；此处只判"能否下载"，不解析下载标识。
    冷却期与新标准判定由下载链 SQL 负责，此处不重复。

    类别闸/版权闸命中时抛 `FavoriteSkip`（业务终态，重试无意义）。
    """
    std_type = _get_standard_type(favorite_id, db)
    # 分类为空（v57 前旧收藏或未分类）时不做拦截，避免升级后历史收藏被整批当成非国标直接终态。
    # 已有分类且非国标的仍抛 FavoriteSkip，因为自动下载只支持国标、重试无意义。
    if std_type and std_type != "NationalStd":
        raise FavoriteSkip(f"非国标标准（{std_type}），自动下载仅支持国标")

    query_result = _load_cached_query_result(db, standard_number)
    if query_result is None or not getattr(query_result, "hcno", ""):
        query_result = _query_std_gov(mgr, standard_number)
    if query_result is None:
        # 查询链路拿不到"该标准已收录"的证据（与下载标识无关）
        raise FavoriteArchiveError(f"无法获取标准查询结果: {standard_number}")
    if getattr(query_result, "is_adopted", False):
        raise FavoriteSkip(f"{ADOPTED_SKIP_MESSAGE}: {standard_number}")
    return query_result


def _fetch_into_inbox(mgr: Any, query_result: Any, standard_number: str, inbox_path: Path) -> None:
    """经下载引擎取字节写入 inbox（失败抛 FavoriteArchiveError，由外层统一补通知）。"""
    from pilotstd.download.models import DownloadTask

    content, err = mgr.download_engine.fetch_bytes(
        DownloadTask(
            standard_number=standard_number,
            query_result=query_result,
            source_site="std_gov",
        )
    )
    if not content:
        # 引擎侧同样以该文案表达"采标跳过"（引擎字节抓取的版权闸）→ 归为终态跳过
        if err == ADOPTED_SKIP_MESSAGE:
            raise FavoriteSkip(f"{err}: {standard_number}")
        # 不在此处发送失败通知：抛出异常后由外层异常捕获统一补发一次
        # （避免同一失败路径双通知——内层原始错误 + 外层包装错误）
        raise FavoriteArchiveError(f"下载失败: {standard_number}, {err}")
    inbox_path.write_bytes(content)


def _reuse_existing_file(
    db: Database, favorite_id: int, standard_number: str, user_id: int, notify: bool
) -> bool:
    """file_index 已有该标准文件时直接标记完成并返回 True（避免重复下载）。

    复用路径同样视为"下载归档完成"，向用户发一次完成通知（notify=False 时抑制）。
    """
    existing = _find_in_file_index(standard_number, db)
    if not existing:
        return False
    db.execute(
        "UPDATE favorite_downloads SET status = 'done', stage = 'done',"
        " stage_finished_at = datetime('now'), local_path = ?,"
        " updated_at = datetime('now') WHERE favorite_id = ?",
        (existing, favorite_id),
    )
    logger.info("复用已有文件: %s", existing)
    _notify_download_complete(user_id, standard_number, favorite_id, existing, notify)
    return True


def _archive_inbox_file(
    mgr: Any, inbox_path: Path, standard_number: str, notify: bool = True
) -> str | None:
    """把 `inbox` 里的下载件交给归档器（搬入标准库 + 写 file_index）；返回错误说明，正常返回 None。

    技术债 #29：原先这里只「等」别的机制去登记索引，但事实上**没有任何调度会归档 `inbox`**——
    `auto_scan` 只 UPDATE `standards` 表（根本不碰 `inbox`）；`monitor` 的 `_on_file` 只调
    `scan_directory`（仅解析文件名、不搬文件、不写 `file_index`，却照计 `success` 计数）。
    因此下载 100% 成功也必然在窗口末尾判「归档超时」。这里由链路自己补齐归档这一环：
    解析文件名 → 交给 `archive_standards`（`organizer` 负责移动文件并 `upsert` `file_index`）。

    `notify=False`（批量链路）：归档入口不再逐条发 `archive_complete` /
    `standard_first_registered`，由运行汇总 `batch_download_complete` 承载
    （2026-11-29 通知颗粒度 P0：一次批量下载 = 1 条通知，而不是每标准一条）。
    """
    # 必须用**规范标准号**解析，不能用 `inbox` 文件名：`_safe_filename` 会把 `GB/T` 转义成
    # `GB_T`（非法文件名字符替换），据文件名解析会得到 logical_code="GB" 而规范口径是
    # "GB/T" → 归档器按前者写索引、链路按后者查 → 永远查不到（实测：'GB_T 5613-2026_x.pdf' → logical_code='GB'）
    parsed = mgr.parse_standard_number(standard_number)
    if parsed is None:
        return f"标准号无法解析: {standard_number}"
    # `organizer` 依据 source_path 定位待归档文件（与 scan_directory 的约定一致）
    parsed.source_path = str(inbox_path)
    parsed.raw_filename = inbox_path.name  # 归档日志/命名用（与归档 API 口径一致）
    try:
        mgr.archive_standards([parsed], word_source_root=str(inbox_path.parent), notify=notify)
    except Exception as e:  # 归档失败不阻断后续索引复核（复核可能仍命中）
        logger.warning("归档调用失败: %s — %s", inbox_path, e)
        return f"归档调用异常: {e}"
    return None


def _wait_for_archive_registration(
    db: Database, favorite_id: int, standard_number: str, user_id: int, notify: bool
) -> Optional[str]:
    """轮询 file_index 直至归档器登记完成；成功时置 done + 通知并返回路径。

    轮询期的瞬时数据库读失败不得把整条任务判死：记警告后进入下一轮。
    D-02：进入轮询即处于「索引登记」阶段（stage=index），页面可据此显示"正在登记索引"。
    """
    # 阶段推进：归档器已搬移文件，正在等待 file_index 登记（此阶段无独立 status，用 stage 表达）
    try:
        db.execute(
            "UPDATE favorite_downloads SET stage = 'index', stage_started_at = datetime('now'),"
            " updated_at = datetime('now') WHERE favorite_id = ?",
            (favorite_id,),
        )
    except DatabaseError as e:
        logger.warning("favorite stage(index) 写入失败: %s", e)  # i18n-allow: 内部运维日志
    for _ in range(30):
        time.sleep(2)
        try:
            found = _find_in_file_index(standard_number, db)
        except DatabaseError as e:
            logger.warning("archive polling: file_index read failed, retrying: %s", e)
            continue
        if not found:
            continue
        db.execute(
            "UPDATE favorite_downloads SET status = 'done', stage = 'done',"
            " stage_finished_at = datetime('now'), local_path = ?,"
            " updated_at = datetime('now') WHERE favorite_id = ?",
            (found, favorite_id),
        )
        logger.info("归档完成: %s", found)
        # 扫描器已把文件登记到索引，通知用户下载归档全流程完成
        _notify_download_complete(user_id, standard_number, favorite_id, found, notify)
        return found
    return None


def download_to_inbox(favorite_id: int, user_id: int, record_id: int, notify: bool = True) -> None:
    """收藏下载任务：复用已有文件 → 下载到 inbox → 轮询 file_index → 更新状态。
    所有状态更新写入 favorite_downloads 表（v44 解耦），不再操作 user_favorites。

    notify=False：抑制逐条通知（started/failed/complete），供批量链路按批汇总使用
    —— 逐条发会在一次运行里产生上百条通知并触发 Telegram 429（2026-09-21 实测
    1119 条中 622 条被拒），故链路改为运行结束发 1 条汇总。
    """
    # 44：所有状态更新目标表为_下载（非_）
    db = None
    standard_number = ""  # 预初始化：异常路径补发失败通知时安全引用（A-3）
    try:
        db = Database(get_db_path())

        cursor = db.execute("SELECT standard_number FROM announcement_record WHERE id = ?", (record_id,))
        row = cursor.fetchone()
        if not row:
            raise FavoriteArchiveError(f"记录不存在: {record_id}")
        standard_number = row["standard_number"]
        if not standard_number:
            raise FavoriteArchiveError(f"标准号为空: {record_id}")

        # 检查是否已有文件（复用）：命中即视为完成，直接返回
        if _reuse_existing_file(db, favorite_id, standard_number, user_id, notify):
            return

        from pilotstd.manager.facade import StandardManager

        mgr = StandardManager()
        query_result = _resolve_download_target(mgr, db, favorite_id, standard_number)

        # 校验通过后再通知用户下载开始（避免"有始无终"）
        _notify_download_started(user_id, standard_number, favorite_id, notify)
        db.execute(
            "UPDATE favorite_downloads SET status = 'downloading', stage = 'download',"
            " stage_started_at = datetime('now'), stage_finished_at = NULL,"
            " updated_at = datetime('now') WHERE favorite_id = ?",
            (favorite_id,),
        )

        inbox_dir = _get_inbox_dir()
        inbox_dir.mkdir(parents=True, exist_ok=True)
        suffix = str(favorite_id)[-6:]
        inbox_path = inbox_dir / _safe_filename(standard_number, suffix)

        if not inbox_path.exists():
            _fetch_into_inbox(mgr, query_result, standard_number, inbox_path)

        db.execute(
            "UPDATE favorite_downloads SET status = 'archiving', stage = 'archive',"
            " stage_started_at = datetime('now'), stage_finished_at = NULL, local_path = ?,"
            " updated_at = datetime('now') WHERE favorite_id = ?",
            (str(inbox_path), favorite_id),
        )

        # 归档：链路自己把 `inbox` 文件交归档器登记（不再依赖周期机制，见技术债 #29）
        archive_error = _archive_inbox_file(mgr, inbox_path, standard_number, notify)

        if _wait_for_archive_registration(db, favorite_id, standard_number, user_id, notify):
            return

        db.execute(
            "UPDATE favorite_downloads SET status = 'failed', error_message = ?,"
            " stage = CASE WHEN status = 'downloading' THEN 'download'"
            "              WHEN status = 'archiving' THEN 'archive'"
            "              ELSE stage END,"
            " stage_finished_at = datetime('now'),"
            " updated_at = datetime('now') WHERE favorite_id = ?",
            (
                "归档超时：文件未被归档器登记进索引" + (f"（{archive_error}）" if archive_error else ""),
                favorite_id,
            ),
        )
        logger.warning("收藏归档超时: favorite_id=%s", favorite_id)
        # 归档超时补发下载失败通知（避免用户只收到"开始下载"再无后续）
        _notify_download_failed(user_id, standard_number, "归档超时：文件未被扫描器处理", favorite_id, notify)

    except FavoriteSkip:  # 终态跳过不写 failed（否则链路按失败重试 7 次），原样上抛由链条置终态
        raise
    except Exception as e:
        logger.error("收藏失败: favorite_id=%s, %s", favorite_id, e, exc_info=True)
        if db:
            db.execute(
                "UPDATE favorite_downloads SET status = 'failed', error_message = ?,"
                " stage = CASE WHEN status = 'downloading' THEN 'download'"
                "              WHEN status = 'archiving' THEN 'archive'"
                "              ELSE stage END,"
                " stage_finished_at = datetime('now'),"
                " updated_at = datetime('now') WHERE favorite_id = ?",
                (str(e), favorite_id),
            )
        # 异常路径补发下载失败通知（链接缺失等场景不再"有始无终"）
        if standard_number:
            _notify_download_failed(user_id, standard_number, str(e), favorite_id, notify)
    finally:
        if db:
            db.close()
