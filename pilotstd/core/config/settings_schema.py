# 模块：项目/核心/配置/_表结构脚本
"""配置 Schema 注册表 —— 单一数据源（SSOT）。

所有可配置项的元数据集中定义于此。
前端可请求 GET /api/settings/schema 获取完整 schema，按 tab 分组动态渲染表单。
新增配置项只需在 SCHEMA 中加一条记录，无需修改前后端任何其他文件。
"""

from dataclasses import dataclass, field
from typing import Any

from .settings_schema_llm import build_llm_schema

# 控件类型：前端根据此字段选择渲染的用户界面组件
# 归属口径：server=仅服务端读取；client=仅 Win 客户端读取；both=两端都读取。
# Web 表单只渲染 server/both；client 项放 CLIENT_SCHEMA，不能回到 Web 表单。
# 新增设置必须同时声明 scope 与 consumer（谁消费），由归属门禁测试校验。
# 死项不留在 SCHEMA/CLIENT_SCHEMA；若两端都无运行期读取点，应删除并记审计。
# 说明：设置页自己的 GET/PUT 读写不算运行期消费点。
FIELD_INPUT = "input"  # <input> 文本框
FIELD_PASSWORD = "password"  # <input type="password">
FIELD_SELECT = "select"  # <select> 下拉（options 必填）
FIELD_TOGGLE = "toggle"  # 开关组件
FIELD_NUMBER = "number"  # <input type="number">
FIELD_TAGS = "tags"  # 逗号分隔标签输入
FIELD_TIME = "time"  # 时间选择器
FIELD_CRON = "cron"  # cron 表达式输入


@dataclass
class SettingDef:
    """单个配置项的元数据。"""

    # scope/consumer 为必填字段：缺字段会在模块加载时报错，避免静默漏标归属。
    key: str  # 配置键名（如 "storage.root_dir"）
    tab: str  # 所属 Tab（"storage"/"network"/"query"/"scan"/"ui"/"ocr"）
    scope: str  # 消费归属：server / client / both
    consumer: str  # 谁消费（一句可核对说明）
    field_type: str = FIELD_INPUT  # 控件类型
    default: Any = ""  # 默认值
    placeholder: str = ""  # 占位提示
    options: list[dict[str, Any]] = field(default_factory=list)  # SELECT 的选项
    help_text: str = ""  # 辅助说明
    required: bool = False  # 是否必填


# ──完整配置──

