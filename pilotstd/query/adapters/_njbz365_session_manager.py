# 模块：项目/查询/适配器/_365__管理器脚本
# 365会话管理与请求签名—原_365，现为独立类
# 分隔
# 会话管理流程（3 步）：
# 1.首页→获取+令牌
# 2.输入输出→获取_+
# 3.搜索→带签名（/过期时自动刷新）
# 分隔
# 签名算法：过滤空值→排序→拼接→拼接私钥→5大写
# 重试策略：指数退避（2^秒），最多3次

import base64
import hashlib
import logging
import re
import time
from typing import Any, Dict, Optional, cast

import requests

logger = logging.getLogger(__name__)

def _get_base_api() -> str:
    """从配置中心读取 njbz365 查询端点，未配置时回退硬编码默认值。"""
    from ..site_config import get_site_config

    config = get_site_config("njbz365")
    if config and config.search_url:
        return config.search_url
    return "https://www.njbz365.cn/apis"


HOME_URL = "https://www.njbz365.cn/"

# 算法签名私钥
_PRIVATE_KEY_B64 = "OlFnZH0rZFIyZmExRkZiV1tzQU8+LWQ6Si9QSEdxU1M="
_PRIVATE_KEY = base64.b64decode(_PRIVATE_KEY_B64).decode()


