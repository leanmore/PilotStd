# Telegram Bot Token 轮换操作卡（2026-12-01）

> 背景：0.242 之前通知投递失败的 `error_msg` 曾以明文落库（含 `/bot<token>/`），该 token 视为已泄漏。
> 0.242 起落库前统一脱敏（只止血新数据），**历史 token 必须轮换**。
> 影响面：仅 Telegram 通知渠道；轮换期间该渠道通知会失败（已配置到的其它渠道不受影响）。

## 一、轮换步骤（约 3 分钟）

1. 打开 Telegram，私聊 **@BotFather**；
2. 发送 `/revoke` → 选择目标 Bot → 按提示确认；
   - BotFather 会返回**新 token**（形如 `123456789:AA...`），旧 token **立即失效**；
3. 把新 token 写入运行配置（二选一，优先环境变量）：
   - **推荐：环境变量** `PILOTSTD_TELEGRAM_BOT_TOKEN=<新 token>`（0.242 密钥治理：env 优先级最高，且不会被 save() 固化进 config.json；改后需重启容器生效）；
   - 或在 Web「设置 → 通知 → Telegram」粘贴新 token 保存（加密落库，界面只回显掩码）；
4. 确认 `chat_id` 未变化（`/revoke` 不影响 chat_id；若 Bot 被重新加入会话才需更新）。

## 二、验证清单（逐条打勾）

| # | 检查 | 预期 |
|---|---|---|
| 1 | 容器重启后 `/api/health` 正常 | `status=ok` |
| 2 | Web 设置页 Telegram 配置显示 token 为 `***`（后 4 位） | 不回显明文 |
| 3 | 点击「测试发送」（或调用渠道测试接口） | Telegram 收到测试消息 |
| 4 | `notification_log` 最近 Telegram 行 `status=success` | 无投递失败 |
| 5 | 用旧 token 手工调 `sendMessage` | 返回 401（确认旧 token 已失效） |
| 6 | 抽查 `notification_log.error_msg`：`SELECT COUNT(*) FROM notification_log WHERE error_msg LIKE '%bot%:%'` | 新数据为 0（历史行可能非 0，仅记录） |
| 7 | 配置来源确认：env 生效时不落 config.json | `git grep`/`docker exec cat config.json` 无明文 token |

## 三、回滚

- 若新 token 配置错误：再次 `/revoke` 生成新 token 并更新配置（旧 token 不可复用）；
- 通知渠道可在设置页临时关闭 Telegram，避免失败告警刷屏（0.242 投递失败已按渠道+错误类型 1h 聚合）。

## 四、轮换后告知

轮换完成并验证第 1~6 项后告知运维方；运维方会：
- 抽查生产 `notification_log` 确认无新明文 token；
- 更新本文档的时间与执行人；
- 在 `docs/onboarding/08-known-boundaries.md` 的密钥治理边界处标注「已完成轮换」。
