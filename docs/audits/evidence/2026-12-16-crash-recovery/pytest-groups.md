# Crash-recovery test groups (2026-12-16)

Baseline: `main` 01213e2d (0.275.3; 0.275.3 deployed by user as verified 01213e2d / schema 91).
All groups passed locally against current code.

```
A 98 passed
  tests/core/test_validity_move_rollback.py
  tests/test_archive_reconcile.py
  tests/test_v4_archive_orphan_audit.py
  tests/test_q5_root_relocation.py
  tests/test_q5_root_rollback.py
  tests/test_root_relocation_classify_027421.py
  tests/test_root_dirs_init_027421.py
  tests/test_retention_groups_027421.py
  tests/test_retire_027417.py
  tests/test_backup_restore_p224.py
  tests/test_api_backup_restore_p224.py
  tests/test_task_history.py
  tests/test_scheduler_lock_iso.py
  tests/test_docker_scheduler.py

B 60 passed
  tests/test_archive_pipeline_v2_reconcile.py
  tests/test_backup_retention.py
  tests/test_task_single_flight_runs.py
  tests/test_pending_resolve_ops.py

C 39 passed
  tests/test_db_migration_lock_loop.py
  tests/test_migrations_blank_db.py
  tests/test_migration_checksum_guard.py
  tests/test_migrations_latest_schema.py

D 9 passed
  tests/test_app_startup_failfast.py
  tests/test_half_mechanism_b1_query.py
  tests/test_half_mechanism_b2_archive.py

E 4 passed
  tests/test_p1_11_validate_paths_audit.py

F 24 passed
  tests/test_pipeline_store.py
  tests/test_pipeline_run_metrics.py

total: 234 passed, 0 failed
```
