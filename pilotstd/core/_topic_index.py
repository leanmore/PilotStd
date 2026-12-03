"""主题索引数据（聚合器专用）——**领域数据字典，非文案、勿 i18n**。

数据本体在 `topic_index_data.json`（数据与展示分离：Python 侧只做加载，不承载文案字面量）。

为什么不是文案：本表把「通知标题的渲染值」映射到**主题串**（`scan`/`download`/…），
用于聚合分组与托盘节流的「同主题」判定。它是**数据字典**，不是给用户看的文案：

- 表内的中文是 i18n 包中**真实标题**的取值（作为匹配契约），不是界面文案；
- 把它改成 i18n 键会让匹配退化为「先判语言再查表」，且三语需各维护一份关键词表
  （属数据结构变更，收益为负）；
- 因此本表按**数据字典**口径维护，不进 G-047 基线、也不做逐行豁免。

英文标题为何还有关键词兜底：i18n 契约表覆盖 `notification.*` 的真实标题；
`_LEGACY_TOPIC_KEYWORDS` 只作**跨语言兜底**（英文标题里出现 `backup`/`announce` 等词时
仍能归组），不承担主要判定。

**加载失败必须降级、不能抛异常**（2026-12-03，v0.258.0）：本模块被
`core/notification_aggregator.py` **模块级 import**，数据文件（onedir 下位于
`PilotStd/_internal/pilotstd/core/topic_index_data.json`）缺失/损坏/被杀软清理时，导入期
抛异常会连带设置页、托盘、主窗口整条启动链崩溃；主题分组退化为兜底只是聚合体验变差。
故任何加载失败 → 空表 + WARNING（含路径与异常类型），消费方（`_extract_topic`）对空表
有现成的关键词/兜底分支，行为安全。
"""

import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

_DATA_PATH = Path(__file__).with_name("topic_index_data.json")


def _load(path: Path | None = None) -> tuple[dict[str, str], tuple[tuple[str, tuple[str, ...]], ...]]:
    """读取数据文件；**任何**失败（缺失/损坏/结构不符）都退化为空表 + WARNING。

    Args:
        path: 数据文件路径；默认模块同目录的 `topic_index_data.json`（测试可注入）。

    Returns:
        `(topic_by_event, legacy_topic_keywords)`；失败时 `({}, ())`。
    """
    data_path = path or _DATA_PATH
    try:
        payload = json.loads(data_path.read_text(encoding="utf-8"))
        by_event: dict[str, str] = {str(k): str(v) for k, v in payload["topic_by_event"].items()}
        legacy: tuple[tuple[str, tuple[str, ...]], ...] = tuple(
            (str(topic), tuple(str(w) for w in words)) for topic, words in payload["legacy_topic_keywords"]
        )
    except Exception as exc:  # noqa: BLE001 — 兜底须覆盖 IO/JSON/结构三类失败
        # 内部诊断日志：排查打包缺文件用，非界面文案
        logger.warning(  # i18n-allow: 内部诊断日志
            "主题索引数据不可用，退化为空表（聚合主题分组落兜底）：path=%s error_type=%s error=%s",
            data_path,
            type(exc).__name__,
            exc,
            exc_info=True,
        )
        return {}, ()
    return by_event, legacy


_TOPIC_BY_EVENT, _LEGACY_TOPIC_KEYWORDS = _load()
