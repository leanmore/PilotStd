# 通知系统覆盖度基线

> 生成日期：2026-09-26 ｜ 审计工具：[`scripts/audit_notification_coverage.py`](../../scripts/audit_notification_coverage.py)
> 用途：**新增事件的准入基线**。任何新增通知事件必须在本表中达到三个维度全 ✅ 才允许合入。
> 本文档由脚本实际扫描生成，**禁止手工编辑矩阵行**——改代码后重跑脚本并同步本文件。

---

## 一、审计方法（三维度判定标准）

| 维度 | 数据源 | 合格标准 | 性质 |
|------|--------|---------|------|
| **i18n** | `pilotstd/i18n/{zh_CN,zh_TW,en}.json` | 该事件构建器调用的全部 `t()` 键在**三语中齐备** | 阻断 |
| **端到端测试** | `tests/test_notification_e2e.py` 的 `EVENTS` | 事件出现在 EVENTS 中，**且 `trigger_file` 物理存在** | 阻断 |
| **审计留痕** | 触发文件内的 `write_audit(` | **安全类**事件（`security_*` / `notification_credential_changed`）必须有；业务类标注 `N/A` | 阻断（仅安全类） |
| **术语登记** | `docs/governance/glossary.json` | 构建器键在术语表登记 | 跟踪（不阻断） |

**扫描实现**：全部用 AST（非正则）——`ALL_EVENTS` 是**带类型注解的赋值**（`ast.AnnAssign`），
且其元素是常量名（`EventDef(EVENT_X)`）而非字符串字面量，故需两段解析；`EVENTS` 列表用
括号配平 + `ast.literal_eval`。

**已验证的审计发现（本基线的直接产出）**：

| 发现 | 性质 | 处置 |
|------|------|------|
| `batch_query_summary` / `query_failed` / `query_empty` 的 `trigger_file` 指向**已不存在的** `pilotstd/manager/facade/_query_exec.py`（真实触发在 `_query_subsystem.py:230/246/251`） | 测试元数据失真——会让覆盖度断言"有触发点"变成假绿 | **已修** |
| `notification_credential_changed` / `security_password_changed` / `security_token_refreshed` 的 `trigger_file` 记为 `security_notifier.py`（投递管道），而安全动作与审计在 **API 端点** | 元数据失真——审计维度会误判为"无审计" | **已修**（改指端点） |

---

## 二、覆盖度矩阵（46 事件 × 4 维度）

图例：✅ 通过 ｜ ⚠️ 跟踪项未达标（不阻断）｜ ❌ 阻断缺口 ｜ N/A 业务事件无安全语义

<!-- BEGIN GENERATED MATRIX -->

