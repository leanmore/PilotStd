# 模块：项目/管理器/_服务脚本
# 定时任务专用方法：扫描入库、更新检测、批量查询/下载

import logging
import os
from typing import Any, Dict, List

from ..core.config import get_library_root
from ..core.file_utils import ensure_dot_ext, hash_file_content
from ..core.frozen import is_frozen
from ..core.path_rules import is_skipped_dir
from ..download.models import DownloadTask
from .announce_cache_query import build_cached_result, standard_number_from_item

logger = logging.getLogger(__name__)

# 6-1: 扫描排除规则统一走 path_rules（含 _quarantine/_external/回收站）
_EXCLUDED_PREFIXES = (".",)
_EXCLUDED_SUFFIXES = (".tmp", ".partial")


def _scan_code_candidates(parsed: Any) -> list[str]:
    """扫描匹配用代号候选：归一后的 logical_code + 原始别名代号（保序去重）。

    别名归一（v0.265.0）会把 `NBSHT`/`ANSI API` 解析成 `NB/SH/T`/`API`，但 `standards.code`
    存的是**历史原始代号**；匹配时两种写法都要能对上，否则文件名解析成功却静默 skip。
    """
    from ..core.std_code_alias import canonical_code

    codes: list[str] = []
    for code in (
        str(getattr(parsed, "logical_code", "") or ""),
        str(getattr(parsed, "raw_logical_code", "") or ""),
    ):
        if code and code not in codes:
            codes.append(code)
    canonical = canonical_code(codes[0] if codes else "")
    if canonical and canonical not in codes:
        codes.append(canonical)
    return codes or [""]


def _same_path(left: str, right: str) -> bool:
    """路径比较（Windows 大小写不敏感，与对账口径一致）。"""
    return os.path.normcase(os.path.abspath(left)) == os.path.normcase(os.path.abspath(right))


