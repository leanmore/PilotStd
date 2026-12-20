# WG 批2实施记录（2026-12-20，v0.279.0）

基线 main `5b637eb0`（v0.278.0，OBS-08已合并）；用户四项批2决定及后续补充。

- WG-06：v94 `win_query_history`（manual、无user_id、正常有结果对象才记，未收录/站点失败也记，异常/取消/空结果不记，200批上限）；`local_history.py`、QueryWorker钩子、facade；三语只读查询历史Dialog列表+详情。后端3+真实Dialog1 passed。
- WG-05：`NotificationManager.send_event`仅在本地sink存在且system无管理员时本地单owner兜底，Web无sink仍拒；`_dispatcher._deliver_local_sink`启用时托盘成功/失败写desktop日志，通知关闭仅skipped不投托盘不写sent；新4例+既有通知回归共34 passed；NotificationLogDialog全库不按账号过滤+真实Dialog1 passed。
- WG-07：StandardStatusDialog复用StandardService `file_index.status`四卡，未知=未知桶-upcoming，非validity；真实Dialog/四桶映射1 passed。
- WG-08：backup_admin受管`<data>/backups`、手动/退出前缀、旧根.bak只读不可恢复不删不改名；退出改用create_exit_backup；对话框创建/预检/确认回调；MainWindow回调预检→停worker→关库→令牌恢复→退出强制重启；不接prune。后端2+真实Dialog1 passed。
- 门禁：ruff/G-010/G-012/G-064/precommit通过；version准备v0.279.0。待PR CI/main push/Release/新exe真机验收；未完成前不写已发布。
