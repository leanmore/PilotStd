"""P3 版本化提示词模板、渲染与 prompt_hash（不可信文本只进数据字段）。"""

# 约定：
# 一、模板按 (prompt_key, prompt_version) 唯一定位；版本变更必须换 version 并进缓存键。
# 二、制度/法规/依据文本只作为 JSON 数据字段，不拼入 system 指令区，避免提示词注入。
# 三、system 指令是固定模板；response_schema 必须与模板声明一致，否则显式 config_error。
# 四、prompt_hash 覆盖实际发送的 system/user 消息规范 JSON；不落 prompt 原文到日志。

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from .models import LlmConfigError, LlmRequest

_PROMPTS_DIR = Path(__file__).with_name("prompts")


@dataclass(frozen=True, slots=True)
class RenderedPrompt:
    """渲染后的消息与哈希；hash 用于 LlmResponse/llm_call_log/cache_key。"""

    messages: tuple[dict[str, str], ...]
    prompt_hash: str
    prompt_key: str
    prompt_version: str
    response_schema: str


@lru_cache(maxsize=32)
def _load_template(prompt_key: str, prompt_version: str) -> dict[str, Any]:
    """按 key/version 读版本化 JSON 模板；缺失抛显式 config_error。"""
    filename = f"{prompt_key}_{prompt_version}.json"
    # 只允许简单标识符文件名，防止 key/version 携带路径穿越字符。
    if not prompt_key.isidentifier() or not prompt_version.replace(".", "").replace("-", "").isalnum():
        raise LlmConfigError("prompt_not_found")
    path = _PROMPTS_DIR / filename
    # 模板文件缺失必须显式报错，避免用空提示词继续出站。
    if not path.is_file():
        raise LlmConfigError("prompt_not_found")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    # 模板是版本化资源；损坏必须显式失败，不能拿空提示词继续调用。
    except (OSError, ValueError) as exc:
        raise LlmConfigError("prompt_load_failed") from exc
    # 模板 JSON 结构不符必须拒绝，避免用坏模板约束模型。
    if not isinstance(data, dict) or not isinstance(data.get("system"), str):
        raise LlmConfigError("prompt_invalid")
    return data


def render_prompt(req: LlmRequest) -> RenderedPrompt:
    """渲染 system/user 消息；变量只进 JSON data 字段，不进入指令文本。"""
    template = _load_template(req.prompt_key, req.prompt_version)
    # schema 不一致必须拒绝，避免用错误模板约束模型输出。
    if str(template.get("response_schema") or "") != req.response_schema:
        raise LlmConfigError("prompt_schema_mismatch")
    required = template.get("required_variables") or []
    # 缺必要变量不发起调用，避免模型在空白/缺依据上编造。
    missing = [name for name in required if name not in req.variables]
    if missing:
        raise LlmConfigError("prompt_variable_missing")
    data: dict[str, str] = {}
    for key in sorted(req.variables):
        value = req.variables[key]
        # 变量只允许字符串；非字符串会被序列化成数据而非指令，但仍拒绝显式错型。
        if not isinstance(value, str):
            raise LlmConfigError("prompt_variable_invalid")
        data[str(key)] = value
    user_payload = {
        "instructions": str(template.get("user_instructions") or ""),
        "data": data,
        "response_schema": req.response_schema,
    }
    messages = (
        {"role": "system", "content": str(template["system"])},
        {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False, sort_keys=True)},
    )
    canonical = json.dumps(messages, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return RenderedPrompt(
        messages=messages,
        prompt_hash=hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
        prompt_key=req.prompt_key,
        prompt_version=req.prompt_version,
        response_schema=req.response_schema,
    )


def prompt_set_version(req: LlmRequest) -> str:
    """返回便于审计的 prompt 版本标识（key@version，不含原文）。"""
    return f"{req.prompt_key}@{req.prompt_version}"
