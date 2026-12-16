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