| 事件 | i18n | 术语 | e2e | 审计 | 构建器 |
|------|------|------|-----|------|--------|
| `archive_complete` | ✅ | ✅ | ✅ | N/A | `_build_archive_complete_message` |
| `standard_status_changed` | ✅ | ⚠️ | ✅ | N/A | `_build_standard_status_changed_message` |
| `standard_first_registered` | ✅ | ⚠️ | ✅ | N/A | `_build_standard_first_registered_message` |
| `announcement_fetch_complete` | ✅ | ⚠️ | ✅ | N/A | `_build_announcement_fetch_complete_message` |
| `auto_backup` | ✅ | ⚠️ | ✅ | N/A | `_build_auto_backup_message` |
| `announcement_check_complete` | ✅ | ⚠️ | ✅ | N/A | `_build_announcement_check_complete_message` |
| `batch_download_complete` | ✅ | ⚠️ | ✅ | N/A | `_build_batch_download_complete_message` |
| `auto_scan_failed` | ✅ | ⚠️ | ✅ | N/A | `_build_auto_scan_failed_message` |
| `validity_batch_report` | ✅ | ⚠️ | ✅ | N/A | `_build_validity_batch_report_message` |
| `validity_round_summary` | ✅ | ⚠️ | ✅ | N/A | `_build_validity_round_summary_message` |
| `validity_standard_failed` | ✅ | ⚠️ | ✅ | N/A | `_build_validity_standard_failed_message` |
| `validity_system_failed` | ✅ | ⚠️ | ✅ | N/A | `_build_validity_system_failed_message` |
| `image_update_available` | ✅ | ⚠️ | ✅ | N/A | `_build_image_update_available_message` |
| `batch_query_summary` | ✅ | ⚠️ | ✅ | N/A | `_build_batch_query_summary_message` |
| `trust_ip_update` | ✅ | ⚠️ | ✅ | N/A | `_build_trust_ip_update_message` |
| `worker_error` | ✅ | ⚠️ | ✅ | N/A | `_build_worker_error_message` |
| `date_reminder` | ✅ | ⚠️ | ✅ | N/A | `_build_date_reminder_message` |
| `download_failed` | ✅ | ⚠️ | ✅ | N/A | `_build_download_failed_message` |
| `archive_abandoned` | ✅ | ⚠️ | ✅ | N/A | `_build_archive_abandoned_message` |
| `normalize_complete` | ✅ | ⚠️ | ✅ | N/A | `_build_normalize_complete_message` |
| `scan_complete` | ✅ | ⚠️ | ✅ | N/A | `_build_scan_complete_message` |
| `task_execution_failed` | ✅ | ⚠️ | ✅ | N/A | `_build_task_execution_failed_message` |
| `scan_empty` | ✅ | ⚠️ | ✅ | N/A | `_build_scan_empty_message` |
| `query_failed` | ✅ | ⚠️ | ✅ | N/A | `_build_query_failed_message` |
| `query_empty` | ✅ | ⚠️ | ✅ | N/A | `_build_query_empty_message` |
| `archive_failed` | ✅ | ⚠️ | ✅ | N/A | `_build_archive_failed_message` |
| `announcement_fetch_failed` | ✅ | ⚠️ | ✅ | N/A | `_build_announcement_fetch_failed_message` |
| `normalize_failed` | ✅ | ⚠️ | ✅ | N/A | `_build_normalize_failed_message` |
| `expire_standard_moved` | ✅ | ⚠️ | ✅ | N/A | `_build_expire_standard_moved_message` |
| `replacement_not_found` | ✅ | ⚠️ | ✅ | N/A | `_build_replacement_not_found_message` |
| `quota_exhausted` | ✅ | ⚠️ | ✅ | N/A | `_build_quota_exhausted_message` |
| `announce_fetch_summary` | ✅ | ⚠️ | ✅ | N/A | `_build_announce_fetch_summary_message` |
| `favorite_created` | ✅ | ⚠️ | ✅ | N/A | `_build_favorite_created_message` |
| `download_started` | ✅ | ⚠️ | ✅ | N/A | `_build_download_started_message` |
| `download_complete` | ✅ | ⚠️ | ✅ | N/A | `_build_download_complete_message` |
| `favorite_abandoned_summary` | ✅ | ⚠️ | ✅ | N/A | `_build_favorite_abandoned_summary_message` |
| `notification_delivery_failed` | ✅ | ⚠️ | ✅ | N/A | `_build_notification_delivery_failed_message` |
| `notification_delivery_recovered` | ✅ | ⚠️ | ✅ | N/A | `_build_notification_delivery_recovered_message` |
| `notification_credential_changed` | ✅ | ⚠️ | ✅ | ✅ | `_build_notification_credential_changed_message` |
| `security_password_changed` | ✅ | ⚠️ | ✅ | ✅ | `_build_security_password_changed_message` |
| `security_token_refreshed` | ✅ | ⚠️ | ✅ | ✅ | `_build_security_token_refreshed_message` |
| `security_login_failed` | ✅ | ✅ | ✅ | ✅ | `_build_security_login_failed_message` |
| `task_progress` | ✅ | ⚠️ | ✅ | N/A | `_build_task_progress_message` |
| `desktop_toast` | ✅ | ⚠️ | ✅ | N/A | `_build_desktop_toast_message` |
| `auto_pipeline_summary` | ✅ | ⚠️ | ✅ | N/A | `_build_auto_pipeline_summary_message` |
| `defense_probe_alert` | ✅ | ⚠️ | ✅ | N/A | `_build_defense_probe_alert_message` |

<!-- END GENERATED MATRIX -->

**汇总**：i18n **39/39** ｜ e2e **39/39** ｜ 安全事件审计 **4/4** ｜ 术语登记 **1/39**（跟踪项）

---

## 三、缺口分类与处置

### A 类（必须修）——**本批已清零**

| # | 缺口 | 处置 |
|---|------|------|
| A-1 | 3 个事件 `trigger_file` 指向已删除的 `_query_exec.py` | 已修正为 `_query_subsystem.py` |
| A-2 | 3 个安全事件 `trigger_file` 记为投递管道而非触发端点，致审计维度误判 | 已修正为对应 API 端点 |

**结论**：i18n 键齐备率 39/39、e2e 覆盖率 39/39、安全事件审计 4/4——**A 类为零**。

### B 类（建议修，本批仅记录）

