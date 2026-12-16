# Crash-recovery probes (2026-12-16)

## 1. real process interrupt during root relocation

Probe: temp DB/root; `apply_plan_from_db` child process replaces `_move_file` with
`original(item); os._exit(9)` (interrupt after filesystem move, before `_set_state(moved)`).

```
child_exit 9
after_crash {'intent_state': 'pending', 'source_exists': False, 'target_exists': True,
  'file_index': 'C:\\Temp\\crash_root_reloc_ko7c_0yr\\standards\\GBT 1-2020 测试.pdf',
  'standard_local_path': 'C:\\Temp\\crash_root_reloc_ko7c_0yr\\standards\\GBT 1-2020 测试.pdf'}
reconcile_archive {'checked': 1, 'repaired': 0, 'missing': 1, 'orphans': 0}
recover_call {'recovered': 0, 'intent_state_after': 'pending'}
```

Observed: the file is at target, both ledgers still point to the missing source, the intent is
`pending`; startup archive reconcile records the orphan audit but does not recover it; calling
`_recover` also ignores `pending` (its state filter covers moved/ledger_updated only).

## 2. scheduler lock with a dead PID but fresh heartbeat

Probe: fake `scheduler_lock` row `pid=999999`, `heartbeat_at=iso_now()`; `os.kill(999999, 0)`
reports the PID is not alive; `_acquire_scheduler_lock()` with stale timeout 600s.

```
{'dead_pid': 999999, 'pid_alive': False, 'acquire_result': False}
```

Observed: no PID liveness check; fresh heartbeat wins over a dead process.

## 3. backup restore: kill in the middle of live-write

Probe: child process wraps `_connect_readonly` so `backup()` uses `pages=1` with a progress
callback; `os._exit(9)` after the third page, inside `_restore_into_live` (before `dst.commit`).
Target live DB starts with `marker='old'`; source has `marker='new'` plus ~1.3MB of pages;
an independent safety copy exists.

```
child_exit 9
{'integrity': 'ok', 'marker': 'old', 'tmp': 'C:\\Temp\\crash_restore_vaywma8m'}
```

Observed: SQLite rollback journal restored the live DB; integrity ok and old marker preserved.

## 4. retention: kill after export/audit, before DELETE

Probe: child process wraps the audit writer to write `RETENTION_QUERY_METRICS` then
`os._exit(9)` before `_cleanup_rows` executes `DELETE`.

```
child_exit 9
{'rows_after_kill': 1, 'audit_count': 1, 'export_files': 1}
```

Observed: the old row remains, the exported JSON and audit record are both present; deletion
is retryable without losing data.

## 5. maintenance op transaction: kill before COMMIT

Probe: child process wraps the `data_repair` connection so `execute("COMMIT")` calls
`os._exit(9)` after the UPDATE and domain-audit INSERT but before commit.

```
child_exit 9
{'local_path_after_kill': 'C:\\Temp\\crash_maintenance_tx_0d6zmhfw\\missing.pdf',
 'audit_count': 0}
```

Observed: SQLite rolled back the whole transaction; `favorite_downloads.local_path` is still
the old value and no `DATA_RECONCILE_REPAIR` audit row was committed.
