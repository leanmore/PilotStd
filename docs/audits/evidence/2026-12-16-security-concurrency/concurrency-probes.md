baseline: main 59d738f9 (VERSION 0.275.2); local probes only, no production writes

1) task_single_flight: 20 threads race acquire("audit_20")
task_single_flight {'threads': 20, 'acquired': 1, 'rejected': 19, 'running': False}

2) maintenance_ops op lock: 20 threads race _acquire_op_lock("audit_op")
maintenance_op_lock {'threads': 20, 'results': {'acquired': 1, 'op_locked': 19}}
different_ops_concurrent True

3) backup_restore lock: 20 threads race restore_backup with blocking preflight stub
backup_restore_lock {'threads': 20, 'preflight_calls': 1, 'codes': {'restore_in_progress': 19, 'preflight_failed': 1}}

4) data_reconcile preview: 20 threads run_reconcile(db=same_db, fix_safe=False)
data_reconcile_concurrent {'threads': 20, 'results': {'ok': 20}}

5) Database.backup to the same target path: 20 threads
backup_same_path {'threads': 20, 'results': {'ok': 20}, 'file_exists': True, 'size': 720896}
integrity ok rows 1

6) POST /api/backup/create path generation: 20 threads, fake manager, write_audit no-op
backup_endpoint {'threads': 20, 'responses': {'None': 20}, 'unique_paths': 1,
  'paths': ['C:\\Temp\\backups\\pilotstd_manual_20261216_121138.bak']}
(20 success response models; one unique target path because filename is second-resolution)

7) file_index/doc_index upsert: 20 threads, one shared SQLite DB
index_concurrent {'threads': 20, 'results': {'ok': 20}, 'file_index_count': 20, 'doc_index_count': 20}
