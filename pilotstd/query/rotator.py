# 模块：项目/查询/轮转器脚本
# 查询网站轮转冷却机制：限流保护、故障冷却、备用地址切换

import logging
import random
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# 站点冷却默认时长（秒）
DEFAULT_COOLDOWN_SECONDS = 600  # 10 分钟
# 等待冷却恢复的最大超时（秒）
WAIT_FOR_RECOVERY_TIMEOUT = 900  # 15 分钟


@dataclass
class SiteState:
    """单个查询网站的运行状态。"""

    name: str  # 网站标识（如 csres）
    base_url: str  # 主URL
    fallback_urls: List[str] = field(default_factory=list)  # 备用URL
    search_url: str = ""  # 实际查询 URL（配置化，替代适配器硬编码 SEARCH_URL）
    probe_url: str = ""  # 健康检查探活 URL（空则回退 base_url，绝不回退 search_url）
    probe_method: str = "GET"  # 探活请求方法（GET/POST）
    # 探活请求参数：AJAX 端点（如 energy 的 stdPage）不带参数会直接返回 400，
    # 会让健康检查把在线站点误判为 `down`，故按各站真实请求形态配置
    probe_params: Dict[str, Any] = field(default_factory=dict)
    max_requests: int = 200  # 每轮冷却前最大请求数
    daily_limit: int = 800  # 每日最大请求数（次日凌晨自动重置）
    cooldown_seconds: int = 600  # 冷却时长（10分钟）
    request_interval: float = 0.5  # 单次查询间隔（秒），执行层 time.sleep 落地
    request_count: int = 0  # 当前轮次请求计数（冷却后归零）
    daily_count: int = 0  # 当日累计请求数
    daily_date: str = ""  # 日计数器日期（YYYY-MM-DD，跨天自动重置）
    cooldown_until: float = 0.0  # 冷却到期时间戳
    consecutive_errors: int = 0  # 连续错误计数
    active_url: str = ""  # 当前使用的URL

    def __post_init__(self) -> None:
        if not self.active_url:
            self.active_url = self.base_url


