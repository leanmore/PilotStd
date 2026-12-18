# 升级回滚相关本地回归

命令：

```
python -m pytest tests/test_migrations_full.py tests/test_migrations_blank_db.py \
  tests/test_migrations_latest_schema.py tests/test_gate_ast_refactors.py \
  tests/test_backup_restore_p224.py tests/test_api_backup_restore_p224.py \
  tests/test_backup_auth.py tests/test_backup_download.py -q
```

结果：**170 passed**（35.76s）。覆盖迁移全链/空库/最新 schema、G-012/G-062 静态 schema 门禁、
备份恢复预检/roundtrip/失败回滚/令牌与审计、备份下载越权/路径检查。

未覆盖：真实生产容器内 `restore` HTTP 路由的跨 schema 回滚（本页用同一
`backup_restore.preflight`/`restore_backup` 函数验证其拒绝行为），以及生产网络/镜像替换。
