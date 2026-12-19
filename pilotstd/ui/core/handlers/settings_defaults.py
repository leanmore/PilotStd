# 模块：项目/界面/核心/处理器/设置默认值派生脚本
"""设置页默认值的派生层——唯一真相源是核心 `FACTORY_DEFAULTS`（Win P1-D，v0.269.0）。

## 背景

v0.268.0 之前 `settings_io_flow_engine.py` 手写 4 组 ``DEFAULT_*``，注释自称
"配置项唯一真相源"；但核心 ``pilotstd/core/config/defaults.py::FACTORY_DEFAULTS``
才是真正的出厂默认，二者 30 键全部重叠且已出现 **3 键值漂移**
（``storage.root_dir`` / ``storage.downloads_dir`` / ``scan.skip_folders``）。
设置页"缺键回填"会用 UI 的旧默认值写盘，**反向覆盖核心值**。

## 现口径

- 本模块只声明设置页关心的 **30 个配置键**（4 组，键集与旧 ``DEFAULT_*`` 完全一致，
  向后兼容），值一律从核心 ``FACTORY_DEFAULTS`` **深拷贝**派生；
- 禁止在本模块手写默认值字面量——核心改默认值时设置页自动跟随；
- 核心缺键 / 默认值类型异常 → **导入期显式失败**（不静默回退到手写值）；
- 可变值（list/dict）深拷贝，设置页侧的修改不会污染核心默认值。

## 边界

核心是出厂默认，设置页只做"缺键回填 + 类型校验"，不改变产品语义；UI 展示/占位文案
与核心语义的差异（如 ``storage.root_dir`` 占位符仍写"默认为当前用户文档目录"）
见 ``docs/onboarding/08-known-boundaries.md`` 的「设置默认值单源边界」，本批不改文案。
"""

from __future__ import annotations

import copy
from typing import Any

from ....core.config.defaults import FACTORY_DEFAULTS

# 设置页默认值键集：与旧 SettingsConfigIOEngine.DEFAULT_* 的 30 键一一对应。
# 分组只决定回填方法（serialize/deserialize_general 等）的作用域，不复制任何默认值。
DEFAULT_KEYS: dict[str, tuple[str, ...]] = {
    "general": (
        "appearance.language",
        "appearance.skip_welcome",
        "appearance.hyphen_style",
        "appearance.column_visibility",
    ),
    "appearance": (
        "appearance.theme",
        "appearance.icon_theme",
    ),
    "library": (
        "storage.root_dir",
        "storage.expire_folder",
        "storage.downloads_dir",
        "organize.auto_clean_source",
        "storage.mirror_skipped_dirs",
        "storage.mirror_fallback",
        "watchdog.enabled",
        "file.clear_readonly",
        "scan.skip_folders",
        "scan.extensions",
        "scan.exclude_patterns",
    ),
    "advanced": (
        "network.proxy",
        "network.ua_rotation",
        "announcement.enabled",
        "announcement.since_date",
        "query.use_cache",
        "query.use_announcement_match",
        "query.announcement_url",
        "query.announcement_api_key",
        "ocr.baidu_api_key",
        "ocr.baidu_secret_key",
        "ocr.tencent_secret_id",
        "ocr.tencent_secret_key",
        "ocr.aliyun_access_key_id",
        "ocr.aliyun_access_key_secret",
    ),
}

# 30 键扁平集合（跨组去重后仍为 30；供单源/漂移测试与文档引用）
UI_DEFAULT_KEYS: tuple[str, ...] = tuple(key for keys in DEFAULT_KEYS.values() for key in keys)

# JSON 配置值可承载的类型（bool 是 int 子类，用 isinstance 判定即可：类型保持由派生结果承担）
_SUPPORTED_TYPES: tuple[type, ...] = (str, int, float, bool, list, dict)


def derive_group_defaults(group: str, keys: tuple[str, ...]) -> dict[str, Any]:
    """从核心 ``FACTORY_DEFAULTS`` 派生一组设置页默认值（深拷贝）。

    Parameters
    ----------
    group:
        分组名（``general`` / ``appearance`` / ``library`` / ``advanced``），仅用于报错定位。
    keys:
        该组的配置键元组（完整点分键，如 ``storage.root_dir``）。

    Returns
    -------
    dict[str, Any]
        键序与 ``keys`` 一致的新字典；可变默认值深拷贝，调用方修改不影响核心。

    Raises
    ------
    KeyError
        核心 ``FACTORY_DEFAULTS`` 缺任一键（**显式失败**，绝不回退到手写值）。
    TypeError
        默认值不是 JSON 配置可承载的类型（捕获核心默认值被写成对象/元组等异常）。
    ValueError
        同组键重复声明（重复会让同一配置项出现两套回填入口）。
    """
    if len(keys) != len(set(keys)):
        raise ValueError(f"duplicate default keys declared in group {group!r}")

    missing = [key for key in keys if key not in FACTORY_DEFAULTS]
    if missing:
        raise KeyError(f"FACTORY_DEFAULTS missing keys for group {group!r}: {missing}")

    derived: dict[str, Any] = {}
    for key in keys:
        value = FACTORY_DEFAULTS[key]
        if value is not None and not isinstance(value, _SUPPORTED_TYPES):
            raise TypeError(
                f"FACTORY_DEFAULTS[{key!r}] has unsupported type {type(value).__name__}; "
                "settings defaults must be JSON-serializable"
            )
        derived[key] = copy.deepcopy(value)
    return derived


# 导入期自检：30 键跨组不得重复（重复 = 同一配置项两个回填入口，必然漂移）
if len(UI_DEFAULT_KEYS) != len(set(UI_DEFAULT_KEYS)):
    raise ValueError("duplicate keys declared across settings default groups")
