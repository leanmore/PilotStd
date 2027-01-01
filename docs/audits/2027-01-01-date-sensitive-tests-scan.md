# 全仓日期敏感测试扫描与处置（2027-01-01）

- 触发：v0.284.0 发布当天 main run `53077844368` 中 `test-backend` 失败，本地复现 3/3；根因是 `tests/unit/archive_pdf/test_archive_pdf_b_search.py::test_search_uses_latest_index_version_and_current_sha` 把 `2027-01-01T00:00:00+08:00` 写死为“未来”索引时间。修复 PR #281（`73fb2469` → merge `6d17740d`）改为 `2099-01-01` 后 main CI 全绿、v0.284.0 发布成功；见 [v0.284.0 发布记录](evidence/2027-01-01-release-v0.284.0.md)。
- 用户 2027-01-01 指示：对“日期敏感测试”这类隐患做全仓扫描（这类隐患大概率不止一处）。
- 扫描为只读分析；修复在 PR #282（分支 `test/date-hazards-20270101`，提交 `65091939`，合并 `dddc8737`）。

## 扫描方法

1. 静态扫描 `tests/**/*.py`：日期字面量（`YYYY-MM-DD`/`YYYY/MM/DD`）、时间 API（`datetime.now` / `date.today` / `time.time` / `time.monotonic` 等）、冻结时钟用法（`FrozenDatetime` / `patch(...datetime...)` / `freezegun`/`time_machine`）。
2. 交叉表：同时含日期字面量 + 时间 API 的测试文件 **52 个**（共 447 个测试文件含日期字面量——多数是解析/数据夹具，并非时间相关）；所有未来日期字面量 **43 行**逐条分类。
3. 语义筛选：含 `未来/future/过期/expire/即将/有效期/到期/next_check/usable_until/freshness/stale/保留/retention/reminder/due/TTL` 等词且与日期/时间相关的行（81 行）逐条确认。
4. 检查测试夹具（`tests/fixtures/**` 非 `.py`）：含未来日期的夹具文件 **5 个**（`announcement_gb_2026_30.html`、`announcement_gb_2026_45.html`、`jtst_iframe_empty.html`、`jtst_search_gbt_iframe.html`、`adapters/cssn/search_gbt_35081.json`）。
5. Web 测试：扫描 `web/src/**/*.test.*` / `*.spec.*` / `web/e2e/**/*.ts` 中的 `Date`/未来日期用法；均为动态 `Date.now()` 或 `vi.setSystemTime`/`fakeNow` 冻结，未发现与真实时钟耦合的写死未来日期（`ComplianceReportPanel.test.ts` 的 `2027-01-01` 只是展示 props，不做 now 比较）。
6. 未做动态时钟全量跑（`freezegun`/`time_machine` 未安装）；结论为静态 + 逐文件核验。

## 确认的隐患与处置（均已修）

| 级别 | 文件/位置 | 隐患机理 | 到期 | 处置（PR #282，`65091939`） |
|---|---|---|---|---|
| **近期** | `tests/test_announcement_matcher_full.py:223,560,598` | `AnnouncementMatcher._build_cache_row` 用真实 `datetime.now().date()` 判 “即将实施”；测试把 `2027-06-01` 写死为未来日期 | 2027-06-01 | 改模块常量 `FUTURE_IMPLEMENTATION_DATE = (date.today()+timedelta(days=365)).isoformat()` |
| **近期** | `tests/test_run_capability_measurement_round.py::test_apply_writes_book_version_and_health_is_queryable`（:316） | health 用真实 `date.today()` 对 `book_version`/`measured_at` 算 30 天 `stale`；固定测量日 2026-12-07，当前 25 天为 False | 约 2027-01-07（age>30） | env fixture 把 `docker.api.health.date` 冻结为 `_FrozenDate(today=2026-12-23)`；`stale` 断言与真实日历解耦 |
| 远期 | `tests/test_manager_unit.py:316` | `found_publish_date="2099-01-01"` 未来 → `get_due_downloads` 未到期 | 2099-01-01 | 改为 `date.today()+30d` |
| 远期 | `tests/test_cqis.py:75-76` | `ActiveTime=2099-06-01` 未来 → CQIS adapter `datetime.now()` 判 upcoming | 2099-06-01 | `ActiveTime` 改 `date.today()+30d`；`ReleaseTime` 改稳定的 2020-01-01 |
| 远期 | `tests/core/test_validity_move_rollback.py:243,246` | `parallel_period_active` 用 `datetime.now(timezone.utc).date()`；`2099-01-01` 为未来 | 2099-01-01 | 改为 UTC today+30d |
| 远期 | `tests/test_repair_233_027417.py:224` | 收藏停滞 30 天检查用 SQLite `datetime('now')`；`updated_at=2999-01-01` 为避免被计入 | 2999-01-01 | 改为 UTC now+1 天（仍晚于 now，不计停滞） |
| 远期 | `tests/test_validity_checker_full.py:232` | `new_standard_implementation_date="2999-01-01"` 未来 → 并行期判定用真实 now | 2999-01-01 | 改为 UTC today+30d |
| 远期 | `tests/unit/archive_pdf/test_archive_pdf_b_search.py:91` | 新版索引行 `indexed_at` 需晚于 `_index_text` 当前时间；PR #281 曾改为固定 2099 | 2099-01-01 | 改为 `datetime.now().astimezone()+2d` |

