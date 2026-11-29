# 20 · API 路由全量清单

<<<<<<< HEAD
<<<<<<< HEAD
> 来源：`docker/api/` 扫描，2026-11-07；路由清单为旧快照（新增端点未逐条回填）。当前两个自动校验口径：# 20 · API 路由全量清单

<<<<<<< HEAD
> 来源：`docker/api/` 扫描，2026-11-07；路由清单为旧快照（新增端点未逐条回填）。当前两个自动校验口径：G-052 **141 个唯一 `/api` 路径**；`audit_api_matrix` **158 个 route×method 对**；本文旧快照（含非 `/api`/方法对，不参与门禁）。按模块排序。
=======
> 来源：`docker/api/` 扫描，2026-11-07；本文 **135 个路由**为旧快照。当前两个自动校验口径：G-052 **139 个唯一 `/api` 路径**；`audit_api_matrix` **156 个 route×method 对**；本文 135 个路由（含非 `/api`/方法对，不参与门禁）。按模块排序。
>>>>>>> 1d924c83 (feat(monitor): 数据完整性周巡检 + SQLite 增长治理)
=======
> 来源：`docker/api/` 扫描，2026-11-07；路由清单为旧快照（新增端点未逐条回填）。当前两个自动校验口径：# 20 · API 路由全量清单

> 来源：`docker/api/` 扫描，2026-11-07；路由清单为旧快照（新增端点未逐条回填）。当前两个自动校验口径：G-052 **141 个唯一 `/api` 路径**；`audit_api_matrix` **158 个 route×method 对**；本文旧快照（含非 `/api`/方法对，不参与门禁）。按模块排序。
>>>>>>> 7fde3105 (chore(monitor): 合并后计数/冲突自愈（drift --fix + core 147）)

