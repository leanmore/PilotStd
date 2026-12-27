"""归档 PDF 代理键：ULID 生成与 job 幂等键。

ULID = 48-bit 毫秒时间前缀 + 80-bit 随机段，编码为 26 位 Crockford Base32。
选 ULID 而非 UUIDv4 是为了按插入时间有序，减少 SQLite 主键页分裂；同一进程内
同毫秒/时钟回拨时调用线程安全自增，保证不产生倒序键。
"""

from __future__ import annotations

import hashlib
import secrets
import threading
import time

CROCKFORD_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
# 标识符规范固定 26 位编码（128 位）；数据库长度约束依赖此值。
ULID_LENGTH = 26

# 80 位随机段是规范取值；同毫秒碰撞概率足够低，并与时间前缀组合成 128 位。
_RANDOM_BITS = 80
_RANDOM_LIMIT = 1 << _RANDOM_BITS
# 48 位毫秒时间戳是规范取值；上限用于掩码，避免显式时间戳溢出污染前缀。
_TIME_LIMIT = 1 << 48

_lock = threading.Lock()
_last_ms = -1
_last_rand = 0


def _encode(value: int) -> str:
    """把 128-bit ULID 值编码成 26 位 Crockford Base32（高 2 位补零）。"""
    chars = ["0"] * ULID_LENGTH
    for index in range(ULID_LENGTH - 1, -1, -1):
        chars[index] = CROCKFORD_ALPHABET[value & 0x1F]
        value >>= 5
    return "".join(chars)


def new_ulid(timestamp_ms: int | None = None) -> str:
    """生成 26 位 ULID；同一进程内严格单调递增。"""
    observed_ms = int(time.time() * 1000) if timestamp_ms is None else int(timestamp_ms)
    if observed_ms < 0:
        raise ValueError("ULID timestamp must be non-negative")
    global _last_ms, _last_rand
    with _lock:
        if observed_ms > _last_ms:
            _last_ms = observed_ms
            _last_rand = secrets.randbits(_RANDOM_BITS)
        else:
            # why: 同毫秒或时钟回拨时继续加一，保证同进程生成的 ULID 不倒序。
            _last_rand += 1
            if _last_rand >= _RANDOM_LIMIT:
                # why: 随机段溢出时借用下一毫秒，而不是回绕成重复/倒序值。
                _last_ms += 1
                _last_rand = 0
        ms_value = _last_ms
        rand_value = _last_rand
    return _encode(((ms_value & (_TIME_LIMIT - 1)) << _RANDOM_BITS) | rand_value)


def ulid_timestamp_ms(value: str) -> int:
    """解出 ULID 的毫秒时间前缀（测试/排障用）。"""
    if len(value) != ULID_LENGTH:
        # 长度不符直接拒绝：继续按 26 位解码会得到错误时间或 IndexError，误判比报错更糟。
        raise ValueError("invalid ULID length")
    decoded = 0
    for char in value:
        decoded = (decoded << 5) | CROCKFORD_ALPHABET.index(char)
    return decoded >> _RANDOM_BITS


def new_lineage_id() -> str:
    """新血缘记录 ID（ULID）。"""
    return new_ulid()


def new_job_id() -> str:
    """新处理作业 ID（ULID）。"""
    return new_ulid()


def new_attempt_id() -> str:
    """新处理尝试 ID（ULID）。"""
    return new_ulid()


def build_job_key(lineage_id: str, pipeline_version: str, config_snapshot_hash: str) -> str:
    """按契约生成 job 幂等键；重试复用同一 job，配置/流水线变化生成新 job。"""
    payload = "archive_pdf_job_v1\n" + lineage_id + "\n" + pipeline_version + "\n" + config_snapshot_hash
    return "APDF-JOB-V1:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()
