baseline: main 59d738f9 (VERSION 0.275.2)

$ python scripts/audit_api_matrix.py --check --json C:\Temp\audit_api_matrix_20261216.json --md C:\Temp\audit_api_matrix_20261216.md
routes=181 calls=113 write_without_admin=0 admin_calls=58 unmatched=0 method_mismatch=0 unguarded_views=0

$ python scripts/check_g_028_no_hardcoded_admin.py
G-028 PASS: 未发现硬编码 'admin' 权限判断。

$ python scripts/check_sensitive_endpoint_audit.py
范围: docker/api/**/*.py、docker/auth.py（AST 扫描 @router 装饰器；实扫 58 个文件）
检查项: 总计 4 ｜ 通过 4 ｜ 阻断 0 ｜ 豁免 0
未登记进任何清单的状态变更路由 -> 82 项（清单完备性，仅提示不阻断）
示例（完整列表由门禁打印）:
- DELETE /api/favorites/{record_id}  docker/api/favorites.py:334 remove_favorite()  [无审计]
- DELETE /api/notification/logs  docker/api/notification_logs.py:371 delete_notification_logs()  [无审计]
- PATCH /api/announcement-record/{record_id}  docker/api/announce_detail.py:511 update_record()  [无审计]
- DELETE /api/users/{user_id}  docker/api/users.py:129 api_delete_user()  [已有审计]
