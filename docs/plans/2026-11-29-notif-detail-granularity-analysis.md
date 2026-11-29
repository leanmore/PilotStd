# 任务包分析：通知正文颗粒度补全（feat/notif-detail-granularity）

> 目标分支：`feat/notif-detail-granularity`（基线 `origin/main=0.227.0`），版本目标 `0.232.0`。
> 本文按 AGENTS.md §0.0 的 6 项填写；执行前先落分析，再改代码。

## 1. 问题归属

| # | 问题 | 归属（路径 / 入口） |
|---|---|---|
| 1 | 高价值事件 `NotificationMessage.body` 为空（生产 `notification_log.body=''`） | `pilotstd/core/notification/_builders_*.py`（52 个构建器中仅 3 个显式设置 body）；构建出口 `pilotstd/core/notification/manager.py::_build_message`（唯一汇聚点） |
| 2 | 通知日志落库没有正文兜底 | `pilotstd/core/notification/_manager_ops.py::NotificationOps.log`（直接写 `msg.body`） |
| 3 | 前端日志详情是否展示正文 | `web/src/views/NotificationLogsView.vue:197`（`detailItem.body`）＋ `web/src/locales/{zh-CN,en,zh-TW}.json` 的 `notification.logs.field.body` |
| 4 | 「颗粒度 vs 防打扰」概念未落到文档 | `docs/reference/notification-user-guide.md`（用户口径）、`docs/architecture/modules/core.md`（代码口径）、`docs/onboarding/08-known-boundaries.md` |

**取证（生产 v0.227，近 7 天 `notification_log` 按事件统计 `body=''`）**：
`announce_fetch_summary` 16/16、`announcement_fetch_complete` 16/16、`scan_empty` 14/14、
`notification_delivery_failed` 3/3、`auto_backup` 2/2、`scan_complete` 2/2、`batch_download_complete` 2/4；
`archive_complete` 0/20（已显式设置 body 的好例子）。本地渲染探针复现：细节只在 `blocks`、`msg.body` 为空。

## 2. 类别聚合

**问题类 A：正文（body）空 + 细节只存在于 blocks**（根因同类，一次统一修）
- A1 构建器只填 blocks（`scan_complete` / `scan_empty` / `announce_fetch_summary` /
  `announcement_fetch_complete` / `batch_download_complete` / `auto_backup` / `quota_exhausted` /
  `defense_probe_alert` / `data_reconcile_alert` / `notification_delivery_failed` /
  `notification_delivery_recovered`）。
- A2 侧链写入 `notification_log.body` 无兜底（任何直接构造消息的路径都写空）。
- A3 类内潜在同类：其余 39 个构建器同属 A1 形态——**不逐个改**，在构建出口统一生成。

**问题类 B：概念混用**（「颗粒度」被当成「条数少」）
- B1 文档需给出可检验定义：颗粒度＝**每条正文信息量**；防打扰＝**同质重复条数**。
- B2 两类配置键分列：防打扰 `notification.suppress_nochange` / 批级汇总 / 投递失败窗口聚合；
  颗粒度（正文信息量，无独立开关，由 body 契约保证）。

**问题类 C：可观测性**（日志/导出无正文 → 无法审计）
- C1 `NotificationOps.log` 兜底渲染正文（≤2000 字符）。
- C2 前端详情展示 `body`（已实现，确认 + 文档化，不改代码）。
- C3 契约测试锁住：表驱动 14 个事件 body 非空且含关键计数/失败样本。

## 3. 改动面与依赖

| 文件 | 改动 | 冲突点 |
|---|---|---|
| `pilotstd/core/notification/renderer_base.py` | 新增统一正文生成：`text_body()` / `truncate_body()` / `ensure_body()`（复用现有 `BlockRenderer`，列表块正文只取前 4 条） | 渲染层共享文件；G-010 有效行余量充足（当前 166 左右） |
| `pilotstd/core/notification/manager.py` | `_build_message` 出口调用 `ensure_body`（含 fallback 分支） | G-049 限 340 有效行（当前 333，只 +2） |
| `pilotstd/core/notification/_manager_ops.py` | `log()` 的 body 空时回退渲染文本（≤2000 字符） | G-049 限 350（当前 339） |
| `pilotstd/i18n/{zh_CN,zh_TW,en}.json` | 新增 `notification.body.truncated` 三语键 | G-047 / 三语键数一致门禁 |
| `tests/test_notification_body_granularity.py`（新增） | 表驱动 14 事件 + 防打扰不损颗粒度 + 落库回退 | G-013（feat 带测试） |
| `docs/reference/notification-user-guide.md` | 新增「颗粒度 vs 防打扰」章节（用户口径 + 例子 + 配置键） | G-052 文档漂移（数字声明/配置键必须真实） |
| `docs/architecture/modules/core.md` | 通知章节补正文契约（G-031 强制同步目标） | 与其它 lane 的 core.md 改动可能重叠 |
| `docs/onboarding/08-known-boundaries.md` | 新增边界 #28（正文空已修） | 与 #27 同段，注意合并冲突 |
| `docs/onboarding/26-fix-dossiers.md`、`27-implementation-log.md` | 回写 dossier + 实施记录 | 追加段，冲突面小 |
| `VERSION` / `pilotstd/__init__.py` / `CHANGELOG.md` | 0.227.0 → 0.232.0 | 并行 lane 可能同改版本号 |