class SiteRotator:
    """管理多个查询网站的轮转调度。

    规则：
    1. 按优先级顺序尝试各站点
    2. 单站达到 max_requests 后进入冷却（cooldown_seconds）
    3. 连续 3 次错误自动切换备用 URL
    4. 备用 URL 全部失败则该站进入冷却
    5. 冷却期间跳过该站，到期自动恢复
    """

    def __init__(self, sites: List[SiteState] | None = None, db: Optional[Any] = None):
        self._lock = threading.Lock()
        self._sites: Dict[str, SiteState] = {}
        self._last_cooldown_log: Dict[str, float] = {}  # 冷却日志节流
        self._was_cooling: Dict[str, bool] = {}  # 追踪冷却退出
        # 连续 0 条结果计数（区分“今天没更新”与“解析失效”）
        self._result_streak: Dict[str, int] = {}
        self._suspect_notified: Dict[str, float] = {}
        self._db = db  # 可选：数据库实例，用于持久化冷却状态
        if sites:
            for s in sites:
                self._sites[s.name] = s
        # 从数据库恢复上次冷却状态（跨进程共享）
        if db:
            self._load(db)

    def register(self, site: SiteState) -> None:
        """注册一个站点到轮转器（线程安全）。"""
        with self._lock:
            self._sites[site.name] = site

    @staticmethod
    def _today() -> str:
        """返回当天日期字符串 YYYY-MM-DD，用于日计数器重置判断。"""
        return time.strftime("%Y-%m-%d")

    @staticmethod
    def _check_daily_reset(site: SiteState) -> None:
        """跨天自动重置日计数器。"""
        today = SiteRotator._today()
        if site.daily_date != today:
            site.daily_count = 0
            site.daily_date = today

    def get_available(self, priority_order: List[str]) -> List[str]:
        """返回当前可用站点列表（按优先级排序，跳过冷却/日限达标的站点）。"""
        with self._lock:
            now = time.time()
            available = []
            for name in priority_order:
                site = self._sites.get(name)
                if site is None:
                    available.append(name)
                    continue
                # 日上限检查——到上限后当天不再使用
                self._check_daily_reset(site)
                if site.daily_limit > 0 and site.daily_count >= site.daily_limit:
                    logger.info(
                        "[配额] 站点=%s 日配额耗尽 当日请求=%d 日上限=%d",
                        name,
                        site.daily_count,
                        site.daily_limit,
                    )
                    continue
                # 检测冷却退出
                was_cooling = self._was_cooling.get(name, False)
                if site.cooldown_until > 0 and now < site.cooldown_until:
                    remaining = site.cooldown_until - now
                    last_log = self._last_cooldown_log.get(name, 0)
                    if now - last_log >= 60:
                        logger.info(
                            "[冷却] 站点=%s 冷却中 剩余秒=%.0f 配置冷却=%d",
                            name,
                            remaining,
                            site.cooldown_seconds,
                        )
                        self._last_cooldown_log[name] = now
                    # [追踪]指令7:记录冷却跳过对配额的影响
                    logger.debug(
                        "[配额] 站点=%s 因冷却不可用 剩余秒=%.0f",
                        name,
                        remaining,
                    )
                    self._was_cooling[name] = True
                    continue
                if site.cooldown_until > 0 and now >= site.cooldown_until:
                    # 冷却已到期，自动恢复
                    duration = now - (site.cooldown_until - site.cooldown_seconds)
                    site.cooldown_until = 0.0
                    site.request_count = 0
                    self._was_cooling[name] = False
                    logger.info(
                        "[冷却] 站点=%s 退出冷却 持续秒=%.0f 配置冷却=%d",
                        name,
                        duration,
                        site.cooldown_seconds,
                    )
                elif was_cooling and site.cooldown_until == 0:
                    # 冷却被__冷却或其他方式清零
                    self._was_cooling[name] = False
                if site.request_count >= site.max_requests:
                    self._enter_cooldown(site)
                    self._save()
                    logger.info(
                        "[冷却] 站点=%s 进入冷却 原因=达到最大请求数 "
                        "请求计数=%d 最大请求=%d 冷却秒=%d 当日计数=%d 日上限=%d",
                        name,
                        site.request_count,
                        site.max_requests,
                        site.cooldown_seconds,
                        site.daily_count,
                        site.daily_limit,
                    )
                    self._was_cooling[name] = True
                    continue
                self._was_cooling[name] = False
                available.append(name)
            return available

    def record_success(self, name: str) -> None:
        with self._lock:
            site = self._sites.get(name)
            if site:
                self._check_daily_reset(site)
                site.request_count += 1
                site.daily_count += 1
                site.consecutive_errors = 0
                # 里程碑日志：50%/75%/90% 阈值
                pct = site.request_count / site.max_requests if site.max_requests else 0
                if pct >= 0.9 or (
                    site.max_requests > 0 and site.request_count in (site.max_requests // 2, site.max_requests * 3 // 4)
                ):
                    logger.info(
                        "[ROTATOR] 站点=%s 请求计数=%d/%d (%.0f%%) 当日计数=%d/%d",
                        name,
                        site.request_count,
                        site.max_requests,
                        pct * 100,
                        site.daily_count,
                        site.daily_limit,
                    )
                # 达到_请求上限→立即进入冷却
                # 此前冷却仅在_()中触发，但查询__
                # 的-循环不调用_()，导致超额。
                if site.max_requests > 0 and site.request_count >= site.max_requests:
                    self._enter_cooldown(site)
                    self._save()
                    logger.info(
                        "[冷却] 站点=%s 进入冷却 原因=达到最大请求数 "
                        "请求计数=%d 最大请求=%d 冷却秒=%d "
                        "当日计数=%d 日上限=%d",
                        name,
                        site.request_count,
                        site.max_requests,
                        site.cooldown_seconds,
                        site.daily_count,
                        site.daily_limit,
                    )
                    self._was_cooling[name] = True

    def record_result(self, name: str, found: bool) -> None:
        """记录一次查询是否有结果；连续 10 次 0 条 → 标记疑似失效并冷却。

        单次“没查到”是正常业务（标准不在该站），连续 10 次且没有任何命中才判失效。
        """
        if found:
            self._result_streak[name] = 0
            return
        streak = self._result_streak.get(name, 0) + 1
        self._result_streak[name] = streak
        if streak < 10:
            return
        self._result_streak[name] = 0
        now_ts = time.time()
        if now_ts - self._suspect_notified.get(name, 0) < 21600:  # 6 小时内只告警一次
            return
        self._suspect_notified[name] = now_ts
        # i18n-allow: 内部日志
        logger.warning("[ADAPTER] 站点=%s 连续 10 次 0 条结果，标记疑似失效并冷却 300s", name)
        self.force_cooldown(name, 300)
        try:
            from ..core.notification import notify_system

            notify_system(
                "adapter_suspected_failure",
                {"adapter": name, "consecutive_empty": streak, "cooldown_seconds": 300},
            )
        except Exception:
            logger.warning("适配器失效通知失败", exc_info=True)

    def record_error(self, name: str) -> Optional[str]:
        """记录一次错误。返回切换后的新 URL（如有），或 None。"""
        with self._lock:
            site = self._sites.get(name)
            if not site:
                return None
            self._check_daily_reset(site)
            site.consecutive_errors += 1
            site.request_count += 1
            site.daily_count += 1

            # 类约定连续错误累计到 3 次才处理当前 URL：未满时只计数、继续用它，给单次偶发失败留缓冲。
            # 达到后：有备用就取队首轮换并把旧 base 排到队尾、错误清零，无备用才进冷却并落库；为何取 3 待作者确认。
            if site.consecutive_errors >= 3:
                if site.fallback_urls:
                    new_url = site.fallback_urls.pop(0)
                    site.active_url = new_url
                    site.consecutive_errors = 0
                    site.fallback_urls.append(site.base_url)  # 原URL作为最后的回退
                    site.base_url = new_url
                    logger.warning("[ROTATOR] 站点=%s 切换URL url=%s", name, new_url)
                    return new_url
                else:
                    self._enter_cooldown(site)
                    self._save()
                    logger.warning(
                        "[冷却] 站点=%s 进入冷却 原因=连续错误阈值 请求计数=%d 最大请求=%d 冷却秒=%d 连续错误=%d",
                        name,
                        site.request_count,
                        site.max_requests,
                        site.cooldown_seconds,
                        site.consecutive_errors,
                    )
                    return new_url  # type: ignore[used-before-def]
            return None

    def force_cooldown(self, name: str, seconds: int = DEFAULT_COOLDOWN_SECONDS) -> None:
        """强制进入冷却（如检测到被网站拒绝）。已在冷却中则跳过。"""
        with self._lock:
            site = self._sites.get(name)
            if site:
                now = time.time()
                if site.cooldown_until > now:
                    return  # 已在冷却中，跳过重复触发
                site.cooldown_until = now + seconds
                site.request_count = 0
                site.consecutive_errors = 0
                self._save()  # 持久化冷却状态
                logger.info(
                    "[冷却] 站点=%s 进入冷却 原因=强制冷却 冷却秒=%d",
                    name,
                    seconds,
                )

    def all_in_cooldown(self, priority_order: List[str]) -> bool:
        """检查优先级链上所有站点是否均在冷却中（线程安全）。"""
        with self._lock:
            now = time.time()
            for name in priority_order:
                site = self._sites.get(name)
                if site is None:
                    return False
                if site.cooldown_until == 0 or now >= site.cooldown_until:
                    return False
            return True

    def wait_for_any_recovery(self, priority_order: List[str], timeout: int = WAIT_FOR_RECOVERY_TIMEOUT) -> bool:
        """阻塞等待任一站点冷却恢复，最长 timeout 秒。返回 True=有站点恢复。"""
        import time as _time

        deadline = _time.time() + timeout
        while _time.time() < deadline:
            now = _time.time()
            with self._lock:
                for name in priority_order:
                    site = self._sites.get(name)
                    if site and (site.cooldown_until == 0 or now >= site.cooldown_until):
                        return True
            _time.sleep(5)
        return False

    def list_sites(self) -> list[str]:
        """返回所有已知站点名称列表。"""
        with self._lock:
            return list(self._sites.keys())

    def reset_all_cooldowns(self) -> None:
        """重置所有站点冷却状态（测试用）。"""
        with self._lock:
            for site in self._sites.values():
                site.cooldown_until = 0.0
                site.request_count = 0
                site.consecutive_errors = 0
            # 也清理数据库中的冷却记录
            if self._db:
                try:
                    self._db.execute("DELETE FROM adapter_state")
                # 重置先把内存里的冷却/计数/连续错误清零，再 DELETE adapter_state；数据库删除失败只 warning，
                # 函数照样返回。
                # 此后 DB 里旧冷却记录仍在，新构造 SiteRotator 时 _load
                # 会把仍在冷却期内的记录恢复回来（日志却还写“已重置”）；该接口目前只给测试用，
                # 失败后是否要报错或回滚内存待作者确认。
                except Exception as e:
                    # i18n-allow: 内部运维日志
                    logger.warning("站点轮转状态更新失败（adapter_state 冷却记录未清空）: %s", e)
        logger.info("所有站点冷却已重置")

    def get_cooldown_remaining(self, name: str) -> float:
        """返回站点剩余冷却秒数，0=不在冷却中。"""
        with self._lock:
            site = self._sites.get(name)
            if not site or site.cooldown_until == 0:
                return 0.0
            remaining = site.cooldown_until - time.time()
            return max(0.0, remaining)

    def record_query_result(
        self,
        adapter_name: str,
        success: bool,
        response_time: float = 0.0,
        cooldown_triggered: bool = False,
        cooldown_reason: str = "",
    ) -> None:
        """记录一次查询结果到数据库（用于成功率+响应时间+冷却统计）。"""
        if self._db:
            self._db.update_adapter_stats(
                adapter_name,
                success,
                response_time,
                cooldown_triggered,
                cooldown_reason,
            )

    @staticmethod
    def _enter_cooldown(site: SiteState) -> None:
        # ✅#461:冷却倒计时±10%，防止多线程同时恢复导致请求风暴
        jitter = site.cooldown_seconds * 0.1
        actual = max(1.0, site.cooldown_seconds + random.uniform(-jitter, jitter))
        site.cooldown_until = time.time() + actual
        site.request_count = 0
        site.consecutive_errors = 0

    def _save(self, db: Optional[Any] = None) -> None:
        """持久化所有站点冷却状态到数据库（UPSERT，仅更新查询侧字段组）。"""
        target = db or self._db
        if not target:
            return
        try:
            for name, site in self._sites.items():
                target.execute(
                    "INSERT INTO adapter_state "
                    "(adapter_name, request_count, daily_count, daily_date, cooldown_until, "
                    "consecutive_errors, active_url, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, datetime('now', 'localtime')) "
                    "ON CONFLICT(adapter_name) DO UPDATE SET "
                    "request_count = excluded.request_count, "
                    "daily_count = excluded.daily_count, "
                    "daily_date = excluded.daily_date, "
                    "cooldown_until = excluded.cooldown_until, "
                    "consecutive_errors = excluded.consecutive_errors, "
                    "active_url = excluded.active_url, "
                    "updated_at = excluded.updated_at",
                    (
                        name,
                        site.request_count,
                        site.daily_count,
                        site.daily_date,
                        site.cooldown_until,
                        site.consecutive_errors,
                        site.active_url,
                    ),
                )
        # _save 在运行中写 adapter_state，失败只 warning 不打断当前查询；但异常会跳出循环，后面的站点或本次更新都不会
        # UPSERT。
        # 内存里的冷却/日计数/active_url 本进程仍生效，代价是重启后 _load 只能恢复到上次成功落库的旧值，
        # 刚冷却的站点可能被立刻重新请求；是否需重试补偿待作者确认。
        except Exception:
            logger.warning("持久化站点冷却状态时出错", exc_info=True)

    def _load(self, db: Any) -> None:
        """从数据库恢复冷却状态（仅恢复仍在冷却期内的状态）。"""
        try:
            rows = db.fetchall(
                "SELECT adapter_name, request_count, daily_count, daily_date, "
                "cooldown_until, consecutive_errors, active_url FROM adapter_state"
            )
        except Exception:
            logger.debug("冷却状态恢复跳过", exc_info=True)  # i18n-allow
            return  # 表不存在或查询失败，跳过恢复
        now = time.time()
        for row in rows:
            name = row["adapter_name"]
            if name in self._sites:
                site = self._sites[name]
                # 恢复日计数（跨天自动失效）
                daily_date = row.get("daily_date", "")
                if daily_date == self._today():
                    site.daily_count = row.get("daily_count", 0)
                    site.daily_date = daily_date
                if row["cooldown_until"] > now:
                    site.cooldown_until = row["cooldown_until"]
                else:
                    # 冷却已过期，_清零
                    site.request_count = 0
                    continue
                site.request_count = row["request_count"]
                site.consecutive_errors = row["consecutive_errors"] if row["cooldown_until"] > now else 0
                if row["active_url"]:
                    site.active_url = row["active_url"]