| # | 缺口 | 影响 | 建议 |
|---|------|------|------|
| B-1 | **glossary 只登记 40 / 221 个 `notification.*` 键**（38 个事件的文案键未登记） | G-044 的**三层检查覆盖范围不同**（源码核实：`check_terminology.py:_check_key` / `_check_term_consistency`）：① 三语**存在性**与 ② 禁用词/别名 -> **全部 221 个作用域内键**（作用域外 478 键不检查）；③ 术语三语**值与术语表严格相等** -> **仅 40 个登记键**。故其余 181 键的**值**无标准答案可比对（改简体忘改繁体不会被拦），但键**存在性**已全量校验 | 分批登记：优先高频事件（`scan_*` / `download_*` / `archive_*` / `validity_*`），每批 20–30 键。**不建议一次性全量**——术语表是"受控词汇表"不是"全量字典"，无限扩张会失去治理意义 |
| B-2 | **已收敛（2026-10-03 步 B D4 + D6）**：e2e `EVENTS` 曾为人工维护的 `module`/`level`/`aggregation`/`builder_keys` 四字段，G-045 只校验 `trigger_file` 存在性 | **契约现由事件规格派生**（`event_spec.py` ⇒ `EVENTS`），四字段在**规格侧**已被 G-045 **校验**（`levels` 非空且按严重度升序 / `module_key` 三语齐备 / `aggregation` 闭集 / `payload_keys` 非空字符串集 / `builder_ref` 指向真实构建器函数），故"元数据与构建器脱节"的结构性风险已消除（判别力实证：注入 `aggregation` 越界值 → 门禁 exit 1 并报出该事件）。历史实测（本批前）：`level` 声明集合与构建器实际分支集合零漂移；`level` 用 `a/b` 表示**可产出集合**（如 `info/warning`），**按集合读**才对 | 若将来再引入"非派生"的契约副本，仍须按**集合**比对，且构建器 level 可能经局部变量传递（`level = ...` 再 `level=level`），正则提取会漏——必须走 AST |
| B-3 | 测试覆盖为"事件级"而非"渠道级"：仅 `batch_download_complete` 等少数事件有逐渠道渲染断言 | 新增渠道或改渲染器时，多数事件无跨渠道回归网 | 按渠道补渲染断言（`tests/test_notification_renderer.py` 已有基础设施） |

### C 类（设计如此，不予修复）

| # | 项 | 理由 |
|---|----|------|
| C-1 | 35 个业务事件的审计维度为 `N/A` | 业务通知（扫描/查询/下载/归档/时效性/公告）**无安全语义**，写 `audit_logs` 只会淹没真正的安全事件。审计的价值来自稀缺性 |
| C-2 | 安全告警经 `NotificationManager`（硬编码 `user_id=1`）定向 | 告警目标是**系统所有者/管理员**，而非触发操作的用户——这是正确语义。per-user 投递属已登记技术债（设计文档 D-1） |
| C-3 | `notification_credential_changed` / `security_password_changed` / `security_token_refreshed` **不由** `send_event` 投递 | 第 2 批方案 A：凭证类告警必须在**新凭证落库前**送达**旧**渠道，`send_event` 的聚合缓冲与静音时段会把告警推迟到落库之后 → 流向攻击者。故它们**有意豁免** e2e 的"必须有 send_event 触发点"契约（见 `SECURITY_EVENTS_BY_DESIGN_UNTRIGGERED`），改由 `security_notifier` 直连临时渠道同步 `send()` |
| C-4 | 登录失败告警阈值硬编码 `LOGIN_FAILURE_ALERT_THRESHOLD = 5` | 与限流闸门 `MAX_ATTEMPTS=100` **故意解耦**（后者为压测放宽）。**不应**做成用户可写配置——否则攻击者可调高阈值关闭告警 |

---

## 四、新增事件准入检查清单

新增一个通知事件时，必须逐项完成（缺任一项则 e2e 契约或本审计会 FAIL）：

