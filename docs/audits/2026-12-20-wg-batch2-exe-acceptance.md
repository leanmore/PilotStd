# WG批2 v0.279.0 新exe真机验收（2026-12-20）

## 发布物
- Release v0.279.0：id `489701730`，published `2026-12-20T04:23:08Z`，asset `PilotStd-v0.279.0-win64.zip`（217,358,763 bytes）；main `8564f649a48dfdf297bffa6bcddd625dd010fdf7` push CI 15/15 success。
- 解压到 `C:\Temp\wg279-exe\app\PilotStd.exe`（218,137,838 bytes），便携隔离数据目录 `app\data`，未使用生产库。

## 实跑与证据（本目录截图由CUA抓取新exe真实窗口）
- `--selfcheck` PASS；正常进程启动并初始化真实隔离DB：schema v94，存在 win_query_history/win_announcement_favorites/notification_log。
- `01-announcement-list.png`：公告管理（本机）实际显示3条本地公告（已解析2标准/待解析/失败，失败角标2）；`02-announcement-detail.png`：选择已解析公告后真实显示原文摘要+2条标准明细+解析引擎。
- **WG-03收藏重验（已纠正验收记录）**：`15-favorite-persisted.png`：先在标准明细表选中第一行 GB/T 279-2020（按钮由禁用变为可用），再点收藏后列表显示★1、标准行收藏列显示★。重启exe后只读DB `win_announcement_favorites` 仍有 `('GB/T 279-2020', last_record_id=711)`。先前“坐标点击未持久化”是验收点击落在了按钮上边界之外，遗漏有效点击；不是产品缺陷。源码真实 QTest.mouseClick 回归也 passed。
- `04-query-history-list.png`/`05-query-history-detail.png`：查询历史1批、输入/结果数/站点/批次；详情真实显示found结果与未收录站点失败错误原文。
- `06-notification-log.png`/`07-notification-log-detail.png`：通知日志2条desktop成功/失败均显示；选中失败行详情显示错误+原因码network。
- `08-standard-status.png`：标准状态四卡现行/已废止/即将实施/未知各1，列表4行（file_index口径）。
- `09-backup-list-legacy.png`：显示受管退出/手动快照和旧根pilotstd.db.bak“旧版本不可直接恢复”；`10-backup-manual-created.png`：点击立即创建手动备份成功，新 `pilotstd_manual_20261220_080258_967582.bak` 落app/data/backups；`11-backup-preflight.png`：预检报告ok=true；`12-backup-restore-confirm.png`：确认提示会停worker、关库、替换并退出重启；`13-backup-restore-success-restart.png`：恢复成功提示重启；确认后应用进程真实退出，新实例重启成功 `14-restarted-main.png`。
- 恢复后只读DB：schema94，announcements3/records2/fetch_failures3/win_query_history1/notification_log2/file_index4；出现 `pilotstd_prerestore_20261220_160313.bak` 安全备份；旧根.bak字节仍为 `LEGACY-ROOT-BACKUP-KEEP-UNMODIFIED`。

## 边界
- 新exe过程为隔离副本合成种子数据（不是生产用户数据）；OBS-08真实浏览器证据见另一目录。

## CI flake 记录
- main docs合并 `1a0c7d15` push run `50601080178` attempt1：test-gui-unit(1) `test_auto_pipeline_emits_events` 60s超时并连坐两条worker_lifecycle；同代码8564f649与PR264 CI均green。按用户指令先 `rerun-failed-jobs`；attempt2该shard completed **success**，run final status success。按 flake 记录，不写 attempt1 全绿，也不据此改代码。
