# 模块：项目/查询/模型脚本
# 查询结果数据模型

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Sequence

# ── 查询结果四分类（0.240.0，fix/query-input-classification）──
# 背景：旧实现把任何 `error_message` 一律当「查询失败」逐条发 `query_failed`(error)，
# 「站点未收录」与「输入无法识别」也被报成「标准查询失败」。分类后：
#   matched    —— 命中（有标准名、无错误）
#   not_found  —— 站点查询成功但未收录该标准（说明性，不是故障）
#   unrecognized —— 输入无法识别（名称/格式问题，引导名称搜索）
#   site_failed —— 站点/网络/鉴权/配额异常（唯一应发 error 通知的类别）
RESULT_KIND_MATCHED = "matched"
RESULT_KIND_NOT_FOUND = "not_found"
RESULT_KIND_UNRECOGNIZED = "unrecognized"
RESULT_KIND_SITE_FAILED = "site_failed"
RESULT_KINDS: tuple[str, ...] = (
    RESULT_KIND_MATCHED,
    RESULT_KIND_NOT_FOUND,
    RESULT_KIND_UNRECOGNIZED,
    RESULT_KIND_SITE_FAILED,
)
# 兼容旧构造：未标 kind 时，error_message 含这些词判「未收录」而不是「站点失败」
_NOT_FOUND_HINTS = ("未找到", "未发现", "未查询到", "无结果", "未完成", "不存在")  # i18n-allow: 匹配中文错误文案关键字

# ── B0.6 stale 缓存回退（2026-12-02，v0.252.0）──
# `cache_state` 三值：
#   ""      —— 本次结果未走缓存（实时查询）；
#   "hit"   —— 请求前命中新鲜缓存（既有 use_cache 语义）；
#   "stale" —— 在线查询失败后回退到旧缓存（结果可能过期，UI 须标注 cached_at）。
# `cached_at` 是缓存写入时间（ISO 字符串；只有命中/回退时非空）。
CACHE_STATE_NONE = ""
CACHE_STATE_HIT = "hit"
CACHE_STATE_STALE = "stale"
CACHE_STATES: tuple[str, ...] = (CACHE_STATE_HIT, CACHE_STATE_STALE)


@dataclass
class QueryResult:
    """单个标准的查询结果"""

    standard_number: str  # 标准完整编号，如 GB/T 19001—2020
    standard_name: str = ""  # 标准名称
    status: str = ""  # 现行 / 废止 / 即将实施 / 未知
    replaces: str = ""  # 代替标准
    implementation_date: str = ""  # 实施日期
    responsible_dept: str = ""  # 归口单位（适配器有数据时覆盖）
    is_adopted: bool = False  # 是否采标（True 时 UI 显示"采标"）
    match_status: str = ""  # 原始匹配状态（exact/newer/older/code_only/mismatch）
    source_site: str = ""  # 来源网站标识
    source: str = ""  # 数据来源标注：web端公告缓存 / live_fallback / 空=本地适配器
    publish_date: str = ""  # 发布日期
    abolition_date: str = "网站无此分类"  # 废止日期
    # 站点详情 ID（hbba/njbz365 等按站点解释）；不是 `openstd` 下载 `hcno`。
    # std_gov 的 `pid` 与 `openstd` 的 `hcno` 是两种标识，下载侧禁止读取本字段。
    hcno: str = ""
    split_into: str = ""  # 多部分拆分时，逗号分隔的部分编号列表

    is_downloadable: bool = True  # 是否可下载（采标标准不可下载）
    error_message: str = ""  # 查询失败时的错误信息
    # ── 0.240.0 四分类（空=兼容旧构造，按 error_message 推断，见 resolved_kind）──
    result_kind: str = ""
    # 输入形态（`query_input.QueryInput.kind`）：未识别/纯名称时用于给"检查格式/名称搜索"引导
    input_kind: str = ""
    # 用户原始输入（回显/通知「原输入」；normalized 编号见 standard_number）
    raw_input: str = ""
    # ── 0.246.0 Q-07：未识别输入的名称搜索引导（仅 result_kind=unrecognized 填充）──
    # `guidance` 是可读文案；`guidance_url` 是聚合页深链 `/aggregate?q=<原文 URL 编码>`。
    guidance: str = ""
    guidance_url: str = ""
    # ── B0.6 stale 缓存回退（0.252.0）──
    # `""`=实时查询 / `"hit"`=请求前命中 / `"stale"`=网络失败回退旧值（可能过期）
    cache_state: str = ""
    cached_at: str = ""  # 缓存写入时间（ISO；命中/回退时填充），供 UI 标注"缓存时间"

    def is_found(self) -> bool:
        """查询结果是否有效。
        契约：standard_name 非空 且 error_message 为空。
        构造 QueryResult 时若遗漏 standard_name，此方法返回 False。"""
        return bool(self.standard_name) and not self.error_message

    def resolved_kind(self) -> str:
        """解析四分类（唯一口径）：显式 `result_kind` 优先，否则按字段推断。

        推断只用于**旧构造点**（引擎/适配器之外的历史代码与测试夹具）：
        - 有标准名且无错误 ⇒ matched；
        - error_message 含「未找到/无结果/未完成/不存在」⇒ not_found（站点查询成功但无收录）；
        - 其余 error_message ⇒ site_failed（网络/鉴权/配额/响应异常）；
        - 无 error_message 且未命中 ⇒ not_found（适配器空结果）。
        """
        explicit = (self.result_kind or "").strip()
        if explicit in RESULT_KINDS:
            return explicit
        if self.is_found():
            return RESULT_KIND_MATCHED
        message = self.error_message or ""
        if any(hint in message for hint in _NOT_FOUND_HINTS):
            return RESULT_KIND_NOT_FOUND
        if message:
            return RESULT_KIND_SITE_FAILED
        return RESULT_KIND_NOT_FOUND