| # | 模块 | 方法 | 路径 |
|---|---|---|---|
| 1 | `adapter.py` | GET | `/api/adapter/status` |
| 2 | `adapter.py` | GET | `/api/adapter/config` |
| 3 | `adapter.py` | PUT | `/api/adapter/config` |
| 4 | `adapter.py` | POST | `/api/adapter/test` |
| 5 | `admin_db.py` | POST | `/query` |
| 6 | `announce.py` | POST | `/api/announce/check` |
| 7 | `announce.py` | GET | `/api/announce/results` |
| 8 | `announce.py` | GET | `/api/announce/ocr-status` |
| 9 | `announce.py` | GET | `/api/announce/fetch-log` |
| 10 | `announce.py` | GET | `/api/announce/reconcile` |
| 11 | `announce.py` | GET | `/api/announce/stats` |
| 12 | `announce_detail.py` | GET | `/api/announcements/{announce_no}/records` |
| 13 | `announce_detail.py` | GET | `/api/announcements/{announce_no}` |
| 14 | `announce_detail.py` | GET | `/api/announcements/{announce_no}/lite` |
| 15 | `announce_detail.py` | GET | `/api/announcements/by-no/{announce_no}` |
| 16 | `announce_detail.py` | POST | `/api/announcements/{announce_no}/parse` |
| 17 | `announce_detail.py` | POST | `/api/announcements/{announce_no}/reparse` |
| 18 | `announce_detail.py` | GET | `/api/announcements/{announce_no}/parse-status` |
| 19 | `announce_detail.py` | PATCH | `/api/announcement-record/{record_id}` |
| 20 | `announce_detail.py` | POST | `/api/announcement-record/batch-approve` |
| 21 | `announce_lookup.py` | GET | `/api/announce/lookup` |
| 22 | `announcements.py` | POST | `/api/announcements/fetch` |
| 23 | `announcements.py` | GET | `/api/announcements/status/{task_id}` |
| 24 | `announcements.py` | GET | `/api/announcements/results/{task_id}` |
| 25 | `archive.py` | POST | `/api/archive` |
| 26 | `audit.py` | GET | `/api/admin/audit` |
| 27 | `auth_register.py` | POST | `/api/auth/register` |
| 28 | `auto.py` | POST | `/api/auto` |
| 29 | `backup.py` | GET | `/api/backup/list` |
| 30 | `backup.py` | POST | `/api/backup/create` |
| 31 | `backup.py` | GET | `/api/backup/download/{name}` |
| 32 | `cache.py` | GET | `/api/cache/config` |
| 33 | `cache.py` | PUT | `/api/cache/config` |
| 34 | `cache.py` | GET | `/api/cache/stats` |
| 35 | `cache.py` | POST | `/api/cache/cleanup` |
| 36 | `download.py` | POST | `/api/download` |
| 37 | `download.py` | POST | `/api/download/import` |
| 38 | `export.py` | GET | `/api/export/standards` |
| 39 | `favorites.py` | POST | `/api/favorites` |
| 40 | `favorites.py` | DELETE | `/api/favorites/{record_id}` |
| 41 | `favorites.py` | GET | `/api/favorites` |
| 42 | `favorites.py` | POST | `/api/favorites/batch-status` |
| 43 | `favorites.py` | GET | `/api/favorites/export` |
| 44 | `health.py` | GET | `/api/health` |
| 45 | `logs.py` | GET | `/api/logs` |
| 46 | `logs.py` | GET | `/api/admin/logs/app` |
| 47 | `logs.py` | DELETE | `/api/admin/logs` |
| 48 | `logs.py` | GET | `/api/logs/rotated` |
| 49 | `logs.py` | GET | `/api/logs/rotated/{filename}` |
| 50 | `monitor.py` | GET | `/api/monitor/config` |
| 51 | `monitor.py` | PUT | `/api/monitor/config` |
| 52 | `monitor.py` | GET | `/api/monitor/status` |
| 53 | `monitor.py` | GET | `/api/monitor/stats` |
| 54 | `monitor.py` | POST | `/api/monitor/start` |
| 55 | `monitor.py` | POST | `/api/monitor/stop` |
| 56 | `normalize.py` | POST | `/api/normalize` |
| 57 | `notification.py` | POST | `/api/notification/test-event` |
| 58 | `notification.py` | POST | `/api/notification/test` |
| 59 | `notification_callback.py` | GET | `/api/notification/callback/wechat` |
| 60 | `notification_callback.py` | POST | `/api/notification/callback/{channel}` |
| 61 | `notification_config.py` | GET | `/api/notification/config` |
| 62 | `notification_config.py` | GET | `/api/notification/channels` |
| 63 | `notification_config.py` | GET | `/api/notification/spec` |
| 64 | `notification_config.py` | PUT | `/api/notification/quiet-hours` |
| 65 | `notification_config.py` | PUT | `/api/notification/config` |
| 66 | `notification_logs.py` | GET | `/api/notification/logs` |
| 67 | `notification_logs.py` | GET | `/api/notification/logs/{log_id}/failed-items` |
| 68 | `notification_logs.py` | GET | `/api/notification/logs/{log_id}/diagnostics` |
| 69 | `notification_logs.py` | POST | `/api/notification/read` |
| 70 | `notification_logs.py` | GET | `/api/notification/unread-count` |
| 71 | `notification_logs.py` | DELETE | `/api/notification/logs` |
| 72 | `notification_policy.py` | GET | `/api/notification/policy` |
| 73 | `notification_policy.py` | PUT | `/api/notification/policy` |
| 74 | `organize.py` | GET | `/api/files` |
| 75 | `organize.py` | POST | `/api/clean-empty` |
| 76 | `pending.py` | GET | `/api/pending` |
| 77 | `pending.py` | POST | `/api/pending/requery` |
| 78 | `quality.py` | POST | `/api/quality/run` |
| 79 | `query.py` | POST | `/api/query` |
| 80 | `query.py` | POST | `/api/query/save` |
| 81 | `query.py` | GET | `/api/query/results` |
| 82 | `query_debug.py` | POST | `/debug` |
| 83 | `scan.py` | POST | `/api/scan` |
| 84 | `scan.py` | POST | `/api/scan-and-index` |
| 85 | `scheduler.py` | GET | `/api/scheduler/status` |
| 86 | `scheduler.py` | GET | `/api/scheduler/history` |
| 87 | `scheduler.py` | GET | `/api/scheduler/history/stats` |
| 88 | `settings.py` | GET | `/api/settings/metadata` |
| 89 | `settings.py` | GET | `/api/settings` |
| 90 | `settings.py` | PUT | `/api/settings` |
| 91 | `settings.py` | GET | `/api/settings/sites` |
| 92 | `settings.py` | PUT | `/api/settings/sites/{name}` |
| 93 | `settings.py` | GET | `/api/settings/token` |
| 94 | `settings.py` | POST | `/api/settings/token/refresh` |
| 95 | `settings.py` | GET | `/api/settings/schema` |
| 96 | `standards.py` | GET | `/api/standards/status/stats` |
| 97 | `standards.py` | GET | `/api/standards/status` |
| 98 | `stats.py` | GET | `/api/stats` |
| 99 | `system.py` | GET | `/version` |
| 100 | `system.py` | POST | `/update` |
| 101 | `system.py` | GET | `/health` |
| 102 | `system.py` | GET | `/resources` |
| 103 | `tasks.py` | GET | `/api/tasks` |
| 104 | `tasks.py` | GET | `/api/tasks/runs` |
| 105 | `tasks.py` | GET | `/api/tasks/{task_id}` |
| 106 | `tasks.py` | POST | `/api/tasks` |
| 107 | `tasks.py` | POST | `/api/tasks/{task_id}/retry` |
| 108 | `tasks.py` | POST | `/api/tasks/{task_id}/cancel` |
| 109 | `tasks.py` | GET | `/api/tasks/runs/{run_id}` |
| 110 | `upload.py` | POST | `/api/upload` |
| 111 | `upload.py` | GET | `/api/backgrounds/{filename}` |
| 112 | `upload.py` | GET | `/api/login-background` |
| 113 | `user.py` | GET | `/api/user/preferences` |
| 114 | `user.py` | GET | `/api/user/preferences/{key:path}` |
| 115 | `user.py` | PUT | `/api/user/preferences/{key:path}` |
| 116 | `user.py` | PUT | `/api/user/preferences` |
| 117 | `user.py` | DELETE | `/api/user/preferences/{key:path}` |
| 118 | `user.py` | GET | `/api/user/settings` |
| 119 | `user.py` | PUT | `/api/user/settings` |
| 120 | `users.py` | GET | `/api/users` |
| 121 | `users.py` | POST | `/api/users` |
| 122 | `users.py` | DELETE | `/api/users/{user_id}` |
| 123 | `users.py` | PUT | `/api/users/password` |
| 124 | `validity.py` | GET | `/api/validity/config` |
| 125 | `validity.py` | PUT | `/api/validity/config` |
| 126 | `validity.py` | POST | `/api/validity/run` |
| 127 | `validity.py` | GET | `/api/validity/history` |
| 128 | `validity.py` | POST | `/api/validity/enqueue` |
| 129 | `wechat_ip.py` | GET | `/api/wechat-ip/config` |
| 130 | `wechat_ip.py` | PUT | `/api/wechat-ip/config` |
| 131 | `wechat_ip.py` | POST | `/api/wechat-ip/check` |
| 132 | `wechat_ip.py` | GET | `/api/wechat-ip/status` |
| 133 | `tasks.py` | POST | `/api/tasks/runs/{run_id}/stop` |
| 134 | `tasks.py` | POST | `/api/tasks/runs/{run_id}/resume` |

