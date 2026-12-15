# 技术债登记

> 版本：v2.0.0（**2026-10-16 结构拆分**：主档只留登记规则 + 状态汇总 + 导航；正文按"已完成 / 已接受 / 未修 / 需观察"四类分入 `docs/debt/`，**1946 行 → 主档精简，内容零删除**，拆分前的 §二/§六 原文逐字存档于 01 文件附录）
> 更新日期：2026-11-21
> **先读**：[状态汇总与导航](#状态汇总与导航2026-10-16-拆分) —— 一眼看清"还剩多少、都在哪一类"。
> 2026-11-21 **设计令牌治理（14 提交，PR #9 draft 双绿）**：新增主题无关尺度层 63 令牌（`web/src/styles/design-tokens.css`）；修复 D1–D5（11 个未定义 CSS 变量 / 26 处引用、`style.css` 默认层与 light 主题漂移、`--warn` 拼写、失效文档引用、文档字面量，提交 `53b7d3ee`）；审计 1722 命中（A 979 / B 115 / C 628 / D 0）后**全量替换 A 类 979 条**（6 批独立提交，每批四件套绿）；新增 **G-055 棘轮门禁**（A 必须为 0；基线 611 条目 / 18 组；只拦新增、禁止脚本改基线），接入 `check_all.sh --fast` 与 CI `test-frontend`（提交 `00097f12`）。遗留 DT-12 / 2 条内联 / B 类 115 总账 / `no-literal` 177 口径风险 → A-50/A-51/A-52、V-19。
> 替换后现状：**A=0 / B=115（113 TODO + 2 内联）/ C=628 / D=0**（与审计报告 §0/§11 及 G-055 基线 `counts` 一致；上文 1722 / A 979 为阶段二快照）。
> 2026-10-01 **第十四轮 R14-4d：#32-D 测试侧收敛 + 哨兵机制——#32 正式闭环**。**收敛**：`tests/` 目录中文状态字面量 **504 → 25 处**（−95%），扫描/替换与生产同一套 AST 口径（排除 docstring，UTF-8 字节偏移精确定位），共替换 **456 处**、覆盖 **67 个测试文件**；**哨兵机制**：刻意保留 **5 处**直写中文字面量作为哨兵（均带 `# Sentinel: 确保枚举 value 与现网中文契约一致` 注释且有断言），分布在「字典契约／生产扫描基准／API 历史中文入参／解析格式层外部输入／DB 历史 DDL 默认值」五个不同层，杜绝「有人顺手改枚举 value 导致与外部系统静默脱节」。**验证**：全量测试 **4356 passed / 6 skipped**（本批为纯测试侧改动，生产代码零改动）；ruff/mypy 全绿；`--fast --guards --local` 与 `--deep` EXIT=0；CI 13/13。**#32 由此正式闭环**（A 建字典 → B 后端收敛 → C 前后端闭环 → D 测试收敛+哨兵），由「二、剩余台账」移入「一、已清理」。详见 7.31。 |
> 2026-10-01 **第十四轮 R14-4c：#32-C 贯通 API 契约 + 落库迁移 + 前端 i18n 映射（前后端闭环）**。**① API 契约**：`pilotstd/core/status.py` 新增 `status_key()`（数据值 → 稳定英文键）与 `resolve_status_filter()`（同时接受英文键与历史中文值）；`/api/standards/status`、`/api/query/results`、`/api/pending/requery` 的记录在原有中文 `status` 之外新增 `status_key`（**向后兼容，无破坏性变更**）。**② DB**：新增 **v61 迁移**（`_migrate_v61_enum_status_defaults.py`）把 `file_index.status`／`standard_validity.status` 的列默认值收敛到字典——默认值已等于枚举值时**不重建表**（现网命中，零数据搬动），漂移时才走 SQLite 12 步重建修复；**未改任何历史迁移源码（P-106）**；`CURRENT_SCHEMA_VERSION` 60 → 61。**③ 前端**：新增唯一事实源 `web/src/utils/stdStatus.ts`，13 处中文状态比较全部改为 `status_key` 比较（`i18n-allow` 状态项 **13 → 0**），筛选下拉提交英文键（后端两种口径都接受）。**验证**：新增契约测试 25 例 + 迁移测试 6 例 + 前端 4 例；核心/迁移回归 506 passed；前端 vitest 301 passed、`vue-tsc -p tsconfig.app.json` 零错误；`check_i18n_key_count.py` 三语对齐 PASS（860×3）；schema 一致性 PASS；`--fast --guards --local` 与 `--deep` EXIT=0；CI 13/13。详见 7.30。 |
> 2026-10-01 **第十四轮 R14-4b：#32-B 后端业务字面量大收敛——运行时裸状态字面量 211 → 0（分 5 个原子 commit）**。**范围**：`pilotstd/` + `docker/` 业务代码，按域分 5 批（B1 core/announcement/pipeline 27 处 → B2 query 96 处 → B3 manager 32 处 → B4 ui 39 处 → B5 docker 5 处），共 **199 处**中文状态字面量改为 `Status.<MEMBER>.value`。**口径**：统一 `.value`（保证 API 返回、DB 落库、日志、SQL 参数处均为**严格 str**，不依赖 str 子类序列化细节）——API 契约绝对不变。**计数（tokenize 口径）**：生产 **220 → 21 处**，其中 **9 处＝`core/status.py` 枚举定义本身**（字典，保留）、**12 处＝`pilotstd/templates/adapter/**` cookiecutter 脚手架模板**（含 Jinja 占位符、非合法 Python、非运行时代码）→ **运行时代码裸字面量 211 → 0** ✓（≤20 验收达成）。**新增守卫测试** `tests/unit/core/test_status_convergence.py`（AST 口径扫描生产目录断言零裸字面量 + `ValidityChecker` 行为断言 + 枚举 round-trip）；受影响回归 1829+393+284+381 passed。详见 7.29。 |
> 2026-10-01 **第十四轮 R14-4a：#31 正式闭环（P3 降级观察）＋ #32-A 状态枚举落地（零行为变化）**。**#31**：用户裁定 P3（跨进程文件锁）**降级为观察项**——P2+P1 后写盘已由“每次查询必写”降到“首次创建/迁移/显式修改才写”（单批查询 126 → 2 次）、构造 133 → 1，跨进程同毫秒写冲突概率可忽略，而文件锁跨平台语义（flock vs LockFileEx／NFS／异常退出）维护成本远高于其防范风险；若未来真观测到冲突，改用“原子写+重试”或 SQLite 配置后端即可。**#31 由「二、剩余台账」移入「一、已清理」**（核心闭环），P3 另立观察项 **T-35**。**#32-A**：新增叶子模块 `pilotstd/core/status.py`（`Status` 枚举 value 与现网中文**逐字一致**；`STATUS_I18N_KEYS`/`STATUS_EN_KEYS` i18n 脚手架；`normalize_status()` 做 `废止`→`已废止` 归一；5 组命名集合），并把 **9 处容器定义**改为引用该字典（`_EXPIRE_STATUSES`×5、`ABOLISHED_STATUS_TOKENS`、`EXPIRED_STATUSES`、`_EXCLUDED_FROM_OVERRIDE`、`_VALID_STATUSES`），**取值逐一等价**；**未替换任何业务字面量**（B 阶段）、未改迁移脚本、未改 API 返回。**新受控用例 15 例**（9 值 round-trip／别名归一／映射脚手架覆盖／5 组集合等价／容器同一对象／API tuple 类型）。详见 7.28。 |
> 2026-10-01 **第十四轮 R14-3b：#31-P1 落地——共享 ConfigManager 实例 + 显式失效通知，热路径构造 133 → 1（稳态 0）**。**改动**：`pilotstd/core/config/manager.py` 新增 `get_shared_config()/invalidate_shared_config()/register|unregister_invalidation_listener()` 与 `save()` 写盘后的失效发布（`_publish_config_written`，`_SHARED_LOCK` 用**可重入锁**——首次运行写盘会重入）；消费方三处改从共享实例取（`query/routing/scorer.py`、`query/site_config/_loader.py`、`core/config/service.py`），站点配置模块注册清缓存监听者。**受控矩阵**：`test_parallel_batch_query` 的 `ConfigManager.__init__` **133 → 7**（其中 **6 为一次性 DB 迁移读配置**，落点均在 `@migration` 函数内、受 **P-106** 保护；**热路径仅 1 次**＝共享实例冷启动）、稳态探针 **50 次 get_profile 构造 1 → 0**；`get_profile` 耗时 **577 ms → 5 ms**（单次 0.04 ms）；`save()` **保持 2**（P2 未被破坏）。**新增用例 12 例**（共享/失效 8 例 + 热路径端到端 4 例）；回归 **826 passed / 1 skipped**；CI 13/13。详见 7.27。 |
> 2026-10-01 **第十四轮 R14-3a：#31-P2 落地——`_load()` 改为 dirty 写盘，热路径 save() 135 → 2（−98.5%）**。**改动**（仅 `_load()` 与一处 `import copy`，未触 P1 缓存/注入与 P3 跨进程锁）：`pilotstd/core/config/manager.py::_load()` 在“文件已存在”分支改为**先留存内存态快照 → 补默认值 + 迁移旧键 → 仅当内容真的变化才 `save()`**；**四条契约保持**：① 首次创建仍写盘 ② 补默认值/迁移有变更写盘一次 ③ 显式 `set()`+`save()` 仍持久化 ④ 损坏文件仍先备份 `.corrupted.<ts>` 再以默认值初始化并写盘。**受控矩阵（同一探针，修复前→后）**：`test_parallel_batch_query` **save() 135 → 2**、`get_profile` **577 ms → 153 ms**（单次 4.58 → **1.21 ms**，−73.6%）；对照用例 save() 26 → 1（98 → 23 ms）；单批无谓覆盖写 **≈519 KiB → ≈7.7 KiB**（config.json 4220 B × 2）。**新增受控用例** `tests/unit/core/config/test_manager_dirty.py`（7 例，锁定四条契约 + “完整配置零写盘” + “reload 零写盘”）；回归 **697 passed / 1 skipped**（20 个引用 ConfigManager 的文件集）；Ruff/Mypy/G-020/G-038 全 PASS；CI 13/13。**文档联动（R-006）**：`docs/architecture/modules/core.md` 的「配置」机制条目补写盘语义与量化收益（该文件由 G-031 与 `pilotstd/core/` 强制同步）。详见 7.26。 |
> 2026-10-01 **第十四轮 R14-2（阶段一：仅盘点与方案，不动业务代码）：#31 / #32 原挂窗项攻坚方案**。**盘点结论**：两项**挂窗均已逾期**（窗口＝第十二轮，锚定 `v0.119.x → v0.120.0`；当前 `v0.120.2-2-gcf70b6ad`）——按 #32 行自定的规则本应「当轮转已接受并关闭」，本批视为**用户显式推翻该自动条款**并要求攻坚，故在台账登记**窗口重锚**；**阻塞点均未消除**（#31 三处结构缺陷原样、#32 字面量计数一字未变），但**均非硬依赖**——拆分后每一步都可独立落地。**今日复测（只读探针）**：#31 单查询 `ConfigManager.__init__=133`／`save()=135`／`get_profile=126`（577 ms，4.58 ms/次）、对照 25/26/21；#32 生产字面量 **248 处/50 文件**、测试 **456 处/65 文件**、容器 **9 处/5 名**、前端 `i18n-allow` **27 行**（其中状态值比较 13 处）。**裁定**：#31 优先（活的数据丢失 + 性能缺陷），拆 **R14-3a=P2 dirty 标记**／**R14-3b=P1 实例复用+失效通知**／**R14-3c=P3 跨进程锁（可转观察）**；#32 拆 **R14-4a=A 枚举落地**／**R14-4b=B 后端收敛**／**R14-4c=C 契约+迁移+前端**／**R14-4d=D 测试收敛**。详见 7.25。**本批零业务代码改动**。 |
> 2026-10-01 **第十四轮 R14-1：T-27 修复——`check-repo-compliance.sh` 的「新增文件」检查在推送路径上恒空（假绿）已闭环**。**调查结论（根因）**：脚本用 `git diff --diff-filter=A "origin/${BASE_BRANCH}..HEAD"` 取“本次新增文件”，但**推送事件**触发时 CI 已把 `origin/<base>` 推进到本次 tip（`origin/main == HEAD`）→ **范围恒空** → 恒打印 `PASS: 无新增文件`（白名单/黑名单/根目录可疑文件判定**从未在推送路径生效**）。**修法**：与 docs-sync（T-25/R11-3b）**同一手法**——workflow 显式传 `COMPLIANCE_RANGE=${{ github.event.before }}..${{ github.sha }}`；脚本优先用它，未提供或 `before` 全零时回退 `origin/<base>...HEAD`（三点＝merge-base，PR/本地口径）；**加假绿防护**：显式范围若“变更文件数 == 0”直接 FAIL（拒绝静默 PASS）；并把 `--diff-filter=A` 扩为 **`AR`**（改名后的目标路径同样是新入仓路径，堵住借改名绕过）。**受控矩阵 6/6 通过**：① 修复前假绿（`PASS: 无新增文件`）→ 修复后 FAIL 拦截；② 白名单新增不误拦；③ 仅修改不误触防护；④ 显式范围 0 变更 → 防护 FAIL；⑤ `before` 全零回退不硬失败；⑥ 改名命中黑名单 → FAIL。**验证**：`--fast --guards --local` 与 `--deep` EXIT=0；CI 13/13（`repo-compliance` 步骤日志将打印真实范围与计数）。禁止项遵守：未改与 T-27 无关代码，未触碰 #31/#32。 |
> 2026-10-01 **第十三轮 R13-2：T-33 + T-34 合并收口——`tests/` 永久 skip 归零 + 本地 G-020 口径对齐 CI**。**① T-33**：删除 `tests/gui/test_e2e_settings.py` / `test_e2e_settings_io.py`（均为 `def test_x(): pass` 空壳占位，自述已由 handler 测试覆盖）→ 静态普查 **`mark_skip` 2 → 0**；受控基线 `tests/test_skip_census.py` 由 `== 2` 改为 **`== 0`**；同步更新引用文档（`docs/testing/e2e-test-manifest.md` 两行→说明、`docs/guides/settings-io-engine-pattern.md:178` 改写、本簿「四、已跳过测试」T-10 两行＋更正注记）。**② T-34**：`scripts/check_all.sh` 的 vulture 由 `vulture pilotstd/ --min-confidence 80` 对齐为 CI 口径 **`vulture pilotstd/ docker/ tests/ scripts/ whitelist.py --min-confidence=100`**（R13-1 首跑 CI 红、本地 `--deep` 绿的成因）。**验证**：`--deep` EXIT=0（含对齐后的 vulture）、`mark_skip == 0`、CI 13/13 success。**禁止项遵守**：未改任何业务代码，未触碰 T-27／#31／#32。 |
> 2026-10-01 **第十三轮 R13-1b：CI 首跑红灯修正（vulture 100% 置信度）+ 新观察项 T-34**。**失败**：run `36795410642`（sha `0d501ee6`）`test-backend` failure → `test-gui-coverage`／`version`／`docker`／`exe` 连带 skipped（8/13）。**根因**：CI 的 G-020 步骤命令为 `vulture pilotstd/ docker/ tests/ scripts/ whitelist.py --min-confidence=100`（**覆盖 tests/**），而**本地 `check_all.sh` 的 vulture 只扫 `pilotstd/`、`--min-confidence 80`** → 我新增用例里 `def _engine(tuples, …)` 的未用参数被 CI 判为 `unused variable 'tuples' (100% confidence)`，本地 `--deep` 却全绿（**典型“本地绿、CI 红”口径差**）。**修正**：参数改名 **`_tuples`**（vulture 默认忽略下划线前缀），本地按 CI 原命令复跑 **EXIT=0** ✓，三个受影响测试文件 **40 passed**。**新观察项 T-34**：建议把本地 G-020 口径与 CI 对齐（一行改动），待用户放行（P-103／P-107：不越界改门禁）。 |
> 2026-09-27 **第十三轮 R13-1：T-29 清零——`tests/` 全部 8 处永久 `@pytest.mark.skip` 转为真实用例（0 xfail / 0 删除）**。**关键发现**：这 8 处的**函数体全是 `pass`（空壳占位）**——skip 掩盖的不是“失败的测试”，而是**从未写过的测试**。**逐处归宿**：`tests/unit/manager/facade/test_query_subsystem_snapshot.py` ×4（公告缓存命中/未命中/超时降级、缓存优先+引擎降级回填、`_finalize_query` 统计与通知、`query()` 缓存分支+进度接线）与 `tests/unit/query/engine/test_batch_dispatch.py` ×4（`_init_batch_state` 心跳与计数、`_bucket_worker` 双路径、`_dispatch_queries` 并行编排与溢出汇总、`_finalize_batch` 组装与状态复位）**全部按策略第 1 档“修复测试”处理**，用 mock/monkeypatch 驱动真实编排逻辑（不触网、不起真实组件）。**证据**：两文件 **26 passed + 8 skipped → 34 passed（0 skipped）**；静态普查 `mark_skip` **10 → 2**（余下 2 处为 GUI 空壳，另立 **T-33**）；后端全量 CI 同口径 **4033 passed / 14 skipped → 4040 passed / 6 skipped**（+7 passed ＝ 8 处空壳转真实用例、其中 facade 侧 4→5 例；−8 skipped 完全对应）；GUI 全量 1022 passed 不变。**测试侧同步**：`tests/test_skip_census.py` 基线由 `mark_skip >= 8` 更新为 `== 2`，并新增「T-29 两文件零永久 skip 且无 `pass` 空壳」断言。
> 2026-09-27 **第十二轮 R12-8：EventBus 内部锁改 `threading.Lock`——#34 ✅ 已修复（三重回归门全绿）**。**改动**（仅锁相关代码）：`pilotstd/ui/core/event_bus.py` 类级 `_lock` 由 `QMutex()` 改 **`threading.Lock()`**，3 处 `with QMutexLocker(cls._lock):`／4 处 `with QMutexLocker(self._lock):` 改为 `with cls._lock:`／`with self._lock:`，移除 Qt 锁导入、新增 `import threading`；未动业务逻辑／订阅者管理／世代号／reset 协议，未引入第三方依赖，未保留 QMutex 备选。**三重回归门**：① 本地 `probe_mutexlocker_race.py --lock qt` → **37/100 崩（37.0%）**（探针有效性成立）；② 本地 `--lock python` → **0/100 崩**；③ CI `gui-race-probe` run `36725863997`（sha `b3dc567a`）**`2026-09-30T15:29:39.1821302Z === RESULT: loops=50 failures=0 ===`**（结论 `success`）。另加本地端到端：`probe_race_minimal.py`（修复后）**0/100 崩**（修复前基线 47/100）。**#34 终局：✅ 已修复（R12-8）**；候选池 P6 关闭。
> 2026-09-27 **第十二轮 R12-7：最小化复现 + 根因二分定位——#34 根因不在业务逻辑，而在 PyQt6 `QMutex`/`QMutexLocker` × 线程 churn 的 sip 弱引用记账竞态**。**① 最小化复现**：新增诊断脚本 `scripts/probe_race_minimal.py`（脱离 pytest）——单轮 **0.92~1.4s**，**100 次运行 47 次崩溃（47.0%）**，全部 `0xC0000005`，落点＝`event_bus.py:127`（`subscribe()` 的 `with QMutexLocker(...)`）与 `:86`（`reset()` 同类行）。**② PageHeap 受阻**：`gflags`/`appverif` 需写 HKLM IFEO，本会话**无管理员权限**（实测访问被拒绝）、WinDbg MSIX 不含 `cdb.exe` → 改用 **WER LocalDumps（HKCU，无需管理员）+ minidump/pefile 离线解析**，取得原生取证：`ExceptionCode=0xC0000005`，`ExceptionAddress=python312.dll+0x54484` → **`PyWeakref_NewRef+0x114`**，访问参数 **READ @ 0x8**（`PyWeakref_NewRef(NULL, ...)` 读空对象 `ob_type`）。**③ 决定性二分**：新增 **纯 PyQt6** 最小复现 `scripts/probe_mutexlocker_race.py`（不含本项目代码）——变体 A/B（长寿命线程）**0/12 崩**；变体 C（**每轮新建 4 线程 × 200 轮** + QMutexLocker）**6/14 崩（≈43%）**；变体 D（仅把锁换成 `threading.Lock`）**0/14 崩** ⇒ **根因＝PyQt6 Qt 锁在“线程反复创建/销毁”下的 sip 记账竞态**。**④ R12-8 候选（未实施）**：`EventBus` 内部锁由 `QMutex`+`QMutexLocker` 换成 `threading.Lock`（临界区全是纯 Python，无需 Qt 锁），并以两个探针作为回归门。
> 2026-09-27 **第十二轮 R12-6：本地 CI 同口径复现（Python 3.12.10 + PyQt6 6.11.2）**。**环境**：per-user 安装官方 Python **3.12.10** + 隔离 venv（`C:\Temp\pilotstd-probe\venv312`）+ `PyQt6==6.11.0` / **`PyQt6-Qt6==6.11.2`**（`qVersion()` 校验通过）/ sip 13.12.0 + pytest 9.1.1；**仓库零改动**。**结果**：本地 **50 轮 → failures=3**（单轮 min=48.5s / max=114.7s / 均=100.5s）。**✅ 本地复现成功**：已取得可稳定触发的本地复现器与崩溃现场（栈帧/线程/退出码），按用户裁定**不自行修复**，上报由用户裁定 R12-7 方向。 详情见 7.20。
> 2026-09-27 **第十二轮 R12-5：EventBus `reset()` 保活单例 + R4 环境 pin 校正——❌ **回归门未通过（`loops=50 → failures=2`）——按用户裁定立即停止，不自行尝试方向 2／4，转为上报待裁****。**① 环境 pin 校正（已推送 `d0e58f94`）**：探针改为 `shell: pwsh` + 严格错误处理（原先 PowerShell 不因非零退出失败，导致 `pip install PyQt6==6.11.2`（**PyPI 无此版本**）静默失败）；改钉 **`PyQt6-Qt6==6.11.2`**（Qt 运行库真身）并新增**指纹断言**步骤——快检 run `36428298369` 输出 `QT_VERSION_STR(build) 6.11.0` / **`qVersion(runtime) 6.11.2`** / `PYQT_VERSION_STR 6.11.0`，断言通过。**口径纠正**：R12-4d 记的「Qt 6.11.0」是 **PyQt6 编译期常量**，不是运行库版本（真身看 `qVersion()`）。**连带关键发现**：换到正确 Qt 运行库后崩溃率 **4%（2/50 @6.11.0）→ ≈33%（1/3 @6.11.2）**，且落点回到历史用例 `TestThreadSafety::test_concurrent_subscribe` —— 证明方向 3 对复现能力至关重要。**② 保活单例（用户裁定方向 1）**：`reset()` 不再 `cls._instance = None`／不再 `deleteLater()`，只做「关门 → 清订阅者表 + `_generation += 1` → 有界排空 → 复位」；删除实例级 `_accepting` 与无调用方的 `_drain_barrier`；新增**世代号**使 reset 前入队的旧事件失效（逻辑重置替代换新实例）。契约修正：`reset()` 保证 **`instance() is old` 且 `_subscribers == {}`**；用例 `test_reset_creates_new_instance` 不删除、改为 `test_reset_keeps_instance_and_clears_state`。**本地实测**：崩溃点文件 **20 轮连跑全绿（每轮 19 passed / exit=0，Qt 6.11.2）**；全量 `tests/gui/ + test_regression_architecture.py` → **1022 passed / 2 skipped / EXIT=0**（421.8s）。**③ 回归门**：`gui-race-probe` run `36431925613`（sha `fa179320`，loops=50）→ **failures=2**（结论 `failure`）。
> 2026-09-27 **第十二轮 R12-4d：R4 探针结果入账——❌ R2 未完全覆盖根因，#34 维持 P6 并启动 R12-5 深挖**。**探针实测**（`gui-race-probe` run `36313158979`，sha `0404cea4`＝**含 R2**，`windows-latest` + **Python 3.12.10** + **Qt 6.11.0 / PyQt 6.11.0**）：`loops=50 → failures=2`（**第 2 次、第 43 次**迭代），两次均为 `..................F`（18 passed 后第 19 项失败）且子进程退出码 **-1073741819 = 0xC0000005（STATUS_ACCESS_VIOLATION）**；单轮 ≈109s，整作业 10:38→12:39（≈121 分钟）。**失败落点**：文件顺序第 19 项＝本轮新增的 `TestResetQuiescenceProtocol::test_publisher_thread_during_reset_does_not_raise`（3 个守护线程持续 `EventBus.instance()` + publish，主线程连续 `reset()` 5 次）——即 **R2 的静止协议在该“跨线程创建单例 + 并发 reset”场景下仍会触发原生访问违例**。**裁定（按用户预设条件表）**：❌ **R2 未完全覆盖根因 → #34 维持 P6 强制项 + 立即启动 R12-5 深挖**。**附带发现**：① 探针的环境 pin **未生效**（日志指纹为 Qt 6.11.0，而登记为 6.11.2）→ R12-5 必须校正；② 该探针给出了**可复现性 4%（2/50）的回归门**，R12-5 的验收即“同一探针 loops=50 → failures=0”。
> 2026-09-27 **第十二轮 R12-4c：R2 验证数据入账（本地 20 轮循环 + CI 全绿）**。**本地循环**：`tests/gui/test_event_bus_integration.py` 连跑 **20 轮**（每轮 19 passed，`exit=0`，单轮 ≈101.6~103.9s，累计 ≈34 分钟连续执行）→ **0 次 access violation**。**CI 验证**：R12-4b 的 run `36313155232`（sha `0404cea4`）**13/13 作业 success，含 `test-gui-unit` success**（R2 落地后 CI 无回归、无 access violation）。**R4 探针状态**：`gui-race-probe` 已派发两次——修复前（`a7c7e265`）30 轮 **in_progress**、修复后（`0404cea4`）50 轮 **pending**（同一并发组串行）；两次结果待落定后记入 R12-4d。**#34 终局**：R2（根因侧）+ R4（环境实证）均已交付，是否将 #34 从「转已接受」升级为「已修复（R2）并继续观察」待 R4 数据落定后裁定。
> 2026-09-27 **第十二轮 R12-4b：R2 静止协议落地（切断 teardown 跨线程内存访问）**。**改动**：`pilotstd/ui/core/event_bus.py` 四步协议——① 关门（类级 `_resetting` + 实例级 `_accepting=False` + 清空订阅者，`publish/subscribe/unsubscribe` 一律无副作用直接返回）；② 有界排空（实例属本线程才 `processEvents()`；**移除无界 `BlockingQueuedConnection`**——实测它在“实例线程亲和性无事件循环”时会永久挂住 teardown）；③ `deleteLater()` 延迟销毁，不同步析构 QObject；④ 复位 `_resetting`；并把 `publish()` 的入队动作移入临界区（reset 拿到锁即无 in-flight publish 在入队）。**新增受控用例 6 例**（`TestResetQuiescenceProtocol`，含“多线程 publish 与 reset 并发不抛异常”的冒烟用例，该用例正是暴露无界阻塞缺陷的那一例）；**本地实测**：`tests/gui/test_event_bus_integration.py` → **19 passed in 101s**（原 13 例 + 新 6 例，其中 CI 曾失败的 `TestThreadSafety::test_concurrent_subscribe` 通过）。**R4 取证**：`gui-race-probe`（windows-latest + Python 3.12 + PyQt6 6.11.2）已分别对**修复前**（`a7c7e265`）与**修复后**派发循环跑；结果记入 R12-4c。
> 2026-09-27 **第十二轮 R12-4a：T-32 关闭（L1 触发式纳入 .pyi/.pyw）+ R4 探针工作流立项**。**T-32 修复**：`scripts/check_all.sh` 的 L1 触发式 `^scripts/|`+`\.py$` → **`^scripts/|\.py[wi]?$`**（并同步 WARN/日志文案与注释）；**受控验证**：暂存 `pilotstd/_t32_probe.pyi`（142 字符行）→ L1 **如期触发**并 `❌ [FAIL] L1 ruff check`（`E501 Line too long (142 > 120)`，EXIT=1），而修复前同一探针可正常提交（见 7.18）→ **T-32 ✅ CLOSED**，由「六、观察项」移入「一、已清理」。**R4 立项**：新增独立工作流 `.github/workflows/gui-race-probe.yml`（`workflow_dispatch` 专用，不与 ci.yml 常态流水线混跑）——在 **windows-latest + Python 3.12 + PyQt6==6.11.2**（与 `test-gui-unit` 同口径）下循环跑 `tests/gui/test_event_bus_integration.py`，用于取得 #34 的实证：**修复前捕获 access violation／修复后证明 N 次 0 崩溃**。**R2 代码（静止协议）在本批工作区已完成、随 R12-4b 提交**，故本批先以“修复前”状态派发探针取基线。
> 2026-09-27 **第十二轮 R12-3b：方案 C 受控失败实证 + G 第 3 个数据点 + ⚠️ #34 哨兵触发**。**① 方案 C 受控失败（PR #8，一次性分支，main 未受影响）**：注入 `pilotstd/_r12_3_probe.pyi`（142 字符行）→ run `36310949966` **总时长 19.0s**（基线 828s，**−97.7%**）：`lint-fast` failure（16.0s，日志 `E501 Line too long (142 > 120)`），**下游 12 个作业全部 skipped**；实验后 PR 关闭、分支（远端+本地）删除、工作区 clean。**② G 第 3 个数据点**：R12-3 的 run `36310444541` **首个作业启动 +16.0s**（lint-fast）——**原始值超 ≤10s 阈值**；分析见 7.18（同 ref 的 R12-2b 被本次推送取消、runner 分配 + 门控后的指标语义变化）。**③ 方案 C 绿灯代价实测**：快闸启动 +16.0s、时长 14.0s，下游首个作业 +32.0s（门控放行后）→ 绿灯路径 +≈30s。**④ ⚠️ #34 复发（T-26 哨兵触发）**：同一 run 的 `test-gui-unit` 在 `test_event_bus_integration.py::TestThreadSafety::test_concurrent_subscribe FAILED` 后报 `Windows fatal exception: access violation`（与历史两次逐行同构）→ 按 T-26 预先约定「**再复发 ≥1 次 → 当轮必须做 R2 + R4**」，**哨兵现已触发**，R2（`reset()` 静止协议）+ R4（CI 环境对齐复现）为第十二轮强制项（计划见 7.18）；该 run 的 failure 与 R12-3 改动无关（快闸与其余 9 个下游作业均 success）。
> 2026-09-27 **第十二轮 R12-3：方案 C 落地（lint-fast 快闸 + 下游重作业 `needs` 门控）**。**改动**：`.github/workflows/ci.yml` 新增 **`lint-fast`** 作业（checkout(fetch-depth 1) → setup-python → `pip install ruff mypy` → `python scripts/check_g_038_legacy_errors.py`，命令与范围**零改动**），并给 **9 个下游作业**加 `needs` 门控（`test-backend`／`test-gui-coverage`（保留原 `test-backend` 依赖）／`e2e-coverage`／`security-scan`／`test-frontend`／`test-e2e`／`frontend-e2e`（保留原 `test-frontend` 依赖）／`test-gui-unit`／`repo-compliance`）；`version`（原 `needs` 8 作业）与 `docker`／`exe` 由此**传递性**被门控。**预期收益**：lint 失败时下游**根本不启动**，失败 run 时长 828s → ~30~60s；绿灯路径代价 ≈ +20s（快闸自身时长）。**受控失败实验（本批）**：在一次性分支用 `.pyi` 长行（ruff 会检查 `.pyi`，而本地 L1 触发式 `^scripts/|`+`\.py$` **漏 `.pyi`** → 无需 `--no-verify` 即可提交，实验干净）验证「① 快闸快速失败；② 下游未触发；③ 主分支不受影响」，结果见 R12-3b 批次；同时把该 L1 触发缺口登记为观察项 **T-32**。
> 2026-09-27 **第十二轮 R12-2b：T-28 完整落地（`-rs` 覆盖全部 pytest 调用）+ G 首个数据点入账**。**补充改动**：按用户要求把 `-rs` 从 `test-backend` 扩到**全部 5 处 pytest 调用**——`test-backend`（`tests/`）、`test-gui-coverage`（`tests/gui/`，xvfb 包裹）、`e2e-coverage`（`tests/e2e/`）、Windows GUI E2E（`tests/gui/ -m e2e`）、`test-gui-unit`（`tests/gui/ tests/test_regression_architecture.py`）；复核脚本列出 5/5 均含 `-rs`（YAML 经 PyYAML 解析）。**G 首个数据点（R12-2 推送后实测）**：R12-2 的 run `36309693229` 作业启动延迟 **中位 +2.0s**（2.0~4.0，n=7），**同一时间窗对照**旧组 run `36309485009`（R12-1）**中位 +198s**（197~257）——对照组正是旧模型的排队行为。**T-28 标记 ✅ CLOSED** 并移入「一、已清理」。**路线确认**：R12-3＝方案 C（lint-fast + `needs` 门控），D/E 挂后待 G+C 稳定。
> 2026-09-27 **第十二轮 R12-2：方案 G 落地（并发组按 ref 拆分 + cancel-in-progress）+ T-28 修复**。**改动（仅 CI 配置，检查逻辑零变更）**：① `.github/workflows/ci.yml` 的 `concurrency` 由 `group: ci-cd` + `cancel-in-progress: false` 改为 `group: ci-cd-${{ github.ref }}` + `cancel-in-progress: true`；② `test-backend` 的 pytest 命令加 `-rs`（跳过明细进 CI 日志，可被 `tests/skip_census.py` 解析）。**依据**：R12-1 归因（78 run：33% 的 run 被前一 run 挡住、等待中位 ≈300s；run 中位 828s）。**预期**：同一 ref 内新推送取消被取代的旧 run → 排队≈0；分支/PR 推送不再与 main 争同一槽位。**首个数据点**（推送后实测）与后续 3 次观察记入 R12-3 批次；若 3 次观察的“作业启动延迟”中位 ≤10s，则 G 判定生效，再启动方案 C。
> 2026-09-27 **第十二轮 R12-1：候选池立项 + T-30 排队归因（纯只读取数，未改 CI）**。**候选池**：用户批准 P0~P6 优先级，登记于新增「〇 · **0.2 第十二轮候选池**」。**T-30 归因（78 个 run 全量 + 10 个 run 关键路径，见 7.15）**：① **自串行**——`concurrency: group: ci-cd` + `cancel-in-progress: false` 使 **26/78 = 33%** 的 run 在创建时被前一个 run 挡住，等待 1~1340s（被挡样本中位 ≈300s）；② **runner 分配不是瓶颈**——未被挡时作业启动仅 **+3s**；③ **真正把等待放大的是一次 run 太长**——run 总时长中位 **828s（13.8 min）**，关键路径＝`test-gui-unit` **467s** → `version` 8s → `docker`/`exe` ≈176s；④ **「bump 提交额外 run」假设被证伪**——自动 bump 提交由 `GITHUB_TOKEN` 推送，**不触发任何 workflow**（78 个 run 中 bump 类型 **0** 个）→ 新观察项 **T-31**。**方案对比（A~F）已入 7.15**，推荐「**单并发组改按 ref + `cancel-in-progress: true`**」（1 行，消除 33% 自串行等待且分支推送不再阻塞 main）＋（第二批）缩短关键路径；**待用户选型后进 R12-2 落地**。
> 2026-09-27 **第十一轮 R11-5：T-24 L3 落地（CI 红灯暴露时间实测）**。**改动**：`.github/workflows/ci.yml` 的 `repo-compliance` 作业里，把 `G-038 — 历史遗留错误清零（Ruff+Mypy+裸noqa）`**由末位前移到最前端**（紧跟 checkout）——检查逻辑、命令、范围一字未改，纯步骤顺序调整。**数据（11 次 run 实测，见 7.14）**：该步骤原在作业内 **+13s** 完成（其前面 10 个步骤合计仅 ~3s），前移后 ≈ **+12s** → **顺序收益约 1s**；对照组 `test-backend` 的 Ruff 步骤作业内 **+30~34s**（其前置 `Install dependencies` 独占 23~29s）。**关键结论（原假设需更正）**：真正主导“红灯暴露时间”的是 **runner 排队**——11 次 run 的作业启动时刻相对 run 开始为 **中位 154s、最长 471s**（源于全局并发组 `ci-cd` + `cancel-in-progress: false` 使连续推送串行），而三次 E501 事故 run 的 lint 红灯其实在作业内 **+12~14s** 就已由 `repo-compliance` 的 G-038 报出（`test-backend` 的 Ruff 晚 22~24s）——“等 3 分钟”是排队，不是步骤顺序。故 L3 的实质收益＝让 lint 成为作业内**首个**信号；真正的杠杆（并发组按 ref 拆分／给下游重作业加 `needs` 门控）登记为新观察项 **T-30**，挂第十二轮由用户裁定。**同批入账**：**T-20 关闭（✅ CLOSED，用户裁定方案 A）**、新增 **T-29**（8 处永久 `@pytest.mark.skip`，可偿还候选，挂第十二轮）、T-28 维持挂窗。连带 `docs/governance/gates.md` v1.44 + `README.md` 索引 + 能力矩阵重生成。
> 2026-09-27 **第十一轮 R11-4：T-20 实测与 fixture 基线（口径更正）**。**实测三口径**：① **静态**——`tests/` 的 `self.skipTest` **60 处 / 10 文件**（T-20 原登记值，其中 43 处是`Fixture not found` 守卫）；② **本地运行期**——全量非 GUI 套件 **14 skipped**（网络 6／依赖 5／其他 2／平台 1）；③ **CI 运行期**——run `36306309371` 的 `test-backend` = **44 skipped**（断网 + `_CI` 双因素）。**结论（T-20 原判据被否定）**：43 个 fixture 守卫依赖的 **15 个 fixture 文件全部已入库**，运行期**一次也不触发** → 「因缺 fixture 而跳过」= **0 处**；「60 处会让跳过数长期偏高」是把**静态调用点**当成了运行期跳过数（口径错误，已在 T-20 行更正）。**交付物（仅新增，未改既有测试逻辑）**：`tests/fixture_baseline.py`（fixture 基线登记表 15 项 + 守卫覆盖率判定）、`tests/skip_census.py`（运行期/静态双口径普查工具，把 `pytest -rs` 输出按 fixture／random／platform／network／dependency／other 分类）、配套受控测试 **10 例**。**剩余可治理候选**：8 处 `@pytest.mark.skip`（`test_query_subsystem_snapshot.py` ×4 与 `test_batch_query… dispatch` ×4，理由为“依赖 HTTP／ThreadPoolExecutor／daemon 线程”），属可偿还候选而非环境依赖 → 连同新发现的 T-28 一并挂第十二轮，T-20 终局方案待用户裁定。
> 2026-09-27 **第十一轮 R11-3b：T-25 补丁之二——遗漏补修 + 浅克隆根因**。**① 自曝遗漏**：R11-3 首次提交（`30de04e4`）时 `ci.yml` 的 YAML 修改**因编辑工具在 CRLF 文件上锚点失配而未落盘**（改用补丁脚本重做时只覆盖了两个 .py，漏了 YAML）；CI 日志立刻自证——run `36306033918` 的步骤环境仍为 `DOCS_SYNC_RANGE: 409a5be1…92..`（右端为空）。**② 第二层根因**：回退候选 `origin/main...HEAD` 在推送 main 时因 `origin/main == HEAD` **恒空**。**③ 第三层根因（本轮新查明）**：同一作业更早的 `check-repo-compliance.sh` 执行 `git fetch origin main --depth=1`，**在 tip 建立浅边界**（`.git/shallow`）→ `HEAD~1` 不可用（实测 `fatal: Needed a single revision`）、`git log -n2` 只剩 1 条 → 兜底范围 `HEAD~1..HEAD` 也失效。**修复**：`.github/workflows/ci.yml` 右端改 `${{ github.sha }}`（通用上下文，push 时即本次推送 tip）；`check-repo-compliance.sh` 去掉 `--depth=1`（不再截断历史，行为等价——checkout 本已 `fetch-depth: 0`）；两个脚本新增 `_is_shallow_clone()`——浅克隆下必须声明“历史被截断”，而不是谎称“该范围无变更”。**验证（本地按 actions/checkout 流程端到端复刻浅克隆）**：右端为空 → 输出带浅克隆提示；**显式完整范围 → 真实评估 8 个文件**（证明修复在浅克隆下同样有效）；受控测试 **23 passed**（新增 4 例浅克隆断言）。**连带发现（第六个 CI 盲区同族）**：`check-repo-compliance.sh` 的“新增文件”检查在推送 main 时 `origin/<base>..HEAD` **恒空** → 白名单/黑名单判定从未生效 → 已登记「六、观察项」**T-27**，挂第十二轮。
> 2026-09-27 **第十一轮 R11-3：T-25 补丁——CI 范围取值陷阱（第五个 CI 盲区实证）**——R11-2 收尾核对 CI 证据时发现的直接续修。**根因**：`.github/workflows/ci.yml` 的 `Docs sync check` 步骤写的是 `DOCS_SYNC_RANGE: ${{ github.event.before }}..${{ github.event.sha }}`，而 **push 事件载荷里没有 `event.sha` 字段**（正确为通用上下文 `github.sha`，push 时即本次推送 tip；push 专有字段是 `github.event.after`）→ 右端展开为空 → `DOCS_SYNC_RANGE=<before>..` 被两个脚本判为非法 → 回退 `origin/main...HEAD` → 推送到 main 时 `origin/main` 与 `HEAD` 同一提交、diff 恒空 → **步骤仍旧空转**（GitHub 在步骤日志里直接打印该变量：run `36304263963` = `DOCS_SYNC_RANGE: 27a39d6102c4d076a05f960100668acc08ef9c93..`，左端正确、**右端为空**）——即 T-25 此前属“接线对了但范围算错”的半修。**修复**：① `.github/workflows/ci.yml` 右端改 `${{ github.sha }}`；② `scripts/check_docs_sync.py` 与 `scripts/docs_sync_check.py` 的回退链新增“**候选必须确实含变更文件**”校验（严格模式生效，非严格模式保持旧行为以免本地误抓历史提交去改文档）——空 diff 的候选继续回退到 `HEAD~1..HEAD`，全部为空时以“该范围无变更”显式说明收场，**绝不静默 PASS**；`--range` 硬指定不受该过滤影响。**受控验证**：右端为空 → 两脚本均回退 `HEAD~1..HEAD` 并输出真实判定（此前为“无变更文件／跳过”）；`--range` 仍被尊重；真实未同步范围 → `WARN(告警期)` + EXIT=0。**反证**：新增 11 例受控测试（`tests/test_check_docs_sync.py` 6 例 + `tests/test_docs_sync_check.py` 5 例），对修复前脚本跑 **6 failed**、修复后 **19 passed**。**T-16 观察计时器再次归零**（自 R11-3 起重新计时——前 6 次因 CI 跑的是形近脚本而无效，R11-1 之后那 1 次因范围恒空而无效）。**批次重排**：R11-4 = T-20（测试 fixture 基线）、R11-5 = T-24 L3。连带 `docs/governance/gates.md` **v1.41** + `README.md` 索引 + 能力矩阵重生成。
> 2026-09-27 **第十一轮 R11-2：三债终局裁定（#31／#32／#34）**——本轮**只出裁定书、不做全量偿还**，已逐条写入「二、剩余台账」对应行（四要素：现状量化／偿还方案+成本／转已接受的代价／终局结论）。**判决**：**#31 → [挂窗第十二轮]**（>1 commit 且连锁风险高：`_load()` 的“构造即写回”契约被 `tests/test_core_config.py:333-340` 依赖、P3 引入跨进程锁语义；“只做 P1 缓存”的 1-commit 方案经评估因缺失效通知而被否决）；**#32 → [挂窗第十二轮起分阶段偿还]**（四阶段路线图：A 枚举落地 → B 后端收敛 → C API 契约层+落库迁移 → D 测试收敛，合计 7~12 commit／跨 ≥3 轮，A 阶段须第十二轮完成）；**#34 → [转已接受+代价]**（R1 落地后 14 个 run 的 `test-gui-unit` 14／14 success，满足本行预先约定的接受判据；同时声明该样本在 ≈1／40 基率下零复发概率 ≈70%、不足以证明根因消除，**哨兵＝复发 ≥1 次即当轮做 R2+R4**）。**同批数据更正**：#32 的容器定义点由“7 处”更正为 **9 处／5 个名字**（原探针未解包 `frozenset(...)`，漏计 EXPIRED_STATUSES／_EXCLUDED_FROM_OVERRIDE）；#31 单位成本本轮复测 4.28／4.27／4.28 ms（每次恰 1.00 构造 + 1.00 save）；#34 新增 R1 后 14 run 全绿数据点与统计效力声明。连带 `docs/governance/gates.md` **v1.40** + `docs/governance/README.md` 索引版本 + 能力矩阵重生成；「六、观察项」新增 **T-26**（#34 复发哨兵）；「七、操作记录」新增 **7.10**（裁定取数方式）。
> 2026-09-27 **第十一轮 R11-1（T-25 接线修复）**：开轮侦察发现 CI 的 `Docs sync check` 步骤跑的是**形近脚本** `scripts/check_docs_sync.py`（而非第十轮实现严格模式的 `scripts/docs_sync_check.py`），且前者当时只做 `origin/<base>..HEAD`（推送 main 时恒空）→ **步骤长期空转、恒 `PASS: 无变更文件`**；后果：T-16 的 6 次告警期观察**全部无效**（第四个 CI 盲区实证）。**修复**：`ci.yml` 该步骤**依次跑两个脚本**（`set -e`）；`check_docs_sync.py` 补齐范围回退链与**告警期语义**（未同步只 `WARN(告警期) … 未阻断（exit 0）`，绝不静默 PASS；`--strict-block` 才 exit 1），并修其 GBK 控制台 `UnicodeEncodeError` 假性 exit 1；主簿新增 **T-25**、T-16 行注明**计时归零重置**（自 R11-1 起重新计时）。
> 2026-09-27 第十轮 **收尾之二（CI 事故修复 + T-24 登记）**：① **CI 事故**：`scripts/update_docs.archived.py`（T-15 归档件）头部 4 行超 ruff `line-length=120`（E501）→ `test-backend`（Ruff check blocking）与 `repo-compliance`（G-038）双双失败并连带 skipped 4 个 job（run `36300484047`/`36301031251`/`36301267833`），已由 `fed654ea` 修复（run `36301687032` **全绿 12/12**）；② **T-24 登记（用户裁定：分层落地）**——**L1 ✅** `--fast` 下暂存含 `scripts/` 或 `*.py` 时自动增跑 ruff+mypy（G-038 同口径，<5s，工具缺失降级 WARN）；**L2 ✅** 新增 `--with-lint` 强制增跑；**L3 挂第十一轮**（G-038 的 ruff/mypy 提前到 CI `repo-compliance` 最前端，红灯 1 分钟内暴露）；③ 受控反证：注入一条 150 字符行 → L1 复现 CI 同款 `E501` 并 `FAIL`（EXIT=1）；④ 连带 `gates.md` v1.38、`README.md` 索引、能力矩阵。
> 2026-09-27 第十轮 **收尾（T-23 裁定入账）**：新增「七、操作记录 **7.9**」——「三-B、i18n key 一致性检查」标签**经评估保留不收敛**（功能性子节，非结构性空档；与已收敛的「六-B」→「六」性质不同），附四条裁定理由。**本轮状态：CLOSED**（T-01~T-22 全部销项；T-23 已裁定并补记）。
> 2026-09-27 第十轮 **第五批：章节编号收敛 + 本轮收尾入账（T-22 + T-14/T-15/T-16/T-17/T-19/T-20/T-21）**——① **编号收敛**：「六-B、观察项」→ **「六、观察项」**、「八、操作记录」→ **「七、操作记录」**（含其 `8.x` → `7.x` 八个子节），全库引用同步（`gates.md` v1.31/v1.33 行、归档存根去向表、`docs/ci-lessons.md`），历史提及一律加「编号收敛前为…」限定；② **已清理补登 4 项**：T-14（删死脚本 `check_docs_sync.sh`）、T-15（归档 `update_docs.py`）、T-17（G-032/G-033 排除归档件）、T-19（删两个空章节）——按用户裁定用「根因 + 处置 + 验证 commit」三要素，不填窗口/代价；③ **观察项新增 3 条**：T-16（`docs_sync_check` 严格模式告警期 → 阻断条件与切换方式）、T-20（`self.skipTest` 60 处 → 挂第十一轮）、T-21（本地 vitest 偶发 exit=1 → 挂起观察）；④ 连带 `docs/governance/gates.md` **v1.36**、`README.md` 索引版本、能力矩阵重生成。
> **本文件为技术债唯一数据源（SSOT）**：旧簿 `architecture/technical-debt-registry.md` 已于 2026-09-27 废止并归档为
> [`technical-debt-registry.archived.md`](architecture/technical-debt-registry.archived.md)（仅存归档说明，内容不再维护）；
> 其有价值内容已并入本文件（已跳过测试明细 → 「四」；已接受决策 → 「五」#6/#7/#8；历史条目 → 「一」「六」）。
> 2026-09-27 第十轮 **第四批：P1 清理（T-19 空章节删除 + T-14 废弃死脚本）**——① **删除两个空章节**：「六、待决策」「七、清理项」的唯一内容已于同轮移入「五、已接受的设计决策 · 归档并入」与「一、已清理」；**「六-B、观察项」标签当批刻意保留不改名**（被 `gates.md` v1.31 行、归档存根与本文件共 11 处历史引用）；**该标签已在同轮第五批（T-22）统一收敛为「六、观察项」**（连同「八、操作记录」→「七、操作记录」及其 `8.x` → `7.x` 子节）。② **删除 `scripts/check_docs_sync.sh`**：其自述"渐进式部署，仅提醒不阻断"、全库无任何调用点（`git grep check_docs_sync` 排除自身后 0 命中），功能已被 CI 侧的 `docs_sync_check.py` 覆盖；连带清理 `gates.md` v1.31 行里对它的反引号引用（避免 G-032 交叉引用告警）。③ 连带 `docs/governance/gates.md` **v1.33**、`docs/governance/README.md` 索引版本、能力矩阵重生成。
> 2026-09-27 第十轮（架构优化与债务清算轮）**第三批：代码层 TODO 登记 + 门禁幽灵路径（T-12/T-13）**——① **`AppLayout.vue` 空列表兜底分支与过期 TODO 已删除**（探针实测真实 router：21 条记录 / `showInSidebar` 11 条；`navItems` role 空·guest·未知 → 10 项、user·admin → 11 项 **恒非空**；全库无 `addRoute`），同步修 `AppLayout.test.ts` fixture（原 fixture 无 `showInSidebar` 标记，项数实来自被删兜底），G-010 `AppLayout.vue` **434 → 420**；② **`Tech-Debt #8` 编号悬空补登**（真实指向 `docs/investigations/aura-token-sync-feasibility.md`，落地 `d38e88b1`；与主簿 `TD-8`（测试跳过项）撞号已在此说明）；③ 代码层另 2 类 TODO 入「六、观察项」（`_attachment_parser.py:104` 的 `.doc`/OLE2 `TODO(P2)`、`HomeView.vue:17` 的 grid-layout-plus workaround）；④ **门禁幽灵路径清理**：`scripts/check_g_030_tech_debt.py` 的 `DEBT_REGISTER_PATHS` 删除从未存在过的 `docs/governance/tech-debt-register.md`（保留 `docs/technical-debt.md`），同批更新 `docs/governance/gates.md`（v1.32）+ `docs/governance/README.md` 索引版本 + 重生成能力矩阵（G-031 联动）。
> 2026-09-27 第十轮（架构优化与债务清算轮）**第二批：过期数据与口径刷新（T-07~T-11 + T-18）**——① #11 的 `NotificationConfig.vue` 425 → **438**（批 1 i18n 化所致）；② #32 前端比较点 **9 → 13 处**并刷新全部行号（补登 `WechatTrustIP.vue:229-230`）；③ 「五」#3 警告区"8 个/最高 487" → **3 个 / 最高 438 / 阻断档 0**，并与 #11 去重（指向 #11）；④ 「四」更正"7 个 Handler E2E 已删除"的失实表述（实测 `tests/gui/` 现存 11 个 `test_e2e_*.py`、其中 2 个带 `@pytest.mark.skip`，CI 用 `--ignore-glob` 排除），并补登本节口径下漏登的环境依赖跳过点（`test_manager`×5、`test_file_utils`×3、`gui/test_file_tree`、`unit/.../test_mirror`、`test_i18n_key_count`、`stress_winui`）+ 按机制给出全库跳过点总量（**102 处**）；⑤ 「三、维持现状」行数列标注**物理行/有效行**双口径（426/371、142/109、263/209、143/116、51/39）；⑥ #27 行内未转义 `\|\|` 加转义，消除表格列错位。所有数字均为 2026-09-27 探针实测。
> 2026-09-27 第十轮（架构优化与债务清算轮）开轮：**① 轮次口径立项**（见「〇、0.1」，取代此前无锚点的"第 N 轮"表述）；**② 唯一数据源确立**——旧簿废止归档、有价值内容并入本文件、`scripts/docs_sync_check.py` 的 Handler/Mixin 联动目标重指本文件（原指向旧簿）。归档判定：旧簿「六、G-010 警告基线（9 文件）」等数字已过期（实测警告档仅 3 个），直接废弃；其余按"有价值即并入、过期即废弃"逐节处理。
> 2026-09-27 新登记 **#32（可偿还）后端状态值用中文，前端硬编码中文做比较**——阻碍 i18n 真正完成 + 同一语义两种口径。实测：后端生产代码 **248 处**中文状态字面量（50 文件，9 个值）、测试 **456 处**（65 文件 / 277 个测试函数）、**7 处**重复状态集合定义（无统一枚举）；`废止`（查询/待确认链路）与 `已废止`（统计链路）并存，前端 `PendingView.vue:62-63`（行号已于第二批 T-08 刷新，原记 60-61）还在比较后端**从不返回**的 `'Active'`/`'Withdrawn'`。窗口 **最迟第十轮（架构优化轮）· 待用户确认**（与 #31 同窗）；只登记，未修。
> 2026-09-27 新登记 **#31（可偿还）ConfigManager 多实例交错写 + 查询热路径高频 IO**——每实例一把锁（无文件锁/无单例）、`_load()` 每次无条件 `save()`、`scorer.get_profile()` 每次评分都新建实例；实测一次 mock 查询（4 条目）触发 **126 次构造 + ≈126 次写盘**，且该段无停止检查点（与 2026-09-26 的 CI GUI abort 直接相关）。窗口 **最迟第十轮（架构优化轮）· 待用户确认**；只登记，未修。
> 2026-09-26 收尾轮（monitor 计数误导）：**TD-30（原 #30）已清理**——`pilotstd/monitor/scheduler.py::_on_file` 此前只调 `scan_directory`（仅解析文件名、不搬文件、不写 `file_index`）却照记 `success`：`monitor.auto_archive` 开关与「文件就绪后触发自动归档」的注释**从未有过实现**（`git log -S 'archive_standards' -- pilotstd/monitor/scheduler.py` 为空）。现补上归档（复用统一入口 `archive_standards`，非第二套实现）并改按**真实归档结果**计数（`moved>0` 才记成功；解析不出或归档报错记失败；一条没搬不计成败）；与 TD-28 零重叠（延迟回调先判 `os.path.exists`，链路已搬走的文件根本不会触发回调）。验证：单元 6 例 + 集成真跑 4 例，`git stash` 反证 **8 failed**；至此「一、已清理」共 15 行。**#17a 残留（单条请求/大文件 IO 不可中断）转 ✅ 已接受（ROI 判断）**——本轮补齐逐层实测上界、"取消延迟不累加"的机制依据、7 处穿透成本（估 150–300 行）与两处真无上界的实情（`resp.content` 的空闲超时、`safe_move` 的复制/哈希无超时），该行在「六」内闭环；TD-30 的转义名残留同步闭环（B-1：`_safe_filename` 把 `/` 改为删除而非转义，含 `/` 的 code 往返还原 124/124、0 撞名）——**技术债文档至此零残留**。
> 2026-09-26 第八轮（四线并行）：① **#11 G-010 警告区治理执行完毕**——警告区 **8 → 3**、最高有效行 **487 → 438**（拆 5 个文件，见本条台账）；② **#15 通知聚合器实例不共享** 转最终判断；③ **#16 两个死列** 删除（新增 v60 迁移）；④ **#19 `/api/favorites/{id}/status` 端点存废** 按 `[STATUS_API]` 日志实测 UA 分布定案。各线独立分支、独立提交、独立验证。
> 2026-09-26 第七轮（两条线并行：前端 CI 缺陷 + #17a 到期偿还）：
> ① **前端 CI 缺陷已修**（非"偶发"）：`primevue/tablist/index.mjs:48-53` 在 `mounted()` 排的 150ms ink-bar 定时器无句柄、`unmounted` 不清理，测试文件在 150ms 内结束时回调落在 jsdom 全局被摘除之后 → `ReferenceError: HTMLElement is not defined`（unhandled → `Tests 230 passed` + `Errors 1 error` + exit 1）。修法：`web/src/test-setup.ts` 接管 `setTimeout` 登记未触发句柄，文件级 `afterAll` 清理；连跑 10 次 `Errors 0 / exit 0`。详见「七、操作记录 7.6」。
> ② **#17a 已偿还并移入「一、已清理」**（TD-23）：8 处停止入口对应 7 类 worker 全部加中断检查点（抛 `WorkerAborted` 终止底层流，而非仅跳过信号发射）；中断延迟实测 scan 14ms / query 6ms / 暂停中 query 60ms / DriveEnumerator 54ms（修复前四者均 ~5s 超时 + 保活计数 +1）。残留的单条网络阻塞窗口登记为「六、观察项」。
> 2026-09-26 第六轮（技术债收尾：验证 → 消除 → 记录）：① **#18 巡检改走公开 API 复核**——`GET /api/favorites/export?format=json` 无分页截断（导出行数 105 == 库内行数 105），A/B/C 三组的 `user_favorites` 维度可本地算得全 0；`favorite_downloads`/`announcement_record`/`download_queue` 三表列**未在任何公开端点暴露**（`favorites.py:341-346` 只给 4 个下载字段），其维度仍经 `POST /query` 取证，结果同为 0。② **#11 紧急项已还**：`scripts/check_g_012_sql_schema.py` 有效行 **497 → 139**（拆出 `scripts/_sql_schema_parser.py`），`docker/auth.py` **490 → 394**（拆出 `docker/_static_token.py`）；G-010 警告区 **10 → 8**，最高 487。③ **#15 现状更新**（`StandardManager()` 构造点实测 **9 处**）。④ **#21 新登记**；`docs/deployment/README.md` 过时内容已更新。⑤ 第五节 5 条已接受设计补齐审计轨迹。
> 2026-09-25 勘误与收尾：**#18 只读巡检已通过 `POST /query` API 实际执行完毕**（A/B 两组共 8 项全 0、C 组 0 行）——上一轮把它标为"环境不可达"是**错的**：`admin_db.py` 的表白名单只作用于 `DROP TABLE`，SELECT 不受限制（第三轮"该表不在白名单→只能容器内 SQL"同样不成立）。据此补记「七、操作记录」的执行通道对比，并新增一条待决策：该端点对管理员等同全库读写。
> 2026-09-25 第五轮（逐条验证 + 分类还债）：**逐条查代码验证 #11~#20**（证据见各条），其中 **#13/#14/#20 直接修复并移入「已清理」**，**#17 拆成 17a（可偿还）/17b（技术无解）**，**#11/#15 归入 ROI 判断**并写明最终判断轮次；**#16 死列 → 清理项**、**#19 残留 → 待决策**、**#18 SQL → 操作记录**（不再混在台账里）。第五节 5 条已接受设计补「不还的代价」。
> 2026-09-25 登记规则修正：每笔债必须写全 **根因 / 现状 / 偿还窗口 / 不还的代价**；窗口必须是具体轮次，不接受"等复评条件"或无期限挂账。

---

## 〇、登记规则与分类标准（2026-09-25 起生效）

每笔技术债**必须写全四项**，缺一项视为登记无效：

| 字段 | 要求 |
|---|---|
| **根因** | 为什么会变成这样（可追溯到代码/数据/流程），不接受"历史遗留"这类空话 |
| **现状** | 今天实测到什么（附证据/命令/行号），影响面到哪里 |
| **偿还窗口** | **具体轮次**或"最迟第 N 轮"；触发式提前条件（如门禁阻断、error 级告警）可另附 |
| **不还的代价** | 用户/项目会具体损失什么（中断、脏数据、无法运维、返工成本） |

**分类标准**（每条债必须落在其中一类）：

| 分类 | 判定标准 | 处理 |
|---|---|---|
| **可偿还** | 能用代码/配置/数据解决 | 写具体轮次，到期必还 |
| **技术无解** | 受限于语言/框架/外部系统，改代码解决不了 | 写明"已接受" + 具体技术限制 + 代价，**不挂窗口** |
| **ROI 判断** | 技术上能做但收益低于成本 | 写明"最迟第 N 轮做最终判断：要么还，要么正式转已接受并关闭" |
| **环境依赖** | 依赖外部环境，代码侧无解 | 保留在「四、已跳过测试」 |

配套约束：①不接受"等复评条件"作唯一期限；②不接受"无用户投诉"作拖延理由；③已关闭项也要写清代价；④每轮做残留审查；⑤「一、已清理」「三、维持现状」「四、已跳过测试」「五、已接受的设计决策」不适用偿还窗口。

### 0.1 轮次口径（2026-09-27 定义，取代此前的"第 N 轮"模糊表述）

| 项 | 定义 |
|---|---|
| **当前轮次** | **第十一轮 —— 债务终局裁定轮**（R11-1 T-25 接线修复 → R11-2 #31／#32／#34 终局裁定 → **R11-3／R11-3b T-25 补丁：CI 范围取值陷阱（第五个 CI 盲区）+ 浅克隆根因** → R11-4 T-20 测试 fixture 基线 → R11-5 T-24 L3（G-038 前移））；上一轮为**第十轮 —— 架构优化与债务清算轮**（专项清理历史技术债／优化底层架构／完善治理门禁） |
| **起算点** | 自 **v0.110.0**（i18n 批 0 启动）起算，至所有 **P0/P1 债务清零或降级**为止 |
| **三债终局裁定（第十一轮 R11-2 完成）** | **#31 → [挂窗第十二轮]**（锚定 v0.119.x → v0.120.0）；**#32 → [挂窗第十二轮起分阶段偿还]**（A 阶段须第十二轮落地，B~D 跨轮推进）；**#34 → [转已接受+代价]**（保留 R1；哨兵＝复发 ≥1 次即当轮做 R2+R4，见「六、观察项」T-26）。原窗口“最迟第十轮”已到期——本轮**只出裁定书**，判决、量化与代价见「二、剩余台账」各行裁定书 |
| **后续规则** | 轮次一律按**季度**或**大版本号**（如 `v0.120.0`）划分，并写明具体版本号或时间窗口；**禁止再使用"第 N 轮"这类无锚点表述**。存量条文中已写的"最迟第 N 轮"按上表映射到第十轮 |

**每轮固定动作（2026-10-01 R15 起，耗时上限 2 分钟）**：批次收尾时**必须**打开「六、观察项 · 真·观察项复核表」，逐条只做两件事——① 若 `Review_Trigger` 已发生 → 当轮就地处理或升级为债务条目（写明版本号/季度窗口）；② 若为计数型（如 T-16 的 `1/3~5`）→ 更新计数并在表内回写。**禁止**再出现"持续观察""待观察"这类无动作表述；未回写计数的批次视为轮次未收尾。

> 说明：本口径生效前登记的"最迟第 N 轮"窗口按上表统一解释；此后新登记的债务**必须**写具体版本号或季度窗口，否则视为登记无效（§〇 四项要求之一）。

### 0.2 第十二轮候选池（2026-09-27 用户批准，按优先级）

| 优先级 | 项 | 预估成本 | 备注 | 登记位置 |
|---|---|---|---|---|
| **P0** | **T-30** CI 排队瓶颈 | 3~5 commit | 真正杠杆；需设计并发组拆分策略 + `needs` 门控方案（R12-1 归因数据 + A~F 对比已交付；**R12-2 已落地方案 G**（按 ref 分组 + cancel-in-progress），数据点 **+2.0s／+7.0s**（同窗对照旧组 +198s）；**R12-3 已落地方案 C**（lint-fast + 9 作业 needs 门控），数据点 3＝+16.0s（超 ≤10s，原因见 7.18）；**收口判定待用户裁定**；D/E 挂后） | 本节 · 六、观察项 T-30 |
| **P1** | **T-29** 8 处永久 skip | ≤2 commit | 可偿还候选；`test_query_subsystem_snapshot.py` ×4 + `tests/unit/query/engine/test_batch_dispatch.py` ×4 | **✅ CLOSED（R13-1）：8/8 转为真实用例，0 xfail／0 删除；两文件 34 passed、`mark_skip` 10→2** |
| **P2** | **T-28** CI pytest 缺 `-rs` | 1 commit | **✅ CLOSED（R12-2／R12-2b）**：`-rs` 覆盖全部 5 处 pytest 调用，CI 日志实证 44 条跳过明细 | 六、观察项 T-28 |
| **P3** | **T-27** 新增文件检查盲区 | ✅ **CLOSED（R14-1，2026-10-01）** | T-25／T-26 同族（范围恒空 → 假绿）；修法类似 | 六、观察项 T-27（**已闭环**，见「一、已清理」归档行与 7.24；**2026-10-05 补标状态**——此前本行漏标 ✅，与正文不一致） |
| **P4** | **#32** 中文状态值分阶段偿还 | 7~12 commit | 四阶段路线图已就绪；视第十二轮容量决定是否启动 A 阶段 | 二、剩余台账 #32 |
| **P5** | **#31** ConfigManager 交错写 | 3~5 commit | 锚定 `v0.120.0`；需跨进程锁设计 | 二、剩余台账 #31 |
| **P6** | **#34** EventBus 竞态 R2+R4 | 2~3 commit | **⚠️ 哨兵已触发（R12-3 的 run `36310444541`，access violation 复发）→ R2+R4 升为第十二轮强制项** | **✅ CLOSED（R12-8）：根因＝PyQt6 Qt 锁 × 线程 churn；修复＝内部锁改 `threading.Lock`；三重回归门全绿** |

### 0.3 R16 候选池（2026-10-01 R15 收尾，用户裁定优先级）

| 优先级 | 项 | 台账位置 | 预估成本 | 验收判据 |
|---|---|---|---|---|
| **P0** | 门禁受控测试自动化（防 G-040 基线清零事件重演） | 六、观察项 · `tests/` 受控测试不在本地门禁路径 | ✅ **R16 完成** | `check_all.sh` 新增 `run_gate_selftests`：`--fast` 下暂存命中 G-040 基线/门禁脚本（含**删除**）即自动跑其受控测试；`--deep` 无条件跑（CI 的 deep-gate 走该路径）。**受控实验**：删基线文件并暂存 → `--fast` **EXIT=1**（1 failed, 19 passed）；`--deep` 同样 FAIL；无门禁变更时跳过 |
| **P1** | 两形近 docs 脚本改名消除形近 | 六、观察项 · T-25 残留 | ✅ **R16 完成** | `scripts/check_docs_sync.py` → **`scripts/check_module_doc_mappings.py`**（`git mv` 保留历史；两脚本头部互指职责边界）；同步更新 `ci.yml` 执行行与注释、受控测试（`tests/test_check_module_doc_mappings.py`）、`gates.md` 历史行的反引号引用（去反引号，G-032 保持 13）；**T-16 计数归零重算**。验证：`python scripts/check_module_doc_mappings.py --strict` → PASS；改名后 3 个受控测试 **43 passed** |
| **P2** | schema 门禁提示（零成本 DX） | 六、观察项 · `check_schema_consistency` 约束无提示 | ✅ **R16 完成** | MISSING>0 分支新增两行提示：用中性表名建表 + `ALTER TABLE … RENAME TO <生产表名>`，并说明直接建同名表会因列集不全被判 MISSING |
| **P3** | T-30 收口裁定（纯文档动作） | 六、观察项 · T-30（`待裁定`） | ✅ **R16 完成** | 按「队列效应消除」收口，指标重定义为「首个作业启动 ≤20s 且旧组同窗 ≥100s」；T-30 移入「一、已清理」，观察项活跃 12 → 11 |

### 0.4 R15 观察期（2026-10-01 起，约一周）

**边界（R16 修订，2026-10-01）**：观察期内**允许**改动与三个被观察对象无关的部分（脚本 / 门禁 / 文档 / 测试）；一旦改动 `docker/auth.py`、`docker/entrypoint.sh`、`pilotstd/core/config/manager.py` 三者之一 → **观察期重新计时**；一旦改动 `scripts/check_docs_sync.py` / `scripts/docs_sync_check.py`（第 3 项的仪器）→ **T-16 计数归零重算**（先例：R11-1 / R11-3 两次归零）。

正常使用软件一周，只盯三件事：

| # | 观察点 | 判定标准 | 记录位置 |
|---|---|---|---|
| 1 | 容器重启后是否掉线（会话不跨重启为设计） | 重启后需重新登录为正常；若显式设置 `JWT_SECRET` 后仍掉线 → 检查该环境变量是否传入容器；不再检查 `/app/data/.jwt_secret`（D-61 已撤销落盘复用） | D-61（取代 R15 落盘复用） |
| 2 | 配置自愈是否触发 | 日志出现 `配置解析失败，已从写前备份回滚` → 说明发生过损坏并自愈成功；同时看 `config.json.bak` 是否存在且可读 | 真·观察项复核表 · T-35 行 |
| 3 | docs_sync 误报计数 | 每批推送后读 CI `[docs-compliance]` 段：无误报 → 计数 +1（**自 R16 起重新计时，当前 0/3~5**） | 真·观察项复核表 · T-16 行 |

> **配套裁定（2026-10-01，用户裁定）：`deep-gate.yml` 维持现状，不加 `on: push`。**
> **触发面实测更正**：该工作流实际为 `pull_request`（main/develop）+ `workflow_dispatch`——**不含 push、也不含定时**；
> 本仓日常为直推 main（无 PR 流），故它**只在手动派发时运行**（R16 用 GitHub API 查本次 tip：仅 `ci.yml` 一个 run，印证此点）。
> **裁定理由**：① P0 的防护面已闭环——`--fast` 覆盖开发者提交路径、`--deep` 在手动/PR 时兜底，两者均在本地受控实验中实测拦住（删基线 → `--fast` EXIT=1、`--deep` FAIL）；
> ② 观察期内保持 CI 信号干净（仅 `ci.yml` 13 作业）更利于快速定位 R15 引入的问题；
> ③ 待 **R15 观察期结束且 Phase 4（配置审计）落地后**，结合该工作流的实际使用频率与稳定性，再评估是否纳入 push 触发。
> **再评估触发条件**＝观察期结束 + Phase 4 完成；若届时纳入，属**门禁结构变更**，需同批更新本文件 §0.4 边界与 `docs/governance/gates.md`（G-031）。

> 排期口径：P0 起每批一次独立提交（`--fast --guards --local` + `--deep` 双跑后推送）；**候选池本身不设窗口**——它与各条目的自有窗口（P4/P5 锚定 `v0.120.0`、P6 为触发式）并行生效。

> **§0.4 收口（2026-10-16）**：R15 观察期（2026-10-01 起约一周）此前**无收口记录**，本次补记：三个观察点与"deep-gate 是否纳入 push"的再评估结论见
> [04-watch.md](debt/04-watch.md) 第三节。要点：① JWT 持久化实现仍在、未见掉线记录（但无部署侧重启实测）；② 配置自愈**从未触发**（`logs/` 搜回滚文案 0 命中，属好事）；
> ③ **docs_sync 误报计数一直未回写**，而 main 上自 2026-09-27 起已有 **176 次 push 运行** ⇒ 切换阻断的条件事实上早已满足（**待裁定**，见 03-open D-1）；
> ④ **Phase 4（配置审计）全库无完成记录 ⇒ 视为未启动**，故"再评估 deep-gate"的前置未完成、**未到期**。

---

## 半套机制盘点（2026-12-09，30 格）

> 口径：Q1 进入有登记/离开有去处；Q2 失败有原因码且界面分得开；Q3 新增可追踪/删除可追溯；Q4 状态有终态。
> 「完整」需四问 × 代码/运行两类证据齐全；「缺失」= 至少一问缺一类证据；「不适用」= 该切面确无实现，附代码证据。
> 结论编码：`缺哪一问` 列写 `Q…` ⇒ **缺失**；写 `—` ⇒ **完整**；写 `不适用` ⇒ 不适用。全表 **完整 0 / 缺失 28 / 不适用 2**。
> 完整证据与复现命令见 [ops/2026-12-09-half-mechanism-inventory.md](ops/2026-12-09-half-mechanism-inventory.md)；分级 P0=1 / P1=9 / P2=18（P0 为 B1 实施前复核新增，见公告链 Win 行）。

| 链路 | 切面 | 缺哪一问 | 现象 | 证据 | 评级 | 修法 |
|---|---|---|---|---|---|---|
| 公告链 | Web | Q1/Q2 | 手动抓取失败只写 `data/announce_failures.json`；`fetch_failures` 表 0 行；无 reason_code；该 JSON 全库无读侧 | 代码 `docker/api/announce.py:23,200-208`；运行 `probe_inventory.py §1`：手动失败后 `fetch_failures=0`，同一失败走定时 `check_all` 后 `=1` | P1 | `check_filtered` 逐适配器 `record_failure` + 原因分类；失败页只读 `fetch_failures`；删除 JSON 旁路 |
| 公告链 | Win | Q1/Q2/Q4 | **P0（B1 复核）**：`announce_stream` 调不存在的 `_get_or_create_engine/_get_ocr_provider`，Win「立即抓取」必抛 AttributeError；失败只留在内存 + JSON；抓取线程无终态 | 代码 `pilotstd/manager/facade/__init__.py:87`；运行 `probe_win_announce.py`：`AttributeError: 'AnnounceService' object has no attribute '_get_or_create_engine'`；`tests/test_half_mechanism_b1_announce.py::test_win_announce_stream_records_failure` 修前红/修后绿 | **P0** | 改走 `crawler.engine/_get_ocr_provider`；失败登记 `fetch_failures`；Win 守卫超时收敛为 error 终态 |
| 公告链 | core | Q2/Q4 | `fetch_failures` 无 reason_code；`fetch_task` 只有重启时 zombie 清理，无运行中超时；reparse 删除旧记录无审计 | 代码 `pilotstd/announce/persistence.py:80-86`、`docker/app.py:80-95`、`pilotstd/announce/crawler_service.py:186-189` | P1 | 失败原因稳定键（复用 `classify_failure`）；`fetch_task` 超时回收；reparse 删除写审计 |
| 查询链 | Web | Q2 | `site_failed` 逐条状态写 `reason_code=""`，前端无法区分网络/鉴权/配额 | 代码 `docker/api/query.py:197-198`；运行 `probe_inventory.py §2`：`{'status':'failed','reason_code':''}` | P1 | 由 `result.error_message` 分类为 `network/auth/timeout/other` 后落库 |
| 查询链 | Win | Q2 | 失败仅有 `error_message` 文案，无机器码；站点失败在结果面板只按 `site_failed` 汇总 | 代码 `pilotstd/ui/core/handlers/query_result_kind_panel.py`（按 result_kind 分支） | P2 | 复用同一分类器，面板显示 reason 并可筛选 |
| 查询链 | core | Q3/Q4 | `batch_state` 只在批次完成写 `completed`，全仓无 SELECT/恢复；中断批次无终态 | 代码 `pilotstd/query/engine/_batch_dispatcher.py:390-419`（注释自述「不是断点续跑」） | P2 | 补 stale/中断终态与读侧，或删表并在 08 写明「不做续跑」 |
| 下载链 | Web | Q3 | `clear_finished` 硬删 completed/failed/cancelled（含 `task_type=download`），无审计；下载失败列表同表读取会被一起清掉 | 代码 `pilotstd/task/queue.py:142-159`、`pilotstd/download/task_store.py:121-135`；运行 probe §6：删 2 行、审计 0 | P2 | 清理限定任务类型/保留失败行；删除写审计或软删 |
| 下载链 | Win | Q3 | Win 任务中心「清除已完成」同样直调 `clear_finished`，无审计 | 代码 `pilotstd/ui/pages/task_page.py:203-208`；运行 probe §6 | P2 | 同 Web：限定类型 + 审计 |
| 下载链 | core | Q3 | `task_queue` 同一 `task_id` upsert 覆盖，重试历史不保留；清理无 tombstone | 代码 `pilotstd/download/task_store.py:57-66` | P2 | 增加 attempt 历史或审计行 |
| 归档链 | Web | Q4 | 服务重启只把 `pipeline_runs`/`fetch_task` 置中断，`pipeline_items` 仍停在 `archiving` | 代码 `docker/app.py:91-95`；运行 `probe_recheck.py §B`：run=`interrupted`，item 仍 `archiving` | P1 | 启动清理非终态 items → `interrupted/failed` + reason_code；阶段超时 |
| 归档链 | Win | Q4 | Win 归档线程无超时/取消终态，关闭窗口只能等待或强杀 | 代码 `pilotstd/ui/workers/archive.py`（无 timeout/join 上限） | P2 | 接 `TaskQueue` 超时或 worker 终态回写 |
| 归档链 | core | Q3 | 核心 `archive_standards` 不写审计；审计只在 Web API / Win handler 包装层，CLI/auto 路径无审计 | 代码 `pilotstd/manager/facade/_organize.py:213-268`；运行 `probe_fav_archive.py`：moved=1、`ARCHIVE_MOVE` 审计 0 | P2 | 核心出口写 `ARCHIVE_MOVE`（带 actor/source） |
| 通知链 | Web | Q2/Q4 | `notification_log` 无 reason_code；`delivery_status` 入库即 `pending`，全库无 UPDATE 点 | 代码 `pilotstd/core/notification/_manager_ops.py:89-135`；运行 `probe_inventory.py §4`：`status=failed, delivery_status=pending`；grep 无 `UPDATE … delivery_status` | P1 | 发送结果回写 `sent/failed`；失败加稳定 reason_code |
| 通知链 | Win | Q2 | 本地托盘 sink 失败只影响投递；日志仍无机器码 | 代码 `pilotstd/core/notification/_dispatcher.py`（local sink 分支） | P2 | 与 Web 共用 reason_code |
| 通知链 | core | Q2/Q4 | 渠道异常只存 `error_msg`；投递态无终态；队列有 `expired/sent/failed` 但 log 投递态不跟随 | 代码 `pilotstd/core/notification/_suppression_queue.py:171-207`、`_manager_ops.py:60-139` | P1 | 统一 `network/auth/timeout` 分类；发送结果双写 log/queue |
| 收藏链 | Web | Q3 | `remove_favorite` 硬删 `user_favorites`（FK CASCADE 删队列行），无审计；取消/删除不可追溯 | 代码 `docker/api/favorites.py:328-363`；运行 `probe_cancel_favorite.py`：两表均 0 行、审计 0 | P2 | 写 `FAVORITE_REMOVE` 审计（record_id/status） |
| 收藏链 | Win | 不适用 | Win 无收藏页/收藏 API 调用 | `pilotstd/ui` 全目录 grep `favorite|收藏` 0 命中；`ui/pages` 仅 aggregate/settings/task | — | 不新增；08 写明 Win 不做收藏 |
| 收藏链 | core | Q2/Q4 | 下载异常分支只置 `failed`，重试 7 次仍不 `abandoned`（不再入选也不通知）；无 reason_code 列 | 代码 `pilotstd/services/favorite_chain_processor.py:344-347`（异常分支缺达上限判定）vs `:306-334`；运行 `probe_recheck.py §E`：`failed/retry=7` | P1 | 异常分支复用达上限判定；失败写稳定 reason_code |
| 调度链 | Web | Q4 | APScheduler 默认 `max_instances=1`：重叠触发被跳过后只打 warning，`task_execution_history` 无 `skipped` 行；启动清理不处理 `pipeline_items` | 代码 `docker/scheduler.py:69-81,315`（只监听 `EVENT_JOB_ERROR`）；运行 `probe_recheck.py §A`：3 次执行/3 行/8 次 skip 0 行 | P1 | 监听 `EVENT_JOB_MAX_INSTANCES`/`EVENT_JOB_MISSED` 落 `skipped`；启动清 items |
| 调度链 | Win | Q2/Q3 | `task_queue` 只有 `error_log` 文案、无 reason_code；`clear_finished` 硬删无审计 | 代码 `pilotstd/task/queue.py:186-205,142-159`；运行 probe §5：超时行 `error_log='任务超时 (1s)'` | P1 | `task_queue` 加 reason_code/trigger；删除审计 |
| 调度链 | core | Q3 | `task_execution_history` 30 天清理硬删，无删除计数/审计 | 代码 `pilotstd/core/task_history.py:201-230`；运行 probe §5：旧行删 0 留、审计 0 | P2 | 清理前后写统计/审计行 |
| 配置链 | Web | Q4 | 配置无版本号/迁移台账；`PUT /api/settings` 有审计但迁移是否完成无终态 | 代码 `pilotstd/core/config/manager.py:192-241`；运行 probe §7：config 无 `_version` | P2 | 增加 `config_version` + 迁移记录 |
| 配置链 | Win | Q3 | Win 设置页保存只调 `ConfigManager.save`，无审计 | `pilotstd/ui` 中 `write_audit` 仅 4 处（exit/update/archive/cleanup），设置页 0 | P2 | 设置保存写 `SETTINGS_WRITE` 审计（带 actor） |
| 配置链 | core | Q3/Q4 | `save()` 有 `.bak` 但无审计、无版本；`reset(key)` 删除无痕迹 | 代码 `pilotstd/core/config/manager.py:73-132`；运行 probe §7：`.bak` 有、审计 0 | P2 | `save/reset` 发审计事件；版本号 |
| 权限链 | Web | Q1 | API key 只验 key 存在 + 方法只读；`api_keys.scopes` 只写不读；GET 管理端点仍按 cookie 角色，key 无角色映射 | 代码 `docker/auth_state.py:96-124`、`docker/auth_middleware.py:180-184`、`docker/auth.py:162-200` | P2 | 明确 key 只读语义并删 scopes，或实现 scope→role；08 写边界 |
| 权限链 | Win | 不适用 | Win 无登录/角色/API key/CSRF；单机 OS 账户 + DPAPI，鉴权由文件系统 ACL 承担 | `pilotstd/ui` 无 login/auth 模块；`pilotstd/platform/desktop_audit.py` 注入 actor | — | 不新增；08 写明 Win 权限边界 |
| 权限链 | core | Q3/Q4 | 审计写失败静默 warning；无 API key 生命周期审计；session 清理无终态记录 | 代码 `pilotstd/core/audit.py:93-101`、`docker/auth_middleware.py:258-278` | P2 | 审计失败计数/告警；key 生命周期审计 |
| 发布链 | Web | Q3/Q4 | `/api/health` 有 version/schema，但发布动作无审计；无自动回滚；迁移失败只 500 | 代码 `docker/api/health.py:89-96`；`scripts/` 无 release rollback 工具 | P2 | 发布记录 + 迁移失败原因码 + 回滚 runbook/开关 |
| 发布链 | Win | Q4 | 更新器替换 exe 前有审计，但无回滚/失败终态 | 代码 `pilotstd/ui/workers/update_download.py:70`；rollback 0 命中 | P2 | 保留上一版本 + 失败回滚 + 状态记录 |
| 发布链 | core | Q4 | schema 迁移只向上，有 checksum 无 downgrade；回滚靠备份库 | 代码 `pilotstd/core/db/migrations.py`、`_schema_version.checksum` | P2 | 明确「只向前」+ 备份回滚，08 写系统不做什么 |

> **B1 收口（2026-12-09，未发版）**：公告链 3 格 + 查询链 3 格已修，schema 86；
> 反例测试 7 例 + 迁移/公告回归 114 例 + 查询回归 183 例全绿，证据见
> [ops 摘要 §六](ops/2026-12-09-half-mechanism-inventory.md)。P0（公告 Win）已闭环；
> 本批不含 HM-01~HM-06（B2/B3）。
>
> **B2 收口（2026-12-09，未发版）**：归档链 3 格 + 通知链 3 格已修，schema 87；
> `pipeline_items` 重启终态、核心归档审计、`delivery_status` 终态与 `reason_code`、
> Win 归档守卫超时。反例测试 6 例红转绿；通知/迁移回归 64+ 例、B2 6 例全绿；
> 证据见 ops 摘要 §七。HM-01/02/03 闭环，HM-04/05/06 留 B3。
>
> **B3 收口（2026-12-09，未发版）**：收藏链 3 格 + 调度链 3 格已修，schema 88；
> 收藏异常路径统一收敛 `abandoned` + `reason_code`、取消收藏审计；
> 调度重叠/错过落 `skipped` 历史、`task_queue.reason_code`、清理审计。
> 反例测试 7 例红转绿；证据见 ops 摘要 §八。
>
> **B4 收口（2026-12-09，未发版）**：配置链 3 格 + 权限链 3 格已修；
> `meta.config_version` 终态、`save(audit=True)`、Win 设置审计；
> API key 只读边界写明（scopes 历史列不参与授权）、审计失败计数/ERROR、会话清理审计。
> 反例测试 3 例红转绿；证据见 ops 摘要 §九。
>
> **B5 收口（2026-12-09，未发版）**：下载链 3 格 + 发布链 3 格已修，schema 89；
> 清理保留下载失败行、`download_attempts` 尝试台账；`RELEASE_UPDATE`/`UPDATE_FAILED`
> 审计 + 回滚 runbook。反例测试 4 例红转绿；证据见 ops 摘要 §十。30 格全部闭环。

### Q5 引用可信：30 格全扫（2026-12-10）

> 判据：读 `standards` / `file_index` / `doc_index` 做判断时，是否核实被引用对象仍有效。
> 检索式按任务包四条 grep 实跑：`FROM` 67 处、hash 5 处、`local_path|file_path` 211 处、状态 49 处。
> **代码证据**=文件:行号；**运行证据**（2026-12-10 生产只读）：周巡检 `disk_orphan_unregistered=checked 2681 / drift 159`，
> 3 条样本均 `/standards/@eaDir/...@SynoEAStream`；`/api/files` 库根 1366 文件；`/query` file_index=1130、doc_index=1392；
> `archive_baseline_backfill` dry-run `disk_files=2522 / already_registered=2522 / extra_files=0`。
> 30 格中 **8 格不可信**（全部 core），按 B 分三批修：PR2=扫描/归档，PR3=公告/收藏，PR4=监控/修复。

| 链路 | 切面 | 文件:行号 | 依赖哪些字段 | 校验方式（存在性/状态/指纹/无） | 结论 | 修复归属 |
|---|---|---|---|---|---|---|
| 公告链 | Web | — | — | — | 不涉及：只展示 `statsData.matched` 聚合数，不读三本账 | —（不修） |
| 公告链 | Win | `pilotstd/ui/workers/announce.py:53` | `matched` 计数 | 无 | 不涉及：只消费抓取进度计数，不读登记 | —（不修） |
| 公告链 | core | `pilotstd/announcement/matcher.py:295-317` | `logical_code`/`number`/`year`/`file_path` | 无 | **不可信（缺失，进 B）**：死账被当“已有文件”，公告 `matched=1` | **PR3** |
| 查询链 | Web | — | — | — | 不涉及：查询端点不读三本账 | —（不修） |
| 查询链 | Win | — | — | — | 不涉及：结果面板只消费查询结果 `result_kind` | —（不修） |
| 查询链 | core | `pilotstd/query/health_probe.py:105` | `logical_code`/`number`/`year` | 无（只计数） | 不涉及：只做统计，不对单条判有效 | —（不修） |
| 下载链 | Web | — | — | — | 不涉及：下载 API 不读三本账 | —（不修） |
| 下载链 | Win | — | — | — | 不涉及：任务页不读三本账 | —（不修） |
| 下载链 | core | `pilotstd/download/engine.py:427` | 文件系统路径 | 存在性（`os.path.exists`） | 不涉及：读的是目标文件本身，不是登记 | —（不修） |
| 归档链 | Web | — | — | — | 不涉及：仅委托 `mgr.archive_standards` | —（不修） |
| 归档链 | Win | — | — | — | 不涉及：归档 worker 委托 manager | —（不修） |
| 归档链 | core | `pilotstd/manager/organize/mirror.py:248-253` | `file_hash`/`path`/`status` | doc 侧仅 `status='active'`，无路径存在性 | **不可信（缺失，进 B）**：死账挡住同内容判重/归档 | **PR2** |
| 通知链 | Web | — | — | — | 不涉及：通知日志不读三本账 | —（不修） |
| 通知链 | Win | — | — | — | 不涉及：本地 sink 不读三本账 | —（不修） |
| 通知链 | core | — | — | — | 不涉及：builder 只拼消息，不判登记 | —（不修） |
| 收藏链 | Web | `web/src/views/FavoritesView.vue:21` | `favorite_downloads.local_path` | 无 | 不涉及：读的是收藏下载行，不读三本账；判定在 core | —（PR3 传导） |
| 收藏链 | Win | — | — | — | 不适用：Win 无收藏页/API | —（不修） |
| 收藏链 | core | `pilotstd/tasks/favorite_download.py:89-114,302-310,368-376` | `logical_code`/`number`/`year`/`file_path` | 无 | **不可信（缺失，进 B）**：死账直接标 `done`/复用 | **PR3** |
| 调度链 | Web | — | — | — | 不涉及：任务历史不读三本账 | —（不修） |
| 调度链 | Win | — | — | — | 不涉及：任务队列不读三本账 | —（不修） |
| 调度链 | core | `pilotstd/manager/scheduled_service.py:217-226` | `standards.local_path` | 存在性（`os.path.exists`） | 可信：路径不存在会改指并计数 | —（不修） |
| 配置链 | Web | — | — | — | 不涉及：配置读写不读三本账 | —（不修） |
| 配置链 | Win | — | — | — | 不涉及：设置页不读三本账 | —（不修） |
| 配置链 | core | — | — | — | 不涉及：ConfigManager 不读三本账 | —（不修） |
| 权限链 | Web | — | — | — | 不涉及：鉴权不读三本账 | —（不修） |
| 权限链 | Win | — | — | — | 不适用：Win 无登录/角色 | —（不修） |
| 权限链 | core | — | — | — | 不涉及：审计不读三本账 | —（不修） |
| 发布链 | Web | — | — | — | 不涉及：更新端点不读三本账 | —（不修） |
| 发布链 | Win | `pilotstd/ui/workers/update_download.py:70` | 更新包版本/文件名 | 无（审计替换动作） | 不涉及：不读登记 | —（不修） |
| 发布链 | core | `pilotstd/core/db/migrations.py` | schema 版本 | checksum | 不涉及：不读业务登记 | —（不修） |

**A 批 8 个不可信点（PR 归属）**

| # | 链路/切面 | 文件:行号 | 修复归属 |
|---|---|---|---|
| 1 | 扫描/core | `pilotstd/scan/scanner.py:90` | **PR2** |
| 2 | 扫描/core | `pilotstd/core/_file_index_query.py:187` | **PR2** |
| 3 | 归档/core | `pilotstd/manager/organize/mirror.py:248,252` | **PR2** |
| 4 | 公告/core | `pilotstd/announcement/matcher.py:295,302` | **PR3** |
| 5 | 收藏/core | `pilotstd/tasks/favorite_download.py:89,302,368` | **PR3** |
| 6 | 监控/待确认-core | `pilotstd/manager/pending_service.py:77` + `pilotstd/monitor/reconcile_checks.py:253` | **PR4** |
| 7 | 监控/修复-core | `pilotstd/monitor/data_repair_match.py:60` + `pilotstd/monitor/data_repair.py:137,160` | **PR4** |
| 8 | 归档/基线-core | `pilotstd/monitor/archive_baseline_backfill.py:88,271` | **PR4** |

> A 批不改业务代码；B 批统一按“三分判活”修：路径存在+active→重复；路径存在+missing→复活仍算重复；路径不存在→死账标 missing、不算重复。
> 禁止只修 `find_by_hash`：`find_live_by_hash` 用于判重，`find_by_hash` 保留给移动修复，移动修复后仍须核实/落 missing。

> **B1~B3 收口（2026-12-10，PR2~PR4，未发版）**：8 个不可信点已全部改走
> `registration_validity` 三分判活；扫描/镜像/公告/收藏/待确认/修复/baseline 均有死账反例。
> - PR2（#184）：扫描/镜像 `find_live_by_hash` / `find_live_duplicate`；
> - PR3（#185）：公告 matcher、收藏 `_find_in_file_index`；
> - PR4（#186）：pending `in_local_index`、data_repair 候选、baseline 已登记集合 + C 元数据排除。
> `find_by_hash` 保留给移动修复；`filter_live_rows`/`is_live_registration` 覆盖只读批量场景。
> 测试：B1 4 例、B2 4 例、B3/C 5 例；B1~B3 31 例原反例不回归。

> **D 收口（2026-12-11，PR5 + 修正）**：`root_relocation` op + schema 90 意图表；
> dry-run 五类互斥公式 `relocatable + skipped_by_rule + undecidable + conflict + dup_at_target = 1,366`；
> 生产预检 **463 / 13 / 887 / conflict 3 / dup 0**（887 = 847 解析失败 + **40 图号误判 parse_misclass**），
> apply 移 463、库根 903（3 条 conflict 按规则 4 留原处，另立 P2-19 正本替换）。40 个图号
> （`^\d{5}[A-Z]{2}-[A-Z]{2}\d{2}-\d{4}`）留原地、单列清单；本批不修解析器，登记 ISSUE_LEDGER。
> apply 属生产写，**等用户窗口**；apply 前随机抽 20 个给用户核名/目标目录。
> 0.274.11 增 `root_relocation_rollback`（单条/整批/dry-run，审计+幂等），apply 后抽 1 条回滚、
> 再重新 dry-run/apply。**2026-12-11 已生产 apply：463/903**，plan_hash `92f8bc70…`，
> 备份 `pilotstd_maintenance_root_relocation_20261211_220022.bak`，审计 id 14413。
> P2-19/20 由 0.274.13 `root_consistency` op 收口（replace/rename，生产待部署后执行）。
> **判重口径**：按内容哈希，不按标准号（P2-21 32 个同号不同名兄弟）。

---

## 状态汇总与导航（2026-10-16 拆分）

> **为什么拆**：本簿原有 **1946 行**，其中 `§七 操作记录` 独占 **1421 行（73%）**，全是历史执行记录 ⇒ 每次查"现在还有什么没做"都要翻过大量历史。
> 拆分后：**主档只留登记规则 + 本汇总 + 导航**，四类内容各归其位，**同一 commit 内完成，任何内容都没有删**。

| 分类 | 文件 | 内容 | 规模 |
|---|---|---|---|
| **① 已完成（归档）** | [debt/01-archive-closed.md](debt/01-archive-closed.md) | 已闭环债务的历史归档（含量化收益）＋ `§七` 全部执行记录（7.1~7.32）＋ **拆分前 `§二`/`§六` 原文附录** | 1613 行（**只增不改**） |
| **② 技术上无解 / 已接受** | [debt/02-accepted.md](debt/02-accepted.md) | 维持现状（E2E 兜底）、已跳过测试（环境依赖）、已接受的设计决策、审计结论固化（中文参与逻辑 27 处 / G-010 五文件决策 / 两条观察项） | 217 行 |
| **③ 可修复、尚未修复** | [debt/03-open.md](debt/03-open.md) | **正式存续债 3 条**（T-40 / T-42 / T-43）＋ 可动作项 3 条（A-37/C-6 已闭环、A-41 转接受、A-33 已删、新增 A-44）＋ 待裁定 5 条 ＋ 本次裁定关闭 6 条 | 活文档 |
| **④ 已修复 / 需观察** | [debt/04-watch.md](debt/04-watch.md) | 已闭环但保留周期复核 4 条（W-1~W-4）＋ 观察中 13 条（V-2~V-14、V-16~V-18；V-1/V-4/V-5/V-12 已销账，V-15 已移入 02）＋ R15 观察期收口 | 活文档 |
| **⑤ 全项目体检（2026-10-17）** | [debt/05-audit-2026-10-17.md](debt/05-audit-2026-10-17.md) | 三路只读体检的 **46 项**发现（门禁/CI 结构 20 + 文档/流程 26 + 代码/测试见该文 §四），按 **A~E 五个批次**排序；另含"体检明确无问题"清单（防误判） | 活文档（装载**整类**新发现） |

**当前计数（2026-10-17 更新）**：正式存续债 **3** 条（T-40 用户择期 / T-42 基座已具备·残留按码收敛 / T-43 已实现·待部署取证）；可动作项 **3** 条；待裁定 **2** 条（D-2/D-3；D-1 已切换）；观察中 **13** 条；已闭环待复核 **4** 条；**全项目体检新发现 46 项**（批次 A~E，见 ⑤）。

**2026-11-21 增补**：可动作项 3 → **6**（新增 A-50 状态圆点对比度 / A-51 两条内联高度 / A-52 B 类 115 总账）；观察中 13 → **14**（新增 V-19 `no-literal` 口径风险）。本轮 D1–D5 属**同步修复关闭**，按 §〇 规则 5 不占债务编号，记录见 [debt/01-archive-closed.md](debt/01-archive-closed.md)。

**维护规则（拆分后仍然适用）**：
1. **新增债务/观察项一律登记在 [03-open.md](debt/03-open.md) 或 [04-watch.md](debt/04-watch.md)**（按"能不能动"分流），**不再往主档堆正文**；
2. 做完即移入 [01-archive-closed.md](debt/01-archive-closed.md)（只增不改）；决定不做即移入 [02-accepted.md](debt/02-accepted.md)；
3. **`docs/technical-debt.md` 这个路径必须保持存在**——门禁 `scripts/check_g_030_tech_debt.py:30` 与文档同步规则 `scripts/_docs_sync_rules.py:37` 都以它为"技术债唯一数据源"入口；
4. **不要把本簿的四个文件加进 `docs/index.md`**：`check_g_037_trigger_alignment.py:162-166` 会把"index 里有、AGENTS §8.1 表里没有"判红（索引只收"按触发条件必读"的文档）；
5. 编号规则见 §〇：**已闭环的修复不套债务编号**；新编号前先 `grep` 占用。



---

**2026-11-21 收口（A-50）**：A-50（`--warning` 对比度）**已修**，可动作项 **6 → 5**（余 A-51 两条内联高度、A-52 B 类 115 总账、D2 结构性、G-013 误报、V-19 观察不在可动作口径内）。DT-12 同日关闭，附提交与 `27` #109；未新开债号。

**2026-12-07 增补（Win #5~#9 lane）**：新增观察项 **V-21**（Win/Docker 能力书启动比对双实现契约——受
「Docker 禁 import pilotstd / Win 禁 import docker」两条硬边界约束，改一侧必须同步另一侧，由跨实现矩阵
测试锁定）与 **V-22**（`legacy_qss_colors.json` 回滚快照仍保留一版——已纳入生成器指纹受控校验，待删除）
已登记 [debt/04-watch.md](debt/04-watch.md)。均为**观察项**，不是待修债；当前正式债/可动作项计数不变。
