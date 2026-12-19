# 模块：项目/_/调度器脚本
# 覆盖率：Selenium 流程不在单元测试范围；不再整文件 `pragma` 排除（D-16）
# 详见//-文档
"""可信 IP 定时更新调度器。使用 daemon 线程定期检测 IP 变化。"""

import logging
import os
import threading
from typing import Any, Callable, Optional

from .browser import DEFAULT_CACHE_DIR as _default_cache_dir
from .browser import BrowserError, WechatIPUpdater
from .cookie_mgr import decrypt_cookie, encrypt_cookie, fetch_cookiecloud, mask_cookie
from .detector import detect_ip as do_detect_ip
from .logic import build_update_result, is_ip_changed, parse_app_urls

logger = logging.getLogger(__name__)

# 可信 IP 定时检测的默认轮询间隔：start() 先立即跑一次，之后每 6 小时一次；管理服务实际用配置
# wechat_ip.interval_hours（默认 6）换算后传入。
# 调短能更快同步公网 IP 变化、但增加浏览器登录/站点请求；调长更省但旧 IP 失效窗口更久；为何默认 6 小时待作者确认。
DEFAULT_INTERVAL = 6 * 3600
_check_thread: Optional[threading.Thread] = None
_stop = threading.Event()


def run_check(config: Any, notify_cb: Optional[Callable] = None) -> dict:
    """执行一次 IP 检测 + 更新流程。返回结果字典。

    .. note:: E2E-Scope
       Pure logic (IP comparison, URL parsing, result building) tested in
       tests/unit/test_wechat_ip_logic.py.
       This function's network detection + browser automation chain requires
       integration/E2E testing.
       See: docs/testing/playbook.md §UI-layer skip rule #3
    """
    result = {"ip": "", "changed": False, "updated": False, "error": ""}

    # 1.检测
    ip = do_detect_ip()
    if not ip:
        result["error"] = "IP 检测失败"
        _notify(notify_cb, "IP 检测失败", "所有检测源均不可用", status="failed")
        return result
    result["ip"] = ip

    # 2. 对比
    last_ip = config.get("wechat_ip.last_ip", "")
    if not is_ip_changed(ip, last_ip):
        return result
    result["changed"] = True
    logger.info("IP 变化: %s → %s", last_ip, ip)

    # 3.获取
    cookie = _get_cookie(config)
    if not cookie:
        result["error"] = "无法获取 Cookie"
        # 同一 IP 的同一失败只通知一次，避免每小时重复轰炸（修复后仍可继续重试）
        fail_key = f"cookie|{ip}"
        if config.get("wechat_ip.last_fail_key", "") != fail_key:
            _notify(notify_cb, "IP 更新失败", "无法获取企业微信 Cookie", status="failed")
            # 单键安全写：本函数持有的是调用方传入的实例，可能早于其他写入点构造，
            # 直接 save() 会整文件覆盖（2026-11-20 修复）
            config.update("wechat_ip.last_fail_key", fail_key)
        return result

    # 4. 获取应用列表
    urls_str = config.get("wechat_ip.app_urls", "")
    app_urls = parse_app_urls(urls_str)
    if not app_urls:
        result["error"] = "未配置应用管理地址"
        return result

    # 5. 更新
    mode = config.get("wechat_ip.update_mode", "append")
    engine = config.get("wechat_ip.engine", "auto")
    headless = config.get("wechat_ip.headless", True)
    cache_dir = config.get("wechat_ip.cache_dir", "") or _default_cache_dir

    try:
        updater = WechatIPUpdater(headless=headless, cache_dir=cache_dir, engine=engine)
        results = updater.update_multiple(app_urls, ip, cookie, mode)
        ok, failed = build_update_result(results)
        result["updated"] = ok

        if ok:
            # 浏览器更新可能跑几分钟，收尾必须重读再写，不能 save() 整份旧快照
            config.update_many({"wechat_ip.last_ip": ip, "wechat_ip.last_fail_key": ""})
            _notify(notify_cb, "可信 IP 已更新", f"公网 IP 已变更为 {ip}", status="ok")
        else:
            _notify(notify_cb, "IP 更新部分失败", f"失败: {', '.join(failed[:3])}", status="failed")
    except BrowserError as e:
        result["error"] = str(e)
        _notify(notify_cb, "IP 更新失败", str(e), status="failed")
    except Exception as e:
        # Playwright/CloakBrowser 缺失或其它未预期异常也要变成可见结果与通知，
        # 不能只让后台线程 logger.exception 后静默结束。
        result["error"] = f"浏览器不可用或启动失败: {e}"
        logger.warning("wechat_ip run_check failed: %s", e, exc_info=True)
        _notify(notify_cb, "IP 更新失败", str(result["error"]), status="failed")

    return result