class ScheduledService:
    """定时任务服务：提供扫描入库、版本更新检测、按号查询/下载等批量操作。

    这些方法供定时任务（scheduler）调用，不依赖 UI 交互，直接操作底层引擎。
    """

    def __init__(
        self,
        cfg: Any,
        scanner: Any,
        parser: Any,
        query_engine: Any,
        file_index: Any,
        quota_tracker: Any,
        download_engine: Any,
        announce_service: Any = None,
    ):
        """注入依赖。

        Args:
            cfg: ConfigManager 实例
            scanner: FileScanner 实例
            parser: StandardParser 实例
            query_engine: QueryEngine 实例
            file_index: FileIndexRepository 实例
            quota_tracker: DailyQuotaTracker 实例
            download_engine: DownloadEngine 实例
        """
        self._cfg = cfg
        self._scanner = scanner
        self._parser = parser
        self._query_engine = query_engine
        self._file_index = file_index
        self._quota_tracker = quota_tracker
        self._download_engine = download_engine
        self._announce_service = announce_service

    # ════════════════════════════════════════════════════════════════ 分隔
    # 扫描入库
    # ════════════════════════════════════════════════════════════════ 分隔

    def scan_and_index(self) -> Dict[str, int]:
        """Q6-1: 扫描标准库根目录，四要素（sha256/code/name/size）命中后修复登记。

        归档管道 v2（C 部分）起不再「只 UPDATE standards、绝不 INSERT」：
          - 命中但无 `file_index` 行 → **补行**（`inserted`），并回写 standards 关联；
          - 已 `indexed` 但 `local_path` 失效 → **修路径**（`repaired`），不再一律 `skip_not_pending`；
          - 补行/修复失败 → `still_missing`（留 warning，不静默丢）。
        旧计数（`indexed/skipped/failed` + 三类 skip 细分）保留兼容。

        ── 为什么要把 skipped 拆成多类（G-27，2026-11-23）──
        生产实测 `indexed=0 / skipped=825 / failed=0`，但原实现把三种**完全不同**的
        跳过原因都记进同一个 `skipped`：
          ① 文件名解析失败（`parse()` 返回 None）
          ② 四要素（sha256/code/name/size）查询无命中
          ③ 命中但已一致（旧实现记为 `not_pending`）
        现在每类单独计数并在汇总日志里打出，同时给出**第一条**未匹配样本的
        四要素值（脱敏后只留 code/name/size），下次生产复跑即可直接定位断在哪一环。
        """
        result: Dict[str, int] = {
            "indexed": 0,
            "skipped": 0,
            "failed": 0,
            # 归档管道 v2 补行/修复计数
            "inserted": 0,
            "repaired": 0,
            "still_missing": 0,
            # 细分（合计 == `skipped`）——供生产排查定位
            "skip_parse_failed": 0,
            "skip_no_match": 0,
            "skip_not_pending": 0,
        }
        scan_root = get_library_root(self._cfg)
        # 记录第一条未匹配样本的四要素，用于定位「断在哪一环」
        first_miss: Dict[str, Any] | None = None

        if not os.path.isdir(scan_root):
            logger.error("scan_and_index: 根目录不存在 %s", scan_root)
            result["failed"] += 1
            return result

        for dirpath, dirnames, filenames in os.walk(scan_root):
            # 原地修改阻止递归进入排除目录（path_rules 统一：_quarantine/_external/回收站）
            dirnames[:] = [d for d in dirnames if not is_skipped_dir(d) and not d.startswith(".")]

            for filename in filenames:
                if filename.startswith(_EXCLUDED_PREFIXES) or filename.endswith(_EXCLUDED_SUFFIXES):
                    continue
                file_path = os.path.join(dirpath, filename)
                miss = self._index_one_file(file_path, result)
                if miss is not None and first_miss is None:
                    first_miss = miss

        self._log_scan_summary(result, first_miss)
        return result

    def _index_one_file(self, file_path: str, result: Dict[str, int]) -> Dict[str, Any] | None:
        """处理单个文件：解析 → 四要素匹配 → 补行/修复，就地累加 `result` 计数。

        返回「首条未匹配样本」的四要素摘要（供调用方记录），其余情况返回 None。
        G-27：三类跳过原因分别累加 `skip_parse_failed` / `skip_no_match` / `skip_not_pending`。
        """
        try:
            # NEW-23：先做**廉价**判断（解析文件名、取大小），再做**昂贵**的全文哈希。
            file_size = os.path.getsize(file_path)

            # 解析（仅传文件名，与解析器约定一致）
            parsed = self._parser.parse(os.path.basename(file_path))
            if parsed is None:
                logger.warning("文件名解析失败，跳过: %s", file_path)
                result["skipped"] += 1
                result["skip_parse_failed"] += 1
                return None

            # 终点防御：确保带点号
            parsed.ext = ensure_dot_ext(parsed.ext)

            # 廉价排除：先用「`code` + `name` + `size`」查（不含 sha256）。
            # v0.265.0：代号用候选集合（归一后 + 原始别名写法），兼容 `standards.code` 存量键。
            codes = _scan_code_candidates(parsed)
            placeholders = ",".join("?" for _ in codes)
            candidates = self._file_index.db.fetchall(
                f"SELECT id, sha256, scan_status, local_path FROM standards "
                f"WHERE code IN ({placeholders}) AND name=? AND size=?",
                (*codes, parsed.std_name or "", file_size),
            )  # type: ignore[union-attr]
            miss = {
                "file": file_path,
                "sha256": "(not computed: code/name/size miss)",
                "code": parsed.logical_code,
                "name": parsed.std_name or "",
                "size": file_size,
            }
            if not candidates:
                logger.debug("3-element (code/name/size) miss, skip hashing: %s", file_path)
                result["skipped"] += 1
                result["skip_no_match"] += 1
                return miss

            # 只有存在候选时才计算全文哈希，并在候选中精确匹配
            file_hash = hash_file_content(file_path)
            miss["sha256"] = file_hash[:16]
            match = next((cand for cand in candidates if cand["sha256"] == file_hash), None)
            if match is None:
                logger.debug("四要素未匹配，保持 pending: %s", file_path)
                result["skipped"] += 1
                result["skip_no_match"] += 1
                return miss

            self._apply_scan_match(parsed, file_path, file_hash, match, result)
        except Exception as e:
            logger.error("scan_and_index 单文件异常: %s, error=%s", file_path, e)
            result["failed"] += 1
        return None

    def _apply_scan_match(
        self,
        parsed: Any,
        file_path: str,
        file_hash: str,
        match: Dict[str, Any],
        result: Dict[str, int],
    ) -> None:
        """四要素命中后的登记动作：补 file_index 行 → standards 关联/路径修复。"""
        has_row = self._file_index_row_exists(file_path)
        if not has_row:
            if not self._insert_file_index(parsed, file_path, file_hash):
                logger.warning("scan_and_index 补 file_index 行失败（仍缺登记）: %s", file_path)  # i18n-allow
                result["still_missing"] += 1
                return
            result["inserted"] += 1

        status = str(match.get("scan_status") or "")
        local_path = str(match.get("local_path") or "")
        if status == "indexed":
            # 路径有效（同路径或已指向另一份副本）：不改 standards，副本由重复组报告
            if local_path and os.path.exists(local_path):
                result["skipped"] += 1
                result["skip_not_pending"] += 1
                return
            cursor = self._file_index.db.execute(
                "UPDATE standards SET local_path=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                (file_path, match["id"]),
            )  # type: ignore[union-attr]
            if cursor.rowcount == 1:
                result["repaired"] += 1
            else:
                result["still_missing"] += 1
            return

        # pending / 未知（旧数据与测试替身）：保持原「仅 pending 可闭环」语义
        cursor = self._file_index.db.execute(
            "UPDATE standards SET scan_status='indexed', local_path=?, updated_at=CURRENT_TIMESTAMP "
            "WHERE id=? AND scan_status='pending'",
            (file_path, match["id"]),
        )  # type: ignore[union-attr]
        if cursor.rowcount == 1:
            result["indexed"] += 1
        elif has_row:
            result["skipped"] += 1
            result["skip_not_pending"] += 1
        else:
            result["still_missing"] += 1

    def _file_index_row_exists(self, file_path: str) -> bool:
        """该库内路径是否已有 `file_index` 行（补行的判定依据）。"""
        row = self._file_index.db.fetchone("SELECT 1 AS x FROM file_index WHERE file_path=?", (file_path,))
        return row is not None

    def _insert_file_index(self, parsed: Any, file_path: str, file_hash: str) -> bool:
        """补一条 `file_index` 行（标准侧本路径）；失败返回 False 由调用方计 still_missing。"""
        try:
            self._file_index.upsert(
                file_path=file_path,
                logical_code=str(getattr(parsed, "logical_code", "") or ""),
                number=int(getattr(parsed, "number", 0) or 0),
                year=int(getattr(parsed, "year", 0) or 0),
                part=getattr(parsed, "part", None),
                std_name=str(getattr(parsed, "std_name", "") or ""),
                file_hash=file_hash,
            )
        except Exception as e:
            logger.error("scan_and_index 补 file_index 行异常: %s, error=%s", file_path, e)
            return False
        logger.info("scan_and_index 补 file_index 行: %s", file_path)  # i18n-allow: 内部运维日志
        return True

    @staticmethod
    def _log_scan_summary(result: Dict[str, int], first_miss: Dict[str, Any] | None) -> None:
        """输出 scan_and_index 汇总日志（补行/修复 + 三类跳过细分 + 首条未匹配样本）。"""
        logger.info(
            "scan_and_index done: indexed=%d, inserted=%d, repaired=%d, still_missing=%d, "
            "skipped=%d(parse_failed=%d/no_match=%d/not_pending=%d), failed=%d",
            result["indexed"],
            result["inserted"],
            result["repaired"],
            result["still_missing"],
            result["skipped"],
            result["skip_parse_failed"],
            result["skip_no_match"],
            result["skip_not_pending"],
            result["failed"],
        )
        if first_miss is not None:
            # 只打第一条样本，避免刷屏；四要素值用于与 `standards` 表比对定位断点
            logger.warning(
                "scan_and_index 首条未匹配样本: code=%r name=%r size=%s sha256=%s... file=%s",
                first_miss["code"],
                first_miss["name"],
                first_miss["size"],
                first_miss["sha256"],
                first_miss["file"],
            )  # i18n-allow: 内部运维日志

    # ════════════════════════════════════════════════════════════════ 分隔
    # 批量查询/下载
    # ════════════════════════════════════════════════════════════════ 分隔

    def query_by_numbers(
        self, numbers: List[str], force_refresh: bool = False, preferred_site: str | None = None
    ) -> tuple[Any, Any]:
        """直接按标准号字符串列表查询（跳过扫描步骤）。

        0.240.0（fix/query-input-classification）：
        - 输入先经 `parse_query_input` 统一识别——名称+编号混输（生产真机
          `TSG 气瓶安全技术规程 23-2021`）、全角破折号、噪声前缀均可容错提取编号；
        - **不可解析的输入不再静默丢弃**（旧实现 `if p:` 直接跳过 ⇒ 结果数组比入参短、
          API 无法区分「未识别」与「未收录」）：按原顺序回填一条
          `result_kind=unrecognized` 结果，携带 `input_kind`/`raw_input` 供前端给引导；
        - 引擎条目元组修正为 `(code, number, year, std_name, part, num_prefix, num_suffix)`，
          与 `QueryEngine.query_standards` 的既有解包口径一致（旧实现把 `num_prefix`
          塞进 `std_name`、把用户原串塞进 `num_prefix`，TSG Z 系列会丢掉分类字母）。

        0.246.0（fix/query-minor）：
        - `input_kind`/`raw_input` 按**原输入下标**回填到**所有**结果行（生产 v0.245 实测：
          命中行这两个字段为空，只有自建的 unrecognized 占位行有值）；
        - 未识别行补 `guidance`/`guidance_url`（聚合页 `?q=` 深链，Q-07 名称搜索引导）。
        """
        from ..core.query_input import parse_query_input
        from ..core.validity_checker_support import build_l2_query_item
        from ..i18n import t as _t
        from ..query.models import RESULT_KIND_SITE_FAILED, RESULT_KIND_UNRECOGNIZED, BatchQueryStats, QueryResult
        from ..query.result_meta import apply_guidance, apply_number_input_meta

        inputs = [parse_query_input(n) for n in numbers]
        items: list[tuple[Any, ...]] = []
        item_indexes: list[int] = []
        for idx, query_input in enumerate(inputs):
            parsed = query_input.parsed
            if parsed is None or not query_input.queryable:
                continue
            # 条目构造走唯一实现（v0.265.0）：raw_code 优先 + 7 元组 + 别名归一到 canonical。
            # 别名（`ANSI/API`→`API`、`NBSHT`→`NB/SH/T`）先归一再交给引擎，站点写法才能命中；
            # 回显/DB 键仍用原始 `standard_number`（本函数不改写它）。
            items.append(build_l2_query_item(parsed))
            item_indexes.append(idx)

        cache_results, miss_items, miss_indexes = self._query_local_cache(items, preferred_site)
        engine_results: list[Any] = []
        if miss_items:
            engine_results = self._query_engine.query_standards(
                miss_items, use_parallel=True, force_refresh=force_refresh, preferred_site=preferred_site
            )
        result_by_item = dict(cache_results)
        for pos, result in zip(miss_indexes, engine_results):
            result_by_item[pos] = result
        # 无缓存命中且全量可解析时保持旧行为（原样返回引擎结果列表，对象同一性不变）
        if not cache_results and len(item_indexes) == len(inputs):
            results = engine_results
        else:
            by_index = {orig_idx: result_by_item[pos] for pos, orig_idx in enumerate(item_indexes)}
            results = []
            for idx, query_input in enumerate(inputs):
                if idx in by_index:
                    results.append(by_index[idx])
                elif idx in item_indexes:
                    results.append(
                        QueryResult(
                            standard_number=query_input.normalized or query_input.original,
                            raw_input=query_input.original,
                            input_kind=query_input.kind,
                            error_message=_t("query.result.missing"),
                            result_kind=RESULT_KIND_SITE_FAILED,
                        )
                    )
                else:
                    results.append(
                        QueryResult(
                            standard_number=query_input.original,
                            raw_input=query_input.original,
                            input_kind=query_input.kind,
                            result_kind=RESULT_KIND_UNRECOGNIZED,
                        )
                    )
        # 0.246.0：引擎结果对象此前不带输入元数据 ⇒ 命中/未收录/站点失败行 `input_kind`/
        # `raw_input` 恒为空。按原输入下标统一回填（与 Q-02 下载错位修复同一对齐思路），
        # 再给未识别行补名称搜索引导（含聚合页深链）。就地修改，返回对象同一性不变。
        apply_number_input_meta(inputs, results)
        apply_guidance(results)
        return results, BatchQueryStats.from_results(results)

    def _query_local_cache(
        self, items: list[tuple[Any, ...]], preferred_site: str | None
    ) -> tuple[dict[int, Any], list[tuple[Any, ...]], list[int]]:
        """服务端公告缓存优先：命中先构造结果，未命中才交给实时查询引擎。"""
        # 只有非冻结 exe、已注入公告服务、未指定 preferred_site 且显式开启 query.use_announcement_match
        # 时才查本地公告缓存；否则跳过缓存直接交给实时查询引擎。
        # 指定站点必须实时查该站、冻结 exe 不使用该缓存口径，避免把服务端公告缓存结果用错来源；默认关闭与
        # _query_subsystem 一致。
        if (
            preferred_site is not None
            or self._announce_service is None
            or is_frozen()
            or not self._cfg.get("query.use_announcement_match", False)
        ):
            return {}, list(items), list(range(len(items)))
        hits: dict[int, Any] = {}
        misses: list[tuple[Any, ...]] = []
        miss_indexes: list[int] = []
        for pos, item in enumerate(items):
            try:
                std_num = standard_number_from_item(item)
                row = self._announce_service.lookup_announcement(std_num)
                if isinstance(row, dict):
                    hits[pos] = build_cached_result(std_num, row)
                    continue
            except Exception as exc:  # noqa: BLE001 - 缓存失败只降级，不阻断查询
                logger.warning("公告缓存本地查询失败，回退实时查询: %s", exc)  # i18n-allow: 内部运维日志
            misses.append(item)
            miss_indexes.append(pos)
        return hits, misses, miss_indexes

    def download_by_numbers(self, numbers: List[str]) -> tuple[Any, Any]:
        """按标准号列表下载。先查询获取采标状态，采标标准给提示并跳过。

        Q-02（0.245.0）：不可解析输入**按原下标占位**（旧实现 `if p:` 丢弃后用
        `zip(numbers, query_results)` 对齐 ⇒ 一旦有输入被丢，后续查询结果/下载目标整体错位）；
        引擎条目统一为 7 元组 `(code, number, year, std_name, part, num_prefix, num_suffix)`
        （与 `query_by_numbers`/引擎解包口径一致，代号用 `raw_code` 保留 `GB/T` 斜杠）。
        """
        from ..core.std_utils import parse_std_number
        from ..core.validity_checker_support import build_l2_query_item

        positions: list[int] = []
        items: list[tuple[Any, ...]] = []
        for index, raw in enumerate(numbers):
            item = parse_std_number(raw)
            if item is None:
                continue
            positions.append(index)
            items.append(build_l2_query_item(item))
        queried = self._query_engine.query_standards(items, use_parallel=True) if items else []
        # 结果按原下标回填：不可解析行占位 None，绝不把结果错配到别的标准号
        query_results: list[Any] = [None] * len(numbers)
        for position, result in zip(positions, queried):
            query_results[position] = result
        tasks = []
        adopted_skipped = []
        for n, r in zip(numbers, query_results):
            if r is None:
                # 输入无法解析（无 target）：跳过该行，但不影响其它行的目标
                continue
            if getattr(r, "is_adopted", False):
                adopted_skipped.append(n)
                logger.info("采标标准，跳过下载: %s", n)
            else:
                tasks.append(
                    DownloadTask(
                        standard_number=n,
                        query_result=r,
                        source_site=getattr(r, "source_site", ""),
                    )
                )

        if adopted_skipped:
            logger.warning(
                "共 %d 条采标标准跳过下载: %s",
                len(adopted_skipped),
                ", ".join(adopted_skipped[:10]),
            )

        # 没有任何可下载任务时返回空列表和一个带 total/success/failed/skipped_*/errors 属性的匿名空结果对象，保持与
        # download_batch 返回形状一致。
        # 调用方可继续按属性读取统计，不会因 None 或缺少字段报错；total 仍是输入条数，success/failed 为 0。
        if not tasks:
            return [], type(
                "obj",
                (object,),
                {
                    "total": len(numbers),
                    "success": 0,
                    "failed": 0,
                    "skipped_adopted": len(adopted_skipped),
                    "skipped_exists": 0,
                    "errors": 0,
                },
            )()

        return self._download_engine.download_batch(tasks)  # type: ignore[no-any-return]  # 子引擎返回值类型委托