**共享门禁**：G-010 / G-031 / G-047 / G-048（不新增 `.py`，计数不变）/ G-049 / G-052 / G-013。

## 4. 并行 / 串行判定

- 单 lane 串行（本 worktree 独立）：helper → 接入 → 测试 → 文档 → 版本 → 门禁。
- 依赖顺序硬约束：`renderer_base` helper 先行；`manager` / `_manager_ops` 依赖它；
  测试依赖三处代码；文档与测试可并行起草，最终一起跑门禁。
- 与其他 lane 的隔离：独立 worktree + 分支；不改 `pilotstd/download/`、`pilotstd/query/`、`.github/`。

## 5. 验收方式

| 条目 | 判据 |
|---|---|
| 正文补全 | 表驱动 14 事件：`body` 非空、长度 ≥20、含关键数字/失败样本；`body` ≤6 行 |
| 统一 helper | 单个 helper 覆盖全部构建器；构建器文件零改动（除已有 3 个显式 body） |
| 落库兜底 | 构造 `body=''` 的消息写 `notification_log` → 行的 `body` 非空且 ≤2000 字符 |
| 防打扰不损颗粒度 | 开 `suppress_nochange`：`scan_empty` 不发；同批 `archive_complete` 照发且 body 仍含 counts/失败样本；聚合后 body 仍含 counts |
| 前端确认 | `NotificationLogsView.vue` 详情含 `detailItem.body`，三语 `notification.logs.field.body` 均存在 |
| 文档 | 用户指南「颗粒度 vs 防打扰」章节 + 两类配置键；core.md 同步；G-052 绿 |
| 门禁 | `pytest tests/test_notification*.py -q`、`bash scripts/check_all.sh --fast --guards --local`、`--ci` 全绿 |

## 6. 门禁与约束预检

- **G-010**：`renderer_base.py` 307 行/166 有效行（新增 ~70 有效行仍 <400）；`manager.py` 333→335（G-049 ≤340）；
  `_manager_ops.py` 339→~343（G-049 ≤350）。**不新增 `.py`**，`_builders_task_results.py`（333 有效行）不增长。
- **G-031**：改 `pilotstd/core/` ⇒ 同批改 `docs/architecture/modules/core.md`（block 模式）。
- **G-047**：新增用户可见文案一律走 i18n 三语；开发日志允许 `# i18n-allow`。
- **G-048**：不新增模块，`core.md`「子模块数」保持 150（改动后仍需复核）。
- **G-052**：文档不写死事件数/API 数；新配置键必须真实存在（本批不新增配置键，只引用既有键）；
  i18n 键以反引号出现在文档时会被识别为 i18n 键（已存在的 `notification.body.truncated` 放行）。
- **G-013**：feat 提交必须带测试（新增测试文件）。
- **前端四件套**：不改 `web/`（详情页已展示 body），故不触发；若后续要加断言再补。
- **不改变阈值/渠道发送逻辑**：不改政策表、聚合窗口、渠道实现；只在构建出口补 body。
- **已知偏离**：任务清单中的 `auto_health_check` 在代码中**不是事件**（`EventSpec` 无此键），
  它作为定时任务失败时走 `task_execution_failed`（`_builders_system._TASK_NAME_KEY_MAP` 已含该任务名）。
  本批按「生产实际事件」验证：`task_execution_failed(task_name=auto_health_check)` 的 body 含任务名/错误，
  并在文档与测试中注明该别名，不新增事件（新增事件会触发事件总数/矩阵/覆盖率多处联动，超出本 lane 范围）。