def _get_cookie(config: Any) -> Optional[str]:
    """获取 Cookie：CookieCloud > 手动导入。"""
    if config.get("wechat_ip.cookie_source", "") == "cookiecloud":
        url = config.get("wechat_ip.cookiecloud_url", "")
        key = config.get("wechat_ip.cookiecloud_key", "")
        pwd = config.get("wechat_ip.cookiecloud_password", "")
        if url and key:
            cookie = fetch_cookiecloud(url, key, pwd)
            if cookie:
                logger.info("CookieCloud: %s", mask_cookie(cookie))
                # 加密缓存到本地；密钥缺失时拒绝使用公开默认值
                secret = os.environ.get("WECHAT_IP_ENCRYPT_SECRET", "") or str(
                    config.get("wechat_ip.encrypt_secret", "") or ""
                )
                if not secret:
                    logger.warning("wechat_ip: encrypt secret missing, cookie not cached")
                    return cookie
                config.update("wechat_ip.encrypted_cookie", encrypt_cookie(cookie, secret))
                return cookie

    encrypted = config.get("wechat_ip.encrypted_cookie", "")
    if encrypted:
        secret = os.environ.get("WECHAT_IP_ENCRYPT_SECRET", "") or str(
            config.get("wechat_ip.encrypt_secret", "") or ""
        )
        if not secret:
            logger.warning("wechat_ip: encrypt secret missing, cannot decrypt cookie")
            return None
        try:
            return decrypt_cookie(encrypted, secret)
        # 本地 encrypted_cookie 解密时密钥不符、密文损坏或解码失败只 warning 返回 None；_get_cookie 不再回退手动来源，
        # run_check 本轮报“无法获取 Cookie”并通知失败。
        # 吞掉异常让调度线程不因缓存坏掉而退出，代价是同一 IP 只通知一次失败、并且要重新加密缓存或手动导入才能恢复；
        # 解密错误与缺 Cookie 同形。
        except Exception as e:
            logger.warning("Cookie 解密失败: %s", e)
    return None


def _notify(cb: Optional[Callable], title: str, body: str, status: str = "info") -> None:
    """安全调用通知回调，异常静默丢弃。

    `status` 是**机器可读**的结果标记（`ok` / `failed` / `info`）：级别由它判定，
    不再由标题里的中文（如"失败"二字）推断——后者会让文案一改就改变通知级别。
    """
    if cb:
        try:
            cb(title, body, status)
        except Exception as e:
            # 通知回调失败不影响检测结果，但必须可观测（原实现静默放过）
            logger.warning("wechat_ip notify callback failed: %s", e, exc_info=True)


def start(config: Any, interval: int = DEFAULT_INTERVAL, notify_cb: Optional[Callable] = None):
    """启动定时检测线程。"""
    global _check_thread, _stop
    if _check_thread and _check_thread.is_alive():
        return
    _stop.clear()

    def loop():
        """定时检测主循环：先立即执行一次，之后按间隔周期执行。"""
        logger.info("可信 IP 定时检测已启动 (间隔=%ds)", interval)
        try:
            run_check(config, notify_cb)
        # start 的线程目标 loop 先立即执行一次 run_check；首轮异常若不吞，线程会在进入 while 前退出，此后可信 IP
        # 再也不会自动更新。
        # 这里只 logger.exception 后继续按 interval 等待下一轮；代价是首轮失败没有结果字典/通知，
        # 只能从日志发现（run_check 内部已把多数错误转成结果通知，走到这里是意外异常）。
        except Exception:
            logger.exception("初始检测失败")  # i18n-allow: 内部运维日志
        while not _stop.wait(interval):
            try:
                run_check(config, notify_cb)
            # while 里的单轮 run_check 异常只 logger.exception，线程继续下一轮等待，不会因一轮错误退出定时更新。
            # 代价是这一轮没有返回结果/失败通知，用户可能以为 IP 仍正常，只能靠日志和下一次成功更新发现；
            # 与首轮异常的处理口径一致。
            except Exception:
                logger.exception("定时检测异常")  # i18n-allow: 内部运维日志

    _check_thread = threading.Thread(target=loop, daemon=True, name="wechat-ip")
    _check_thread.start()


def stop():
    """停止定时检测。"""
    _stop.set()
    global _check_thread
    if _check_thread:
        _check_thread.join(timeout=5)
        _check_thread = None