@dataclass
class BatchQueryStats:
    """批量查询统计（四分类为唯一口径，`from_results` 是唯一来源）"""

    total: int = 0
    found: int = 0
    downloadable: int = 0
    adopted_restricted: int = 0
    exact: int = 0  # 精确匹配条数（置信100分）
    pending: int = 0  # 待确认条数（match_score <= 80，含 mismatch）
    not_found: int = 0  # 未收录（站点查询成功但无该标准）
    unrecognized: int = 0  # 未识别输入（格式/名称问题，非故障）
    failed: int = 0  # 站点失败（网络/鉴权/配额/响应异常）
    errors: int = 0  # 兼容旧字段：与 `failed` 同口径
    # ── B0.6 缓存来源计数（0.252.0）：请求前命中 / 网络失败回退旧值 ──
    cache_hit: int = 0  # `cache_state="hit"` 的条数
    cache_stale: int = 0  # `cache_state="stale"` 的条数

    @classmethod
    def from_results(cls, results: Sequence[Any]) -> "BatchQueryStats":
        """按逐条查询结果统计各项计数（**唯一**统计口径，各查询入口共用）。

        ⚠️ 不要退回"只填 total/found"的写法：`/api/query` 会原样透出
        `downloadable`/`not_found`/`unrecognized`/`failed`，漏填即恒为 0，与逐条
        `result_kind` 自相矛盾，使用方据此判断会误判（2026-10-16 现场实测：两条结果都
        `is_downloadable=true`，而 `stats.downloadable=0`）。

        `downloadable` 按 `is_downloadable` 计——未命中项因该字段默认 `True` 也计入，
        与管道查询 `_finalize_query` 的既有口径保持一致。
        """
        stats = cls(total=len(results))
        for r in results:
            kind = r.resolved_kind()
            if kind == RESULT_KIND_MATCHED:
                stats.found += 1
            elif kind == RESULT_KIND_UNRECOGNIZED:
                stats.unrecognized += 1
            elif kind == RESULT_KIND_SITE_FAILED:
                stats.failed += 1
            else:
                stats.not_found += 1
            if r.is_downloadable:
                stats.downloadable += 1
            if getattr(r, "is_adopted", False):
                stats.adopted_restricted += 1
            if getattr(r, "match_status", "") == "exact":
                stats.exact += 1
            cache_state = getattr(r, "cache_state", "")
            if cache_state == CACHE_STATE_HIT:
                stats.cache_hit += 1
            elif cache_state == CACHE_STATE_STALE:
                stats.cache_stale += 1
        stats.errors = stats.failed
        return stats



@dataclass
class CacheEntry:
    """缓存条目元数据"""

    standard_number: str
    source_site: str
    cached_at: datetime
    expires_at: datetime