## 说明

- 路由多不等于页面多；很多是配置/日志/通知/用户/运维支撑。
- Web 五段式主链仍是 scan→query→download→normalize→archive。
- 完整功能域说明见 `19-web-win-inventory.md`。
；本文旧快照（含非 `/api`/方法对，不参与门禁）。按模块排序。
<<<<<<< HEAD
=======
> 来源：`docker/api/` 扫描，2026-11-07；本文 **135 个路由**为旧快照。当前两个自动校验口径：G-052 **139 个唯一 `/api` 路径**；`audit_api_matrix` **156 个 route×method 对**；本文 135 个路由（含非 `/api`/方法对，不参与门禁）。按模块排序。
>>>>>>> 1d924c83 (feat(monitor): 数据完整性周巡检 + SQLite 增长治理)
=======
>>>>>>> 7fde3105 (chore(monitor): 合并后计数/冲突自愈（drift --fix + core 147）)

| # | 模块 | 方法 | 路径 |
|---|---|---|---|
| 1 | `adapter.py` | GET | `/api/adapter/status` |
| 2 | `adapter.py` | GET | `/api/adapter/config` |
| 3 | `adapter.py` | PUT | `/api/adapter/config` |
| 4 | `adapter.py` | POST | `/api/adapter/test` |
| 5 | `admin_db.py` | POST | `/query` |
| 6 | `announce.py` | POST | `/api/announce/check` |
| 7 | `announce.py` | GET | `/api/announce/results` |
| 8 | `announce.py` | GET | `/api/announce/ocr-status` |
| 9 | `announce.py` | GET | `/api/announce/fetch-log` |
| 10 | `announce.py` | GET | `/api/announce/reconcile` |
| 11 | `announce.py` | GET | `/api/announce/stats` |
| 12 | `announce_detail.py` | GET | `/api/announcements/{announce_no}/records` |
| 13 | `announce_detail.py` | GET | `/api/announcements/{announce_no}` |
| 14 | `announce_detail.py` | GET | `/api/announcements/{announce_no}/lite` |
| 15 | `announce_detail.py` | GET | `/api/announcements/by-no/{announce_no}` |
| 16 | `announce_detail.py` | POST | `/api/announcements/{announce_no}/parse` |
| 17 | `announce_detail.py` | POST | `/api/announcements/{announce_no}/reparse` |
| 18 | `announce_detail.py` | GET | `/api/announcements/{announce_no}/parse-status` |
| 19 | `announce_detail.py` | PATCH | `/api/announcement-record/{record_id}` |
| 20 | `announce_detail.py` | POST | `/api/announcement-record/batch-approve` |
| 21 | `announce_lookup.py` | GET | `/api/announce/lookup` |
| 22 | `announcements.py` | POST | `/api/announcements/fetch` |
| 23 | `announcements.py` | GET | `/api/announcements/status/{task_id}` |
| 24 | `announcements.py` | GET | `/api/announcements/results/{task_id}` |
| 25 | `archive.py` | POST | `/api/archive` |
| 26 | `audit.py` | GET | `/api/admin/audit` |
| 27 | `auth_register.py` | POST | `/api/auth/register` |
| 28 | `auto.py` | POST | `/api/auto` |
| 29 | `backup.py` | GET | `/api/backup/list` |
| 30 | `backup.py` | POST | `/api/backup/create` |
| 31 | `backup.py` | GET | `/api/backup/download/{name}` |
| 32 | `cache.py` | GET | `/api/cache/config` |
| 33 | `cache.py` | PUT | `/api/cache/config` |
| 34 | `cache.py` | GET | `/api/cache/stats` |
| 35 | `cache.py` | POST | `/api/cache/cleanup` |
| 36 | `download.py` | POST | `/api/download` |
| 37 | `download.py` | POST | `/api/download/import` |
| 38 | `export.py` | GET | `/api/export/standards` |
| 39 | `favorites.py` | POST | `/api/favorites` |
| 40 | `favorites.py` | DELETE | `/api/favorites/{record_id}` |
| 41 | `favorites.py` | GET | `/api/favorites` |
| 42 | `favorites.py` | POST | `/api/favorites/batch-status` |
| 43 | `favorites.py` | GET | `/api/favorites/export` |
| 44 | `health.py` | GET | `/api/health` |
| 45 | `logs.py` | GET | `/api/logs` |
| 46 | `logs.py` | GET | `/api/admin/logs/app` |
| 47 | `logs.py` | DELETE | `/api/admin/logs` |
| 48 | `logs.py` | GET | `/api/logs/rotated` |
| 49 | `logs.py` | GET | `/api/logs/rotated/{filename}` |
| 50 | `monitor.py` | GET | `/api/monitor/config` |
| 51 | `monitor.py` | PUT | `/api/monitor/config` |
| 52 | `monitor.py` | GET | `/api/monitor/status` |
| 53 | `monitor.py` | GET | `/api/monitor/stats` |
| 54 | `monitor.py` | POST | `/api/monitor/start` |
| 55 | `monitor.py` | POST | `/api/monitor/stop` |
| 56 | `normalize.py` | POST | `/api/normalize` |
| 57 | `notification.py` | POST | `/api/notification/test-event` |
| 58 | `notification.py` | POST | `/api/notification/test` |
| 59 | `notification_callback.py` | GET | `/api/notification/callback/wechat` |
| 60 | `notification_callback.py` | POST | `/api/notification/callback/{channel}` |
| 61 | `notification_config.py` | GET | `/api/notification/config` |
| 62 | `notification_config.py` | GET | `/api/notification/channels` |
| 63 | `notification_config.py` | GET | `/api/notification/spec` |
| 64 | `notification_config.py` | PUT | `/api/notification/quiet-hours` |
| 65 | `notification_config.py` | PUT | `/api/notification/config` |
| 66 | `notification_logs.py` | GET | `/api/notification/logs` |
| 67 | `notification_logs.py` | GET | `/api/notification/logs/{log_id}/failed-items` |
| 68 | `notification_logs.py` | GET | `/api/notification/logs/{log_id}/diagnostics` |
| 69 | `notification_logs.py` | POST | `/api/notification/read` |
| 70 | `notification_logs.py` | GET | `/api/notification/unread-count` |
| 71 | `notification_logs.py` | DELETE | `/api/notification/logs` |
| 72 | `notification_policy.py` | GET | `/api/notification/policy` |
| 73 | `notification_policy.py` | PUT | `/api/notification/policy` |
| 74 | `organize.py` | GET | `/api/files` |
| 75 | `organize.py` | POST | `/api/clean-empty` |
| 76 | `pending.py` | GET | `/api/pending` |
| 77 | `pending.py` | POST | `/api/pending/requery` |
| 78 | `quality.py` | POST | `/api/quality/run` |
| 79 | `query.py` | POST | `/api/query` |
| 80 | `query.py` | POST | `/api/query/save` |
| 81 | `query.py` | GET | `/api/query/results` |
| 82 | `query_debug.py` | POST | `/debug` |
| 83 | `scan.py` | POST | `/api/scan` |
| 84 | `scan.py` | POST | `/api/scan-and-index` |
| 85 | `scheduler.py` | GET | `/api/scheduler/status` |
| 86 | `scheduler.py` | GET | `/api/scheduler/history` |
| 87 | `scheduler.py` | GET | `/api/scheduler/history/stats` |
| 88 | `settings.py` | GET | `/api/settings/metadata` |
| 89 | `settings.py` | GET | `/api/settings` |
| 90 | `settings.py` | PUT | `/api/settings` |
| 91 | `settings.py` | GET | `/api/settings/sites` |
| 92 | `settings.py` | PUT | `/api/settings/sites/{name}` |
| 93 | `settings.py` | GET | `/api/settings/token` |
| 94 | `settings.py` | POST | `/api/settings/token/refresh` |
| 95 | `settings.py` | GET | `/api/settings/schema` |
| 96 | `standards.py` | GET | `/api/standards/status/stats` |
| 97 | `standards.py` | GET | `/api/standards/status` |
| 98 | `stats.py` | GET | `/api/stats` |
| 99 | `system.py` | GET | `/version` |
| 100 | `system.py` | POST | `/update` |
| 101 | `system.py` | GET | `/health` |
| 102 | `system.py` | GET | `/resources` |
| 103 | `tasks.py` | GET | `/api/tasks` |
| 104 | `tasks.py` | GET | `/api/tasks/runs` |
| 105 | `tasks.py` | GET | `/api/tasks/{task_id}` |
| 106 | `tasks.py` | POST | `/api/tasks` |
| 107 | `tasks.py` | POST | `/api/tasks/{task_id}/retry` |
| 108 | `tasks.py` | POST | `/api/tasks/{task_id}/cancel` |
| 109 | `tasks.py` | GET | `/api/tasks/runs/{run_id}` |
| 110 | `upload.py` | POST | `/api/upload` |
| 111 | `upload.py` | GET | `/api/backgrounds/{filename}` |
| 112 | `upload.py` | GET | `/api/login-background` |
| 113 | `user.py` | GET | `/api/user/preferences` |
| 114 | `user.py` | GET | `/api/user/preferences/{key:path}` |
| 115 | `user.py` | PUT | `/api/user/preferences/{key:path}` |
| 116 | `user.py` | PUT | `/api/user/preferences` |
| 117 | `user.py` | DELETE | `/api/user/preferences/{key:path}` |
| 118 | `user.py` | GET | `/api/user/settings` |
| 119 | `user.py` | PUT | `/api/user/settings` |
| 120 | `users.py` | GET | `/api/users` |
| 121 | `users.py` | POST | `/api/users` |
| 122 | `users.py` | DELETE | `/api/users/{user_id}` |
| 123 | `users.py` | PUT | `/api/users/password` |
| 124 | `validity.py` | GET | `/api/validity/config` |
| 125 | `validity.py` | PUT | `/api/validity/config` |
| 126 | `validity.py` | POST | `/api/validity/run` |
| 127 | `validity.py` | GET | `/api/validity/history` |
| 128 | `validity.py` | POST | `/api/validity/enqueue` |
| 129 | `wechat_ip.py` | GET | `/api/wechat-ip/config` |
| 130 | `wechat_ip.py` | PUT | `/api/wechat-ip/config` |
| 131 | `wechat_ip.py` | POST | `/api/wechat-ip/check` |
| 132 | `wechat_ip.py` | GET | `/api/wechat-ip/status` |
| 133 | `tasks.py` | POST | `/api/tasks/runs/{run_id}/stop` |
| 134 | `tasks.py` | POST | `/api/tasks/runs/{run_id}/resume` |

## 说明

- 路由多不等于页面多；很多是配置/日志/通知/用户/运维支撑。
- Web 五段式主链仍是 scan→query→download→normalize→archive。
- 完整功能域说明见 `19-web-win-inventory.md`。