- [ ] **1. 注册事件**：`pilotstd/core/notification/events.py` 加 `EVENT_X` 常量 + 加入 `ALL_EVENTS`
- [ ] **2. 构建器**：在对应 `_builders_*.py` 加 `_build_x_message(data)`；文案一律 `t("notification.<category>.<event>.<field>")`，**调用期取 `t()`**（模块级求值会把语言固化）
- [ ] **3. 重导出与映射**：`_message_builders.py` 加导入；`manager._init_event_builders` 加 `"x": _build_x_message,`（键名与事件名一致）
- [ ] **4. i18n 三语齐备**：`pilotstd/i18n/{zh_CN,zh_TW,en}.json` 同步加键，**占位符集合三语必须一致**
- [ ] **5. 术语登记**：`docs/governance/glossary.json` 加条目（含 `keys`），随后跑 `check_terminology.py`
- [ ] **6. 默认渠道规则**：若事件应默认投递，在 `defaults.py` 加 `notification.rules.<event>`——否则策略表为空时回退 config 也拿不到渠道，事件"注册了但发不出去"
- [ ] **7. e2e 契约**：**自 2026-10-03 步 B D4 起 `EVENTS` 由事件规格派生**——本项**无需手改**；只需确认规格四字段合法（`trigger_file` 必须真实存在且含触发方；G-045 同时校验 `levels`/`module_key`/`aggregation`/`payload_keys`/`builder_ref`）
- [ ] **8. 安全类额外要求**：触发文件必须调用 `write_audit`；若因时序要求绕过 `send_event`，需加入 `SECURITY_EVENTS_BY_DESIGN_UNTRIGGERED` 并写明理由
- [ ] **9. 跑门禁**：`audit_notification_coverage.py`（G-045 本基线）+ `check_terminology.py`（G-044）+ `check_sensitive_endpoint_audit.py`（G-043，若涉及敏感端点）

---

---

## 一-B、渠道派生一致性检查（B1–B4，2026-10-03 步 A C2 增补）

**为什么需要第二类检查**：§一 的四维度只回答"**事件**是否齐备"（数据完备性）；它管不到
"同一事实在**多个落点之间**是否一致"（派生一致性）。渠道声明的唯一来源确立后（步 A C1
引入 `channel_spec.py`），真正的风险从"漏登记"变成"**某处没跟着派生**"——本类检查专治后者。

**⚠️ 命名区分（勿混）**：本节的「B1–B4」是**门禁的检查项编号**；§三 的「A/B/C 类」是
**事件缺口的处置分类**。两者是不同维度，同名纯属巧合。门禁输出中的 `[覆盖度]`/`[派生]` 前缀
同样指**检查族**（A＝事件覆盖度、B＝渠道派生一致性），不是 §三 的缺口类别。

| 编号 | 检查 | **锚定对象（必须非派生）** | 性质 |
|------|------|--------------------------|------|
| **B1** | 声明类 vs 实现类 | `channels/*.py` **源码**中 `NotificationChannel` 的**直接子类名** | 阻断 |
| **B2** | spec 自洽性 | spec **自身**结构（字段非空/名唯一/形态合法/`ctor` 引用有效/`password`↔`type` 自洽） | 阻断 |
| **B3** | 后端无渠道名字面量 | `manager.py`、`docker/api/notification.py` 与 `docker/api/notification_config.py` 的 **AST**（不得残留"与渠道名常量比较"；2026-10-03 步 C 拆分后 API 侧落点迁至后者） | 阻断 |
| **B4** | 前端硬编码棘轮 + 集合一致 | 前端**源码文本**（渠道列表字面量块内的 `key:`/`value:`） | **缓阻断**（见下）+ 集合一致为阻断 |

**为什么每项都必须锚定非派生对象**：若比较双方都由同一来源派生，断言会退化为
"同一来源的两个视图互相验证"——**恒真、判别力为零**。这正是步 A C1 替换掉的旧锁
（`白名单 == _CHANNEL_CLASSES`，两者在 C1 后都由 spec 派生）的毛病。

**扫描实现**（`scripts/_notification_spec_audit.py` + `scripts/_frontend_channel_scan.py`）：
B1/B2/B3 用 **AST**（门禁不 import 被检对象，避免副作用与路径依赖）；B4 用**源码文本**，
且**键集由调用方传入**（不写死 4 个渠道——写死会让新增第 5 渠道在前端完全不可见）。
判定口径：① 只认"渠道键作为**独立字符串字面量**"；② **先剥离 i18n 键字符串再匹配**
（不用整行白名单——实测反例：`{ label: t('notification.channel.wechat'), value: 'wechat' }`
里的 `value: 'wechat'` 会被整行放行漏掉）；③ 跳过整行注释。

### B4 的棘轮：清理方案与过渡期截止点（**已于 C3 收口**）

**状态**：**缓阻断**（不阻断存量、**阻断增量**）。前端在 C2 时点仍硬编码渠道键——
实测 **26 行**（`NotificationConfig.vue` 23 + `NotificationLogsView.vue` 3），
基线记录在 `_notification_spec_audit.FRONTEND_LITERAL_BASELINE`。