SCHEMA: list[SettingDef] = [
    SettingDef(
        key="storage.root_dir",
        tab="storage",
        scope="both",
        consumer="服务端配置/文件定位与 Win 设置页读取",  # i18n-allow: schema 元数据
        field_type=FIELD_INPUT,
        default="",
        placeholder="~/标准",
        help_text="标准文件的本地存储根目录",
    ),
    SettingDef(
        key="storage.expire_folder",
        tab="storage",
        scope="both",
        consumer="服务端归档/有效性检查与 Win 设置页读取",  # i18n-allow: schema 元数据
        field_type=FIELD_INPUT,
        default="过期作废",
        placeholder="过期作废",
        help_text="过期标准的归档文件夹名",
    ),
    SettingDef(
        key="organize.auto_clean_source",
        tab="storage",
        scope="both",
        consumer="服务端归档清理与 Win 设置页读取",  # i18n-allow: schema 元数据
        field_type=FIELD_TOGGLE,
        default=False,
        help_text="归档后自动清理源文件",
    ),
    SettingDef(
        key="tasks.auto_scan_enabled",
        tab="tasks",
        scope="server",
        consumer="Docker 调度器 auto_scan 任务开关",  # i18n-allow: schema 元数据
        field_type=FIELD_TOGGLE,
        default=False,
        help_text="定时自动扫描标准库目录，解析文件名中的标准号",
    ),
    SettingDef(
        key="tasks.auto_scan_cron",
        tab="tasks",
        scope="server",
        consumer="Docker 调度器 auto_scan cron",  # i18n-allow: schema 元数据
        field_type=FIELD_CRON,
        default="0 3 * * *",
        placeholder="0 3 * * *",
        help_text="定时扫描的 cron 表达式",
    ),
    SettingDef(
        key="query.query_interval",
        tab="query",
        scope="server",
        consumer="服务端查询引擎请求间隔",  # i18n-allow: schema 元数据
        field_type=FIELD_NUMBER,
        default=[0.5, 1.5],
        help_text="查询请求间隔范围（秒），输入最小值，最大值保持不变",
    ),
    SettingDef(
        key="query.use_cache",
        tab="query",
        scope="both",
        consumer="服务端查询缓存与 Win 设置页读取",  # i18n-allow: schema 元数据
        field_type=FIELD_TOGGLE,
        default=True,
        help_text="启用查询结果缓存，减少重复请求",
    ),
    SettingDef(
        key="scan.skip_folders",
        tab="scan",
        scope="both",
        consumer="服务端扫描忽略目录与 Win 设置页读取",  # i18n-allow: schema 元数据
        field_type=FIELD_TAGS,
        default=[],
        placeholder="过期作废",
        help_text="扫描时跳过的文件夹名，逗号分隔",
    ),
    SettingDef(
        key="scan.extensions",
        tab="scan",
        scope="both",
        consumer="服务端扫描扩展名与 Win 设置页读取",  # i18n-allow: schema 元数据
        field_type=FIELD_TAGS,
        default=[".pdf", ".doc", ".docx", ".txt"],
        placeholder=".pdf, .doc, .docx",
        help_text="扫描时关注的文件扩展名，逗号分隔",
    ),
    SettingDef(
        key="scan.exclude_patterns",
        tab="scan",
        scope="both",
        consumer="服务端扫描排除词与 Win 设置页读取",  # i18n-allow: schema 元数据
        field_type=FIELD_TAGS,
        default=[],
        placeholder="~$",
        help_text="文件名包含这些关键词时跳过扫描",
    ),
    SettingDef(
        key="appearance.login_bg",
        tab="ui",
        scope="server",
        consumer="服务端登录页背景接口",  # i18n-allow: schema 元数据
        field_type=FIELD_INPUT,
        default="",
        placeholder="https://... 或留空使用默认",
        help_text="登录页背景图 URL 或上传图片",
    ),
    SettingDef(
        key="tasks.auto_announce_enabled",
        tab="tasks",
        scope="server",
        consumer="Docker 调度器 auto_announce 任务开关",  # i18n-allow: schema 元数据
        field_type=FIELD_TOGGLE,
        default=False,
        help_text="定时自动检查标准公告更新",
    ),
    SettingDef(
        key="tasks.auto_announce_cron",
        tab="tasks",
        scope="server",
        consumer="Docker 调度器 auto_announce cron",  # i18n-allow: schema 元数据
        field_type=FIELD_CRON,
        default="0 1 * * *",
        placeholder="0 1 * * *",
        help_text="定时公告检查的 cron 表达式",
    ),
    SettingDef(
        key="tasks.date_reminder_enabled",
        tab="tasks",
        scope="server",
        consumer="Docker 调度器 date_reminder 任务开关",  # i18n-allow: schema 元数据
        field_type=FIELD_TOGGLE,
        default=False,
        help_text="标准实施日期到期提醒（30/15/7/0天前推送）",
    ),
    SettingDef(
        key="tasks.date_reminder_cron",
        tab="tasks",
        scope="server",
        consumer="Docker 调度器 date_reminder cron",  # i18n-allow: schema 元数据
        field_type=FIELD_CRON,
        default="0 2 * * *",
        placeholder="0 2 * * *",
        help_text="日期提醒的 cron 表达式",
    ),
    SettingDef(
        key="tasks.auto_health_check_enabled",
        tab="tasks",
        scope="server",
        consumer="Docker 调度器 auto_health_check 任务开关",  # i18n-allow: schema 元数据
        field_type=FIELD_TOGGLE,
        default=True,
        help_text="定时对查询/公告适配器做轻量级健康检查",
    ),
    SettingDef(
        key="tasks.auto_health_check_cron",
        tab="tasks",
        scope="server",
        consumer="Docker 调度器 auto_health_check cron",  # i18n-allow: schema 元数据
        field_type=FIELD_CRON,
        default="0 * * * *",
        placeholder="0 * * * *",
        help_text="健康检查的 cron 表达式",
    ),
    SettingDef(
        key="tasks.auto_archive_retry_enabled",
        tab="tasks",
        scope="server",
        consumer="Docker 调度器 auto_archive_retry 任务开关",  # i18n-allow: schema 元数据
        field_type=FIELD_TOGGLE,
        default=True,
        help_text="收藏到期后自动下载到 inbox（收藏→下载链路唯一入口，禁用即链路停摆）",
    ),
    SettingDef(
        key="tasks.auto_archive_retry_cron",
        tab="tasks",
        scope="server",
        consumer="Docker 调度器 auto_archive_retry cron",  # i18n-allow: schema 元数据
        field_type=FIELD_CRON,
        default="0 4 * * *",
        placeholder="0 4 * * *",
        help_text="收藏下载的 cron 表达式",
    ),
    SettingDef(
        key="ocr.provider",
        tab="ocr",
        scope="both",
        consumer="服务端 OCR 选择与 Win 设置页读取",  # i18n-allow: schema 元数据
        field_type=FIELD_SELECT,
        default="",
        options=[
            {"label": "云端优先", "value": ""},  # i18n-allow: 设置项展示文案
            {"label": "本地（CPU）优先", "value": "local"},  # i18n-allow: 设置项展示文案
        ],
        help_text="云端优先：先云后本地；本地优先：先本地后云端；均自动回退",  # i18n-allow: 设置项帮助文案
    ),
    SettingDef(
        key="ocr.baidu_api_key",
        tab="ocr",
        scope="both",
        consumer="服务端 OCR 凭据与 Win 设置页读取",  # i18n-allow: schema 元数据
        field_type=FIELD_PASSWORD,
        default="",
        placeholder="百度云 API Key",
        help_text="百度云 OCR API Key（有免费额度）",
    ),
    SettingDef(
        key="ocr.baidu_secret_key",
        tab="ocr",
        scope="both",
        consumer="服务端 OCR 凭据与 Win 设置页读取",  # i18n-allow: schema 元数据
        field_type=FIELD_PASSWORD,
        default="",
        placeholder="百度云 Secret Key",
        help_text="百度云 OCR Secret Key",
    ),
    SettingDef(
        key="ocr.tencent_secret_id",
        tab="ocr",
        scope="both",
        consumer="服务端 OCR 凭据与 Win 设置页读取",  # i18n-allow: schema 元数据
        field_type=FIELD_PASSWORD,
        default="",
        placeholder="腾讯云 Secret ID",
        help_text="腾讯云 OCR Secret ID（有免费额度）",
    ),
    SettingDef(
        key="ocr.tencent_secret_key",
        tab="ocr",
        scope="both",
        consumer="服务端 OCR 凭据与 Win 设置页读取",  # i18n-allow: schema 元数据
        field_type=FIELD_PASSWORD,
        default="",
        placeholder="腾讯云 Secret Key",
        help_text="腾讯云 OCR Secret Key",
    ),
    SettingDef(
        key="ocr.aliyun_access_key_id",
        tab="ocr",
        scope="both",
        consumer="服务端 OCR 凭据与 Win 设置页读取",  # i18n-allow: schema 元数据
        field_type=FIELD_PASSWORD,
        default="",
        placeholder="阿里云 Access Key ID",
        help_text="阿里云 OCR Access Key ID（应急备用）",
    ),
    SettingDef(
        key="ocr.aliyun_access_key_secret",
        tab="ocr",
        scope="both",
        consumer="服务端 OCR 凭据与 Win 设置页读取",  # i18n-allow: schema 元数据
        field_type=FIELD_PASSWORD,
        default="",
        placeholder="阿里云 Access Key Secret",
        help_text="阿里云 OCR Access Key Secret",
    ),
    # ──存储──
    # ──网络──
    # ──查询──
    SettingDef(
        key="query.use_announcement_match",
        tab="query",
        scope="both",
        # i18n-allow: schema 元数据
        consumer="服务端查询优先本地公告缓存与 Win 设置页读取；Win 冻结 exe 保留对端 HTTP 缓存",
        field_type=FIELD_TOGGLE,
        default=False,
        # i18n-allow: schema 元数据
        help_text="优先使用公告缓存（Web 直接读本地库；Win 由 query.announcement_url/api_key 指向对端）",
    ),
    # ──扫描──
    # ──界面──
    # 说明：──文字识别──
]
SCHEMA.extend(build_llm_schema(SettingDef, FIELD_INPUT, FIELD_SELECT, FIELD_PASSWORD, FIELD_NUMBER, FIELD_TOGGLE))

