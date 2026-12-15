# Web 设置归属审计（2026-12-15）

> 范围：`pilotstd/core/config/settings_schema.py` 中 Web 设置页当前展示的 31 个 `SettingDef` 键。
> 判据：先查服务端（`docker` + 非 UI 的 `pilotstd`）运行期读取点；没有再查 Win 客户端（`pilotstd/ui`）读取点；两端都没有则记为**死项**。
> 本审计不把设置页自己的 `GET/PUT` 读写当作运行期消费点（`docker/api/settings.py` 被排除）。

## 逐键结论

| 键 | 服务端读取点 | Win 读取点 | 结论 / 处理 |
|---|---|---|---|
| `storage.root_dir` | 有（配置/文件定位） | 有 | Web `both`，保留 |
| `storage.expire_folder` | 有（归档/有效性） | 有 | Web `both`，保留 |
| `storage.downloads_dir` | **无** | 仅设置页读写，无运行期消费者 | **死项**；从 Web schema/API 移除，Web「存储」不再展示 |
| `organize.auto_clean_source` | 有（归档清理） | 有 | Web `both`，保留 |
| `file.clear_readonly` | 无（服务端不消费） | 有（清理处理器 `ensure_clear_readonly`） | **客户端项**；从 Web schema/API 移除，移入 `CLIENT_SCHEMA`，Win 保留 |
| `tasks.auto_scan_enabled` | 有（Docker 调度器） | 无 | Web `server`，保留 |
| `tasks.auto_scan_cron` | 有（Docker 调度器） | 无 | Web `server`，保留 |
| `network.proxy` | **无** | 仅设置页读写，无运行期消费者 | **死项**；从 Web schema/API 移除，Web「网络」Tab 一并下线（无服务端字段） |
| `network.ua_rotation` | **无** | 仅设置页读写，无运行期消费者 | **死项**；从 Web schema/API 移除，Web「网络」Tab 一并下线 |
| `query.query_interval` | 有（查询引擎） | 无 | Web `server`，保留 |
| `query.use_cache` | 有（查询缓存） | 有 | Web `both`，保留 |
| `query.announcement_api_key` | 原先由服务端 HTTP 读取（A2 后不再需要） | 有（冻结 exe 的对端公告缓存 HTTP） | **客户端项**；从 Web schema/API 移除，移入 `CLIENT_SCHEMA`，Win 保留 |
| `query.use_announcement_match` | 有（A2 后查询子系统本地读取） | 有 | **新增到 Web，`scope=both`**；Web 可读写，Win 保留对端 HTTP 路径 |
| `scan.skip_folders` | 有（扫描器） | 有 | Web `both`，保留 |
| `scan.extensions` | 有（扫描器） | 有 | Web `both`，保留 |
| `scan.exclude_patterns` | 有（扫描器） | 有 | Web `both`，保留 |
| `appearance.login_bg` | 有（登录背景接口） | 无 | Web `server`，保留 |
| `tasks.auto_announce_enabled` | 有（Docker 调度器） | 无 | Web `server`，保留 |
| `tasks.auto_announce_cron` | 有（Docker 调度器） | 无 | Web `server`，保留 |
| `tasks.date_reminder_enabled` | 有（Docker 调度器） | 无 | Web `server`，保留 |
| `tasks.date_reminder_cron` | 有（Docker 调度器） | 无 | Web `server`，保留 |
| `tasks.auto_health_check_enabled` | 有（Docker 调度器） | 无 | Web `server`，保留 |
| `tasks.auto_health_check_cron` | 有（Docker 调度器） | 无 | Web `server`，保留 |
| `tasks.auto_archive_retry_enabled` | 有（Docker 调度器） | 无 | Web `server`，保留 |
| `tasks.auto_archive_retry_cron` | 有（Docker 调度器） | 无 | Web `server`，保留 |
| `ocr.provider` | 有（OCR 选择） | 有 | Web `both`，保留 |
| `ocr.baidu_api_key` | 有（OCR 凭据） | 有 | Web `both`，保留 |
| `ocr.baidu_secret_key` | 有（OCR 凭据） | 有 | Web `both`，保留 |
| `ocr.tencent_secret_id` | 有（OCR 凭据） | 有 | Web `both`，保留 |
| `ocr.tencent_secret_key` | 有（OCR 凭据） | 有 | Web `both`，保留 |
| `ocr.aliyun_access_key_id` | 有（OCR 凭据） | 有 | Web `both`，保留 |
| `ocr.aliyun_access_key_secret` | 有（OCR 凭据） | 有 | Web `both`，保留 |

## 处理结果

- `SettingDef` 新增 `scope`（`server`/`client`/`both`）与 `consumer`（一句可核对说明）；缺少即构造失败，归属门禁另有反例测试。
- Web schema 只返回 `server`/`both`；`CLIENT_SCHEMA` 保存 2 个 Win 客户端专用项，Web API 不返回、不接收写入。
- `/api/settings`: 移除上述 3 个死项与 2 个客户端项的读/写；新增 `query.use_announcement_match` 读写；`/api/settings/metadata` 与 Web Tab 键表移除空的 `network` Tab；Win 设置页的客户端项（含 `query.announcement_api_key`）保持不动。
- 死项在 Win 设置页仍存在但无运行期消费者；本轮只完成 Web 归属清理，Win 侧字段清理/接线需在 Win 交付面回归时决定（不作为本版 Web 验收依据）。
- 新归属门禁：`tests/test_settings_scope_gate.py`（实际 27 Web + 2 client 定义；缺失 scope、Web 混入 client、各端 consumer grep 均有断言与反例）。