**已于 C3 收口**：C3（前端 schema 驱动改造）已落地 ⇒ 前端不再有硬编码渠道键，
基线 `FRONTEND_LITERAL_BASELINE` 由 **26 → 0**，B4 现输出 **`0 行 / 基线 0`**，本项转入**全阻断**
（`> 0` 即任何新增硬编码当场红灯）。过渡期截止点 = C3 落地时，**已达成**。

**清理方案（C3 已逐项落地，逐项可核对）**：

| # | 清理对象 | 动作 | 归属 |
|---|---------|------|------|
| 1 | `NotificationConfig.vue` 的 `CHANNELS` 常量（`:96-101`）与 `channelOpen`（`:103-108`） | 改由 `GET /api/notification/channels` 的响应构建 | C3 F2/F3 |
| 2 | 四处 `for (const ch of ['wechat','telegram','feishu','dingtalk'])` 循环（`:115/:168/:197` 等） | 遍历 API 返回的渠道列表 | C3 F6/F7 |
| 3 | 按渠道的 `if/else` 分支（`:119-134` 回填、`:217-220` 测试参数） | 按 `fields` 通用遍历 | C3 F4/F8 |
| 4 | `chStatus` / `chSeverity` 的渠道特有判定（`:233-255`） | 由 `status_rule` 通用解释器求值 | C3 F9/F10 |
| 5 | 四个 `<template v-if="ch.key === '…'">` 模板块（`:314-385`） | 单个 `v-for="f in ch.fields"` 动态表单 | C3 F11 |
| 6 | `NotificationLogsView.vue` 的 `channelOptions`（`:107-112`）与 `CHANNEL_KEYS`（`:120-124`） | 由 API 的 `label_key` 派生（**顺带修漏 dingtalk**） | C3 L1/L2 |

**过渡期截止点（硬）**：**C3 落地时**。C3 完成后须把 `FRONTEND_LITERAL_BASELINE` 收紧为
**0**；门禁在字面量归零但基线未收紧时会输出 `[派生·B4] …请把基线收紧为 0（否则棘轮失效）`
警告，**防止"只缓不清"**。**不得跨步**（C3 未完成前不得把基线调高，也不得关闭 B4）。

**棘轮语义**（为什么这是"缓阻断"的可执行形式）：`≤` 基线 → 警告；`>` 基线 → **阻断**。
即存量放过、**增量必拦**——新增一行硬编码渠道键当场红灯。

---

## 五、门禁接入状态

| 工具 | 编号 | 阻断 | 接入位置 |
|------|------|------|---------|
| `audit_notification_coverage.py` | **G-045** | 阻断缺口 → 退出码 1（**A 类事件覆盖度 + B1–B4 渠道派生一致性**，B4 已全阻断（基线 0）） | ✅ `check_all.sh --fast` + `ci.yml`（紧跟 G-044） |
| `check_sensitive_endpoint_audit.py` | G-043 | 敏感端点缺 `write_audit` | ✅ `check_all.sh --fast` + `ci.yml` |
| `check_terminology.py` | G-044 | 禁用词命中 / 术语三语不一致 | ✅ `check_all.sh --fast` + `ci.yml` |
| `audit_notification_chain.py` | **G-046** | 静默吞错 / 空文本风险 / 缺空值守卫 | ✅ `check_all.sh --fast` + `ci.yml`（紧跟 G-045，**问题数 79 → 0** 后接入） |

**三个已接入门禁均打印 `[覆盖摘要]`（L-23）**：PASS 之后追加五段式摘要（`范围` /
`检查项` / `检查口径` / `豁免明细`或`跟踪项明细` / `未覆盖说明`），显式声明**检查了什么、
豁免了什么、没检查什么**——否则 PASS 会掩盖空洞（G-044 的术语三语值校验只覆盖
40 个登记键、G-043 的 7 项豁免；G-045 的四字段**已于 2026-10-03 由"未校验"升为"校验"**（规格侧）。

**豁免/跟踪**必须以**逐条名单**呈现，不能只给计数——三处门禁的豁免数据源都可枚举：
G-043 的 7 项待接入路由（含理由）、G-044 的 16 个豁免键 + 10 个豁免词、
G-045 的 38 个未登记术语表的事件。段标题按语义区分（G-045 用「跟踪项明细」）。
格式实现见 `scripts/_gate_coverage_summary.py`（三处门禁共用，改动须同步三处），
契约由 `tests/test_gate_coverage_summary.py`（12 例）锁定。

**G-045 的计数口径（2026-10-03 起）**：`检查项` = **41 事件 + 4 个 B 类检查** = 45；
`检查口径` 按 `A 类`（i18n / e2e / 安全审计 / 术语登记）与 `B1–B4` **分开逐条列出**——
两类检查对象不同（事件 vs 渠道），合并成一个数字会让"总计/通过"不可解释。
B4 的**全阻断**状态（基线 0）在 `检查口径` 与 `未覆盖说明` 两处显式声明。