CLIENT_SCHEMA: list[SettingDef] = [
    SettingDef(
        key="file.clear_readonly",
        tab="storage",
        scope="client",
        consumer="Win 客户端清理处理器 ensure_clear_readonly",  # i18n-allow: schema 元数据
        field_type=FIELD_TOGGLE,
        default=True,
        help_text="自动清理文件的只读属性",
    ),
    SettingDef(
        key="query.announcement_api_key",
        tab="query",
        scope="client",
        consumer="Win 冻结客户端查询子系统（对端公告缓存 HTTP）",  # i18n-allow: schema 元数据
        field_type=FIELD_PASSWORD,
        default="",
        placeholder="API Key",
        help_text="对端公告缓存 API 密钥；留空表示未启用该通道，留空保存不会清除已存值",  # i18n-allow: 设置项帮助文案
    ),
]


def get_schema() -> list[dict[str, Any]]:
    """返回 schema 的 JSON 可序列化形式。"""
    return [
        {
            "key": s.key,
            "tab": s.tab,
            "scope": s.scope,
            "consumer": s.consumer,
            "field_type": s.field_type,
            "default": s.default,
            "placeholder": s.placeholder,
            "options": s.options,
            "help_text": s.help_text,
            "required": s.required,
        }
        for s in SCHEMA
    ]


