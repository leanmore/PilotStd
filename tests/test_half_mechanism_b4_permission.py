# tests/test_half_mechanism_b4_permission.py
"""B4 反例测试：审计写失败必须可观测（权限链 core Q3/Q4）。"""

from __future__ import annotations

import logging

from pilotstd.core import audit


def test_audit_failure_is_counted_and_logged(monkeypatch, caplog) -> None:
    """审计写失败不得只留 warning：计数 + ERROR 日志，供健康检查/运维看到。"""
    before = audit.get_audit_failure_count()

    def _boom(*args, **kwargs):
        raise RuntimeError("db down")

    monkeypatch.setattr(audit.Database, "execute", _boom)
    with caplog.at_level(logging.ERROR):
        audit.write_audit("PROBE_ACTION", "probe://resource", {"k": "v"})

    assert audit.get_audit_failure_count() == before + 1
    assert "审计写入失败" in caplog.text
    assert "PROBE_ACTION" in caplog.text