---

## 六、已修复的遗留项

| # | 遗留项 | 状态 | 修复方式 |
|---|--------|------|---------|
| 1 | **`i18n._lang` 模块级全局导致线程/异步串扰** | ✅ **已修复**（2026-09-26 专项） | `pilotstd/i18n/__init__.py` 的语言状态由模块级 `_lang`/`_current` 改为 `contextvars.ContextVar`；新增 `language()` 上下文管理器（嵌套安全 + 异常路径恢复）；新增 `SUPPORTED_LANGUAGES` / `DEFAULT_LANGUAGE`，非法语言码回退默认并告警。原实现下"另一线程 set_language 会改写本线程看到的语言"，而通知构建器/渲染器/聚合器都在 `ThreadPoolExecutor`（6 文件）与 `asyncio`（8 文件）中调用 `t()`。契约由 `tests/test_i18n_thread_safety.py`（17 例）锁定，其中"子线程免疫其它线程的语言写入"用例经对照实验确证有判别力（旧实现 6/6 被污染）。 |
| 2 | **`_on_timer` 续期末轮跨越硬上界** | ✅ **已修复**（2026-09-26 专项） | `notification/aggregate_buffer.py::_on_timer` 的续期由「固定完整窗口」改为「`min(窗口, 到上界的剩余时间)`」，并在剩余不足 `min(窗口×0.1, 0.05)` 时直接强制发送。**缺陷上界**：`elapsed < MAX` 只保证"下一次续期会超时"，那次续期可能跨过上界**最多一个窗口 w** → 越界上界 `MAX + w`（生产 `w=5s/MAX=300s` 即 305s）。**实测判别**：`window=0.2s/max=0.3s` 时旧实现 409ms（越界 109ms）→ 新实现界内；`tests/test_scheduler_timer_drift.py` 对该比例 1 FAIL / 其余 13 pass。同批把两条发送路径统一移到**锁外**（原早退路径在 `with self._lock` 内发送），并新增"强制发送偏差 ms"告警日志与"续期下次触发时刻"调试日志。**过程更正**：专项前两次分析各错一次——先误判"必然越界一个完整窗口"（`w=5s/MAX=300s` 整除时不越界），后误判"旧实现永不越界"（由整除特例错误推广）；结论以上述实测比例为准。 |
| 3 | **`_extract_topic` 主题分组跨语言失效** | ✅ **已修复**（2026-09-26 专项） | `core/notification_aggregator.py::_extract_topic` 原用**简体中文关键词**猜测主题，故 `失败`（zh_CN）命中而 `失敗`（zh_TW）不命中、英文标题全不命中，其余落到「标题前 8 字符 + `_`」兜底 → **同一事件在不同语言下归入不同分组**；实测 **46 个标题变体 × 3 语言中 65 条**落兜底。修法改为 **i18n 契约驱动**：扫三语语言包取 `notification.*` 下全部 `.title*` 键（47 键，实测 **39/39 可映射到事件**，唯一无关键是 `notification.channel.test.title`），建立「标题 → 主题」**精确索引（134 条）+ 9 条模板正则**（覆盖 `第 {round} 轮…` 裸值占位符与 `Scan Complete ({failed} unrecognized)` 计数形态）；生成正则时**仅把紧邻占位符的字面空白转为弹性 `\s*`**——否则占位符取空值时「通配符与字面空格争抢同一空格」会让 `Scan Complete ( unrecognized)` 失配（该缺陷由第三轮审核带出；首次修复用「折叠空白」机制错误且不生效，已改为弹性空白，实测完整形正则独立命中）；「括号去掉」变体**只针对含占位符的括号组，并连同其前导空白一并删除**——否则英文会留下尾随空格（`Scan Complete `）而与静态标题字面`Scan Complete` 不相等，成为**死正则**（第五轮审核发现；中英原本不对称）；**构建期冲突检测**——同一标题若推导出不同主题则告警（实测 0 冲突）。原简体关键词表保留为回退层（自定义标题向后兼容）。**终检（用渲染器同款 `str.format` 构造样本）**：标题变体（三语合计）**138 = 静态 132 + 动态 6**；动态 6 变体 × 12 取值 = 72 样本；**总样本 204，兜底 0**；跨语言主题不一致事件 **0**。**测试有效性前提**：样本必须用 `str.format` 而非 `re.sub` 构造——后者会产出渲染器**不会产出**的形态（如 `Scan Complete ()`），据此断言属无效验证（曾因此得出错误结论）。**实际生效范围（实测）**：全库唯一调用点，平台层调用方传 `_("download_results_title")` 这类静态键，故现实收益是"UI 切繁中/英文后分组重新正确"。**边界现状**：`第 {round} 轮…` 取空串渲染为双空格亦**能命中**（弹性空白覆盖），但该输入实际不可达（调用方恒传 `round = round_count + 1 ≥ 1`）；非 i18n 自定义标题的跨语言合并**不在范围内**（`TestCustomTitleBoundary` 锁定）。契约由 `tests/test_notification_aggregator_topic_i18n.py`（**53 例**）锁定。同批确认 `_BUFFER_WINDOW = 0.3s` **设计意图正确、不变更**——桌面 toast 合并窗口，与服务端 `DEFAULT_WINDOW_SECONDS = 5.0s` 分属两条独立链路（`TestBufferWindowIntent`）。 |

