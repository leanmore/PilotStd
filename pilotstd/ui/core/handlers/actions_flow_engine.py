# 模块：项目//核心/处理器/__引擎脚本
"""ActionsFlowEngine — 动作处理相关的纯逻辑层（无 Qt 依赖）。"""

from __future__ import annotations

import time as _time

# ── 常量 ──────────────────────────────────────────────────
_TOOLBAR_BUTTON_KEYS = (
    "btn_select",
    "btn_query",
    "btn_download",
    "btn_normalize",
    "btn_save",
    "btn_auto",
    "btn_announce",
    "btn_pause",
)

# 检查更新后 24 小时内再点只提示“已是最新”，不再请求更新接口。
# 取 24 小时以及防频繁请求/重复弹窗的动机待作者确认；时间戳在请求前就写入，所以检查失败也占满窗口、要等过期才能再试。
_THROTTLE_SECONDS = 86400  # 24 小时


class ActionsFlowEngine:
    """动作处理相关的纯逻辑层。"""

    # ═══════════════════════════════════════════════════════════ 分隔
    # 常量
    # ═══════════════════════════════════════════════════════════ 分隔

    @staticmethod
    def get_toolbar_button_keys() -> tuple[str, ...]:
        """返回工具栏所有操作按钮的键名列表。"""
        return _TOOLBAR_BUTTON_KEYS

    # ═══════════════════════════════════════════════════════════ 分隔
    # 版本/更新
    # ═══════════════════════════════════════════════════════════ 分隔

    @staticmethod
    def is_update_throttled(last_check_ts: float | int) -> bool:
        """检查是否在 24h 节流窗口内。返回 True 表示应跳过检查。"""
        if not isinstance(last_check_ts, (int, float)):
            return False
        return _time.time() - last_check_ts < _THROTTLE_SECONDS

    @staticmethod
    def is_frozen() -> bool:
        """判断当前是否为 PyInstaller 打包后的 exe 运行模式。"""
        import sys

        return bool(getattr(sys, "frozen", False))
