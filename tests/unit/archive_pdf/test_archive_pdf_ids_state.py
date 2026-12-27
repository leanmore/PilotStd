"""归档 PDF 契约的 ULID / job_key / 状态白名单单元测试。"""

from __future__ import annotations

from pilotstd.archive_pdf.ids import (
    CROCKFORD_ALPHABET,
    build_job_key,
    new_attempt_id,
    new_job_id,
    new_lineage_id,
    new_ulid,
    ulid_timestamp_ms,
)
from pilotstd.archive_pdf.state import (
    COMPLETED,
    FAILED,
    INDEX_STATE_FAILED,
    INDEXED,
    LEGAL_TERMINAL_COMBOS,
    NA,
    NOOP,
    NOT_INDEXED,
    NOT_NEEDED,
    PARTIAL,
    PARTIALLY_INDEXED,
    PENDING,
    PERMANENT,
    PROCESSING,
    RETRYABLE,
    SKIPPED,
    A,
    B,
    can_transition_attempt,
    can_transition_job,
    is_legal_terminal_combo,
)


def test_ulid_format_timestamp_and_monotonic() -> None:
    value = new_ulid(1_700_000_000_000)
    assert len(value) == 26
    assert set(value) <= set(CROCKFORD_ALPHABET)
    assert ulid_timestamp_ms(value) == 1_700_000_000_000
    first = new_ulid(1_700_000_000_000)
    second = new_ulid(1_700_000_000_000)
    assert first < second
    third = new_ulid(1_600_000_000_000)  # 时钟回拨仍不得倒序
    assert second < third
    assert ulid_timestamp_ms(third) == 1_700_000_000_000
    many = {new_ulid(1_700_000_000_000) for _ in range(200)}
    assert len(many) == 200
    assert len({new_lineage_id(), new_job_id(), new_attempt_id()}) == 3


def test_job_key_is_deterministic_and_scoped_by_contract_fields() -> None:
    lineage_id = "01ARZ3NDEKTSV4RRFFQ69G5FAV"
    base = build_job_key(lineage_id, "v1", "a" * 64)
    assert base.startswith("APDF-JOB-V1:")
    assert base == build_job_key(lineage_id, "v1", "a" * 64)
    assert base != build_job_key(lineage_id, "v2", "a" * 64)
    assert base != build_job_key(lineage_id, "v1", "b" * 64)
    assert base != build_job_key("01ARZ3NDEKTSV4RRFFQ69G5FAW", "v1", "a" * 64)


def test_terminal_combo_whitelist() -> None:
    for combo in LEGAL_TERMINAL_COMBOS:
        assert is_legal_terminal_combo(*combo)
    assert is_legal_terminal_combo(COMPLETED, A, INDEXED)
    assert is_legal_terminal_combo(PARTIAL, A, NOT_INDEXED)
    assert is_legal_terminal_combo(SKIPPED, NA, NOT_NEEDED)
    assert not is_legal_terminal_combo(COMPLETED, NOOP, INDEX_STATE_FAILED)
    assert not is_legal_terminal_combo(PARTIAL, NOOP, NOT_INDEXED)
    assert not is_legal_terminal_combo(SKIPPED, NA, NOT_INDEXED)
    assert not is_legal_terminal_combo(FAILED, A, NOT_INDEXED)
    assert is_legal_terminal_combo(PARTIAL, B, PARTIALLY_INDEXED)
    assert is_legal_terminal_combo(PARTIAL, A, PARTIALLY_INDEXED)
    assert is_legal_terminal_combo(FAILED, NA, INDEX_STATE_FAILED)


def test_job_transition_whitelist() -> None:
    assert can_transition_job(PENDING, PROCESSING)
    for terminal in (COMPLETED, PARTIAL, SKIPPED, FAILED):
        assert can_transition_job(PROCESSING, terminal)
    assert can_transition_job(PARTIAL, PROCESSING)
    assert can_transition_job(FAILED, PROCESSING, failure_kind=RETRYABLE)
    assert not can_transition_job(FAILED, PROCESSING, failure_kind=PERMANENT)
    assert not can_transition_job(FAILED, PROCESSING)
    assert not can_transition_job(COMPLETED, PROCESSING)
    assert not can_transition_job(SKIPPED, PROCESSING)
    assert not can_transition_job(PENDING, COMPLETED)
    assert not can_transition_job(PROCESSING, PENDING)
    assert not can_transition_job(PROCESSING, PROCESSING)


def test_attempt_transition_whitelist() -> None:
    for terminal in (COMPLETED, PARTIAL, SKIPPED, FAILED):
        assert can_transition_attempt(PROCESSING, terminal)
    for terminal in (COMPLETED, PARTIAL, SKIPPED, FAILED):
        assert not can_transition_attempt(terminal, PROCESSING)
        assert not can_transition_attempt(terminal, terminal)
    assert not can_transition_attempt(PENDING, PROCESSING)