### L-01：敏感端点审计（G-043 升级为函数级判定）

- **判定升级**：G-043 原为**模块级**判定（同文件任一端点有 `write_audit` 即整模块通过），
  实测该口径对 4 个敏感路由"通过"是**对的但理由不全对**：其中 3 个（`update_config` /
  `api_change_password` / `login`）的审计**经同模块辅助函数**实现
  （`_persist_config_and_audit` / `_audit_password_change` / `_notify_login_failure`），
  故"只看函数体"会**假 FAIL**；而"展开同模块全部辅助函数"又会因
  `trigger_cleanup → get_stats` 这类非审计调用**假 PASS**。
  → 采用 **`AUDIT_WRAPPERS` 显式注册表**（当前 8 条，含 `write_audit` 本体）+
  `validate_wrappers()` 自校验（每条必须真的调用 `write_audit`）。
  **本方案以人工维护注册表换取判定精确性，不是消除依赖**。
- **接线范围**：`EXEMPT_ROUTES` 由 7 项**清空为 0**——6 项 P1/P2 端点（用户增删 / 自助注册 /
  日志批删 / 缓存清理 / 手动备份）共 **24 处出口**（成功 8 + 失败 16，按 HTTP 状态码区分）
  全部接入审计；`POST /query` 本就函数可达 `write_audit`，移出豁免。
- **B 类补漏（出口级，非端点级）**：两个已合规端点内部各有一处遗漏出口——
  `notification.py` 的掩码字段预校验失败（400）补 `NOTIFICATION_CREDENTIAL_CHANGE_REJECTED`；
  `auth.py` 的锁定超限（429）补 `LOGIN_ATTEMPT_BLOCKED`（含 **S2 时间闸门**去重：
  该路径不写 `login_attempts`，计数停滞在阈值上，故不能用"恰好等于阈值"判断）。
- **L2（出口覆盖）的定位：《接线约定，不进入 G-043 判定》**
  G-043 只做 **L1（函数可达 `write_audit`）**。"产生状态变更的出口"无法纯静态判定
  （需理解语义），故 L2 由**接线时遵守 + 测试断言**承担，而非门禁。
  **本批 24 处接线已按 L2 处理**。
- **清单完备性（本次补）：只提示、不阻断**
  上述判定只覆盖 `SENSITIVE_ROUTES` + `EXEMPT_ROUTES` **清单内**的路由——清单外的新增
  路由不被拦截（实测 **55 个**状态变更路由未登记，如 `PUT /api/notification/policy`
  改通知策略、`POST /api/upload`）。已在 `[覆盖摘要]` 的「检查口径」与「未覆盖说明」中
  显式给出未登记**数量与前 10 项**（每项标注 `[已有审计]` / `[无审计]`）。
  **不阻断的理由**：判定"哪个路由敏感"需**语义理解**（`POST /api/scan` 与
  `PUT /api/notification/policy` 都改状态，敏感度不同），无法纯静态判定——与 L2 的
  处理原则一致：无法静态判定者交给人，不进阻断。
  判别测试：`tests/test_gate_unregistered_routes.py`（10 例，含 5 项注入验证）。

### L-08：`audit_notification_chain.py`（G-046）