class Njz365SessionManager:
    """njbz365 会话管理、CSRF 刷新、请求签名与重试逻辑。

    原 _Njbz365SessionMixin，现为独立类（组合注入到 Njbz365Adapter）。
    """

    def __init__(self, session: requests.Session):
        self._session = session
        self._initialized = False
        self._jwt = ""
        self._csrf_token = ""
        self._session_val = ""

    def _ensure_session(self, force_refresh: bool = False) -> None:
        """确保有有效的访客 JWT。force_refresh 时强制重新获取。"""
        if self._initialized:
            return

        if force_refresh or not self._jwt:
            self._refresh_token()

        self._initialized = True

    def _refresh_token(self) -> None:
        """通过 login_status_refresh 接口获取访客 JWT token。

        旧机制（已失效）：GET 首页 → Set-Cookie 的 token 字段包含 JWT。
        新机制：POST login_status_refresh → 响应 JSON 的 "token" 字段包含 JWT。
        """
        url = f"{_get_base_api()}/user_center/user/login_status_refresh"
        params: dict[str, Any] = {
            "org_id": "", "api": "gbtitle_gl", "time_str": str(int(time.time() * 1000)),
            "fws_source": "nj_std", "check_login_device": "", "c_s": "pc",
            "is_web": "1", "source": "gbtitle_gl", "token2": "", "_router_": "website/index", "token": "",
        }
        params["sign"] = self._compute_sign(params)
        try:
            resp = self._session.post(url, json=params, timeout=30)
            data = resp.json()
            if data.get("code") == "0":
                self._jwt = data.get("token", "")
            else:
                logger.warning("njbz365 token 获取失败: code=%s msg=%s", data.get("code"), data.get("msg"))
        # 取 token 的网络异常或 JSON 解析异常只记 error 不抛：_ensure_session 仍会把会话置为已初始化，
        # 后续请求带着空或旧的 _jwt 走查询/重试分支。
        # 这样初始化不因站点抖动中断，但后续可能被站点以鉴权失败拒绝，调用方只看到查不到；排障要先看这条 error
        # 以区分网络抖动与凭证/响应改版。
        except (requests.RequestException, ValueError) as e:
            logger.error("njbz365 token 获取异常: %s", e)

    def _refresh_csrf(self) -> None:
        """通过 OPTIONS 请求获取 csrf_token，失败时重试 3 次。"""
        for attempt in range(3):
            try:
                resp = self._session.options(
                    f"{_get_base_api()}/std_base/web/jg_sel_standardcode",
                    timeout=15,
                )
                cookies = resp.headers.get("Set-Cookie", "")
                m = re.search(r"csrf_token=([^;]+)", cookies)
                if m:
                    self._csrf_token = m.group(1)
                m2 = re.search(r"session=([^;]+)", cookies)
                if m2:
                    self._session_val = m2.group(1)
                if self._csrf_token:
                    self._session.cookies.set("csrf_token", self._csrf_token, domain=".njbz365.cn")
                if self._session_val:
                    self._session.cookies.set("session", self._session_val, domain=".njbz365.cn")
                return
            # OPTIONS 取 csrf_token/session 只在 requests 请求异常时重试，总共 3 次、前两次失败后等 1s/2s；第 3
            # 次失败只 warning 并保留旧或空令牌继续。
            # 这给站点抖动恢复窗口，但全失败后后续需要该令牌的请求可能失败；3 次与退避值依据待作者确认。
            except requests.RequestException as e:
                if attempt < 2:
                    wait = 2**attempt
                    logger.warning("获取 csrf_token 失败（%d/3），%ds后重试: %s", attempt + 1, wait, e)
                    time.sleep(wait)
                else:
                    logger.warning("获取 csrf_token 最终失败: %s", e)

    def _retry_request(
        self,
        method: str,
        url: str,
        max_retries: int = 3,
        timeout: int = 30,
        err_msg: str = "",
        **kwargs: Any,
    ) -> Optional[requests.Response]:
        """发送 HTTP 请求（使用实例 session），网络超时/连接失败时指数退避重试。"""
        last_exc = None
        for attempt in range(max_retries):
            try:
                resp = self._session.request(method, url, timeout=timeout, **kwargs)
                resp.raise_for_status()
                return resp
            # 只对超时/连接失败这类瞬时网络故障重试：总共最多尝试 max_retries（默认 3）次，前两次失败后按 2^attempt 等
            # 1s、2s；HTTP 状态等其它请求异常交给下面分支立即返回 None。
            # 重试给抖动恢复机会，但末次仍失败只记 error 返回 None，调用方拿不到异常；注意“尝试 3 次”不是失败后再重试 3
            # 次。
            except (requests.Timeout, requests.ConnectionError) as e:
                last_exc = e
                if attempt < max_retries - 1:
                    wait = 2**attempt
                    logger.warning("%s失败（%d/%d），%ds后重试: %s", err_msg, attempt + 1, max_retries, wait, e)
                    time.sleep(wait)
            # 超时/连接失败之外的 RequestException（如 raise_for_status 抛出的 4xx/5xx HTTPError）不重试，记 error
            # 后直接返回 None。
            # 这类失败重发同一请求通常无益，省去退避时间并交给上层按请求失败处理；代价是 5xx
            # 这类可能暂时的状态错误也没有重试，返回 None 与重试耗尽同形，排障看 error。
            except requests.RequestException as e:
                logger.error("%s请求异常: %s", err_msg, e)
                return None
        logger.error("%s最终失败（已重试%d次）: %s", err_msg, max_retries, last_exc)
        return None

    @staticmethod
    def _compute_sign(params: Dict[str, str]) -> str:
        """计算请求签名：过滤空值 → key 排序 → 拼接 → MD5 大写。"""
        non_empty = {k: v for k, v in params.items() if v != "" and v is not None and k != "json_data"}
        sorted_keys = sorted(non_empty.keys())
        raw = "&".join(f"{k}={non_empty[k]}" for k in sorted_keys)
        raw += "&key=" + _PRIVATE_KEY
        return hashlib.md5(raw.encode()).hexdigest().upper()  # nosec B324 站点签名协议要求 MD5

    def _build_base_params(self, keyword: str) -> Dict[str, str]:
        """构造基础请求参数（含所有必需的空值字段）。"""
        return {
            "api": "gbtitle_gl",
            "time_str": str(int(time.time() * 1000)),
            "token": self._jwt,
            "gjz": keyword,
            "bzzt": "现行,未生效,废止",
            "fllb_new": "G,C,T,D,N",
            "check_web": "T",
            "is_web": "1",
            "c_s": "pc",
            "source": "gbtitle_gl",
            "fws_source": "nj_std",
            "isNew": "T",
            "reqType": "1",
            "sort_type": "0",
            "key_word_choose": "9",
            "medkey_word_choose": "3,4,6",
            "is_hot": "F",
            "gjz_whole": "F",
            "gjz_list": "[]",
            "_router_": "website/standard",
            "page": "1",
            "limit": "10",
            "org_id": "",
            "check_login_device": "",
            "ptly": "",
            "org_gid": "",
            "user_type": "",
            "fllb": "",
            "code_kind": "",
            "has_pdf": "",
            "is_atlas": "",
            "is_czb": "",
            "dw_gk": "",
            "cyfl": "",
            "pdf_content": "",
            "bzxh": "",
            "bzmc": "",
            "enmc": "",
            "sxq_zbfl": "",
            "sxq_ics": "",
            "sxq_dw_gk": "",
            "sxq_fllb": "",
            "sxq_bzzz": "",
            "is_ewm": "",
            "is_chapter": "",
            "hylb_new": "",
            "ndh": "",
            "bzzz": "",
            "zbfl": "",
            "ics": "",
            "qcr": "",
            "dw_qc": "",
            "origin": "",
            "and_gjz_list": "",
            "fbrq_jsrq": "",
            "fbrq_ksrq": "",
            "ssrq_ksrq": "",
            "ssrq_jsrq": "",
            "fzrq_ksrq": "",
            "fzrq_jsrq": "",
            "result_gjz": "",
        }

    def _do_request(self, search_term: str) -> Optional[dict[str, Any]]:
        """发起搜索请求，token/CSRF 过期时自动刷新并重试。"""
        self._ensure_session()

        url = f"{_get_base_api()}/std_base/web/jg_sel_standardcode"
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/plain, */*",
            "Referer": f"https://www.njbz365.cn/standard?gjz={search_term}",
            "Origin": "https://www.njbz365.cn",
        }

        for attempt in range(3):
            params: dict[str, Any] = self._build_base_params(search_term)
            params["sign"] = self._compute_sign(params)

            try:
                resp = self._session.post(url, json=params, headers=headers, timeout=30)
                data = resp.json()
            # 会话搜索 POST/解析只对超时/连接失败退避重试：最多尝试 3 次，前两次失败后等 1s、2s；JSON 解析失败和其它
            # RequestException 在下面直接返回 None。
            # 这样瞬时网络抖动不立刻放弃，全失败时记 error 返回 None，由调用方按本次查询失败处理；业务码 1001 等 token
            # 过期另走下面的刷新重试分支。
            except (requests.Timeout, requests.ConnectionError) as e:
                if attempt < 2:
                    wait = 2**attempt
                    logger.warning("njbz365 会话请求超时/连接失败（%d/3），%ds后重试: %s", attempt + 1, wait, e)
                    time.sleep(wait)
                    continue
                # i18n-allow: 内部运维日志
                logger.error("njbz365 会话请求最终失败: %s", e)
                return None
            # 超时/连接失败之外的 RequestException（如响应读到一半断开、重定向/URL 错误）记 error 后直接返回 None，
            # 不消耗后两次尝试。
            # 非瞬时故障立即交给上层当查询失败，省去空转，代价是偶发错误少一次恢复机会；这里没有 raise_for_status，HTTP
            # 4xx/5xx 响应走正常业务码/数据分支，不靠这条重试。
            except requests.RequestException as e:
                # i18n-allow: 内部运维日志
                logger.error("njbz365 会话请求失败: %s", e)
                return None
            except ValueError as e:
                # 原为「无日志 `return None`」：与上面两个分支口径不一致，站点改版会完全不可见。
                # i18n-allow: 内部运维日志
                logger.error("njbz365 会话响应 JSON 解析失败: %s", e)
                return None

            if data.get("code") == "0":
                return cast("dict[str, Any] | None", data)

            if data.get("code") == "1001" and attempt < 2:
                logger.info("njbz365 token 过期，刷新重试")
                self._initialized = False
                self._ensure_session(force_refresh=True)
                continue

            if data.get("code") in ("1002", "1003") and attempt < 2:
                logger.info("njbz365 返回 %s，按 token 刷新重试", data.get("code"))
                self._initialized = False
                self._ensure_session(force_refresh=True)
                continue

            logger.warning("njbz365 返回错误 code=%s: %s", data.get("code", "?"), data.get("msg", ""))
            return None

        return None


# 保留旧模块_合并请求_导出兼容
_PRIVATE_KEY = _PRIVATE_KEY
