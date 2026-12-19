# 模块：项目//核心/处理器/持久化__引擎脚本
"""PersistenceFlowEngine — 持久化数据序列化/反序列化纯逻辑层（零 Qt 依赖）。

所有方法输入/输出均为 Python 原生类型（dict、list、int、str、bytes），
不依赖任何 Qt 控件、对话框或信号。
"""

from __future__ import annotations

import base64
import logging
from typing import Any

logger = logging.getLogger(__name__)


class PersistenceFlowEngine:
    """持久化相关数据的序列化与反序列化纯逻辑。"""

    # ═══════════════════════════════════════════════════════════════ 分隔
    # 窗口几何
    # ═══════════════════════════════════════════════════════════════ 分隔

    @staticmethod
    def serialize_window_geometry(x: int, y: int, width: int, height: int) -> dict[str, int]:
        """将窗口坐标和尺寸序列化为 dict。"""
        return {"x": x, "y": y, "width": width, "height": height}

    @staticmethod
    def deserialize_window_geometry(data: Any, default: dict[str, int]) -> dict[str, int]:
        """从 dict 反序列化窗口几何；数据无效时返回 default。"""
        if not isinstance(data, dict):
            return default
        required = ("x", "y", "width", "height")
        if not all(k in data for k in required):
            return default
        try:
            return {k: int(data[k]) for k in required}
        except (ValueError, TypeError):
            return default

    @staticmethod
    def clamp_window_geometry(
        geometry: dict[str, int],
        available: dict[str, int],
    ) -> dict[str, int]:
        """把窗口几何 clamp 到可用屏幕区域：先收尺寸，再保证完整落在区域内。"""
        width = min(int(geometry["width"]), int(available["width"]))
        height = min(int(geometry["height"]), int(available["height"]))
        max_x = int(available["x"]) + int(available["width"]) - width
        max_y = int(available["y"]) + int(available["height"]) - height
        x = max(int(available["x"]), min(int(geometry["x"]), max_x))
        y = max(int(available["y"]), min(int(geometry["y"]), max_y))
        return {"x": x, "y": y, "width": width, "height": height}

    @staticmethod
    def clamp_window_geometry_to_frame(
        frame: dict[str, int],
        geometry: dict[str, int],
        available: dict[str, int],
    ) -> dict[str, int]:
        """按实际外框（frameGeometry）边距求 client geometry，使外框完整落在可用区。

        Windows 的标题栏/边框在 client geometry 之外：只 clamp client 会让 y 变负、
        right/bottom 越界。先保留 frame→geometry 的四边距，再按外框收尺寸/位置，
        最后减去边距换算回 setGeometry 所需的 client 几何。
        """
        fx, fy = int(frame["x"]), int(frame["y"])
        fw, fh = int(frame["width"]), int(frame["height"])
        gx, gy = int(geometry["x"]), int(geometry["y"])
        gw, gh = int(geometry["width"]), int(geometry["height"])
        ax, ay = int(available["x"]), int(available["y"])
        aw, ah = int(available["width"]), int(available["height"])
        left = max(0, gx - fx)
        top = max(0, gy - fy)
        right = max(0, (fx + fw) - (gx + gw))
        bottom = max(0, (fy + fh) - (gy + gh))
        target_fw = min(max(1, fw), max(1, aw))
        target_fh = min(max(1, fh), max(1, ah))
        client_w = max(1, target_fw - left - right)
        client_h = max(1, target_fh - top - bottom)
        actual_fw = client_w + left + right
        actual_fh = client_h + top + bottom
        max_x = ax + aw - actual_fw
        max_y = ay + ah - actual_fh
        target_fx = max(ax, min(fx, max_x))
        target_fy = max(ay, min(fy, max_y))
        return {
            "x": target_fx + left,
            "y": target_fy + top,
            "width": client_w,
            "height": client_h,
        }

    # ═══════════════════════════════════════════════════════════════ 分隔
    # 分栏尺寸
    # ═══════════════════════════════════════════════════════════════ 分隔

    @staticmethod
    def serialize_splitter_sizes(sizes: list[int]) -> list[int]:
        """序列化分栏尺寸列表。"""
        return list(sizes)

    @staticmethod
    def deserialize_splitter_sizes(data: Any, default: list[int]) -> list[int]:
        """反序列化分栏尺寸；数据无效时返回 default。"""
        if isinstance(data, list) and all(isinstance(v, int) for v in data):
            return list(data)
        return list(default)

    # ═══════════════════════════════════════════════════════════════ 分隔
    # 列宽
    # ═══════════════════════════════════════════════════════════════ 分隔

    @staticmethod
    def serialize_column_widths(widths: list[int]) -> list[int]:
        """序列化列宽列表。"""
        return list(widths)

    @staticmethod
    def deserialize_column_widths(data: Any, col_count: int, default: int) -> list[int]:
        """反序列化列宽；数据无效或长度不匹配时返回 [default] * col_count。"""
        if isinstance(data, list) and all(isinstance(v, int) for v in data) and len(data) == col_count:
            return list(data)
        return [default] * col_count

    # ═══════════════════════════════════════════════════════════════ 分隔
    # 表头状态
    # ═══════════════════════════════════════════════════════════════ 分隔

    @staticmethod
    def serialize_header_state(state: bytes) -> str:
        """将表头状态 bytes 编码为 Base64 字符串。"""
        return base64.b64encode(state).decode("ascii")

    @staticmethod
    def deserialize_header_state(data: Any) -> bytes:
        """从 Base64 字符串解码表头状态；解码失败返回 b""。"""
        if not isinstance(data, str):
            return b""
        try:
            return base64.b64decode(data, validate=True)
        except Exception:
            logger.debug("表头状态 Base64 解码失败，返回空 bytes", exc_info=True)
            return b""