def get_client_schema() -> list[dict[str, Any]]:
    """返回客户端专属 schema（仅 Win 消费；Web 不展示）。"""
    return [
        {
            "key": s.key,
            "tab": s.tab,
            "scope": s.scope,
            "consumer": s.consumer,
            "field_type": s.field_type,
            "default": s.default,
            "placeholder": s.placeholder,
            "options": s.options,
            "help_text": s.help_text,
            "required": s.required,
        }
        for s in CLIENT_SCHEMA
    ]


def get_all_schema_defs() -> list[SettingDef]:
    """所有已声明归属的设置定义（供门禁/审计遍历；Web API 只用 SCHEMA）。"""
    return [*SCHEMA, *CLIENT_SCHEMA]


def validation_errors(defs: list[SettingDef], *, web_schema: bool = False) -> list[str]:
    """设置归属门禁：scope/consumer 必填；Web schema 不得混入 client 项。"""
    errors: list[str] = []
    for s in defs:
        if s.scope not in ("server", "client", "both"):
            errors.append(f"{s.key}: scope 必须为 server/client/both（当前 {s.scope!r}）")  # i18n-allow: schema 元数据
        if not str(s.consumer or "").strip():
            errors.append(f"{s.key}: consumer 必填")  # i18n-allow: schema 元数据
        if web_schema and s.scope == "client":
            errors.append(f"{s.key}: Web schema 出现 scope=client")  # i18n-allow: schema 元数据
    return errors


def get_schema_by_tab() -> dict[str, list[dict[str, Any]]]:
    """按 Tab 分组的 schema，方便前端按标签页渲染。"""
    grouped: dict[str, list[dict[str, Any]]] = {}
    for s in get_schema():
        grouped.setdefault(s["tab"], []).append(s)
    return grouped
