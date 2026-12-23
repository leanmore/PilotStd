"""LLM 接口设置项（P3）：由 settings_schema 通过 builder 合入 SCHEMA；未审键不得静默失效。"""

from __future__ import annotations

from typing import Any


def _llm_core_schema(
    SettingDef: Any,
    FIELD_INPUT: Any,
    FIELD_SELECT: Any,
    FIELD_PASSWORD: Any,
    FIELD_TOGGLE: Any,
) -> list[Any]:
    """构造 LLM 开关/provider/base_url/model/api_key 五项配置。"""
    # 默认关闭的开关与外发配置项：全部 scope=server，Web 设置页仅 admin 可写。
    # enabled=false 的绝对优先级由 LLM Service 与 Provider registry 双重保证。
    return [
        # ──LLM 接口（P3；默认关闭，显式开启才可能出站）──
        SettingDef(
            key="llm.enabled",
            tab="llm",
            scope="server",
            consumer="LLM Service 配置门（默认关闭时任何路径不出站）",  # i18n-allow: schema 元数据
            field_type=FIELD_TOGGLE,
            default=False,
            help_text="默认关闭；显式开启后才按 provider 配置调用 LLM（mock 也不出站）",  # i18n-allow: schema 元数据
        ),
        SettingDef(
            key="llm.provider",
            tab="llm",
            scope="server",
            consumer="LLM Provider 注册表选择 mock/openai_compatible",  # i18n-allow: schema 元数据
            field_type=FIELD_SELECT,
            default="mock",
            options=[
                {"label": "Mock（离线零出站）", "value": "mock"},  # i18n-allow: schema 选项
                {"label": "OpenAI 兼容（base_url 可切）", "value": "openai_compatible"},  # i18n-allow: schema 选项
            ],
            help_text="mock=离线零出站；openai_compatible 须显式配置 base_url/model",  # i18n-allow: schema 元数据
        ),
        SettingDef(
            key="llm.base_url",
            tab="llm",
            scope="server",
            consumer="OpenAICompatibleProvider 的 chat/completions base URL",  # i18n-allow: schema 元数据
            field_type=FIELD_INPUT,
            default="",
            placeholder="https://api.openai.com/v1 或 http://127.0.0.1:11434/v1",  # i18n-allow: schema 元数据
            help_text="OpenAI 兼容服务根地址；不得含账号密码/查询串；换地址只改此项",  # i18n-allow: schema 元数据
        ),
        SettingDef(
            key="llm.model",
            tab="llm",
            scope="server",
            consumer="OpenAICompatibleProvider 的模型标识",  # i18n-allow: schema 元数据
            field_type=FIELD_INPUT,
            default="",
            placeholder="gpt-4o-mini / qwen2.5 / llama3.1",
            help_text="Provider 使用的模型名；mock 模式忽略",  # i18n-allow: schema 元数据
        ),
        SettingDef(
            key="llm.api_key",
            tab="llm",
            scope="server",
            consumer="OpenAICompatibleProvider 的 Bearer 密钥（secrets SSOT，加密/掩码）",  # i18n-allow: schema 元数据
            field_type=FIELD_PASSWORD,
            default="",
            placeholder="留空表示不修改；仅加密落盘/环境变量，不回显",  # i18n-allow: schema 元数据
            help_text="LLM API Key；掩码回显、不写日志/审计；PILOTSTD_LLM_API_KEY 优先",  # i18n-allow: schema 元数据
        ),
    ]


def _llm_budget_schema(
    SettingDef: Any,
    FIELD_NUMBER: Any,
) -> list[Any]:
    """构造 temperature/max_tokens/双预算四项配置（数值键必须有 defaults+schema）。"""
    # 数值键同时进入 defaults 与 schema，并由 LlmService 的预算/缓存键消费。
    # 0 的含义是“当日禁用”，不能当作无限制；这些键缺失时 Settings 往返会静默丢值。
    return [
        SettingDef(
            key="llm.temperature",
            tab="llm",
            scope="server",
            consumer="LLM 请求 temperature（进入缓存键）",  # i18n-allow: schema 元数据
            field_type=FIELD_NUMBER,
            default=0,
            help_text="采样温度；默认 0（不承诺云端逐字复现）",  # i18n-allow: schema 元数据
        ),
        SettingDef(
            key="llm.max_tokens",
            tab="llm",
            scope="server",
            consumer="LLM 单次输出 max_tokens（进入预算预占/缓存键）",  # i18n-allow: schema 元数据
            field_type=FIELD_NUMBER,
            default=4096,
            help_text="单次输出最大 token；同时用于预算预占",  # i18n-allow: schema 元数据
        ),
        SettingDef(
            key="llm.max_calls_per_day",
            tab="llm",
            scope="server",
            consumer="LLM 日调用数双预算上限（0=当日禁用）",  # i18n-allow: schema 元数据
            field_type=FIELD_NUMBER,
            default=200,
            help_text="每日实际出站调用上限（含重试）；0 表示禁用",  # i18n-allow: schema 元数据
        ),
        SettingDef(
            key="llm.max_tokens_per_day",
            tab="llm",
            scope="server",
            consumer="LLM 日 token 双预算上限（0=当日禁用）",  # i18n-allow: schema 元数据
            field_type=FIELD_NUMBER,
            default=2000000,
            help_text="每日输入+输出 token 上限；0 表示禁用",  # i18n-allow: schema 元数据
        ),
    ]


def build_llm_schema(
    SettingDef: Any,
    FIELD_INPUT: Any,
    FIELD_SELECT: Any,
    FIELD_PASSWORD: Any,
    FIELD_NUMBER: Any,
    FIELD_TOGGLE: Any,
) -> list[Any]:
    """合入 9 个 llm.* 配置项；字段仍由 settings_schema.SettingDef 精确校验。"""
    return [
        *_llm_core_schema(SettingDef, FIELD_INPUT, FIELD_SELECT, FIELD_PASSWORD, FIELD_TOGGLE),
        *_llm_budget_schema(SettingDef, FIELD_NUMBER),
    ]