- **判定缺陷与修复**（问题数 **79 → 0**）：
  1. **A-1 `empty_text_risk` 是恒真式**：`(not has_body_kwarg) or empty_return`——40 个
     构建器**无一填写 `body`**（正文载体是 `blocks`）→ 40/40 全误报；且没看 `blocks`/`title`，
     而 `manager.py` 的硬约束是三者**至少一项非空**。改为"三者皆空才报"。
  2. **A-2 `missing_null_guard` 过粗 74.8%**：只认 4 种窄形态，漏掉 `data.get(f, DEFAULT)`、
     正向真值判断、`or` 兜底（含推导式内）、类型强转、裸下标、作为可空 dataclass 字段传入。
     判定边界重新界定为"**字段无保护却进入 `str.format()`**"（此时 `None` 会渲染成 "None"）。
  3. **A-3 不解析 `EVENT_*` 常量**：构建器侧与调用点侧均修复（共享常量符号表）；
     无法静态确定者标 `<dynamic>`（**不臆造解析**）。
- **接入**：`ci.yml` 与 `check_all.sh` 的 **G-046**（紧跟 G-045），`--strict`，
  **零基线**——问题数为 0，任何新发现立即阻断（P-104 门禁不绕过）。
- **判别力验证**：`tests/test_audit_notification_chain.py`（40 例）按"好形态不报 + 坏形态必报"
  成对设计；注入修复前形态（A-1 恒真式 / A-2 窄形态 / A-3 只认字面量）分别使
  3 / 4 / 1 个用例 FAIL。

### 未修复（仍在册）

| # | 项 | 归属 |
|---|----|------|
| 4 | B-1 术语登记率 40/221、B-2 EVENTS 元数据无校验、B-3 测试为事件级非渠道级 | §三 |
| 5 | ~~`audit_notification_chain.py` 未接入 CI~~ | ✅ **已修复**（L-08，第 13 批）：判定逻辑修复后问题数 **79 → 0**，已接入 `ci.yml` 与 `check_all.sh` 为 **G-046**（零基线） |
| 6 | `DesktopRenderer` 字段名前缀（第 7 批论证不应加） | 待裁决 |
| 7 | ~~**`desktop_toast` 未登记进 `ALL_EVENTS`**（G-045 盲区）~~ | ✅ **已修复**（阶段 4 · P6 · 4c，2026-10-05）：见下方 L-22 专项（**方案 A 已实施**） |

### L-22：`desktop_toast` 正式登记进 `ALL_EVENTS`（**已闭环 ✅**，2026-10-05）

- **性质**：`desktop_toast` 是 L2 桌面协调层向 L1 服务端聚合器投递时使用的标签（唯一产出点 `pilotstd/core/notification_aggregator.py` 的 `self._new.push(event_type="desktop_toast", ...)`），**不经 `manager.send_event`**，且登记前**无独立构建器与 i18n 键**——其标题/正文由上游传入，故多语言能力**继承自上游事件**，而非"没有 i18n 支持"。
- **处置演进**：先前为**方案 B（不登记 + 摘要显式声明未覆盖）**；用户裁决 **Q10（2026-10-02）＝同意方案 A（借阶段 4 登记）** ⇒ 本批（4c）实施完毕：
  - `events.py`：新增常量 `EVENT_DESKTOP_TOAST` + `ALL_EVENTS` 条目（**41 → 42**）；
  - `event_spec.py`：新增 `EventSpec`（`notify_event="system_health"`、`task_kind=""`、`subscribable=False`、`task_kind` 非任务、`payload_keys=frozenset()`、`trigger_file="pilotstd/core/notification_aggregator.py"`）；
  - 新构建器 `pilotstd/core/notification/_builders_system.py::_build_desktop_toast_message`（含空值兜底，不产空标题/空正文 ⇒ G-046）；
  - i18n 三语键 `notification.system.desktop_toast.{title,body}`；
  - `tests/test_notification_e2e.py`：`TRIGGER_KEYS` 增条目 + 双向闭包期望集合加入平台层事件 + 新增**有理由的例外** `PLATFORM_EVENTS_BY_DESIGN_UNTRIGGERED`（与安全类例外同机制）；
  - `scripts/audit_notification_coverage.py`：覆盖摘要文案由"方案 B 未覆盖"改写为"方案 A 已登记"。
- **反向验证（防误拆双清单）**：`tests/test_notification_desktop_toast.py::test_one_sided_change_fails_at_import` —— 在子进程里只改一侧（`ALL_EVENTS` 去掉 `desktop_toast`）后重载 `event_spec`，断言进程**必须失败**（导入期护栏 `assert set(EVENT_SPEC_KEYS) == {e.key for e in ALL_EVENTS}` 生效）。
- **遗留（非阻断）**：G-044 术语表提示 `desktop_toast` 的 2 个文案键未登记术语表——与另外 6 个既有事件同状态（审计 46/46 通过、0 阻断），属**既有 advisory**，需要时统一登记。