说明：最后一行是 PR #281 的快速释放修复（2027-01-01 → 2099）在本次扫描中进一步改为相对时间，避免 2099 年再次失效。

## 确认安全（不修）的候选

- **legal 测试**（`tests/unit/legal/test_freshness_v64.py` / `test_lifecycle_v64.py` / `test_runtime_v64.py` / `test_standard_basis_v64.py` / `test_sync_p1b.py` / `test_normalization.py` 等）：`NOW`/`today` 作为参数显式传入，`usable_until/next_check` 的 2027 日期是相对固定 `NOW` 的期望值；不读真实时钟。
- **compliance 测试**（`tests/unit/compliance/helpers.py` 等）：`now_provider=lambda: NOW`（固定 2026-12-23）；`detail_until/list_until=2027-01-01` 相对该固定 `NOW`，不是真实时间。
- **guard checks**（`tests/test_guard_checks_027422.py`）：显式 `now=NOW`。
- **date_reminder**（`tests/test_date_reminder.py`）：`_process_record` 显式传 `self.today=date(2026,8,1)`；`run_date_reminder` 用动态 future+30。
- **公告解析夹具**（`tests/test_announcement_parser.py`、`tests/test_announcement_real_samples.py`、`tests/golden/test_announcement_transitions.py` 等）：HTML/文本中的 2027/2028/2029 仅为解析字段，不做 now 比较。
- **其他 adapter**：`dbba`/`hbba` 的测试用 2020 年 epoch 或只断言匹配；`jjg` 用 API 返回的静态 `status` 字段不做 now 比较；`cssn`/`jtst` 不读真实时钟。
- **冻结/动态时钟测试**：`tests/test_cqis.py` 的主 fixture 用例冻结 datetime 到 2026-11-24；`test_announcement_base_full.py` 用 `datetime.now()±timedelta` 动态时间；`test_notification_manager.py`、`test_round3_features.py`、`test_export_utils.py` 等 patch 了 `datetime`；`test_favorite_chain_processor.py`、`test_api_health_cache_endpoints.py`、`test_date_reminder.py` 等用 `date.today()` 动态生成期望。
- `tests/test_announcement_matcher_slash_code.py` 的 `_announce` 默认 `implementation_date="2026-06-01"` 已过去，但相关用例不断言 upcoming 状态（被代替用例只看 `被代替`）；不构成到期失败。
- Web：`web/src/components/compliance/ComplianceReportPanel.test.ts` 的 `2027-01-01` 仅为展示 props；`AdapterStatusAnnounceCard.test.ts` 用 `vi.setSystemTime('2026-03-01')`；`useDetailCache.test.ts` 等用 `Date.now()` 动态值。

## 残余低风险观察

- 若干测试用 `date.today()`/`datetime.now()` 生成期望值（`tests/test_core.py` 的 `last_checked == date.today()`、`test_ci_1066_regressions.py`、`test_api_health_cache_endpoints.py`、`test_date_reminder.py::TestTargetDates`、`test_monitor.py`、`test_batch4_queue_and_notify.py` 等），两侧同源、通常稳定；仅在跨午夜/时区边界运行的极端情形存在 flake 可能，本次未修改。
- 日期窗口类旧数据（`2020-01-01`、`2026-01` 等）作为“旧/过期”夹具，时间越久越稳定，不属到期失效类。

## 验证与合并

- 受影响的 8 个测试文件全部相关用例：**176 passed**；`tests/test_manager_unit.py -k get_due_downloads_filters_by_date` **1 passed**；ruff **All checks passed**。
- 本地完整门禁：`bash scripts/check_all.sh --fast --guards --ci` → **exit 0**（日志归档 `D:\PilotStd-archive\date-hazards-20270101-local-gate.txt`）。
- PR **#282** `test: make future-date assertions clock-independent`：PR CI 13 success / 3 skipped / clean；已合并为 **`dddc8737af91bd2a0fdcafe083721d84bce4ae93`**。
- 合并后 main CI（run **`53089900523`**）：**success**，13 success / 2 skipped（docker/exe；`version (release gate)` success 且 bumped=false，未产生新 tag）；tag `v0.284.0` 与 Release/资产保持不变。
- 归档：报告与原始输出见 `D:\PilotStd-archive\date-sensitive-tests-scan-20270101.md`、`date-scan-20270101.txt`、`date-scan-refined-20270101.txt`、`date-future-all-20270101.txt`、`date-fixtures-future-20270101.txt`。
